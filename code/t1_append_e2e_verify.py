#!/usr/bin/env python3
"""t1_append_e2e_verify.py —— 用 b823 自己的 build_signal_inputs_anchor + drift_check 端到端验证
「T+1 追加会让 1-04 起每天报假警报」（只读源，只写 /tmp，元探 5c41，2027-01-02）

做法
    1) 在 /tmp 造一个「asof 日 22:15 时刻」的 stock-live 树：cache/{val,forecast,fundamentals} 与 d624 用符号链接
       指向真源（它们与本问题无关，必须逐字节相同）；只把
         * cache/fund/{fflow,rzrq}.json  去掉 date >= asof 的行（次日 08:20 daemon 才追加 asof 当日行）
         * signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json  去掉 date >= asof 的 H bar
       （= 重建 asof 22:15 的文件状态）。
    2) 用**未改动的** `snapshot_day.build_signal_inputs_anchor` 对这棵树建锚点，写到 /tmp 的假快照目录。
    3) 用**未改动的** `drift_check.compare_signal_inputs(snap_dir, 真源, asof)` 判定 → 拿到 b823 自己的分类结果。
    4) 与 `t1_append_noise_audit.py` 的预测对照。

口径说明（如实记录）
    * fflow 有 KEEP_FF=320 封顶且 493/510 symbol 已到顶：asof 22:15 的真实文件是「320 行、止于 asof-1」，
      即比今天的文件少一个 asof 当日行、多一个最老行。本脚本只做「去掉 asof 当日行」（ capped symbol 变成 319 行），
      **最老那一行无法还原**（810f 的原始落地 pkl 在 /data/workspace/research/data，本容器不可见）。
      这不改变分类结果（prefix 两种情形都变）；纯封顶挤出的情形由 t1_append_noise_audit 的「第 2 次刷新」链覆盖。
    * 不改判据、不写源、不碰 /data/share/stock-live；/tmp 之外的唯一写入是本脚本自己的输出。

用法
    python3 code/t1_append_e2e_verify.py [asof] [--keep]      # 默认 asof=2026-12-31；--keep 保留 /tmp 树
"""
import json
import os
import shutil
import sys
import time

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code import drift_check  # noqa: E402
from code.snapshot_day import build_signal_inputs_anchor  # noqa: E402

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
DEFAULT_ASOF = "2026-12-31"
ROOT = os.environ.get("T1_E2E_ROOT", "/tmp/t1_e2e")
HK_REL = "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"
FUND_FILES = ("fflow.json", "rzrq.json")


def _row_date(r):
    if isinstance(r, (list, tuple)) and r and isinstance(r[0], str):
        return r[0][:10]
    if isinstance(r, dict):
        d = r.get("date") or r.get("NOTICE_DATE") or r.get("REPORTDATE")
        return str(d)[:10] if d else None
    return None


def _count_rows(obj):
    """递归统计行数（fflow 是 {generated, ff:{sym:[...]}} 嵌套结构）。"""
    if isinstance(obj, list):
        return sum(1 for r in obj if _row_date(r))
    if isinstance(obj, dict):
        return sum(_count_rows(v) for v in obj.values())
    return 0


def _strip_rows(obj, asof):
    if isinstance(obj, list):
        return [r for r in obj if (_row_date(r) or "") < asof]
    if isinstance(obj, dict):
        return {k: _strip_rows(v, asof) for k, v in obj.items()}
    return obj


def _strip_hk(obj, asof):
    out = {}
    for code, v in obj.items():
        ds = [str(x)[:10] for x in (v.get("dates") or [])]
        cs = list(v.get("closes") or [])
        keep = [(d, c) for d, c in zip(ds, cs) if d < asof]
        out[code] = {"dates": [d for d, _ in keep], "closes": [c for _, c in keep]}
    return out


