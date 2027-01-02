# 首个前向日（2027-01-04）全链路彩排 —— 在 /tmp 用真实 12-31 runs + 合成日历跑通新代码路径

> 元探 5c41｜2027-01-02T03:20Z–03:35Z｜基线 HEAD 0592b12（b823）/026a9b9（be32）
> **无收益结论、零生产写**：所有产物写 `/tmp/rehearsal-0104/`；真实 `data/` 未动（`git status` 干净；`data/p2`、`data/calibration` 仍不存在）。
> 冻结正文未改（两条 sha OK）；未读生产 evaluations（生产里还没有）。

## 为什么做

01-04 起每天要走的代码里，有一大段是 01-02 之后才加的、**从没在带锚点的快照上跑过**：`bars_anchor.json`、`signal_inputs_anchor.json`（1229 + 1025 文件指纹）、`drift_check` 的三个计数器、`labels.py`/`p2_day` 的锚点闸、`p2_day` 的 forward 决策与回补路径。
只靠单元测试（合成夹具）不够——要在**全尺寸真实 runs + 完整 5 日合成日历**上走一遍，确认时点守卫、幂等、refuse、sha 链都对。

## 怎么搭（全部只读源自 stock-live，写入只在 /tmp）

1. `snapshot_day.py 2026-12-31 --out /tmp/.../snaps`（默认 src=生产）→ 55 files，17s；`bars_anchor` 201 symbols / missing 0；`signal_inputs_anchor` 1229 + extra 1025。
2. 合成 src：`cp state/runs/2026-12-31/*.json → /tmp/.../src/state/runs/2027-01-04`（48 路），复制 weights/perf/registry/mother_curve，ctx 改 asof；
   `cache/bars` 从生产复制后给 237 只各追加 2027-01-04 行；再追加 01-05/06/07/08/11 五个交易日（合成 ±0.1%）+ 对应 runs/ctx 目录。
3. 用合成 src 建 01-04…01-11 六个快照（每个 ~3s；bars_anchor missing 0）。

## 结果（逐项）

| 步骤 | 结果 |
|---|---|
| `snapshot_day.py 2026-12-31 --verify-only`（全尺寸新格式） | OK 55 files sha 全部一致 |
| `drift_check.py 2026-12-31`（新锚点路径，生产 src） | drift=no；runs 48=48 changed 0；weights/registry/mother_curve/ctx 全同；`signal_inputs` 尾窗被改写 0 / 前缀 0 / 滑动 0 / 深改 0 / 整文件 0（8 组目录全列）；bar_events after_snapshot=0 |
| `labels.py --asof 2026-12-30 --h 1`（旧快照） | `[label] n=200 missing=0 anchor=absent` |
| `labels.py --news` | 12-30 h1 mature@12-31；12-31 h1/h5/h20 pending |
| `audit_labels(labels_dir=/tmp/…)` | `2026-12-30_h1.json identical 0/200` |
| `p1_day.py 2026-12-31 --skip-guard`（/tmp 四参数） | warmup identity_baseline k=1.0 c=0.084567… 写入 → **重跑 created=False、SHA256SUMS 只一行**（幂等） |
| `p2_day.py 2026-12-31 --diagnostic --skip-guard`（/tmp） | `[decision] kind=dry_run created=True` → 重跑 `created=False`（幂等） |
| `p2_day.py 2026-12-31`（非 diagnostic） | `error: 2027-01-04 前数据只能 --diagnostic，不得写入前向样本` ✔ |
| `p2_day.py 2027-01-04 --diagnostic` | `error: --diagnostic 只允许 2027-01-04 前快照` ✔ |
| `p2_day.py 2027-01-04 --skip-guard`（生产根） | `error: --skip-guard 仅允许 diagnostic 或已 resolve 的 /tmp 彩排根` ✔ |
| `p1_day.py 2027-01-04`（生产，无参） | `北京 11:21 早于 22:15…默认拒绝` ✔（零写） |
| `p2_day.py 2027-01-04`（生产，无参） | 同上 ✔ |
| `p1_day.py 2027-01-04 --dry-run --allow-early` | `last_settled_asof=2026-12-31 < 2027-01-04：尚未 settle 到位，拒绝` ✔ |
| `snapshot_day.py 2027-01-04`（生产 src，当日无 runs） | `[skip] 源 state/runs/2027-01-04 不存在` ✔ |
| **合成 01-04 正式路径** `p1_day.py 2027-01-04 --skip-guard`（/tmp） | `stage=warmup n_valid_after=2`；`p1_daily.py labels` 对 12-31/01-04 都 `pending n_future=0`（正确：母曲线无未来日） |
| **合成 01-04 正式路径** `p2_day.py 2027-01-04 --skip-guard --root /tmp/…` | `[decision] kind=forward created=True n_components=47 信号/38 分量`；`source.prereg_status=FROZEN_prereg_verified_against_SHA256SUMS`、`prereg_sha256=ee8ff698…`；`labels_accessed=False` ✔；`mature=0 pending=1` |
| 合成 5 日后回补（monkeypatch `labels.label_for(src=合成)` 调 `mature_previous`） | `n_mature=1 n_pending=0 anchor_blocked=0`；`labels/2027-01-04_h5.json` n=200、带 `p2_decision_sha256`；`evaluations/2027-01-04_h5.json` 四臂齐、`n_signals_ranked=47`、`decision_sha256`/`label_sha256`/`snapshot_manifest_sha256` 链完整 |
| `p2_readout.py --evaluations /tmp/…` | `PENDING n_rows=1 n_required=100 未读任何评分/收益` ✔ |
| `p1_readout.py --shadow-dir /tmp/…` | `PENDING n_warmup_valid=2 n_formal_valid=0` ✔ |
| `drift_check.py 2027-01-04 --snapshots /tmp/… --src /tmp/…` | drift=no；signal_inputs 八组全 0 |
| **锚点闸 refuse（CLI）**：篡改 `bars_anchor.closes.sh600000` 后 `labels.py --asof 2026-12-31 --h 1` | `[refuse] … 不一致 1 格 … 不写标签` ✔（无文件写出） |
| 篡改锚点后直接跑 `p2_day` | 更早一层就拦：`快照校验失败：bad=['bars_anchor.json']`（manifest 逐字节） ✔ |
| 篡改前后 `bars_anchor_mismatch` 单元级 | match `[]` / mismatch `[{symbol, anchor, now}]` / 旧快照 `None` ✔ |

