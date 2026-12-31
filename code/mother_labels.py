"""母组合 h 日累计超额标签的成熟时构造（研究标签，不是交易指令）。

输入是决策日和后续日的不可变快照。只允许读取 <= label_asof 的曲线行；
label_asof 之前先保存决策，成熟后才可构造 y。绝不从 asof=t 的快照拿未来。
"""
from __future__ import annotations

from datetime import date
import hashlib
import json
import math
from pathlib import Path
from typing import Mapping, Sequence


class LabelError(ValueError):
    pass


def sha256_file(path: str | Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise LabelError(f"非法交易日：{value!r}") from exc


def _curve_index(rows: Sequence[Mapping]) -> dict[str, Mapping]:
    out = {}
    for row in rows:
        if not isinstance(row, Mapping) or not isinstance(row.get("date"), str):
            raise LabelError("mother_curve 行缺 date")
        day = row["date"]
        _parse_day(day)
        if day in out:
            raise LabelError(f"mother_curve 重复交易日：{day}")
        for key in ("ret", "bench_ret"):
            value = row.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= -1.0:
                raise LabelError(f"{day}: {key} 非法：{value!r}")
        out[day] = row
    return out


def mature_mother_label(
    decision_asof: str,
    horizon: int,
    future_snapshots: Sequence[str | Path],
    *,
    benchmark_asof: str | None = None,
) -> dict:
    """用 future_snapshots 的 mother_curve 构造决策日后的 h 日累计超额。

    future_snapshots 是 t+1 ... t+N 的快照路径（可含更多日），每条路径名就是 asof。
    label_asof 自动取第 h 个实际存在的 curve 交易日，不猜周末/节假日。
    """
    _parse_day(decision_asof)
    if not isinstance(horizon, int) or isinstance(horizon, bool) or horizon < 1:
        raise LabelError("horizon 必须是正整数")
    # 先按路径顺序核对所有输入快照；母曲线中的“第 h 个后决策日”一旦确定，
    # 更晚的 curve 日不再参与本标签。这样保留修订冲突审计，又避免成熟后 provenance 漂移。
    daily: dict[str, Mapping] = {}
    provenance = {}
    seen_asofs = set()
    label_asof = None
    for raw_path in sorted(future_snapshots, key=lambda p: Path(p).name):
        path = Path(raw_path)
        asof = path.name
        _parse_day(asof)
        if asof <= decision_asof:
            raise LabelError(f"future snapshot {asof} 不晚于 decision_asof {decision_asof}")
        seen_asofs.add(asof)
        manifest = path / "manifest.sha256"
        if not manifest.is_file():
            raise LabelError(f"缺快照 manifest：{manifest}")
        with (path / "mother_curve.json").open() as f:
            rows = json.load(f)
        if not isinstance(rows, list):
            raise LabelError(f"{path}: mother_curve 不是 list")
        # 保留此快照截止 asof 的行，防调用方把 t+20 全曲线当 t+1 的输入。
        eligible = [r for r in rows if isinstance(r, Mapping) and r.get("date", "") <= asof]
        index = _curve_index(eligible)
        if label_asof is None:
            candidates = sorted(day for day in index if decision_asof < day <= asof)
            if len(candidates) >= horizon:
                label_asof = candidates[horizon - 1]
        for day, row in index.items():
            if day <= decision_asof:
                continue
            if day in daily:
                old = daily[day]
                if any(float(old[k]) != float(row[k]) for k in ("ret", "bench_ret")):
                    raise LabelError(f"{day}: 不同后续快照的 mother_curve 行不一致，须 P0 审计")
                continue
            daily[day] = row
            # 第 h 个 curve 日之后的记录不属于本标签；即使它在目标快照的累计曲线里也不记。
            if label_asof is None or day <= label_asof:
                provenance[day] = {
                    "snapshot": str(path), "snapshot_manifest_sha256": sha256_file(manifest),
                    "mother_curve_sha256": sha256_file(path / "mother_curve.json"),
                }

    days = sorted(d for d in daily if label_asof is None or d <= label_asof)
    if len(days) < horizon:
        return {
            "schema": "mother-forward-label-v0", "asof": decision_asof, "horizon": horizon,
            "mature": False, "n_available_days": len(days), "label_asof": None,
            "reason": "awaiting_future_settled_snapshots",
        }
    selected = days[:horizon]
    if selected[-1] != label_asof:
        raise LabelError(f"label_asof={label_asof} 与所选 curve 日不一致，须审计快照")
    # 快照集合有缺日时，连续 h 个 curve 交易日仍可取；但输入路径必须覆盖 label_asof，
    # 以保证我们实际见到了目标日的已校验快照，而非只靠更晚快照回填。
    if label_asof not in seen_asofs:
        raise LabelError(f"缺目标日 {label_asof} 的快照，不能把更晚曲线当作当时已成熟")
    mother_growth = math.prod(1.0 + float(daily[d]["ret"]) for d in selected)
    bench_growth = math.prod(1.0 + float(daily[d]["bench_ret"]) for d in selected)
    y = mother_growth - bench_growth
    if benchmark_asof is not None and benchmark_asof != label_asof:
        raise LabelError("benchmark_asof 与 label_asof 不一致")
    return {
        "schema": "mother-forward-label-v0", "asof": decision_asof, "horizon": horizon,
        "mature": True, "label_asof": label_asof, "component_dates": selected,
        "mother_growth": mother_growth, "benchmark_growth": bench_growth,
        "mother_excess_growth_difference": y,
        "formula": "prod(1+mother_ret)-prod(1+bench_ret)",
        "cost_note": "mother_curve 的平台真实撮合口径；与 cache/bars 朴素信号标签不同",
        "provenance": provenance,
    }
