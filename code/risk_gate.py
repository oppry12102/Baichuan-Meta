"""显式风险门状态机 v0（候选阈值，尚未预注册冻结）。

风险分数由外部可观测特征给出，范围 [0,1]。状态机不使用收益标签、不调用 LLM。
数据无效 = HOLD_NO_DECISION，并原样保留已提交状态；绝不把缺数据解释为低风险。
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
import math
import hashlib
import json

CONFIG_VERSION = "candidate-v0-unfrozen"


@dataclass(frozen=True)
class GateConfig:
    enter_defensive: float = 0.65
    exit_defensive: float = 0.35
    confirm_days: int = 2
    release_days: int = 3
    recovery_days: int = 5
    normal_exposure: float = 1.0
    defensive_exposure: float = 0.50
    recovery_exposure: float = 0.75
    version: str = CONFIG_VERSION

    def __post_init__(self) -> None:
        if not (0.0 <= self.exit_defensive < self.enter_defensive <= 1.0):
            raise ValueError("须满足 0 <= exit_defensive < enter_defensive <= 1")
        if min(self.confirm_days, self.release_days, self.recovery_days) < 1:
            raise ValueError("确认/释放/恢复天数必须为正整数")
        if not (0.0 <= self.defensive_exposure <= self.recovery_exposure <= self.normal_exposure <= 1.0):
            raise ValueError("仓位须满足 defensive <= recovery <= normal 且均在 [0,1]")


@dataclass(frozen=True)
class GateState:
    regime: str = "NORMAL"
    high_streak: int = 0
    low_streak: int = 0
    recovery_age: int = 0
    exposure: float = 1.0
    last_asof: str | None = None
    n_valid_decisions: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, row: dict) -> "GateState":
        state = cls(**row)
        if state.regime not in {"NORMAL", "DEFENSIVE", "RECOVERY"}:
            raise ValueError(f"未知 regime: {state.regime}")
        return state


def _config_audit(config: GateConfig) -> dict:
    values = asdict(config)
    canonical = json.dumps(values, sort_keys=True, separators=(",", ":")).encode()
    return {"config": values, "config_sha256": hashlib.sha256(canonical).hexdigest()}


def _next_asof_guard(previous: str | None, current: str) -> None:
    if not isinstance(current, str) or len(current) != 10:
        raise ValueError("asof 必须是 YYYY-MM-DD 字符串")
    if previous is not None and current <= previous:
        raise ValueError(f"asof 必须严格递增，禁止重复计 streak：{previous} -> {current}")


def decide(state: GateState, asof: str, risk_score: float | None, config: GateConfig = GateConfig()) -> tuple[GateState, dict]:
    """推进一步；返回 (新状态, 可序列化决策)。重复 asof 响亮报错，防重复累计。"""
    _next_asof_guard(state.last_asof, asof)
    if risk_score is None or isinstance(risk_score, bool) or not isinstance(risk_score, (int, float)) or not math.isfinite(risk_score) or not 0.0 <= risk_score <= 1.0:
        return state, {
            "asof": asof, "action": "HOLD_NO_DECISION", "reason": "missing_or_invalid_risk_score",
            "risk_score": None, "exposure": state.exposure, "regime": state.regime,
            "state": state.to_dict(), **_config_audit(config),
        }

    risk = float(risk_score)
    regime = state.regime
    high, low = state.high_streak, state.low_streak
    recovery_age = state.recovery_age
    exposure = state.exposure
    reason = "hold_regime"

    if regime == "NORMAL":
        high = high + 1 if risk >= config.enter_defensive else 0
        low = 0
        if high >= config.confirm_days:
            regime, exposure, reason = "DEFENSIVE", config.defensive_exposure, "confirmed_high_risk"
            high, low, recovery_age = 0, 0, 0
        else:
            exposure = config.normal_exposure
            reason = "high_risk_pending_confirmation" if high else "normal"
    elif regime == "DEFENSIVE":
        low = low + 1 if risk <= config.exit_defensive else 0
        high = 0
        exposure = config.defensive_exposure
        if low >= config.release_days:
            regime, exposure, reason = "RECOVERY", config.recovery_exposure, "confirmed_risk_release"
            high, low, recovery_age = 0, 0, 0
        else:
            reason = "release_pending_confirmation" if low else "defensive"
    elif regime == "RECOVERY":
        high = high + 1 if risk >= config.enter_defensive else 0
        low = 0
        if high >= config.confirm_days:
            regime, exposure, reason = "DEFENSIVE", config.defensive_exposure, "risk_returned_during_recovery"
            high, low, recovery_age = 0, 0, 0
        else:
            recovery_age += 1
            if recovery_age >= config.recovery_days:
                regime, exposure, reason = "NORMAL", config.normal_exposure, "recovery_window_complete"
                high, low, recovery_age = 0, 0, 0
            else:
                exposure = config.recovery_exposure
                reason = "recovery"
    else:
        raise ValueError(f"未知 regime: {regime}")

    new_state = GateState(regime=regime, high_streak=high, low_streak=low,
                          recovery_age=recovery_age, exposure=exposure,
                          last_asof=asof, n_valid_decisions=state.n_valid_decisions + 1)
    return new_state, {
        "asof": asof, "action": "SET_SHADOW_EXPOSURE", "reason": reason,
        "risk_score": risk, "exposure": exposure, "regime": regime,
        "state": new_state.to_dict(), **_config_audit(config),
    }