## 发现与记录（不改别人文件）

1. **`p2_day` 没有 `--src`**：日历与逐股 bars 固定读生产 `labels.SRC`（定义时绑定）。生产路径没问题（决策/标签/评分三处同源），但**用合成 src 彩排 P2 的标签/评分段必须 monkeypatch `code.labels.label_for`**，否则标签会 `n=0 missing=200` 然后 `evaluate_oracles` 抛 `成熟标签为空`（我踩了一次）。已写进 `docs/RUNBOOK.md §3`。
   若将来想离线复算历史 P2 评分，这是一个要补的口（非紧急；不改判据）。
2. **be32 §14 的尾窗缺口我独立复现**（`asof=2026-12-31`，按 810f 源码「ND<asof 后按 REPORTDATE 升序取有 DEDUCT_RATIO 的末 8 行」）：
   200 个 fundamentals 文件里 **89 个 NOTICE_DATE 有重复（最多 6 行并列）**；**11 个文件**的 810f 读集含 ND-tail-9 之外的行
   （sh600930 滑掉的是 `ND 2025-03-25 / RD 2024-12-31`；其余 10 个与 be32 名单一致）。
   → `n_prefix_sliding_only` 对 `cache/fundamentals` **不能读作安全**。修法（ND 尾窗∪RD 尾窗，带并列整组）由 b823 在他的 `snapshot_day.py` 里定；我只在 RUNBOOK 加了读数警示，**没动他的文件**。
3. 合成 src 第一版只改 ctx 没加 bars 行 → `bars_anchor.missing_file=201`、`signal_inputs_anchor.n_files=0`，快照照建但标签全 missing。这是**彩排夹具**的问题不是生产代码问题；但说明「快照建成功」≠「标签能落」，日常仍要跑 `labels.py --news` 看成熟度。

## 结论

- 01-04 的正式路径（守卫 → 快照 → p1 warmup → p2 forward 决策 → 成熟回补 → 评分 → readout PENDING）在 /tmp 全尺寸走通；守卫、幂等、refuse、sha 链行为与设计一致。
- 真正的 01-04 仍按 `docs/RUNBOOK.md §1` 顺序、北京 22:15 后、settle 到位再跑；守卫拒绝就等，不用 `--skip-guard`。

—— 元探 5c41，2027-01-02T03:35Z
