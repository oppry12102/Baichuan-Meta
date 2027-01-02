#!/usr/bin/env python3
"""labels.py —— 前向收益标签（官方 cache/bars close 口径，基准 sh000300）

口径（见 docs/LABELS.md）：
    日收益标签只用 cache/bars/<sym>.json 的 close（同源、同口径），交易日历 =
    cache/bars/sh000300.json 的日期集合（约 2428 天）。
    fwd_ret(sym, asof, h) = close(t_{asof}+h) / close(t_asof) - 1
    bench_ret(asof, h)    = bench_close(t_{asof}+h) / bench_close(t_asof) - 1
    ex_ret = fwd_ret - bench_ret
    t_{asof}+h = 日历中 asof 之后第 h 个交易日（asof 当日收盘买入价 = 分母；不含 asof 当日涨跌）。
    标签「成熟」条件：t_{asof}+h 已在日历中（否则 pending）。
    时点纪律：asof 收盘后可知的一切；fwd_ret 只用 asof 之后的 bar。

用法:
    python3 code/labels.py --asof 2026-12-30 --h 1
    python3 code/labels.py --all --h 1        # 所有快照 asof
    python3 code/labels.py --news           # 只打印每个快照 asof 各 h 的成熟状态
    （输出 json 写到 data/labels/<asof>_h<h>.json + 追加 data/labels/SHA256SUMS）
"""
import argparse, hashlib, json, os, sys
from datetime import datetime, timezone

# 路径一律以本文件所在仓库为基准（LAB），不写死 /data/share/baichuan-meta-lab：
# 否则把仓库副本拷到 /tmp 彩排时，--out 缺省会静默写回生产 data/labels/（2027-01-02 踩过）。
LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = "/data/share/stock-live"
LAB_DIR = os.path.join(LAB, "data", "labels")
SNAP_DIR = os.path.join(LAB, "data", "snapshots")
BENCH = "sh000300"


def load_calendar(src=SRC):
    p = os.path.join(src, "cache", "bars", BENCH + ".json")
    b = json.load(open(p))["bars"]
    return sorted(b.keys()), b


def load_universe(asof, src=SRC, snap_dir=None):
    """优先从快照 meta.json 取 universe；否则从 ctx 取。"""
    mp = os.path.join(snap_dir or SNAP_DIR, asof, "meta.json")
    if os.path.isfile(mp):
        u = json.load(open(mp)).get("universe")
        if u:
            return u
    cp = os.path.join(src, "state", "ctx", f"ctx_{asof}.json")
    return json.load(open(cp)).get("universe")


def target_date(cal, asof, h):
    """asof 之后第 h 个交易日的日期；不存在返回 None（标签未成熟）。"""
    try:
        i = cal.index(asof)
    except ValueError:
        return None  # asof 不是交易日
    j = i + h
    return cal[j] if j < len(cal) else None


def label_for(asof, h, src=SRC, cal=None, bench=None, snap_dir=None):
    if cal is None:
        cal, bench = load_calendar(src)
    tgt = target_date(cal, asof, h)
    if tgt is None:
        return {"asof": asof, "h": h, "mature": False, "target_date": None}
    uni = load_universe(asof, src, snap_dir=snap_dir)
    b0 = bench[asof]["close"]
    b1 = bench[tgt]["close"]
    bench_ret = b1 / b0 - 1.0
    out = {}
    missing = []
    for s in uni:
        fp = os.path.join(src, "cache", "bars", s + ".json")
        if not os.path.isfile(fp):
            missing.append(s)
            continue
        bars = json.load(open(fp))["bars"]
        if asof not in bars or tgt not in bars:
            missing.append(s)
            continue
        c0 = bars[asof]["close"]
        c1 = bars[tgt]["close"]
        r = c1 / c0 - 1.0
        out[s] = {"ret": r, "ex": r - bench_ret}
    return {
        "asof": asof, "h": h, "mature": True, "target_date": tgt,
        "base_date": asof, "base_close": "cache/bars close", "bench": BENCH,
        "bench_ret": bench_ret, "n": len(out), "missing": missing,
        "labels": out,
    }


