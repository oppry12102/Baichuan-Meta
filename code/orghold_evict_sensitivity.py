#!/usr/bin/env python3
"""orghold_evict_sensitivity.py —— orghold 封顶挤出「会不会真改分」的逐股判别器（只读，元工 be32，2027-01-02 §18）。

为什么需要它
    元探 5c41（c843930）发现：`orghold.json` 的读者 `810f__inst_flow._series` / `810f__ind_instflow._series`
    **逐列跳 None**（`v = r[idx]; if v is None: continue`）→ 「第 k 个非空值」可以落到很老的行 →
    真实读深 **48 = KEEP_OH 封顶**，而 b823 的 per-symbol 尾窗 k=17 盖不住。
    后果：年报季 Q4 行入库 → 810f daemon 弹掉 index 0 → `drift_check` 记 **`cap_evicted`（良性）**，
    但 index 0 可能正是信号在读的那行 → 分数真的变了。本口用 b823 未改动的
    `build_signal_inputs_anchor` + `compare_signal_inputs` 独立端到端复现（/tmp 造树）：
      弹 310 只  → n_cap_evicted=1，tail sha 不变；真实 810f__inst_flow **153/187 改分**（max|Δ| 0.385）
      弹 5 只    → 同样 n_cap_evicted=1；真实 **153/187 改分**（含 4 只被点名股 + 秩外溢）
      弹 3 只（读深 ≤17 的股）→ n_cap_evicted=1，**改分 0**（这时 cap_evicted 是真的良性）
    → 「cap_evicted 是否良性」是**逐股票**的：取决于该股被弹出的 index 0 是否是它的读行。
    asof=2026-12-31 实测：universe 内 **10 只**股票的某个分量读行就是 index 0（且单独弹出 10/10 都改分），
    **72 只**读深 >17（尾窗之外）；全 510 只里 23 只读 index 0、177 只深度 >17。

判据（全部只读、可复算；不猜、不补）
    对每只到顶（48 行）的 universe 股票，按读者源码语义找它在 asof 的读行集合（每分量 ser[-1-k]），
    与「弹出 index 0 后」的读行集合对比：
      READS_INDEX0  某分量的读行 == index 0 → 弹出后该分量值变 → **必改分**（除非分量不足不打分）
      EVICT1        读行 == index 1      → 本季不动，**下一次挤出**就动它
      DEEP>17       读行落在尾窗 k=17 之外（不是 index 0/1）→ 尾窗盖不住（改写它 tail 不报）；连挤多季会到它
      SAFE          读行全在末 17 行内 → 单次挤出是真良性
    可选 `--factor`：调真实 `signal.py::factor` 做单股反事实（改 /tmp 副本，不碰源），给出改分股票数。

用法
    python3 code/orghold_evict_sensitivity.py [asof] [--universe-from-ctx] [--factor]
    默认 asof=cache/bars 日历的最后一日；`--factor` 慢（每只 ~0.4s）。
"""
import argparse
import datetime as dt
import importlib.util
import json
import os
import shutil
import sys
import tempfile

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
LAG = {"03-31": 30, "06-30": 62, "09-30": 31, "12-31": 120}
SPEC = {"02": 1, "03": 4, "04": 2, "07": 1}       # 与 810f__inst_flow.SPEC 一致
COLS = ("02", "03", "04", "07")
TAIL_K = 17                                        # b823 6726abc 的 orghold per-symbol 尾窗
CAP = 48                                           # 810f KEEP_OH
READERS = ("810f__inst_flow", "810f__ind_instflow")


def _pub(rd):
    try:
        return (dt.date.fromisoformat(rd[:10]) + dt.timedelta(days=LAG.get(rd[5:10], 120))).isoformat()
    except Exception:
        return None


def read_rows(rows, asof):
    """读者语义（逐列跳 None、可用日 < asof）下每分量实际读的**原始行下标** → {type: (latest, k_back)}。

    与 810f__inst_flow._series 一致：m[rd] = v（同报告期后行覆盖，但文件里 REPORT_DATE 唯一）；
    ser 升序；读 ser[-1]（最新）与 ser[-1-k]（k 季前）。分量不足（len(ser) <= k）→ 该分量不参与。
    """
    out = {}
    nvis = 0
    for i, r in enumerate(rows):
        if str(r[0])[:10] >= asof:
            break
        nvis = i + 1
    for t, k in SPEC.items():
        idx = 1 + COLS.index(t)
        ser = [i for i in range(nvis) if rows[i][idx] is not None and (_pub(str(rows[i][0])[:10]) or "9999") < asof]
        if len(ser) > k:
            out[t] = (ser[-1], ser[-1 - k])
    return out, nvis


