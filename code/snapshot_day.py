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
  bars_anchor.json       universe+bench 在 asof 日的 close 原样值 + 各 bars 文件 sha256（标签端锚点，
                         2027-01-02 加：labels.py 落盘前比对；旧快照无此文件时 labels.py 不比对、只记 absent）
  signal_inputs_anchor.json  cache/{val,forecast,fund,fundamentals} 整文件 sha256+size+mtime_ns
                         +（val/forecast/fundamentals）点时前缀 sha256 + 尾窗 sha256
                         （单键尾窗 = 最后 K 行；fundamentals = NOTICE_DATE 尾窗 ∪ REPORTDATE 尾窗，带并列整组）
                         + extra 组：d624/{ann,ev} 与 signals/*/local_state（同格式）
                         （2027-01-02 加；只作物证、不改任何判据、不进 drift 判定；
                          旧快照无此文件 → drift_check 记 absent；
                          尾窗 = 信号真看得到的最后 K 行 —— 上游 val 是「今天−800 天」滚动窗口、
                          forecast/fundamentals 是 limit=12，例行刷新会挤掉最老的行，全前缀 sha
                          会天天变（a94c#1110），只有尾窗变才是会让已 settle 日改分的修订）
  manifest.sha256        sha256sum 格式清单（覆盖上面全部文件，除 manifest 自身）
"""
import argparse, hashlib, json, os, shutil, sys, time
from datetime import datetime, timezone

DEFAULT_SRC = "/data/share/stock-live"
DEFAULT_OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "snapshots")

SINGLE_FILES = ["weights.json", "perf.json", "registry.json", "mother_curve.json"]
BENCH = "sh000300"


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


BARS_ANCHOR_SYMBOLS_MAX = 300  # universe ~200 + bench；防止误把全市场 500+ 写进快照


def build_bars_anchor(src, asof, universe):
    """记录 asof 日 universe+bench 的 close 原样值 + 各 bars 文件 sha256（只读）。

    * 缺 bar / 缺日 → 该 symbol 记 None，不猜、不补；
    * universe 为空（旧 ctx 缺 universe）→ 仍记 bench 与文件 sha，并标 universe_n=0；
    * 只读 src/cache/bars，绝不写 stock-live。
    """
    bars_dir = os.path.join(src, "cache", "bars")
    syms = []
    for s in list(universe) + [BENCH]:
        if s not in syms:
            syms.append(s)
    syms = syms[:BARS_ANCHOR_SYMBOLS_MAX]
    closes = {}
    files = {}
    missing_day = []
    missing_file = []
    for s in syms:
        fp = os.path.join(bars_dir, s + ".json")
        if not os.path.isfile(fp):
            missing_file.append(s)
            continue
        try:
            files[s] = {"sha256": sha256_file(fp), "size": os.path.getsize(fp)}
            with open(fp) as f:
                bars = json.load(f).get("bars") or {}
        except (OSError, ValueError) as e:
            missing_file.append(s)
            files[s] = {"error": repr(e)}
            continue
        row = bars.get(asof)
        if not row or row.get("close") is None:
            missing_day.append(s)
            closes[s] = None
        else:
            closes[s] = row.get("close")
    return {"asof": asof, "created_at_utc": utcnow(), "source": "cache/bars (read-only)",
            "bench": BENCH, "n_symbols": len(syms), "universe_n": len(universe),
            "closes": closes, "files": files,
            "missing_day": missing_day, "missing_file": missing_file}


SIGNAL_INPUT_DIRS = ("cache/val", "cache/forecast", "cache/fund", "cache/fundamentals")
# 2027-01-02（第五次呼吸）再补两处：d624 公告/事件库（4741__evt_first / 4741__evt_subst 直读）
# 与 signals/*/local_state（4741 的 ann_supp.json、e62e__ah_premium_chg 的 hk_qfq_recent.json）。
# 都在本仓之外、都不进 ctx —— 上游改了它们同样不会改 registry / signal.py sha / meta 行为字段，
# 却会改分。只记「整文件 sha + 点时前缀（date<=asof 的行）+ 尾窗」，**不拷内容**。
# d624 是 510 只 × 2 目录（ann/ev），整库 89MB；按文件记 sha 即可（一个 symbol 一个文件）。
EXTRA_INPUT_GROUPS = {
    # d624 与 stock-live 同级（<share>/d624/…）；用 __dir__ 前缀表示「src 的上一级」→ 临时目录彩排也能测
    "d624/ann": {"root": "__dir__d624/ann", "key": "date", "tail_k": 200},
    "d624/ev": {"root": "__dir__d624/ev", "key": "date@list0", "tail_k": 60},
    "signals/4741__evt_first/local_state": {"root": "__src__signals/4741__evt_first/local_state",
                                            "key": "date@list0.dict", "tail_k": 60},
    "signals/4741__evt_subst/local_state": {"root": "__src__signals/4741__evt_subst/local_state",
                                            "key": "date@list0.dict", "tail_k": 60},
    "signals/e62e__ah_premium_chg/local_state": {"root": "__src__signals/e62e__ah_premium_chg/local_state",
                                                 "key": "date@dates", "tail_k": 30},
}
SIGNAL_INPUTS_NOT_COVERED = ["信号联网取数（如 e62e__ah_premium_chg 的 H 股腾讯行情）"]
# 只对行结构明确的两类目录做「点时前缀」指纹：只哈希 date <= asof 的行 = 信号在 asof 日可能读到的全部历史。
# cache/fund 是异构 dict（按 symbol 嵌套、日期字段不统一），只记整文件 sha。
PREFIX_SPEC = {"cache/val": "date", "cache/forecast": "NOTICE_DATE",
                "cache/fundamentals": "NOTICE_DATE"}
