"""P2 信号路由：点时 A 决策与成熟后 B/C oracle 的唯一实现。

时间坐标固定为：asof 收盘打分 -> top_n 股票等权持有 h 个交易日 ->
close(t+h)/close(t)-1 - benchmark_return。A 不读取任何收益或标签；
B/C 只在成熟标签上计算，绝不代表可实现收益或可直接交易的组合。

所有集合遍历排序；缺少足够共同股票/退化信号响亮排除并留审计，不填 0。
"""
from __future__ import annotations

import math
from typing import Mapping, Sequence

from .panel import build_ranked_panel, pairwise_spearman

SCHEMA = "p2-cluster-routing-v1"
TOP_N = 20
MIN_COMMON = 30
CLUSTER_EDGE_MIN = 0.8
HORIZON = 5
FIRST_READOUT_VALID_DAYS = 100
C_MAX_K = 10


def _mean(values):
    values = list(values)
    return math.fsum(values) / len(values) if values else None


def _component_sets(raw_scores: Mapping[str, Mapping[str, float]], *, asof: str,
                    top_n: int = TOP_N, min_common: int = MIN_COMMON,
                    edge_min: float = CLUSTER_EDGE_MIN) -> dict:
    """与 P1 相同的正相关连通分量，但保留各分量的股票 top 集供路由使用。

    连边只用当日截面，不拿历史收益选团簇。单例是合法分量；负相关不合并。
    并列分数按 symbol 字典序确定性切断，只用于固定 top_n 名单，不改 Spearman 平均秩。
    """
    panel = build_ranked_panel(raw_scores, asof=asof, top_n=top_n, min_names=min_common)
    sids = sorted(panel.signals)
    parent = list(range(len(sids)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i, j):
        a, b = find(i), find(j)
        if a != b:
            parent[b] = a

    pair_rows = []
    for i, left in enumerate(sids):
        for j in range(i + 1, len(sids)):
            right = sids[j]
            rho, n_common = pairwise_spearman(
                panel.signals[left].scores, panel.signals[right].scores,
                min_common=min_common)
            pair_rows.append({"left": left, "right": right, "rho": rho, "n_common": n_common})
            if n_common >= min_common and rho is not None and rho >= edge_min:
                union(i, j)

    groups = {}
    for i, sid in enumerate(sids):
        groups.setdefault(find(i), []).append(sid)
    components = sorted((sorted(v) for v in groups.values()), key=lambda v: (v[0], len(v)))
    return {"panel": panel, "components": components, "pair_rows": pair_rows}


def _sleeve_returns(panel, labels: Mapping[str, Mapping[str, float]]) -> dict[str, float]:
    """冻结 top 名单上，每路信号一个股票等权袖珍组合的实现超额。"""
    out = {}
    for sid in sorted(panel.signals):
        top = sorted(panel.signals[sid].top)
        common = [s for s in top if s in labels]
        missing = sorted(set(top) - set(common))
        if missing or not common:
            raise ValueError(f"{sid}: 冻结 top 名单存在缺标签股票 {missing}；不静默改组合")
        out[sid] = _mean(float(labels[s]["ex"]) for s in common)
    return out


def _allocate(components: Sequence[Sequence[str]], selected_sids: set[str] | None = None,
              *, cluster_equal: bool) -> dict[str, float]:
    """团簇等权或全体有效信号等权；信号只在自身 top 股票内等权。

    selected_sids=None 表示纳入全部。C 先按实现收益选信号，再应用同一映射；
    因此 C 与 A 的收益坐标一致，不是把“平均信号收益”与“股票组合收益”相减。
    """
    groups = []
    for component in components:
        members = [s for s in component if selected_sids is None or s in selected_sids]
        if members:
            groups.append(members)
    if not groups:
        raise ValueError("空信号路由：拒绝把缺失收益当作 0")
    if cluster_equal:
        weights = {sid: 1.0 / len(groups) / len(members) for members in groups for sid in members}
    else:
        members = [sid for group in groups for sid in group]
        weights = {sid: 1.0 / len(members) for sid in members}
    return weights


def _stock_weights(panel, signal_weights: Mapping[str, float]) -> dict[str, float]:
    weights = {}
    for sid, signal_weight in sorted(signal_weights.items()):
        top = sorted(panel.signals[sid].top)
        for symbol in top:
            weights[symbol] = weights.get(symbol, 0.0) + signal_weight / len(top)
    total = math.fsum(weights.values())
    if not math.isclose(total, 1.0, rel_tol=0.0, abs_tol=1e-12):
        raise ArithmeticError(f"股票权重和不为 1：{total}")
    return dict(sorted(weights.items()))


def _sleeve_mix(sleeve_returns: Mapping[str, float], signal_weights: Mapping[str, float]) -> float:
    # 与 _stock_weights 的数学恒等式：信号内股票等权，所以可先平均再加总。
    # 单独保留此函数方便单元测试精确核对两条计算路径。
    return math.fsum(sleeve_returns[sid] * weight for sid, weight in sorted(signal_weights.items()))


def _route_from_scores(raw_scores, *, asof, horizon, top_n):
    """内部共用构造器；公开 A 接口仍只接收分数，不接收收益。"""
    if horizon != HORIZON:
        raise ValueError("P2 v1 主目标只接受 h=5")
    built = _component_sets(raw_scores, asof=asof, top_n=top_n)
    panel, components = built["panel"], built["components"]
    if not components:
        raise ValueError("无有效信号：P2 NO_DECISION，不伪造路由")
    a0_weights = _allocate(components, cluster_equal=False)
    a_weights = _allocate(components, cluster_equal=True)
    a0_stock_weights = _stock_weights(panel, a0_weights)
    a_stock_weights = _stock_weights(panel, a_weights)
    if not a0_stock_weights or not a_stock_weights:
        raise ValueError("有效信号没有可用 top 股票：P2 NO_DECISION")
    return {
        "schema": SCHEMA, "asof": asof, "horizon": horizon, "top_n": top_n,
        "status": "DECISION", "kind": "forward", "stage": "p2_observational_routing_v1",
        "A0": {"rule": "all_valid_signal_sleeves_equal", "signal_weights": a0_weights,
               "stock_weights": a0_stock_weights},
        "A": {"rule": "daily_positive_components_equal_then_signal_equal",
              "signal_weights": a_weights, "stock_weights": a_stock_weights,
              "components": components},
        "D": {"n_components_including_singletons": len(components),
              "component_sizes": [len(c) for c in components]},
        "signal_top": {sid: sorted(panel.signals[sid].top) for sid in sorted(panel.signals)},
        "source": {"feature_asof": asof, "labels_accessed": False,
                   "cluster_edge_rule": f"spearman >= +{CLUSTER_EDGE_MIN:.1f}",
                   "min_common": MIN_COMMON},
        "audit": {"n_input_signals": panel.n_input, "n_valid_signals": len(panel.signals),
                  "excluded_signals": list(panel.excluded), "pair_rows": built["pair_rows"]},
        "note": "A 是未验证的点时规则；B/C 在另一文件中、成熟后才可计算。",
    }


def a_decision(raw_scores: Mapping[str, Mapping[str, float]], *, asof: str,
               horizon: int = HORIZON, top_n: int = TOP_N) -> dict:
    """纯点时 A0/A 路由；不接收 labels 参数，从接口上阻止前视。

    A0 = 全部有效信号袖珍组合等权；A = 当日正相关团簇先等权、团内再等权。
    当前没有前向训练，因此这不是拟合后的路由器；不读取 weights.json 的资金权重。
    每路 top 名单也在当日冻结，C 评分时不得重新按收益构造。
    """
    return _route_from_scores(raw_scores, asof=asof, horizon=horizon, top_n=top_n)


def evaluate_oracles(decision: Mapping, *, raw_scores: Mapping[str, Mapping[str, float]],
                     label: Mapping, max_k: int = C_MAX_K) -> dict:
    """成熟后的一次评分；A0/A 必须与 B/C 共用完全相同的标签坐标。

    B = max(A0,A)，故 A0<=B 且 A<=B；C = max(B, oracle top-k routes)，故 B<=C。
    C 的 top-k 只选择当日已经冻结的信号袖珍组合，再按 A 的团簇均衡规则映射。
    原始 scores 仅用于验证决策与快照一致并恢复点时袖珍组合，绝不用于改名单。
    """
    if decision.get("schema") != SCHEMA or decision.get("status") != "DECISION":
        raise ValueError("P2 决策 schema/status 不匹配")
    if not label.get("mature") or label.get("h") != decision.get("horizon"):
        raise ValueError("P2 只接受相同 h 的成熟标签")
    if label.get("asof") != decision.get("asof"):
        raise ValueError("P2 决策与标签 asof 不一致")
    labels = label.get("labels")
    if not isinstance(labels, Mapping) or not labels:
        raise ValueError("成熟标签为空")
    if not isinstance(max_k, int) or isinstance(max_k, bool) or not 1 <= max_k <= C_MAX_K:
        raise ValueError("max_k 必须为 1..10 的整数")
    frozen_top = decision.get("signal_top")
    if not isinstance(frozen_top, Mapping) or not frozen_top:
        raise ValueError("决策缺少冻结的 signal_top：拒绝用标签重建名单")

    built = _component_sets(raw_scores, asof=decision["asof"], top_n=decision["top_n"])
    panel, components = built["panel"], built["components"]
    current_top = {sid: sorted(panel.signals[sid].top) for sid in sorted(panel.signals)}
    if current_top != frozen_top or components != decision["A"]["components"]:
        raise ValueError("scores 与冻结决策不一致；拒绝评分")
    expected_a0 = _allocate(components, cluster_equal=False)
    expected_a = _allocate(components, cluster_equal=True)
    if decision["A0"]["signal_weights"] != expected_a0 or decision["A"]["signal_weights"] != expected_a:
        raise ValueError("决策的 A0/A 权重与冻结团簇不一致")
    sleeve = _sleeve_returns(panel, labels)

    def score_route(name, weights, *, hindsight=False, selected=None):
        value = _sleeve_mix(sleeve, weights)
        stock_weights = _stock_weights(panel, weights)
        # 两条独立路径的差额必须只是浮点误差；坐标若不同，这里会立即失败。
        direct = math.fsum(stock_weight * float(labels[s]["ex"])
                           for s, stock_weight in stock_weights.items())
        if not math.isclose(value, direct, rel_tol=0.0, abs_tol=2e-15):
            raise ArithmeticError(f"{name}: 信号混合与股票混合坐标不一致")
        return {"route": name, "ex_return": value, "signal_weights": dict(weights),
                "stock_weights": stock_weights, "selection_uses_hindsight": hindsight,
                "selected_signal_ids": selected}

    a0 = score_route("A0", expected_a0)
    a = score_route("A", expected_a)
    ranked_signals = sorted(sleeve, key=lambda sid: (-sleeve[sid], sid))
    candidates = []
    for k in range(1, min(max_k, len(ranked_signals)) + 1):
        selected = sorted(ranked_signals[:k])
        weights = _allocate(components, set(selected), cluster_equal=True)
        candidates.append(score_route(f"C_oracle_top_{k}", weights, hindsight=True,
                                      selected=selected))
    b = max((a0, a), key=lambda row: (row["ex_return"], row["route"] == "A0"))
    b = dict(b, route="B", selection_uses_hindsight=True)
    c = max([b] + candidates, key=lambda row: (row["ex_return"], row["route"] == "B"))
    c = dict(c, route="C" if c["route"] != "B" else "C_equals_B")
    assert a0["ex_return"] <= b["ex_return"] + 1e-15
    assert a["ex_return"] <= b["ex_return"] + 1e-15
    assert b["ex_return"] <= c["ex_return"] + 1e-15
    return {
        "schema": SCHEMA + "-evaluation", "asof": decision["asof"],
        "horizon": decision["horizon"], "target_date": label.get("target_date"),
        "mature": True, "oracle_hindsight": True,
        "return_coordinate": "signal sleeves of top_n equal-weight stocks; close-to-close minus sh000300; no costs",
        "A0": a0, "A": a, "B": b, "C": c, "C_candidates": candidates,
        "B_minus_A0": b["ex_return"] - a0["ex_return"],
        "B_minus_A": b["ex_return"] - a["ex_return"],
        "C_minus_B": c["ex_return"] - b["ex_return"],
        "n_signals_ranked": len(sleeve),
        "note": "B/C 是同一实现收益坐标的事后上界；不是可交易收益、不是前向预测证据。",
    }