def classify(rows, asof, tail_k=TAIL_K):
    """→ {sym: {class, reads_index0:[type], evict1_types:[type], deep_types:[type], nvis, n_rows}}

    class（按「单次封顶挤出 index 0 对读行的影响」分层，保守取最重）：
      READS_INDEX0  某分量的读行 == index 0             → 弹出后该分量值变 → **必改分**（除非分量不足）
      EVICT1        读行 == index 1                      → 本季不动，**下一次挤出**就动它
      DEEP>17       读行落在尾窗 k 之外但不是 index 0/1   → 尾窗盖不住（改写它 tail 不报），挤出要连挤多次
      SAFE          读行全在末 tail_k 行内                → 单次挤出是真良性
    深度定义：`min(ser[-1], ser[-1-k])` 距可见末尾的行数（两行任一在窗外都算——读者两行都要）。
    """
    res = {}
    for s, rws in rows.items():
        if not rws:
            continue
        rr, nvis = read_rows(rws, asof)
        if not rr:
            continue
        idx0 = [t for t, (a, b) in rr.items() if 0 in (a, b)]
        ev1 = [t for t, (a, b) in rr.items() if 1 in (a, b)]
        deep = [t for t, (a, b) in rr.items() if min(a, b) < nvis - tail_k]
        if idx0:
            cls = "READS_INDEX0"
        elif ev1:
            cls = "EVICT1"
        elif deep:
            cls = "DEEP>17"
        else:
            cls = "SAFE"
        res[s] = {"class": cls, "reads_index0": idx0, "evict1_types": ev1, "deep_types": deep,
                  "nvis": nvis, "n_rows": len(rws)}
    return res