# 「信号实际看得到的尾部 K 行」= 每文件 date<=asof 的最后 K 行（按日期升序）。
# 为什么要有这一层（2027-01-02 a94c#1110 告知）：上游 cache/val 是「今天−800 天」滚动窗口、
# forecast/fundamentals 是 ?limit=12，每天 16:05 刷新会把**最老的行挤出窗口**（a94c 标
# window_evicted，不算修订）。全前缀 sha 会因此每天变（实测 489/510 个 val 文件），把窗口滑动
# 误报成「历史被追溯修订」。tail 指纹只看信号真正会读的那一段：例行滑动动不到它，
# 只有「信号看得到的行被改写」才变——那才是会在下一次重算里改分的那种修订。
# K 取值 = 信号回看深度的上界 + 余量：
#   val 132  ← cc80__shares_change LOOKBACK=120 行（2361/c183 取 asof 前最后一行）
#   forecast 12 ← 2ea3 WINDOW=60 / 3f5d WINDOW=40 交易日；be32 实测任意 60 交易日窗内可见行数
#                  max 11（sz001246 @ 2026-09-29）→ 9 的余量为 0，抬到 12（= fetch limit）
#   fundamentals: 见 TAIL_KEYS（NOTICE_DATE≠REPORTDATE，单键尾窗盖不住读集，be32#1236 §14）
TAIL_K = {"cache/val": 132, "cache/forecast": 12}
# 多键尾窗（2027-01-02 第六次呼吸，be32#1236 / 5c41#1252 指出）：cache/fundamentals 的
# NOTICE_DATE **不唯一**（200 文件里 89 个有同日并列，最多 6 行=同日披露多期），而读它的三路信号
# 全部按 **REPORTDATE** 排序取行（810f__quality_income 取有 DEDUCT_RATIO 的末 8 行；
# bb4b__net_margin_sq 取最新一行 + 同年度上一季度；bb4b__payout_ratio 取最新 12-31 年报行）。
# 「按 NOTICE_DATE 排序的末 9 行」不是读集的超集：129,700 个 (文件, asof) 对里 1,026 对的读行出窗
# （晚披露的旧报告期会掉出 ND 尾窗）。更糟的是**滑动**也会动读集：16:05 limit=12 挤掉 ND 最老
# 一行，可能正是 810f 在读的那行（sh600930 的 ND 2025-03-25 / RD 2024-12-31）→ 旧口径把它记成
# 「sliding_only = 无害」，实际 qa 已变。修法 = **ND 尾窗(k=9) ∪ RD 尾窗(k_rd=10)，各自带同日并列
# 整组**（并列必须整组：sh688802 在 ND 2025-06-30 有 4 行并列，切在并列中间仍漏）。
# be32 实测 129,700 对 0 漏；我在 193 个满 12 行的文件上模拟「挤一行 + 披露一行」：
# 0 漏、假阳性 ≤2/文件（挤出正好动了尾窗边界行）。多出来的那几行只会让「窗口滑动」被记成
# tail_changed —— 宁可多看一眼，不可漏看。n_tail_changed 对 fundamentals 的含义因此从
# 「行被改写」放宽为「信号读集可能变了（改写或滑出）」，summarise 里明说。
TAIL_KEYS = {"cache/fundamentals": (("NOTICE_DATE", 9), ("REPORTDATE", 10))}


