#!/usr/bin/env python3
"""orghold_wave_decompose.py —— orghold 封顶挤出波的「改分归因」（只读，元工 be32，2027-01-02 §19）。

为什么需要它
    b823 第十次呼吸（423ca98）把 orghold 的 per-symbol 尾窗改 48=cap → 封顶挤出报 `tail_changed`。
    但 `tail_changed` 是**文件级**标签：年报季 Q4 行入库 → 310 只到顶股各弹 index 0 →
    `drift_check` 报 `n_tail_changed=1`，可是它不告诉你**多少只、哪几只**分数真的动了。
    本脚本按读者源码语义把「一波挤出」的改分拆成两部分：
      DIRECT  该股某分量的读行 (ser[-1], ser[-1-k]) 的 (REPORT_DATE, value) 对变了 → 该股**值**真变
      SPILL   该股读值没变，但**别的股**某分量消失/加入 → 截面中心化秩重排 → 该股分数**微动**
              （810f__inst_flow 每分量 `len(m) < 20` 才跳过、否则全员 `_crank`；任一成员变动都外溢）
    另报 NEXT_WAVE：本次没动、但下一次挤出就会动（读行 == index 1 且到顶）。

判据（只读、可复算；不猜、不补）
    读行语义与 `810f__inst_flow._series` 一致：可用日 = REPORT_DATE + 法定截止（30/62/31/120）< asof，
    **逐列跳 None**，`ser[-1]` 与 `ser[-1-k]`（k: 02→1 / 03→4 / 04→2 / 07→1）。
    波定义：对每个到顶股，文件末尾追加 1 行「不可见行」（pub >= asof，读者跳过）再截断到 KEEP_OH=48
    → 等价于「弹 index 0」。可用 `--factor` 调真实 signal.py 做全量反事实核对改分数。

用法
    python3 code/orghold_wave_decompose.py [asof] [--factor] [--json PATH]
    默认 asof=cache/bars 日历最后一日。退出码 0。
"""
import argparse
import importlib.util
import json
import os
import shutil
import sys
import tempfile

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code.orghold_evict_sensitivity import COLS, SPEC, load_universe, read_rows  # noqa: E402

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
CAP = 48                                            # 810f refresh_fund_caches.KEEP_OH
READERS = ("810f__inst_flow", "810f__ind_instflow")
PHANTOM = ["2099-12-31", None, None, None, None]   # 追加的不可见行：pub>=asof → 读者跳过，只占位挤出


def _val(rows, i, t):
    r = rows[i]
    return (str(r[0])[:10], r[1 + COLS.index(t)])


def reads_pairs(rows, asof):
    """→ {type: ((date, value)_latest, (date, value)_kback)}（读行身份+值，与读者语义一致）。"""
    rr, _ = read_rows(rows, asof)
    return {t: (_val(rows, rr[t][0], t), _val(rows, rr[t][1], t)) for t in rr}


def apply_wave(oh, n=1, cap=CAP):
    """对每只追加 n 行不可见行后截断到 cap（= 弹掉最老 n 行）。"""
    out = {}
    for s, rows in oh.items():
        r = list(rows) + [list(PHANTOM) for _ in range(n)]
        out[s] = r[-cap:]
    return out


def decompose(oh, asof, universe=None, n=1):
    """→ {sym: {"class": DIRECT|SPILL|NONE, "types": [...]}}，只对「读值可能变」的股票给 DIRECT。"""
    nxt = apply_wave(oh, n=n)
    out = {}
    for s, rows in oh.items():
        if not rows:
            continue
        a = reads_pairs(rows, asof)
        b = reads_pairs(nxt[s], asof)
        diff = [t for t in set(a) | set(b)
                if (t not in a) != (t not in b) or (t in a and t in b and a[t] != b[t])]
        out[s] = {"class": "DIRECT" if diff else "NONE", "types": sorted(diff)}
    return out


def next_wave(oh, asof, cap=CAP):
    """本次不动、下次挤出就动的股票（读行 == index 1 且到顶）。"""
    res = {}
    for s, rows in oh.items():
        if len(rows) != cap:
            continue
        rr, _ = read_rows(rows, asof)
        ts = [t for t, (a, b) in rr.items() if 1 in (a, b) and 0 not in (a, b)]
        if ts:
            res[s] = ts
    return res


