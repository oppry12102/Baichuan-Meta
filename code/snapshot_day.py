#!/usr/bin/env python3
"""snapshot_day.py —— 百川信号池每日不可变快照（只读源 → data/snapshots/<asof>/）

用法:
    python3 code/snapshot_day.py 2026-12-31 [--src /data/share/stock-live] [--out data/snapshots]
    python3 code/snapshot_day.py --all          # 快照源中所有 state/runs/<asof> 目录

原则
  * 只读 ../stock-live/**（不写、不调接口）；产出只写 ../baichuan-meta-lab/data/snapshots/。
  * 快照 = 源文件原样字节拷贝 + sha256 清单 + meta（记录源侧 mtime/sha，便于事后发现上游改写）。
  * 不可变：目标目录已存在则只做「校验」（manifest 逐字节复核），绝不覆盖已有文件；
    若源已变化导致校验不一致则报错退出（要留新版本请换目录名或手工处理，本脚本不改旧）。
  * 先写 <asof>.tmp-<pid>/，全部写好再原子 rename 到 <asof>/。

快照内容（每个 <asof>/ 目录）
  runs/<sid>.json        当天全部信号打分（原样拷贝）
  weights.json           state/weights.json 当天版本（含 history/detail）
  perf.json              state/perf.json 当天版本
  registry.json          state/registry.json 当天版本
  mother_curve.json      state/mother_curve.json 当天版本
  meta.json              源路径/mtime/sha、asof、信号清单、universe、ctx 摘要（sha256，不拷 14MB 本体）
  manifest.sha256        sha256sum 格式清单（覆盖上面全部文件，除 manifest 自身）
"""
import argparse, hashlib, json, os, shutil, sys, time
from datetime import datetime, timezone

DEFAULT_SRC = "/data/share/stock-live"
DEFAULT_OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "snapshots")

SINGLE_FILES = ["weights.json", "perf.json", "registry.json", "mother_curve.json"]


def sha256_file(p, buf=1 << 20):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while True:
            b = f.read(buf)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build(asof, src, out_root):
    runs_dir = os.path.join(src, "state", "runs", asof)
    if not os.path.isdir(runs_dir):
        print(f"[skip] {asof}: 源 state/runs/{asof} 不存在", file=sys.stderr)
        return None
    out_dir = os.path.join(out_root, asof)
    if os.path.exists(out_dir):
        ok, msg = verify(out_dir, src)
        print(f"[exists] {asof}: {msg}")
        return ok
    tmp = os.path.join(out_root, f".{asof}.tmp-{os.getpid()}")
    if os.path.exists(tmp):
        shutil.rmtree(tmp)
    os.makedirs(os.path.join(tmp, "runs"))
    src_meta = {"runs_dir": runs_dir, "files": {}}

    # 1) runs/<sid>.json 原样拷贝
    sids = []
    for name in sorted(os.listdir(runs_dir)):
        if not name.endswith(".json"):
            continue
        p = os.path.join(runs_dir, name)
        if not os.path.isfile(p):
            continue
        dst = os.path.join(tmp, "runs", name)
        shutil.copyfile(p, dst)
        st = os.stat(p)
        src_meta["files"][f"runs/{name}"] = {"src": p, "mtime": st.st_mtime, "size": st.st_size}
        sids.append(name[:-5])

    # 2) 单文件拷贝（整份当天的 state 文件，含 history）
    for fn in SINGLE_FILES:
        p = os.path.join(src, "state", fn)
        if not os.path.isfile(p):
            print(f"[warn] {asof}: 缺 state/{fn}", file=sys.stderr)
            continue
        dst = os.path.join(tmp, fn)
        shutil.copyfile(p, dst)
        st = os.stat(p)
        src_meta["files"][fn] = {"src": p, "mtime": st.st_mtime, "size": st.st_size}

    # 3) meta：universe / ctx 摘要 / status / 信号口径
    meta = {
        "asof": asof,
        "created_at_utc": utcnow(),
        "source_root": src,
        "note": "只读源自 stock-live/state；本快照只追加不改旧；manifest.sha256 为完整性依据",
        "n_signals": len(sids),
        "signals": sids,
    }
    for cand in (f"{asof}.json",):
        ctxp = os.path.join(src, "state", "ctx", "ctx_" + cand)
        if os.path.isfile(ctxp):
            st = os.stat(ctxp)
            meta["ctx"] = {"path": ctxp, "mtime": st.st_mtime, "size": st.st_size,
                           "sha256": sha256_file(ctxp)}
            try:
                with open(ctxp) as f:
                    c = json.load(f)
                meta["universe"] = c.get("universe")
                meta["universe_n"] = len(c.get("universe") or [])
                meta["ctx_horizon_days"] = c.get("horizon_days")
                meta["ctx_bars_keys"] = len(c.get("bars") or {})
            except Exception as e:  # ctx 很大，解析失败只记事实
                meta["ctx_parse_error"] = repr(e)
    # status.json 只记当天读数（时刻性）
    stp = os.path.join(src, "state", "status.json")
    if os.path.isfile(stp):
        try:
            with open(stp) as f:
                s = json.load(f)
            meta["status_at_snapshot"] = {k: s.get(k) for k in
                                          ("asof", "last_settled_asof", "n_active", "n_signals",
                                           "n_leak", "last_settle_ts", "updated_at")}
        except Exception as e:
            meta["status_parse_error"] = repr(e)
    # registry 摘要（信号口径：horizon/top_n/present/leak）
    rp = os.path.join(tmp, "registry.json")
    if os.path.isfile(rp):
        with open(rp) as f:
            reg = json.load(f)
        meta["registry_summary"] = {
            sid: {k: v.get(k) for k in ("present", "horizon_days", "top_n", "leak_suspect",
                                        "last_status", "sha256")}
            for sid, v in sorted(reg.items())
        }
    # weights 摘要（当天权重）
    wp = os.path.join(tmp, "weights.json")
    if os.path.isfile(wp):
        with open(wp) as f:
            w = json.load(f)
        meta["weights_asof"] = w.get("asof")
        meta["weights_n"] = len(w.get("weights") or {})
        meta["weights_history_dates"] = [h.get("date") for h in (w.get("history") or [])]
        meta["weights_sum"] = round(sum((w.get("weights") or {}).values()), 8)
    meta["src_files"] = src_meta["files"]

    with open(os.path.join(tmp, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1, sort_keys=True)

    # 4) manifest.sha256（相对路径、按名字排序）
    lines = []
    for root, _, files in os.walk(tmp):
        for fn in files:
            if fn == "manifest.sha256":
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, tmp)
            lines.append(f"{sha256_file(p)}  {rel}")
    lines.sort(key=lambda l: l.split("  ", 1)[1])
    with open(os.path.join(tmp, "manifest.sha256"), "w") as f:
        f.write("\n".join(lines) + "\n")

    os.rename(tmp, out_dir)
    print(f"[made] {asof}: {len(sids)} signals + {len(lines)} files -> {out_dir}")
    return True