def sha256_file_str(text, encoding="utf-8"):
    return hashlib.sha256(text.encode(encoding)).hexdigest()


def _canon(r):
    """行内容的规范串：同日并列行按内容排序用（指纹与文件内行序无关）。"""
    return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sorted_rows(rows, key):
    """按 key 升序；同 key 的行再按内容规范串排序 → 同一组行无论文件内顺序如何，sha 相同。
    （2027-01-02 实测：上游若只是重排同日并列行，稳定排序会让 sha 变 = 假警报）"""
    return sorted(rows, key=lambda r: ((r.get(key) or "")[:10], _canon(r)))


def signal_input_prefix(path, rel, asof):
    """点时前缀指纹（只读）：sha256(该文件里 date <= asof 的行，规范化 JSON)。

    整文件 sha 每天 16:05 例行刷新会整批变（只追加 asof 之后的新行也会变），无法区分
    「例行追加」与「追溯修订历史」；前缀指纹只会在**历史行被改写**时变——那才是会让已 settle 日
    改分的输入修订（2027-01-02 实测 sh688072 的 12-30 total_shares 被改，4 路读 cache/val 的信号改分）。
    返回 None：该目录不做前缀 / 文件解析失败 / 结构不是行列表（不猜）。
    """
    key = PREFIX_SPEC.get(rel)
    if not key:
        return None
    try:
        with open(path) as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return None
    rows = obj.get("rows") if isinstance(obj, dict) else obj
    if not isinstance(rows, list):
        return None
    sel = _sorted_rows([r for r in rows if isinstance(r, dict) and (r.get(key) or "")[:10] <= asof], key)
    body = json.dumps(sel, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    out = {"sha256": sha256_file_str(body), "n_rows": len(sel),
           "last_date": (sel[-1].get(key) or "")[:10] if sel else None,
           "scope": f"rows with {key}<=asof"}
    keys = TAIL_KEYS.get(rel)
    if keys:
        # 多键尾窗：每个键各取末 k 行**并把同日并列整组带上**，再按行去重求并集。
        # 行顺序固定按 sel 原序（即 PREFIX_SPEC 的 key 升序）→ 同一内容同一 sha。
        pick = set()
        for tkey, k in keys:
            order = sorted(range(len(sel)), key=lambda i: ((sel[i].get(tkey) or "")[:10], _canon(sel[i])))
            if len(order) > k:
                b = (sel[order[-k]].get(tkey) or "")[:10]
                order = [i for i in order if (sel[i].get(tkey) or "")[:10] >= b]
            pick.update(order)
        tail = [sel[i] for i in sorted(pick)]
        tbody = json.dumps(tail, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        out["tail"] = {"sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "first_date": (tail[0].get(key) or "")[:10] if tail else None,
                       "last_date": (tail[-1].get(key) or "")[:10] if tail else None,
                       "scope": " ∪ ".join(f"last {k} rows by {tkey}<=asof (ties whole)" for tkey, k in keys),
                       "keys": [{"key": tkey, "k": k} for tkey, k in keys]}
        return out
    k = TAIL_K.get(rel)
    if k:
        tail = sel[-k:]
        tbody = json.dumps(tail, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        out["tail"] = {"k": k, "sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "first_date": (tail[0].get(key) or "")[:10] if tail else None,
                       "last_date": (tail[-1].get(key) or "")[:10] if tail else None,
                       "scope": f"last {k} rows with {key}<=asof"}
    return out


def _extra_rows(obj, key):
    """把 5 类异构输入文件统一解成 [(date10, row), ...]（无法解析 → None，不猜）。"""
    if key == "date":                      # d624/ann: list[dict{date,...}]
        if not isinstance(obj, list):
            return None
        out = []
        for r in obj:
            if isinstance(r, dict):
                d = (r.get("date") or "")[:10]
                out.append((d, r))
        return out
    if key == "date@list0":                # d624/ev: {"ev": [[date,type,score],...]}
        rows = obj.get("ev") if isinstance(obj, dict) else obj
        if not isinstance(rows, list):
            return None
        out = []
        for r in rows:
            if isinstance(r, (list, tuple)) and r:
                out.append((str(r[0])[:10], list(r)))
        return out
    if key == "date@list0.dict":           # ann_supp.json: {sym: [[date,title],...]}
        if not isinstance(obj, dict):
            return None
        out = []
        for sym in sorted(obj):
            rows = obj.get(sym)
            if not isinstance(rows, list):
                continue
            for r in rows:
                if isinstance(r, (list, tuple)) and r:
                    out.append((str(r[0])[:10], [sym, str(r[0])[:10], r[1] if len(r) > 1 else None]))
        return out
    if key == "date@dates":                # hk_qfq_recent.json: {code:{dates:[],closes:[]}}
        if not isinstance(obj, dict):
            return None
        out = []
        for code in sorted(obj):
            v = obj.get(code)
            if not isinstance(v, dict):
                continue
            ds = v.get("dates") or []
            cs = v.get("closes") or []
            for d, c in zip(ds, cs):
                out.append((str(d)[:10], [code, str(d)[:10], c]))
        return out
    return None


def extra_input_prefix(path, group, asof):
    """d624 / local_state 的点时前缀 + 尾窗指纹（只读；结构异构 → 统一解成 (date,row) 再规范化）。

    与 cache/val 等同一道理：整文件 sha 会因为「追加 asof 之后的新行」而变，
    只有 date<=asof 的行被改写才是会让已 settle 日改分的修订。
    返回 None：解析失败/结构不认得（不猜、不补）。
    """
    spec = EXTRA_INPUT_GROUPS.get(group)
    if not spec:
        return None
    try:
        with open(path, encoding="utf-8") as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return None
    pairs = _extra_rows(obj, spec["key"])
    if pairs is None:
        return None
    sel = sorted([p for p in pairs if p[0] and p[0] <= asof],
                 key=lambda p: (p[0], json.dumps(p[1], ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":"))))
    body = json.dumps([p[1] for p in sel], ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    out = {"sha256": sha256_file_str(body), "n_rows": len(sel),
           "last_date": sel[-1][0] if sel else None,
           "scope": f"rows with {spec['key']}<=asof"}
    k = spec.get("tail_k")
    if k:
        tail = sel[-k:]
        tbody = json.dumps([p[1] for p in tail], ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
        out["tail"] = {"k": k, "sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "first_date": tail[0][0] if tail else None,
                       "last_date": tail[-1][0] if tail else None,
                       "scope": f"last {k} rows with {spec['key']}<=asof"}
    return out



def build_signal_inputs_anchor(src, asof):
    """记录信号会绕过 ctx 直接 open() 的磁盘输入文件指纹（只读，不写源）。

    2027-01-02 元尺补：池里至少 16 路信号在 factor(ctx) 里直接读磁盘文件（cache/val、cache/forecast、
    cache/fund、d624、local_state…）。这些文件不在快照里，上游追溯修订它们不会改 registry / signal.py sha /
    meta 行为字段，却会在下一次重算里改分——实测 sh688072 的 12-30 total_shares 被改写
    （292,173,270→296,942,120），4 路读 cache/val 的信号在 3 只股票上改分，Δc=+1.416e-05。
    覆盖 cache/{val,forecast,fund,fundamentals}：val/forecast/fundamentals 另记点时前缀
    （fundamentals 的 NOTICE_DATE<asof 过滤就是 ctx["fundamentals"] 的口径）；fund 异构只记整文件。
    未覆盖项如实列出，缺目录记 available=False，不猜不补。
    """
    out = {"asof": asof, "created_at_utc": utcnow(),
           "covered": list(SIGNAL_INPUT_DIRS) + [f"extra:{k}" for k in EXTRA_INPUT_GROUPS],
           "prefix_spec": {k: f"rows with {v}<=asof" for k, v in PREFIX_SPEC.items()},
           "tail_k": dict(TAIL_K),
           "tail_keys": {k: [{"key": a, "k": b} for a, b in v] for k, v in TAIL_KEYS.items()},
           "extra_tail_k": {k: v.get("tail_k") for k, v in EXTRA_INPUT_GROUPS.items()},
           "not_covered": list(SIGNAL_INPUTS_NOT_COVERED), "dirs": {}, "n_files": 0}
    for rel in SIGNAL_INPUT_DIRS:
        d = os.path.join(src, rel)
        files = {}
        if os.path.isdir(d):
            for name in sorted(os.listdir(d)):
                fp = os.path.join(d, name)
                if not name.endswith(".json") or not os.path.isfile(fp):
                    continue
                st = os.stat(fp)
                ent = {"sha256": sha256_file(fp), "size": st.st_size, "mtime_ns": st.st_mtime_ns}
                pre = signal_input_prefix(fp, rel, asof)
                if pre:
                    ent["prefix"] = pre
                files[name] = ent
            out["dirs"][rel] = {"available": True, "n_files": len(files), "files": files}
            out["n_files"] += len(files)
        else:
            out["dirs"][rel] = {"available": False, "n_files": 0, "files": {}}
    # 3) 补充组：d624 公告/事件库 + signals/*/local_state（2027-01-02 第五次呼吸补）
    out["extra"] = {}
    out["n_extra_files"] = 0
    for group, spec in EXTRA_INPUT_GROUPS.items():
        root = spec["root"]
        if root.startswith("__src__"):
            root = os.path.join(src, root[len("__src__"):])
        elif root.startswith("__dir__"):
            root = os.path.join(os.path.dirname(src.rstrip("/")), root[len("__dir__"):])
        files = {}
        if os.path.isdir(root):
            for name in sorted(os.listdir(root)):
                fp = os.path.join(root, name)
                if not name.endswith(".json") or not os.path.isfile(fp):
                    continue
                st = os.stat(fp)
                ent = {"sha256": sha256_file(fp), "size": st.st_size, "mtime_ns": st.st_mtime_ns}
                pre = extra_input_prefix(fp, group, asof)
                if pre:
                    ent["prefix"] = pre
                files[name] = ent
            out["extra"][group] = {"available": True, "root": root,
                                   "n_files": len(files), "files": files}
            out["n_extra_files"] += len(files)
        else:
            out["extra"][group] = {"available": False, "root": root, "n_files": 0, "files": {}}
    return out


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
                                           "n_leak", "last_settle_ts", "updated_at",
                                           "reason", "last_reason", "last_fingerprint", "phase", "pid")}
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

    # 3b) bars_anchor：标签端锚点。cache/bars 是活的（源升级/补取会改历史行），而 labels.py
    # 的 fwd_ret 只读 cache/bars close；快照若不含 asof 日 close，标签首次落盘前就无物可核。
    # 这里只原样记录 universe+bench 在 asof 日的 close 与各 bars 文件 sha，不改任何源。
    anchor = build_bars_anchor(src, asof, meta.get("universe") or [])
    with open(os.path.join(tmp, "bars_anchor.json"), "w") as f:
        json.dump(anchor, f, ensure_ascii=False, sort_keys=True, indent=1)

    # 3c) 信号直读磁盘输入的指纹（物证用；不改判据、不写源）。整文件 sha：每天 16:05 例行刷新会整批变，
    #     所以 drift_check 只把它当「重算差异归因」的物证，不进 drift 判定。
    inputs = build_signal_inputs_anchor(src, asof)
    with open(os.path.join(tmp, "signal_inputs_anchor.json"), "w") as f:
        json.dump(inputs, f, ensure_ascii=False, sort_keys=True, indent=1)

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
