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
                         （2027-01-02 第十一次呼吸：forecast 尾窗改**自然日窗 120 天**、fundamentals 改
                          **pit 尾窗**（ND<asof 按 REPORTDATE 末 12 = ctx 契约）、fundamentals 前缀改严格 <asof；
                          上游 fund_refresh 取数窗口 12→50 后旧口径会假报/漏报，见 reports/2027-01-02-*）
                         +（val/forecast/fundamentals）点时前缀 sha256 + 尾窗 sha256
                         +（cache/fund）逐 symbol「asof 可见行」指纹（2027-01-02 第七次呼吸；5c41#1252）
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
from datetime import datetime, timedelta, timezone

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
# 2027-01-02 第九次呼吸（5c41#1421/#1436）：extra 组的 prefix 口径从 `date<=asof` 收紧为 **`date<asof`**。
# 理由：这三类读者都只读严格 `<asof` 的行 —— 4741 的 `_ft_list`/`_ev_groups` 里，date==asof 的公告
# 落在交易日索引 j=g 而 v=bisect_right(cal,d)=g+1 → lo=max(j,v,g0)=g+1 > hi=g → 当日公告对当日分数贡献 0
# （只影响次日起的「首发」判据）；e62e 只读 `date <= cal[g-1]`（滞后一个 A 股交易日）。
# 旧口径下「次日刷新补上 date==asof 的行」会每天改 prefix → 假警报（5c41 t1_append_noise_audit）。
EXTRA_INPUT_GROUPS = {
    # d624 与 stock-live 同级（<share>/d624/…）；用 __dir__ 前缀表示「src 的上一级」→ 临时目录彩排也能测
    # d624/ann 不切尾窗（2027-01-02 第七次呼吸；be32 §15 b7ac192 + 5c41 extra_tail_margin_audit）：读它的
    # 4741 两路读集 = 交易日窗口 [g-99,g] ∪ 每条窗口行「同模板上一条」（判首发）；实测 382/510 文件伸出
    # tail-200（2,509 行），抬到 2400(=文件封顶) 才 0 漏（恒等式，不是论证）→ 尾窗盖不住读集。
    # 改用「全可见历史前缀」（date<=asof 全部行）作指纹：任何可见行被改/删/补都变 prefix（d624 已停更，
    # 无窗口滑动噪声）→ drift_check 记 deep_changed(no_tail)。
    "d624/ann": {"root": "__dir__d624/ann", "key": "date", "tail_k": None, "scope": "lt"},
    # d624/ev：读集 age∈[0,80) 交易日，全期 max 深度 40 → k=60 够（余量 20）。
    "d624/ev": {"root": "__dir__d624/ev", "key": "date@list0", "tail_k": 60, "scope": "lt"},
    # ann_supp 是「多股票同文件 + 逐日累积」（无淘汰）：尾窗无论怎么切都不等于读集（4741 的首发判据要
    # 回看同模板上一条，合并表深度可达 782；per-symbol k=12 只是当天行数、余量 0）→ 不切尾窗，
    # 用全可见前缀（文件小：231 行/76 只；追加 date>asof 的行不改前缀）→ 任何可见行被改/删都变 prefix。
    "signals/4741__evt_first/local_state": {"root": "__src__signals/4741__evt_first/local_state",
                                            "key": "date@list0.dict", "tail_k": None, "scope": "lt"},
    "signals/4741__evt_subst/local_state": {"root": "__src__signals/4741__evt_subst/local_state",
                                            "key": "date@list0.dict", "tail_k": None, "scope": "lt"},
    # hk_qfq_recent：122 只 H 股同文件、每 code 最多 250 根、每天重写 → 必须 per-code 尾窗。
    # k=40（5c41 多 asof 扫描：全期深度 max 36 = 2026-10-08 00168，H 股在 A 股休市日也有行；
    # be32 §15 的 k=30 只在天数正好时 0 漏，249 个 asof 里 149 个有漏、8.16% 读行）。
    # per_sym_cap=250（e62e refresh_ah_snapshot.py KEEP=250）：tail 40 < 250 → cap_evicted 允许。
    "signals/e62e__ah_premium_chg/local_state": {"root": "__src__signals/e62e__ah_premium_chg/local_state",
                                                 "key": "date@dates", "per_sym_tail_k": 40,
                                                 "per_sym_cap": 250, "scope": "lt"},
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
#   forecast: **自然日窗**（TAIL_DATE_WINDOW），不是「末 K 行」
#   fundamentals: **pit 尾窗**（PIT_TAIL_DIRS + TAIL_KEYS），= ctx["fundamentals"] 的契约本身
# 2027-01-02 第十一次呼吸（上游 src/fund_refresh.py 8e63b8a 把 FORECAST_LIMIT / FUNDAMENTALS_LIMIT
# 从 12 改成 50 = data_plane pageSize 上限；1-04 16:05 那轮刷新起生效，1-04 22:15 的快照就是扩张后的文件）：
#   · forecast 的「末 12 行」原本**等于** fetch limit，扩张后 133/200 在役文件变长；按 (NOTICE_DATE, 内容)
#     排序取末 12 行会因**边界同日并列被截断**而变 → 实测 26 个文件报 tail_changed（107 个 deep_changed），
#     而真实读集一条没变（真实 signal.py 反事实：3f5d 200/200 逐位相同，2ea3 两边都 0 分）。
#     改用**自然日窗**：读者窗口是 asof 锚定的交易日窗（2ea3 WINDOW=60td / 3f5d 40td），2017-2026 全日历
#     60td 的最大自然日跨度 = **101 天** → (asof-120d, asof] 恒为读集超集（余量 19 天），且与文件长度、
#     同日并列截断、fetch limit 都无关（实测 12 行文件 vs 50 行文件：200/200 尾窗逐字相同）。
#   · fundamentals 的「ND 末 9 ∪ RD 末 10（date<=asof 可见集）」在 50 行数据下**盖不住读集**
#     （实测 1,285 个 (文件, asof) 对的三路读行出窗；12 行数据下是 0），且 ND==asof 的晚到行会**假报**
#     tail_changed（ctx 的 load_fundamentals_pit 是严格 ND<asof，当日公告谁都读不到）。
#     改用 pit 尾窗 = ND<asof 内按 REPORTDATE 末 12（并列整组）——它就是 ctx["fundamentals"][sym] 的定义，
#     读集 ⊆ 尾窗是恒等式（0 漏），扩张前后 200/200 相同。
TAIL_K = {"cache/val": 132}
TAIL_DATE_WINDOW = {"cache/forecast": 120}
PIT_TAIL_DIRS = ("cache/fundamentals",)
TAIL_KEYS = {"cache/fundamentals": (("REPORTDATE", 12),)}
# 点时前缀的可见集口径：默认 `date <= asof`（cache/val 的 cc80__shares_change 读 <=asof；
# cache/forecast 的 2ea3 读 `nd <= asof`）；**cache/fundamentals 用严格 `<asof`** —— 读它的三路信号
# 全部经 ctx["fundamentals"]，而 `load_fundamentals_pit` 是 `NOTICE_DATE < asof`；ND==asof 的当日公告
# 谁都读不到。旧口径（<=asof）下「次日刷新补上 ND==asof 的行」会每天报假 deep_changed（实测 200 文件 ×
# 2428 asof 里有 5,024 个 (文件, asof) 对存在 ND==asof 的行）。前缀输出带 `date_cmp` → 旧锚点（无此字段，
# 视作 le）与新口径重算时由 drift_check 记 `scope_mismatch`（口径差，不是修订）。
PREFIX_SCOPE = {"cache/fundamentals": "lt"}
# 上游 fetch limit（data_plane pageSize 上限 50，src/fund_refresh.py 8e63b8a 起）：
# 满 limit 时新行进来挤掉最老一行（window_evicted）。**仅如实记进锚点 tail.cap，不做判定闸门**——
# 「行数减少 + 尾窗未变 = 良性滑动」的正确性由「尾窗未变」本身保证（见 drift_check 注释）。
FETCH_CAP = {"cache/forecast": 50, "cache/fundamentals": 50}
# 「例行窗口滑动是良性的」这三个目录（a94c#1110）：cache/val = 今天−800 天滚动窗口、
# cache/forecast / cache/fundamentals = ?limit=12 —— 上游刷新会挤掉最老的行（window_evicted，
# 不算修订）。drift_check 只在**这些**目录上用「行数减少 = sliding_only（良性）」这一刻画；
# 其余组（d624、local_state、cache/fund）行数减少不等于良性滑动（可能是日期后移/改写），照实报。
WINDOW_EVICTS_BENIGN = ("cache/val", "cache/forecast", "cache/fundamentals")

# cache/fund（2027-01-02 第七次呼吸；5c41#1252 发现、be32 §15.3b）：12 路在役信号 **直读** 这些文件
# （权重合计 0.18731）：810f 九路 + bb4b__payout_ratio 读 ctx["fund_dir"]，cc80__dy /
# cc80__earnings_quality 写死路径 —— 但此前 signal_inputs_anchor 对这里只记整文件 sha（无前缀/尾窗）。
# 而 810f 的 refresh_fund_caches.py daemon 每天 08:20 增量重建 9 个文件（fflow/rzrq 日频追加；
# dividend_dps / cashflow_bs 的 NOTICE_DATE 会按方案公告日单调后移）→ 整文件 sha **天天变**，
# 分不清「例行追加」与「动了 asof 可见行」。这里记「asof 可见行（date<=asof）」的**逐 symbol** 指纹。
FUND_VISIBLE_DIRS = ("cache/fund",)

# cache/fund 逐文件「读集口径」（2027-01-02 第九次呼吸；5c41#1421/#1436 的 B+D）：
# 从 1-05 起每天会被上游 08:20 刷新打中 3 次（T+1 追加 + 封顶挤出），而那三行没有一行是信号读得到的
# （5c41 用我未改动的 build_signal_inputs_anchor + compare_signal_inputs 端到端证实）。
# 两处修：
#   ① scope：810f 九路 + bb4b__payout_ratio + 810f__quality_income 全部 **严格 `date<asof`**
#      （mainflow/margin_cool 源码 `if r[0][:10] >= asof: break`；holder/top10/accrual 按 NOTICE_DATE < asof；
#       inst_flow/ind_instflow 按「可用日 < asof」）。**例外**：cc80__dy 读 `NOTICE_DATE <= asof`（365 天窗）、
#       cc80__earnings_quality 读 `nd <= asof` → dividend_dps / deduct_ratio 仍用 `date<=asof`
#       （否则会漏掉 asof 当日公告的派息档 / 财报档）。
#   ② per-symbol 尾窗（k = 读深实测 + 10，且 k <= 该文件封顶）：全历史 asof × 510 只扫描得到的**读深最大值**：
#      fflow 60（2025-12-15 bj920185）/ rzrq 21 / holder_num 7 / top10_hold 3 / cashflow_bs 10
#      → k = 70 / 31 / 17 / 13 / 20。这样「T+1 追加」在 `<asof` 口径下不可见、
#      「封顶挤出（fflow KEEP_FF=320，挤出的是 320 深度那行）」落在尾窗之外
#      → drift_check 分类为 cap_evicted（行数减少=挤出），不再冒充 deep_changed 告警。
#   ②b **orghold.json 例外（2027-01-02 第十次呼吸；5c41 c843930 + be32 §18）**：810f__inst_flow /
#      ind_instflow 的 `_series(rows, asof, idx)` 是**逐列**跳 None（`v = r[idx]; if v is None: continue`）
#      → 某类机构只有 5 个非空值时 `ser[-1-k]` 指到 index 0 → **真实读深 48 = KEEP_OH 封顶**（不是 7）。
#      读深 == 封顶 ⇒「行数减少 + 尾窗未变 = 挤出在读集之外」这个断言**不成立**（挤掉的 index 0 可能就是读行）。
#      → orghold 的 tail_k 取 **48（= KEEP_OH）**：尾窗 = 全可见集，**封顶挤出让 tail sha 变 → tail_changed**
#      （不再被记成 cap_evicted）；`cap` 字段落进锚点，drift_check 的 cap_evicted 只有 `tail_k < cap` 才允许
#      （fflow 70<320 ✔、hk 40<250 ✔）。
#      dividend_dps / deduct_ratio 无封顶、读者用 `<=asof` → 不切尾窗（全可见前缀），任何可见行变都是真告警。
FUND_FILE_SPEC = {
    "fflow.json": {"scope": "lt", "tail_k": 70, "read_depth": 60, "cap": 320,
                   "readers": ["810f__mainflow"]},
    "rzrq.json": {"scope": "lt", "tail_k": 31, "read_depth": 21, "cap": None,
                  "readers": ["810f__margin_cool"]},
    # orghold：读深 48 == KEEP_OH 封顶（逐列跳 None）→ tail_k 取 48（尾窗=全可见集），
    # 封顶挤出报 tail_changed；cap 落进锚点供 drift_check 做「tail_k < cap 才许 cap_evicted」的结构前提。
    "orghold.json": {"scope": "lt", "tail_k": 48, "read_depth": 48, "cap": 48,
                     "readers": ["810f__inst_flow", "810f__ind_instflow"]},
    "holder_num.json": {"scope": "lt", "tail_k": 17, "read_depth": 7, "readers": ["810f__holder_conc"]},
    "top10_hold.json": {"scope": "lt", "tail_k": 13, "read_depth": 3,
                        "readers": ["810f__top10_conc", "810f__ind_top10conc"]},
    "cashflow_bs.json": {"scope": "lt", "tail_k": 20, "read_depth": 10,
                         "readers": ["810f__accrual_quality"]},
    "dividend_dps.json": {"scope": "le", "tail_k": None, "read_depth": None,
                          "readers": ["cc80__dy(<=asof)", "bb4b__payout_ratio(<asof)",
                                      "810f__quality_income(<asof)"]},
    "deduct_ratio.json": {"scope": "le", "tail_k": None, "read_depth": None,
                          "readers": ["cc80__earnings_quality(<=asof)"]},
    "industry.json": {"scope": "le", "tail_k": None, "read_depth": None,
                      "readers": ["810f__ind_top10conc", "810f__ind_instflow", "810f__accrual_quality"]},
}
FUND_DEFAULT_SPEC = {"scope": "le", "tail_k": None, "read_depth": None, "readers": []}


def sha256_file_str(text, encoding="utf-8"):
    return hashlib.sha256(text.encode(encoding)).hexdigest()


def _canon(r):
    """行内容的规范串：同日并列行按内容排序用（指纹与文件内行序无关）。"""
    return json.dumps(r, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sorted_rows(rows, key):
    """按 key 升序；同 key 的行再按内容规范串排序 → 同一组行无论文件内顺序如何，sha 相同。
    （2027-01-02 实测：上游若只是重排同日并列行，稳定排序会让 sha 变 = 假警报）"""
    return sorted(rows, key=lambda r: ((r.get(key) or "")[:10], _canon(r)))


def _fund_row_date(r):
    """cache/fund 行日期：兼容 [date, ...] 与 {"date"/"NOTICE_DATE"/"REPORTDATE": ...}（同 5c41 fund_visible_diag）。"""
    if isinstance(r, (list, tuple)) and r and isinstance(r[0], str):
        return r[0][:10]
    if isinstance(r, dict):
        d = r.get("date") or r.get("NOTICE_DATE") or r.get("REPORTDATE")
        return str(d)[:10] if d else None
    return None


def _fund_flat_parts(obj):
    """cache/fund 异构 JSON → {"part.sym" 或 symbol: value}（跳过 generated）。

    三种形态（2027-01-02 实测 9 个文件）：
      * 扁平 {sym: [[date, ...], ...]}（deduct_ratio / dividend_dps / rzrq）→ key = symbol；
      * 嵌套 {generated, part: {sym: [[date, ...], ...]}}（fflow.ff / holder_num.hn / orghold.oh /
        top10_hold.to；cashflow_bs 有 cf/np/ta 三个行部分 + ind 字符串映射）→ key "part.sym"；
      * 标量映射（industry: {generated, ind:{sym:str}, full:{sym:str}}）→ 字符串值（无日期行，n=0）。
    """
    if not isinstance(obj, dict):
        return None
    if obj and all(isinstance(v, list) for v in obj.values()):
        return {str(s): v for s, v in obj.items()}
    out = {}
    for k, v in obj.items():
        if k == "generated":
            continue
        if isinstance(v, dict):
            for s, x in v.items():
                out[f"{k}.{s}"] = x
        else:
            out["(scalar)" + str(k)] = v
    return out


def _fund_sym_rows_hash(rows, date_cmp):
    """单 symbol 可见行的规范化 sha（与文件内行序无关）。

    行内容规范串只算一次（既是排序键也是指纹本体，免二次 dumps；rzrq 83.9 万行 ~5s）。
    返回 (sha_full, n, last_date, rows_sorted) —— rows_sorted 供尾窗切用（按 (date, 内容) 排序）。
    """
    by_d = {}
    dup = False
    for r in rows:
        d = _fund_row_date(r)
        if d in by_d:
            dup = True
        by_d[d] = r
    if not dup:
        # 快路径（绝大多数：一个 symbol 一天一行，如 rzrq 838k 行）→ 按日期排序后整体 dumps 一次
        rows.sort(key=_fund_row_date)
        h = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True,
                                      separators=(",", ":")).encode("utf-8")).hexdigest()
        return h, len(rows), (rows[-1] and _fund_row_date(rows[-1])), rows
    # 同日多行（如 cashflow_bs 同日多期）→ 再按内容规范串排序，与文件内行序无关
    pairs = sorted((_fund_row_date(r), _canon(r)) for r in rows)
    h = hashlib.sha256("\n".join(c for _, c in pairs).encode("utf-8")).hexdigest()
    rows_sorted = [json.loads(c) for _, c in pairs]
    return h, len(rows), pairs[-1][0], rows_sorted