def factor_all(oh_wave, asof, universe, src=SRC, readers=READERS):
    """真实 signal.py 全量反事实 → {reader: {sym: Δ}}（只在 /tmp 副本上写）。"""
    ctx_p = os.path.join(src, "state", "ctx", f"ctx_{asof}.json")
    if not os.path.isfile(ctx_p):
        return {}
    with open(ctx_p, encoding="utf-8") as f:
        ctx = json.load(f)
    uni = universe or ctx.get("universe") or []
    tmp = tempfile.mkdtemp(prefix="oh_wave_")
    try:
        fd = os.path.join(tmp, "fund")
        os.makedirs(fd)
        p = os.path.join(fd, "orghold.json")

        def w(obj):
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"oh": obj}, f)

        out = {}
        for rd in readers:
            sp = importlib.util.spec_from_file_location(rd, os.path.join(src, "signals", rd, "signal.py"))
            m = importlib.util.module_from_spec(sp)
            sp.loader.exec_module(m)
            c = dict(ctx)
            c["fund_dir"] = fd
            w(oh_wave["base"])
            m._CACHE.clear()
            base = m.factor(c)
            m._CACHE.clear()
            w(oh_wave["wave"])
            m._CACHE.clear()
            new = m.factor(c)
            m._CACHE.clear()
            out[rd] = {s: new.get(s, 0.0) - base.get(s, 0.0) for s in uni
                       if (s in base) != (s in new) or (s in base and base[s] != new.get(s))}
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?", default=None)
    ap.add_argument("--factor", action="store_true", help="调真实 signal.py 做全量反事实（~3s）")
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    asof = a.asof
    if not asof:
        from code.ann_supp_freshness import load_cal
        asof = load_cal(SRC)[-1]
    with open(os.path.join(SRC, "cache", "fund", "orghold.json"), encoding="utf-8") as f:
        oh = json.load(f)["oh"]
    uni = load_universe(asof, src=SRC) or []
    uni_set = set(uni)
    dec = decompose(oh, asof)
    atcap = {s for s, r in oh.items() if len(r) == CAP}
    direct = sorted(s for s, d in dec.items() if d["class"] == "DIRECT")
    nxt = next_wave(oh, asof)
    out = {"asof": asof, "src": SRC, "cap": CAP, "n_syms": len(oh), "n_at_cap": len(atcap),
           "universe_n": len(uni_set),
           "direct_all": {s: dec[s]["types"] for s in direct},
           "direct_universe": [s for s in direct if s in uni_set],
           "direct_outside": [s for s in direct if s not in uni_set],
           "next_wave_universe": {s: ts for s, ts in nxt.items() if s in uni_set},
           "next_wave_outside_n": sum(1 for s in nxt if s not in uni_set),
           "phantom": PHANTOM}
    print("[orghold-wave] asof=%s cap=%d n_syms=%d at_cap=%d universe=%d"
          % (asof, CAP, len(oh), len(atcap), len(uni_set)))
    print("  DIRECT（读值真变）: 全部 %d 只 / universe 内 %d 只 %s"
          % (len(direct), len(out["direct_universe"]), out["direct_universe"]))
    print("                    universe 外 %d 只 %s" % (len(out["direct_outside"]), out["direct_outside"]))
    print("  NEXT_WAVE（下次挤出就动，universe 内）: %d 只 %s"
          % (len(out["next_wave_universe"]), sorted(out["next_wave_universe"])))
    if a.factor:
        cf = factor_all({"base": oh, "wave": apply_wave(oh, 1)}, asof, uni, src=SRC)
        for rd, d in cf.items():
            spilled = [s for s in d if s not in direct]
            mx_sp = max((abs(d[s]) for s in spilled), default=0.0)
            mx_d = max((abs(d[s]) for s in d if s in direct), default=0.0)
            out.setdefault("counterfactual", {})[rd] = {
                "n_changed": len(d), "n_direct": sum(1 for s in d if s in direct),
                "n_spill": len(spilled), "max_abs_direct": mx_d, "max_abs_spill": mx_sp}
            print("  反事实 %s: universe 改分 %d/%d = DIRECT %d + SPILL %d ；max|Δ| direct %.4f / spill %.5f"
                  % (rd, len(d), len(uni_set), sum(1 for s in d if s in direct), len(spilled), mx_d, mx_sp))
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
    return out


if __name__ == "__main__":
    main()