def make_tree(asof):
    if os.path.exists(ROOT):
        shutil.rmtree(ROOT)
    src = os.path.join(ROOT, "src")
    os.makedirs(src)
    # 无关目录：符号链接到真源（只读）
    for rel in ("cache/val", "cache/forecast", "cache/fundamentals", "state"):
        os.makedirs(os.path.join(src, os.path.dirname(rel)), exist_ok=True)
        os.symlink(os.path.join(SRC, rel), os.path.join(src, rel))
    os.symlink(os.path.join(os.path.dirname(SRC.rstrip("/")), "d624"),
               os.path.join(ROOT, "d624"))
    # cache/fund：只重写两个日频文件，其余符号链接
    os.makedirs(os.path.join(src, "cache", "fund"))
    for name in sorted(os.listdir(os.path.join(SRC, "cache", "fund"))):
        if not name.endswith(".json"):
            continue
        dst = os.path.join(src, "cache", "fund", name)
        if name in FUND_FILES:
            with open(os.path.join(SRC, "cache", "fund", name), encoding="utf-8") as f:
                obj = json.load(f)
            n0 = _count_rows(obj)
            obj2 = _strip_rows(obj, asof)
            n1 = _count_rows(obj2)
            with open(dst, "w", encoding="utf-8") as f:
                json.dump(obj2, f, ensure_ascii=False)
            print("  [strip] cache/fund/%s: %d → %d 行" % (name, n0, n1))
        else:
            os.symlink(os.path.join(SRC, "cache", "fund", name), dst)
    # e62e local_state：只重写 hk 快照
    hk_dst = os.path.join(src, HK_REL)
    os.makedirs(os.path.dirname(hk_dst), exist_ok=True)
    with open(os.path.join(SRC, HK_REL), encoding="utf-8") as f:
        hk = json.load(f)
    hk2 = _strip_hk(hk, asof)
    n0 = sum(len(v["dates"]) for v in hk.values())
    n1 = sum(len(v["dates"]) for v in hk2.values())
    with open(hk_dst, "w", encoding="utf-8") as f:
        json.dump(hk2, f, ensure_ascii=False)
    print("  [strip] %s: %d → %d 行" % (HK_REL, n0, n1))
    # 其余 local_state 组符号链接
    for grp in ("4741__evt_first", "4741__evt_subst"):
        d = os.path.join(src, "signals", grp, "local_state")
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.symlink(os.path.join(SRC, "signals", grp, "local_state"), d)
    return src


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    asof = args[0] if args else DEFAULT_ASOF
    print("[e2e] asof=%s 源=%s（只读）" % (asof, SRC))
    src = make_tree(asof)
    t = time.time()
    anchor = build_signal_inputs_anchor(src, asof)
    print("[e2e] 建锚点 %.1fs  n_files=%s n_extra_files=%s"
          % (time.time() - t, anchor.get("n_files"), anchor.get("n_extra_files")))
    # 锚点把 extra 组的 root 固化成建锚点时的绝对路径（b823 的设计：d624/local_state 都在 src 树之外）。
    # 这里要模拟「同一棵树在快照之后被上游刷新」，所以把 root 指回真源；
    # 这是本脚本唯一对锚点做的改写，且只改路径、不碰任何指纹值。
    n_relink = 0
    for grp, d in (anchor.get("extra") or {}).items():
        root = d.get("root") or ""
        if root.startswith(src):
            d["root"] = os.path.join(SRC, root[len(src):].lstrip("/"))
            n_relink += 1
    print("[e2e] extra 组 root 指回真源：%d 个（%s）" % (n_relink, sorted((anchor.get("extra") or {}))))
    snap = os.path.join(ROOT, "snap", asof)
    os.makedirs(snap, exist_ok=True)
    with open(os.path.join(snap, "signal_inputs_anchor.json"), "w", encoding="utf-8") as f:
        json.dump(anchor, f, ensure_ascii=False, sort_keys=True, indent=1)
    t = time.time()
    res = drift_check.compare_signal_inputs(snap, SRC, asof)
    print("[e2e] compare_signal_inputs %.1fs" % (time.time() - t))
    print("[e2e] 计数：整文件变 %s / prefix 变 %s / tail 变 %s / sliding_only %s / deep_changed %s"
          "（其中 no_tail %s）/ 缺失 %s / 新增 %s"
          % (res["n_file_changed"], res["n_prefix_changed"], res["n_tail_changed"],
             res["n_prefix_sliding_only"], res["n_prefix_deep_changed"],
             res.get("n_prefix_changed_no_tail"), res["n_missing_now"], res["n_new_since"]))
    print("[e2e] 逐目录：")
    for rel, d in sorted(res["dirs"].items(), key=lambda kv: kv[0]):
        if d["n_file_changed"] or d["n_prefix_changed"]:
            print("   %-46s 整文件变=%s prefix变=%s tail变=%s sliding=%s deep=%s no_tail=%s"
                  % (rel, d["n_file_changed"], d["n_prefix_changed"], d["n_tail_changed"],
                     d["n_prefix_sliding_only"], d["n_prefix_deep_changed"],
                     d["n_prefix_changed_no_tail"]))
    print("[e2e] tail_changed 明细：")
    for x in res["tail_changed"]:
        print("   %s/%s  k=%s per_sym_k=%s  anchor_tail.n_rows=%s live_tail.n_rows=%s"
              % (x["dir"], x["file"], x.get("k"), x.get("per_sym_k"),
                 (x.get("anchor_tail") or {}).get("n_rows"), (x.get("live_tail") or {}).get("n_rows")))
    print("[e2e] deep_changed 明细：")
    for x in res["deep_changed"]:
        print("   %s/%s  no_tail=%s  n_rows %s→%s"
              % (x["dir"], x["file"], x.get("no_tail"), x.get("anchor_n_rows"), x.get("live_n_rows")))
    out = {"asof": asof, "anchor_src": src, "live_src": SRC,
           "counts": {k: res[k] for k in ("n_file_changed", "n_prefix_changed", "n_tail_changed",
                                          "n_prefix_sliding_only", "n_prefix_deep_changed",
                                          "n_prefix_changed_no_tail", "n_missing_now", "n_new_since")},
           "dirs": res["dirs"],
           "tail_changed": [{k: x.get(k) for k in ("dir", "file", "k", "per_sym_k")} for x in res["tail_changed"]],
           "deep_changed": [{k: x.get(k) for k in ("dir", "file", "no_tail", "anchor_n_rows", "live_n_rows")}
                            for x in res["deep_changed"]]}
    with open(os.path.join(ROOT, "e2e_result.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    print("[e2e] 结果已写 %s" % os.path.join(ROOT, "e2e_result.json"))
    if "--keep" not in sys.argv:
        shutil.rmtree(os.path.join(ROOT, "src"), ignore_errors=True)


if __name__ == "__main__":
    main()
