"""影子组合的 decision 段：恒等基线 / 预热观察 / 已冻结单特征线性门。

本模块不写文件、不读标签、不联网。前向正式模式必须提供：
  1) 预热 20 个有效交易日得到的 calibration（type-7 分位规则预先固定）；
  2) 已冻结预注册正文 sha256。
这样 dry_run、warmup、formal_forward 不会在文件中混成同一种证据。
"""
from __future__ import annotations

import hashlib
import json
import math
from typing import Mapping, Sequence

DECISION_SCHEMA = "shadow-decision-v0"


def _equal_weights(signal_ids: Sequence[str]) -> dict[str, float]:
    sids = sorted(set(signal_ids))
    if not sids:
        raise ValueError("signal_ids 为空")
    return {sid: 1.0 / len(sids) for sid in sids}


def _config_sha(row: dict) -> str:
    return hashlib.sha256(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def identity_decision(signal_ids: Sequence[str], *, stage: str, observed_feature: float | None = None) -> dict:
    """k=1 的 Fixed Share 对照；warmup 的 c 只观察，不冒充已校准门。

    warmup 日 c 缺失/非法 = 预注册 §3 第 6 条 NO_DECISION（不得自动满仓/降仓），
    该日不算有效特征日（§2 表；p1_day 与 p1_readout 的计数口径一致）。
    dry_run 只做格式演练，不进入预热校准或正式段，保持恒等输出。
    """
    if stage not in {"dry_run", "warmup"}:
        raise ValueError("identity_decision 只用于 dry_run/warmup")
    base = {
        "schema": DECISION_SCHEMA,
        "stage": stage,
        "observed_cluster_cross_mean": observed_feature,
        "calibration_status": "not_applicable" if stage == "dry_run" else "pending_warmup_20_valid_days",
    }
    if stage == "warmup":
        if observed_feature is None or isinstance(observed_feature, bool) \
                or not isinstance(observed_feature, (int, float)) \
                or not math.isfinite(float(observed_feature)):
            return {**base, "mode": "NO_DECISION", "k": None, "signal_weights": None,
                    "reason": "missing_or_invalid_cluster_cross_mean",
                    "rationale": "预热日 c 缺失/非法：预注册 §3 第 6 条 NO_DECISION，不自动满仓/降仓，不计有效特征日。"}
    return {
        **base,
        "mode": "identity_baseline",
        "k": 1.0,
        "signal_weights": _equal_weights(signal_ids),
        "rationale": "恒等基线；不把预热观察或事后格式演练称为已验证风险门。",
    }


def quantile_type7(values: Sequence[float], q: float) -> float:
    """R/NumPy 常用线性分位数：位置=(n-1)q；不允许 nan。"""
    if not 0.0 <= q <= 1.0:
        raise ValueError("q 不在 [0,1]")
    xs = sorted(float(x) for x in values)
    if not xs or any(not math.isfinite(x) for x in xs):
        raise ValueError("分位数输入为空或含非有限值")
    pos = (len(xs) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def calibrate_warmup(feature_rows: Sequence[Mapping], *, warmup_asofs: Sequence[str]) -> dict:
    """只用写死的 20 个预热 asof 的 c，不读取任何 label/ret 字段。"""
    if len(warmup_asofs) != 20 or len(set(warmup_asofs)) != 20 or list(warmup_asofs) != sorted(warmup_asofs):
        raise ValueError("warmup_asofs 必须是严格排序的 20 个不重复有效特征日；无效日顺延，不填缺失")
    by_asof = {row.get("asof"): row for row in feature_rows}
    if set(by_asof) != set(warmup_asofs):
        raise ValueError("feature_rows 的 asof 集合必须与 warmup_asofs 完全一致")
    values = []
    for asof in warmup_asofs:
        value = by_asof[asof].get("cluster_cross_mean")
        if value is None or isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError(f"{asof}: cluster_cross_mean 缺失；不得伪造校准值，须按预注册处理样本不足")
        values.append(float(value))
    lo, hi = quantile_type7(values, 0.20), quantile_type7(values, 0.80)
    if not lo < hi:
        raise ValueError("预热 20/80 分位相等：k 退化为常数，不裁决，不做临时换特征")
    config = {
        "schema": DECISION_SCHEMA,
        "feature": "cluster_cross_mean",
        "warmup_asofs": list(warmup_asofs),
        "n_warmup": 20,
        "quantile_method": "type7_linear_(n-1)q",
        "q_lo": 0.20, "q_hi": 0.80,
        "c_lo": lo, "c_hi": hi,
        "label_access": "none",
    }
    config["calibration_sha256"] = _config_sha(config)
    return config


def frozen_cluster_cross_decision(
    signal_ids: Sequence[str], features: Mapping, calibration: Mapping, *,
    prereg_sha256: str,
) -> dict:
    """正式前向决策；输入不足 = NO_DECISION，不把缺失当 c=0。"""
    if len(prereg_sha256) != 64 or any(c not in "0123456789abcdef" for c in prereg_sha256):
        raise ValueError("formal_forward 必须有已冻结预注册正文 sha256")
    required = {"feature", "c_lo", "c_hi", "calibration_sha256", "warmup_asofs", "quantile_method"}
    if calibration.get("n_warmup") != 20 or calibration.get("q_lo") != 0.20 or calibration.get("q_hi") != 0.80:
        raise ValueError("calibration 必须精确对应 20 有效日与 20/80 分位")
    if calibration.get("quantile_method") != "type7_linear_(n-1)q" or calibration.get("label_access") != "none":
        raise ValueError("calibration 的分位算法或无标签访问声明不匹配")
    if not required <= set(calibration):
        raise ValueError(f"calibration 缺字段：{sorted(required - set(calibration))}")
    if calibration["feature"] != "cluster_cross_mean":
        raise ValueError("正式 v0 只接受 cluster_cross_mean，不能在正式段临时换特征")
    expected = _config_sha({k: v for k, v in calibration.items() if k != "calibration_sha256"})
    if expected != calibration["calibration_sha256"]:
        raise ValueError("calibration_sha256 不匹配")
    lo, hi = calibration["c_lo"], calibration["c_hi"]
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in (lo, hi)) or not lo < hi:
        raise ValueError("calibration 的 c_lo/c_hi 必须为有限且严格递增的数")
    c = features.get("cluster_cross_mean")
    base = {
        "schema": DECISION_SCHEMA,
        "stage": "formal_forward",
        "feature": "cluster_cross_mean",
        "observed_cluster_cross_mean": c,
        "calibration_sha256": calibration["calibration_sha256"],
        "prereg_sha256": prereg_sha256,
    }
    if c is None or isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c):
        return {**base, "mode": "NO_DECISION", "k": None, "signal_weights": None,
                "reason": "missing_or_invalid_cluster_cross_mean"}
    k = max(0.0, min(1.0, (float(c) - lo) / (hi - lo)))
    return {
        **base,
        "mode": "preregistered_cluster_cross_linear_v0",
        "k": k,
        "signal_weights": _equal_weights(signal_ids),
        "c_lo": lo, "c_hi": hi,
        "rationale": "单特征、闭式线性门；k 越大代表候选满仓系数越高，不是收益承诺。",
    }