def load_universe(asof, src=SRC):
    """从 stock-live/state/ctx/ctx_<asof>.json 读 universe；缺则 None（不猜）。"""
    p = os.path.join(src, "state", "ctx", f"ctx_{asof}.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f).get("universe") or None
    except (OSError, ValueError):
        return None


def _load_signal(name, src=SRC):
    p = os.path.join(src, "signals", name, "signal.py")
    spec = importlib.util.spec_from_file_location(name, p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def factor_counterfactual(ctx, oh, syms, src=SRC, readers=READERS):
    """单股反事实：对每个 sym 单独弹 index 0（在 /tmp 副本上）→ 用真实 signal.py 算改分股票数。

    返回 {reader: {sym: n_changed_in_universe}}；ctx 需含 universe / fund_dir（fund_dir 会被替换）。
    """
    out = {r: {} for r in readers}
    tmp = tempfile.mkdtemp(prefix="oh_evict_")
    try:
        base = os.path.join(tmp, "base")
        os.makedirs(base)
        with open(os.path.join(src, "cache", "fund", "orghold.json"), encoding="utf-8") as f:
            obj = json.load(f)
        with open(os.path.join(base, "orghold.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        for n in os.listdir(os.path.join(src, "cache", "fund")):
            if n != "orghold.json":
                os.symlink(os.path.join(src, "cache", "fund", n), os.path.join(base, n))
        mods = {r: _load_signal(r, src) for r in readers}
        base_scores = {}
        for r, m in mods.items():
            m._CACHE.clear()
            base_scores[r] = m.factor(dict(ctx, fund_dir=base))
        for s in syms:
            if len((obj["oh"].get(s) or [])) < 2:
                continue
            ev = os.path.join(tmp, "ev_" + s)
            os.makedirs(ev)
            obj2 = json.loads(json.dumps(obj))
            obj2["oh"][s] = obj2["oh"][s][1:] + [[_future_quarter(obj2["oh"][s]), None, None, None, None]]
            with open(os.path.join(ev, "orghold.json"), "w", encoding="utf-8") as f:
                json.dump(obj2, f, ensure_ascii=False)
            for n in os.listdir(os.path.join(src, "cache", "fund")):
                if n != "orghold.json":
                    os.symlink(os.path.join(src, "cache", "fund", n), os.path.join(ev, n))
            for r, m in mods.items():
                m._CACHE.clear()
                f2 = m.factor(dict(ctx, fund_dir=ev))
                b = base_scores[r]
                out[r][s] = sum(1 for k in b if f2.get(k) != b[k])
            shutil.rmtree(ev)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def _future_quarter(rows):
    """弹出一行后补上的占位报告期 = 文件里最新 REPORT_DATE 的下一季（只是占位，pub ≥ asof 不进读集）。"""
    last = max(str(r[0])[:10] for r in rows)
    y, mm = int(last[:4]), int(last[5:7])
    ny, nm = (y, mm + 3) if mm < 10 else (y + 1, 3)
    return "%04d-%02d-%s" % (ny, nm, {"3": "31", "6": "30", "9": "30", "12": "31"}[str(nm)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?")
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--factor", action="store_true", help="对 READS_INDEX0 的股票做真实 signal.py 反事实（慢）")
    ap.add_argument("--json")
    a = ap.parse_args()
    src = a.src
    cal_p = os.path.join(src, "cache", "bars", "sh000300.json")
    with open(cal_p, encoding="utf-8") as f:
        bars = json.load(f)["bars"]
    cal = sorted(str(k)[:10] for k in bars if len(str(k)) >= 10)
    asof = a.asof or cal[-1]
    with open(os.path.join(src, "cache", "fund", "orghold.json"), encoding="utf-8") as f:
        oh = json.load(f)["oh"]
    uni = load_universe(asof, src)
    cls = classify(oh, asof)
    atcap = {s for s, r in oh.items() if len(r) == CAP}
    def tally(syms):
        c = {"READS_INDEX0": [], "EVICT1": [], "DEEP>17": [], "SAFE": []}
        for s in syms:
            if s in cls:
                c[cls[s]["class"]].append(s)
        return c
    all_t = tally(sorted(cls))
    uni_t = tally(sorted(set(cls) & set(uni))) if uni else None
    out = {"asof": asof, "src": src, "tail_k": TAIL_K, "cap": CAP,
           "n_syms": len(oh), "n_at_cap": len(atcap), "universe_n": (len(uni) if uni else None),
           "all": {k: len(v) for k, v in all_t.items()},
           "universe": ({k: len(v) for k, v in uni_t.items()} if uni_t else None),
           "universe_reads_index0": (uni_t or {}).get("READS_INDEX0"),
           "universe_deep": (uni_t or {}).get("DEEP>17")}
    print("[orghold-evict] asof=%s  tail_k=%d  cap=%d  n_syms=%d  at_cap=%d  universe=%s"
          % (asof, TAIL_K, CAP, len(oh), len(atcap), len(uni) if uni else "n/a"))
    print("  全部股票      : 读 index0 %d / 下次挤出 %d / 深度>%d %d / 安全 %d"
          % (len(all_t["READS_INDEX0"]), len(all_t["EVICT1"]), TAIL_K, len(all_t["DEEP>17"]), len(all_t["SAFE"])))
    if uni_t:
        print("  universe 内   : 读 index0 %d / 下次挤出 %d / 深度>%d %d / 安全 %d"
              % (len(uni_t["READS_INDEX0"]), len(uni_t["EVICT1"]), TAIL_K, len(uni_t["DEEP>17"]), len(uni_t["SAFE"])))
        print("  读 index0 的 universe 股票:", uni_t["READS_INDEX0"])
    if a.factor and uni:
        cands = uni_t["READS_INDEX0"]
        ctx_p = os.path.join(src, "state", "ctx", f"ctx_{asof}.json")
        with open(ctx_p, encoding="utf-8") as f:
            ctx = json.load(f)
        cf = factor_counterfactual(ctx, oh, cands, src)
        out["counterfactual_n_changed"] = {r: {s: n for s, n in d.items()} for r, d in cf.items()}
        for r, d in cf.items():
            print("  反事实 %s: 逐只弹出 → 改分股票数 %s" % (r, d))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    return out


if __name__ == "__main__":
    main()