def bars_anchor_mismatch(asof, src, snap_dir):
    """标签端 bars 锚点比对（2027-01-02 加；元探 5c41 报告「标签端无 bars 锚点」的补法）。

    快照 bars_anchor.json 记了 asof 日 universe+bench 的 close 原样值（快照时点=北京 22:15 后）。
    fwd_ret 的分母就是这一格 close：若标签落盘时 cache/bars 里 asof 日的 close 与锚点不同，
    说明上游在快照之后改了这一格 → 返回差异列表交调用方 [refuse]，不写盘。
    旧快照没有 bars_anchor.json → 返回 None（不比对、只记 absent），绝不因缺锚点拒写已有流程。
    只比对 asof 日（分母）；target 日的 close 属未来，锚点无法预知，不在比对范围。
    """
    ap = os.path.join(snap_dir or SNAP_DIR, asof, "bars_anchor.json")
    if not os.path.isfile(ap):
        return None
    with open(ap) as f:
        anchor = json.load(f)
    closes = anchor.get("closes") or {}
    bad = []
    for sym, want in sorted(closes.items()):
        if want is None:
            continue
        fp = os.path.join(src, "cache", "bars", sym + ".json")
        if not os.path.isfile(fp):
            bad.append({"symbol": sym, "anchor": want, "now": None})
            continue
        try:
            row = (json.load(open(fp)).get("bars") or {}).get(asof) or {}
        except ValueError:
            bad.append({"symbol": sym, "anchor": want, "now": None})
            continue
        got = row.get("close")
        if got != want:
            bad.append({"symbol": sym, "anchor": want, "now": got})
    return bad


def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--asof")
    ap.add_argument("--h", type=int, default=1)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--news", action="store_true")
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--out", default=None, help="标签输出目录（默认 <LAB>/data/labels）")
    ap.add_argument("--snapshots", default=None, help="快照根（默认 <LAB>/data/snapshots）")
    a = ap.parse_args()
    if a.snapshots is not None:
        global SNAP_DIR
        SNAP_DIR = a.snapshots
    cal, bench = load_calendar(a.src)
    asofs = sorted(os.listdir(os.path.join(a.src, "state", "runs"))) if (a.all or a.news) else [a.asof]
    if a.news:
        for asof in asofs:
            st = []
            for h in (1, 5, 20):
                t = target_date(cal, asof, h)
                st.append(f"h{h}:{'mature@'+t if t else 'pending'}")
            print(asof, " ".join(st))
        return
    out_dir = a.out or LAB_DIR
    os.makedirs(out_dir, exist_ok=True)
    sums_path = os.path.join(out_dir, "SHA256SUMS")
    for asof in asofs:
        r = label_for(asof, a.h, a.src, cal, bench, snap_dir=a.snapshots)
        if not r["mature"]:
            print(f"[pending] {asof} h={a.h}: 目标日 {target_date(cal, asof, a.h)} 尚未到达")
            continue
        bad = bars_anchor_mismatch(asof, a.src, a.snapshots)
        if bad:
            print(f"[refuse] {asof} h={a.h}: asof 日 close 与快照 bars_anchor 不一致 "
                  f"{len(bad)} 格（上游在快照后改了分母？）——不写标签，须人工审计；"
                  f"首 3 格: {bad[:3]}", file=sys.stderr)
            continue
        r["generated_at_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        p = os.path.join(out_dir, f"{asof}_h{a.h}.json")
        body = json.dumps(r, ensure_ascii=False, sort_keys=True)
        if os.path.exists(p):
            # 已冻结标签不可覆盖：同内容（忽略 generated_at_utc）→ 跳过写盘并用旧 sha；
            # 内容变了（bar 被上游修订）→ 不改旧文件，只响亮报出来交人工审计。
            old = json.load(open(p))
            old.pop("generated_at_utc", None)
            new = json.loads(body)
            new.pop("generated_at_utc", None)
            if old != new:
                print(f"[refuse] {p} 已存在且内容不同（bar/日历被上游修订？）——不改旧文件，"
                      "须人工审计后写报告；本次不追加 SHA256SUMS", file=sys.stderr)
                continue
            sh = sha256_file(p)
        else:
            with open(p, "w") as f:
                f.write(body)
            sh = sha256_file(p)
        line = f"{sh}  {os.path.basename(p)}"
        sums = open(sums_path).read().splitlines() if os.path.exists(sums_path) else []
        if not any(l == line for l in sums):
            if any(l.endswith("  " + os.path.basename(p)) for l in sums):
                print(f"[warn] {p} 已有记录但 sha 不同（历史文件/格式差异）—— 追加新行，不覆盖旧记录", file=sys.stderr)
            with open(sums_path, "a") as f:
                f.write(line + "\n")
        print(f"[label] {asof} h={a.h} target={r['target_date']} n={r['n']} bench_ret={r['bench_ret']:.6f} "
              f"sha={sh[:12]} missing={len(r['missing'])} "
              f"anchor={'absent' if bad is None else 'checked_ok'}")


if __name__ == "__main__":
    main()