def fund_visible_prefix(path, rel, asof, spec=None):
    """cache/fund 的「asof 可见行」逐 symbol 指纹 + 逐 symbol 尾窗（只读）。

    2027-01-02 第九次呼吸（5c41#1421/#1436 的 B+D）：
      * **scope 逐文件定**（FUND_FILE_SPEC）：`lt` = date < asof（810f 九路 / bb4b / quality_income 全部严格 <），
        `le` = date <= asof（只有 cc80__dy 的 dividend_dps 与 cc80__earnings_quality 的 deduct_ratio，
        以及无日期的 industry 映射）。旧版一律 <=asof → 次日 08:20 追加的 date==asof 行每天改 prefix（假警报）。
      * **逐 symbol 尾窗**（k = 读深实测 + 10，见 FUND_FILE_SPEC）：有 tail_k 的文件另记 `tail`
        （每 symbol 可见行按 (date, 内容) 排序后的末 k 行；与文件内行序无关）→ 封顶挤出
        （fflow KEEP_FF=320 / orghold KEEP_OH=48 挤掉的是 320/48 深度那行，远在尾窗之外）不再冒充 deep_changed。
        **prefix 仍记全可见行**（保留「读集之外被改也要看见」的能力），drift_check 只按 tail 判定。
      * 没有可见行的 symbol（只有 date>=asof 的行 / 空列表）不进指纹 → 追加未来行不改变指纹。
      * n_rows 减少**不**等于良性滑动（dividend_dps / cashflow_bs 的日期会单调后移，行会「移出」可见集）。
    返回 None：不是该目录 / 解析失败（不猜）。
    """
    if rel not in FUND_VISIBLE_DIRS:
        return None
    if spec is None:
        spec = FUND_FILE_SPEC.get(os.path.basename(path), FUND_DEFAULT_SPEC)
    date_cmp = spec.get("scope") or "le"
    tail_k = spec.get("tail_k")
    try:
        with open(path) as f:
            obj = json.load(f)
    except (OSError, ValueError):
        return None
    parts = _fund_flat_parts(obj)
    if parts is None:
        return None
    keep = (lambda d: d < asof) if date_cmp == "lt" else (lambda d: d <= asof)
    cmp_txt = "date<asof" if date_cmp == "lt" else "date<=asof"
    entries, n_rows, last = {}, 0, None
    tail_entries, t_rows, t_last = {}, 0, None
    for key, val in parts.items():
        if isinstance(val, list):
            rows = [r for r in val if 0 < len((d := _fund_row_date(r) or "")) and keep(d)]
            if not rows:
                continue
            h, n, dmax, rows_sorted = _fund_sym_rows_hash(rows, date_cmp)
            if last is None or dmax > last:
                last = dmax
            entries[key] = [h[:16], n]
            n_rows += n
            if tail_k:
                tk = rows_sorted[-tail_k:] if len(rows_sorted) > tail_k else rows_sorted
                t2 = [r for r in tk if isinstance(r, (dict, list))]
                th = hashlib.sha256(json.dumps(t2, ensure_ascii=False, sort_keys=True,
                                               separators=(",", ":")).encode("utf-8")).hexdigest()
                tail_entries[key] = [th[:16], len(t2)]
                t_rows += len(t2)
                if t2:
                    dl = _fund_row_date(t2[-1])
                    if t_last is None or (dl and dl > t_last):
                        t_last = dl
        else:
            entries[key] = [sha256_file_str(_canon(val))[:16], 0]
    body = json.dumps(sorted(entries.items()), ensure_ascii=False, separators=(",", ":"))
    out = {"kind": "fund_visible_rows", "sha256": sha256_file_str(body),
           "n_rows": n_rows, "n_syms": len(entries), "last_date": last,
           "date_cmp": date_cmp,
           "scope": f"per-symbol rows with {cmp_txt} (cache/fund; rows sorted by (date, content))",
           "syms": entries}
    if tail_k:
        tbody = json.dumps(sorted(tail_entries.items()), ensure_ascii=False, separators=(",", ":"))
        out["tail"] = {"per_sym_k": tail_k, "sha256": sha256_file_str(tbody),
                       "n_rows": t_rows, "n_syms": len(tail_entries), "last_date": t_last,
                       "cap": spec.get("cap"),
                       "scope": f"per-symbol last {tail_k} rows with {cmp_txt} "
                                f"(cache/fund; k=读深实测+10 且 <= 封顶; rows sorted by (date, content))"}
    return out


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
    dcmp = PREFIX_SCOPE.get(rel, "le")
    keep = (lambda d: d < asof) if dcmp == "lt" else (lambda d: d <= asof)
    sel = _sorted_rows([r for r in rows if isinstance(r, dict) and keep((r.get(key) or "")[:10])], key)
    body = json.dumps(sel, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    out = {"sha256": sha256_file_str(body), "n_rows": len(sel),
           "last_date": (sel[-1].get(key) or "")[:10] if sel else None,
           "date_cmp": dcmp,
           "scope": f"rows with {key}{'<asof' if dcmp == 'lt' else '<=asof'}"}
    keys = TAIL_KEYS.get(rel)
    if keys:
        # 键尾窗：每个键各取末 k 行**并把同日并列整组带上**，再按行去重求并集。
        # 行顺序固定按 base 原序（= PREFIX_SPEC 的 key 升序、同键按内容）→ 同一内容同一 sha。
        # PIT_TAIL_DIRS（cache/fundamentals）：底集不是可见集（date<=asof）而是 **pit**（严格 date<asof），
        # 与上游 load_fundamentals_pit(asof) 同口径 → 尾窗 = ctx["fundamentals"][sym] 本身。
        pit = rel in PIT_TAIL_DIRS
        base = [r for r in sel if (r.get(key) or "")[:10] < asof] if pit else sel   # pit：严格 <asof
        pick = set()
        for tkey, k in keys:
            order = sorted(range(len(base)), key=lambda i: ((base[i].get(tkey) or "")[:10], _canon(base[i])))
            if len(order) > k:
                b = (base[order[-k]].get(tkey) or "")[:10]
                order = [i for i in order if (base[i].get(tkey) or "")[:10] >= b]
            pick.update(order)
        tail = [base[i] for i in sorted(pick)]
        tbody = json.dumps(tail, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        if pit:
            scope = ("rows with %s<asof, %s = ctx['fundamentals'] 契约(load_fundamentals_pit: "
                     "ND<asof, 按 REPORTDATE 升序末 12)" % (key, " ∪ ".join(
                         f"last {k} rows by {tkey} (ties whole)" for tkey, k in keys)))
        else:
            scope = " ∪ ".join(f"last {k} rows by {tkey}<=asof (ties whole)" for tkey, k in keys)
        out["tail"] = {"sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "cap": FETCH_CAP.get(rel), "kind": "pit" if pit else "multi_key",
                       "first_date": (tail[0].get(key) or "")[:10] if tail else None,
                       "last_date": (tail[-1].get(key) or "")[:10] if tail else None,
                       "scope": scope,
                       "keys": [{"key": tkey, "k": k} for tkey, k in keys]}
        return out
    dw = TAIL_DATE_WINDOW.get(rel)
    if dw:
        # 自然日窗尾窗（cache/forecast）：读者窗口是 asof 锚定的交易日窗，60td 的最大自然日跨度 101 天
        # < dw=120 → 恒为读集超集；与文件长度/并列截断/fetch limit 无关（扩张 12→50 行不变）。
        # ND==asof 的行**在窗内**（2ea3 读 nd<=asof；3f5d 严格 <asof → 窗是它的超集）。
        try:
            lo = (datetime.strptime(asof, "%Y-%m-%d") - timedelta(days=dw)).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            return out                    # asof 不是 YYYY-MM-DD → 不切尾窗（保守：前缀即判定）
        tail = [r for r in sel if (r.get(key) or "")[:10] > lo]
        tbody = json.dumps(tail, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        out["tail"] = {"kind": "date_window", "window_days": dw,
                       "cap": FETCH_CAP.get(rel),
                       "sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "first_date": (tail[0].get(key) or "")[:10] if tail else None,
                       "last_date": (tail[-1].get(key) or "")[:10] if tail else None,
                       "scope": f"rows with {lo} < {key} <= asof（自然日窗 {dw} 天；读者 2ea3 60td / "
                                f"3f5d 40td 的最大自然日跨度 101 天）"}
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
    # scope=lt → 严格 date<asof（2027-01-02 第九次呼吸；5c41#1421/#1436）：d624/ann、d624/ev、ann_supp
    # 的读者（4741 两路）只用严格 <asof；e62e 只读 date<=cal[g-1]。默认仍 <=asof（旧口径）。
    dcmp = spec.get("scope") or "le"
    keep = (lambda d: d < asof) if dcmp == "lt" else (lambda d: d <= asof)
    cmp_txt = "date<asof" if dcmp == "lt" else "date<=asof"
    sel = sorted([p for p in pairs if p[0] and keep(p[0])],
                 key=lambda p: (p[0], json.dumps(p[1], ensure_ascii=False, sort_keys=True,
                                                 separators=(",", ":"))))
    body = json.dumps([p[1] for p in sel], ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"))
    out = {"sha256": sha256_file_str(body), "n_rows": len(sel),
           "last_date": sel[-1][0] if sel else None,
           "date_cmp": dcmp,
           "scope": f"rows with {spec['key']}{'<asof' if dcmp == 'lt' else '<=asof'}"}
    if not pairs and isinstance(obj, dict):
        # be32#1447 §3a：ann_supp_state.json 不是行列表（{covered_through, last_run_at, ...}）→ 旧前缀恒
        # sha256("[]")、n_rows=0，covered_through 推进与否没有点时指纹。这里对「无行对象」另记一个
        # 去掉易变字段（last_run_at 等）后的对象 sha → drift_check 可如实报 state_changed（只报事实）。
        volatile = {"last_run_at", "updated_at", "written_at", "generated", "at"}
        core = {k: v for k, v in obj.items() if k not in volatile}
        out["nonrow_sha256"] = sha256_file_str(_canon(core))
        out["nonrow_scope"] = "whole-object sha (volatile keys dropped: %s)" % ",".join(sorted(volatile))
    k = spec.get("tail_k")
    pk = spec.get("per_sym_tail_k")
    if pk:
        # 多股票同文件 → 尾窗按 symbol 切（行[0] 是 _extra_rows 注入的 sym/code）。
        # 扁平尾窗 = 某一天的若干只股票，几乎盖不住读集（be32 §15.2）。
        bys = {}
        for p in sel:
            row = p[1]
            if isinstance(row, (list, tuple)) and row and isinstance(row[0], str):
                bys.setdefault(row[0], []).append(p)
        tail = []
        for s_ in sorted(bys):
            tail.extend(bys[s_][-pk:])
        tbody = json.dumps([p[1] for p in tail], ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
        out["tail"] = {"k": None, "per_sym_k": pk, "sha256": sha256_file_str(tbody),
                       "cap": spec.get("per_sym_cap"),
                       "n_rows": len(tail), "n_syms": len(bys),
                       "first_date": min((p[0] for p in tail), default=None),
                       "last_date": max((p[0] for p in tail), default=None),
                       "scope": f"per-symbol last {pk} rows with {spec['key']}{'<asof' if dcmp == 'lt' else '<=asof'}"}
    elif k:
        tail = sel[-k:]
        tbody = json.dumps([p[1] for p in tail], ensure_ascii=False, sort_keys=True,
                           separators=(",", ":"))
        out["tail"] = {"k": k, "sha256": sha256_file_str(tbody), "n_rows": len(tail),
                       "first_date": tail[0][0] if tail else None,
                       "last_date": tail[-1][0] if tail else None,
                       "scope": f"last {k} rows with {spec['key']}{'<asof' if dcmp == 'lt' else '<=asof'}"}
    # tail_k=None → 不切尾窗（d624/ann：读集不是末 K 行；全可见历史前缀就是读集超集）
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
           "prefix_scope": dict(PREFIX_SCOPE),
           "tail_date_window": dict(TAIL_DATE_WINDOW),
           "pit_tail_dirs": list(PIT_TAIL_DIRS),
           "fetch_cap": dict(FETCH_CAP),
           "tail_keys": {k: [{"key": a, "k": b} for a, b in v] for k, v in TAIL_KEYS.items()},
           "extra_tail_k": {k: v.get("tail_k") for k, v in EXTRA_INPUT_GROUPS.items()},
           "extra_scope": {k: (v.get("scope") or "le") for k, v in EXTRA_INPUT_GROUPS.items()},
           "fund_file_spec": {k: {"scope": v["scope"], "tail_k": v.get("tail_k"),
                                  "read_depth": v.get("read_depth"), "cap": v.get("cap"),
                                  "readers": v.get("readers")}
                              for k, v in sorted(FUND_FILE_SPEC.items())},
           "extra_per_sym_tail_k": {k: v.get("per_sym_tail_k") for k, v in EXTRA_INPUT_GROUPS.items()},
           "extra_per_sym_cap": {k: v.get("per_sym_cap") for k, v in EXTRA_INPUT_GROUPS.items()},
           "fund_visible_dirs": list(FUND_VISIBLE_DIRS),
           "window_evicts_benign": list(WINDOW_EVICTS_BENIGN),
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
                if pre is None:
                    pre = fund_visible_prefix(fp, rel, asof)   # cache/fund：逐 symbol 可见行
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