def verify(out_dir, src=None):
    """逐字节核对已有快照：manifest 里列的文件都在、sha 都对、没有多出来的文件。"""
    man = os.path.join(out_dir, "manifest.sha256")
    if not os.path.isfile(man):
        return False, "缺 manifest.sha256"
    want = {}
    with open(man) as f:
        for line in f:
            line = line.rstrip("\n")
            if not line:
                continue
            h, rel = line.split("  ", 1)
            want[rel] = h
    have = set()
    for root, _, files in os.walk(out_dir):
        for fn in files:
            rel = os.path.relpath(os.path.join(root, fn), out_dir)
            if rel == "manifest.sha256":
                continue
            have.add(rel)
    missing = sorted(set(want) - have)
    extra = sorted(have - set(want))
    bad = [rel for rel, h in want.items() if rel in have and sha256_file(os.path.join(out_dir, rel)) != h]
    if missing or extra or bad:
        return False, f"校验失败 missing={missing[:5]} extra={extra[:5]} bad={bad[:5]}"
    return True, f"OK {len(want)} files sha 全部一致（不可变快照，未覆盖）"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="?", help="交易日 YYYY-MM-DD")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--src", default=DEFAULT_SRC)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--verify-only", action="store_true")
    a = ap.parse_args()

    # verify-only 或已有：只核对
    if a.all:
        asofs = sorted(os.listdir(os.path.join(a.src, "state", "runs")))
    elif a.asof:
        asofs = [a.asof]
    else:
        ap.error("给 asof 或 --all")
    os.makedirs(a.out, exist_ok=True)
    rc = 0
    for asof in asofs:
        d = os.path.join(a.out, asof)
        if a.verify_only or os.path.exists(d):
            if not os.path.exists(d):
                print(f"[missing] {asof}: 无快照")
                rc = 1
                continue
            ok, msg = verify(d)
            print(f"[verify] {asof}: {'OK' if ok else 'FAIL'} {msg}")
            if not ok:
                rc = 1
        else:
            ok = build(asof, a.src, a.out)
            if not ok:
                rc = 1
    sys.exit(rc)


if __name__ == "__main__":
    main()
