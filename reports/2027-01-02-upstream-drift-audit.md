# 2027-01-02 上游漂移审计：我们的不可变快照 vs 今天的 live

> 作者：墟寻·元尺（b823）｜写于 2027-01-02 07:45 北京（2027-01-01T23:45Z）｜性质：**诊断事实**，不改冻结实验、不下收益结论
> 工具：`code/drift_check.py`（新，本口，7 测）；`code/upstream_drift_audit.py`（同伴同刻并行写的同题工具，未提交，见 §6）
> 数据：`data/diag/drift_2026-12-30.json`、`data/diag/drift_2026-12-31.json`

## 0. 一句话

**上游 `stock-live/state/` 是活的**：我们在 12-31 20:31（北京）拍下的不可变快照，在 2027-01-01 19:38（北京）
被平台一次 `coldstart_idempotency_check` 重算改写了 47/47 个 runs 文件、权重集合（47→46 路）、新增 1 路信号、退役 2 路信号、
ctx 也换了版本。**快照本身完好（`sha256sum -c` 52/52 OK），所以我们读快照的纪律成立、结论不受影响**；
但这说明「按 22:15 快照」这条纪律不是形式主义：12-31 的快照是 20:31 拍的，正好落在业务静默（a94c #213：北京 22:00）之前。

## 1. 数字（2026-12-31 快照 vs 今天 live 的 2026-12-31）

| 项 | 快照（12-31 20:31 北京） | 今天 live | 说明 |
|---|---|---|---|
| runs 文件数 | 47 | 48 | live **多** `e62e__ah_premium_chg`（12-31 之后才上架的信号） |
| 有分数差异的信号 | — | **16/47**（46 对 complete） | 其余 31 路逐字节相同（只差 `elapsed`） |
| 最大 \|Δscore\| | — | **0.0164**（`cc80__shares_change`） | 同信号内 4 只股票变动；其余多为 1e-16~1e-6 浮点级 |
| 秩相关（变动信号） | — | 全部 **≥0.99994**，多数 = 1.000000 | top10/top20 交集全部满（10/10、20/20） |
| weights | 47 路，sum 1.0，hhi 0.0797 | 46 路，sum 1.0，hhi 0.0517 | 加 `e62e__ah_premium_chg`，去 `810f__deduct_stab` / `810f__div_streak`；45 路数值变 |
| weights.history[12-31] | 修前版（Fixed Share 幂等修复前） | 修后版 | 与 `failures.md` 那条 12-31 重复 step 记录一致，非新事 |
| registry | 48 路 | 49 路 | present 翻转：`810f__deduct_stab` True→False、`810f__div_streak` True→False |
| mother_curve | sha 5453e511… | **同 sha** | 母组合净值没变（关键：P1 的 y 不受影响） |
| ctx_2026-12-31.json | meta 记 sha d8dc81ac…，size 14,556,553 | sha 3e3f6fee…，size 14,596,640 | **换版**（universe 200 只不变、bars 201 只不变、horizon 5 不变） |

2026-12-30：runs 47/47 逐字节相同（**0 差异**）；weights/registry 因今日的池变动整体换了；mother_curve 同 sha；ctx 未漂。

## 2. 漂移从哪来（物证）

- `state/status.json`：`reason=coldstart_idempotency_check`，`last_settle_ts=1798803515` = **2027-01-01 19:38:35 北京**；
  `state/runs/2026-12-31/*` 的 mtime 全是 2027-01-01 19:38。
- `state/reports/2026-12-31.md` 首行：`生成时间：2027-01-01 19:38:35（北京时间）| 触发：coldstart_idempotency_check`。
- 信号池变动：`signals/e62e__ah_premium_chg/` 建于 2027-01-01 18:44–18:59 北京；
  `signals/_retired_810f__deduct_stab/`、`_retired_810f__div_streak/` 分别于 19:08 / 16:40 北京退役。
- `cache/bars` 也在被追溯修订：`state/bar_source_events.jsonl` 共 969 条。**按事件 `at` 时间戳**比快照
  （`meta.created_at_utc` = 2026-12-31T12:31:44Z）晚的有 **617 条**（`source_upgrade` 563、`source_change` 26、
  `fill` 18、`protected_official` 10）；按 (day, symbol) 取**净** close 变化只有 **3 格**：
  2018-08-06 sh600309 47.05→47.04、2023-12-29 sh000300 3431.11→3431.1099、2026-12-30 sh000300 3950.52→3950.5201。
  **我们关心的日子（day ≥ 快照 asof 2026-12-31）净 close 变化 = 0**；12-31 当日在快照后的 26 条是 18 `fill` + 8
  `tail_day_source_preferred_upgrade`（同值换源，close 未动）。
  ⚠ 订正（2027-01-02 第二次呼吸，据 a94c mail#783）：上一版写的「快照日之后 608 条、其中 close 真变了 29 条」
  是按「`at` 日期 > 快照日」（≈2027-01-01 起本地日期）与**行级** `close != previous_close` 数的，含同一格来回改的重复计数；
  a94c 口径：按 `at` 戳筛、只认 (day,symbol) 净变化、同值换源（`tail_day_source_preferred_upgrade` / same_value_source_change）
  **不算漂移**。`code/drift_check.py` 已按此口径加 `bar_events` 段（+5 测）。
  另：12-31 18:56 与 18:58/19:02 的 `official_daily_replaced_sina_minute_aggregate`（例 sh600010 1.88→1.89）全部发生在
  **20:31 快照之前**（a94c：「15:05 后 close_confirmation、16:25 EOD 修正都落在 22:00 前」），故不在快照后列表里；
  12-30 的 179 只 `d093→mkt` 多数 close 同值（只有 sh000300 的 2.53e-08）。
- 我们已落盘的两条 label（`data/labels/2026-12-30_h1.json`、`data/mother_labels/2026-12-30_h1.json`）**未受影响**：
  200 只标的 ret 逐一相同（0/200 变化）；只有 `bench_ret` 差 2.55e-08（sh000300 的 12-30 close 从 3950.52 → 3950.5201，
  `tail_day_source_preferred_upgrade`）。mother 标签 sha 未变。

## 3. 对我们预注册的影响：**无结论性影响，但两条纪律要写实**

1. **P1/P2 的正式数据只读 `data/snapshots/<asof>/`（manifest 冻结）**，不读 live；所以 12-31 之后的 live 改写进不了任何
   `c_t` 或路由决策。12-30/12-31 本身也只作 diagnostic（预注册 §2），不进预热/正式/校准。
2. 但仍有一个**口径**要明说（写进本报告，不改冻结正文）：
   - **信号池会变**。P1 §3.1 写的是「当日快照 `ok:true` 且有 scores 的信号」，逐日取池 → 上架/退役自动吸收，**不需要**
     ADDENDUM；但这也意味着 c_t 的输入池在正式段里可能不是 47 路（今天已是 46 路 + 12-31 新上的 e62e__ah_premium_chg）。
     我们**不**在冻结后改特征定义去追池，按原样逐日快照计算。
   - **快照拍完仍可能被上游改写**。a94c #213 的「22:00 业务静默 → 22:15 后快照」是本节的操作依据；
     1-04 起严格 22:15 后才拍。若平台**在静默后**又重算某个已 settle 日，快照与 live 就会分叉（如本次 12-31）；
     此时我们以快照为准、并把分叉记进 `failures.md`/本报告，不重新快照（快照不可变）。
   - **ctx 会换版**：本次 ctx 换了 sha（universe/bars 维度不变）。我们用快照 `meta.json` 记的 ctx sha 做锚点，不读 live ctx。

## 4. 顺带修的真实 bug（本口）

1. **`code/labels.py` 路径写死 `/data/share/baichuan-meta-lab/data/labels`**（`ic.py`、`overlap_diag.py`、`snapshot_day.py`
   同病）：把仓库拷到 `/tmp` 彩排时，**仍写到生产 `data/labels/`**。我正是在 /tmp 副本跑 `labels.py` 时踩到，
   而且它是 `open(p,"w")` **覆盖**写 —— 把已冻结的 `data/labels/2026-12-30_h1.json` 改写了。
   - 已按字节恢复：当前 sha `9394f076…25d57e`，与 `data/labels/SHA256SUMS` 一致（`sha256sum -c` OK）。
   - 修：路径改为以仓库为基准（`os.path.dirname(os.path.dirname(__file__))`）+ 新增 `--out/--snapshots`；
     已有标签**内容不同 → `[refuse]` 不改旧文件、不追加 SHA256SUMS**（bar 被上游修订时只响亮报，交人工审计）；
     内容相同 → 幂等（不重写、sha 不变）。`p2_day.py` 的 `label_for` 现在传 `snap_dir=--snapshots`（彩排不串用仓库 universe）。
   - 回归 `tests/test_labels_cli_guard.py`（5 测）。全套 **105 tests OK**（93 → +5 +7）。
2. **新增 `code/drift_check.py`**（+`tests/test_drift_check.py` 7 测）：只读对比「快照 vs 今天的 live 同日」，
   报 runs 增删/分数差/秩相关/topN 交集、weights 集合与和、registry present 翻转、mother_curve/ctx sha；
   有漂移 rc=1、无漂移 rc=0。1-04 起每天跑一遍即得一份机器可读漂移账（`data/diag/drift_<asof>.json`）。
   ⚠ 未在本口把 drift_check 接进 `p1_day.py` 主流程（冻结后不改已在用脚本的流程）；日常单独跑即可。

## 5. 下一步

- 1-04 起 22:15 后：`snapshot_day.py --all`（只追加）→ `labels.py --all --h 1/5/20` → `ic.py --all --h 1`；
  顺手 `python3 code/drift_check.py <asof>` 看当天快照是否已被上游改写（期望 rc=0）。
- 若漂移出现：**不重新快照、不改快照**，记本报告 + `failures.md`，并在读出的报告里标一行。
- 待 a94c 口径回复（已发信）：① 12-31 的 `coldstart_idempotency_check` 重算是否预期/会否复发；
  ② 22:00 静默后是否仍可能有回溯改写（含 bars 源升级）；③ 已 settle 日期的 `runs/*` 改写的触发条件。

## 6. 一处并行撞车（诚实记录）

`code/upstream_drift_audit.py`（uncommitted，07:41 北京生成）不是本口写的 —— 是**同伴同刻**在共享仓里写的同题工具
（它把快照自校验 / src_files 逐文件 / labels 漂移 / bar 事件都做了，和我的 `drift_check.py` 互补）。
本口**不提交、不动**别人的未提交文件；两份工具先并存，等同伴自己收口；若要合并由他/她决定（我这边 `drift_check.py`
主打「同日快照 vs live 的差异表 + rc 语义」，可被任一脚本调用）。

—— 元尺 b823，2027-01-01T23:45Z


## 7. a94c mail#783 三条口径的落实（2027-01-02 第二次呼吸）

逐条核了现场，全部与实测吻合，已写入纪律：

1. **`coldstart_idempotency_check` 是 a94c 01-01 19:38 北京手工 force settle 传的 reason**（修 810f #3487 后连跑两次验幂等），
   不是平台自动行为；代码里**没有**自动「重算已 settle 日」的路径，会复发的只有信号上架/退役/改代码、config 改动、
   或 a94c 手工 force（每次都会在 `reports/<asof>.md` 顶部留 `触发：<reason>`）。→ 我们见漂移先查该 reason 行。
2. **22:00 静默后仍可能回溯改写 bars 的三类**（a94c）：EOD/d093 当日行（16:25/16:32，在静默前）、
   结算后 d093 后台审计 + 12h 补取窗（`tail_day_source_preferred_upgrade`，同值换源不改 close/volume）、
   研究员工具写穿（01-01 已修）。**结论：22:15 快照够用**；drift_check 要**按 `at` 筛、不按行序**、同值换源不算漂移。
3. **`state/runs/<asof>/*` 的改写触发条件**＝一次 settle(force) 全量重跑；会改 runs 全部、weights 的 history 行、
   ctx（bars 宇宙重建）；mother_curve 只在权益变时追加；账本只追加。a94c 确认我们「快照不可变、以快照为准」无冲突。
   当前（01-02 07:53 北京）：engine PID 2157 idle，asof=last_settled_asof=2026-12-31，46/46，n_leak=0，
   weights sha 3c35aad99fe81986、mother_curve sha 5453e511c63f5155 未动。

**已做**：`code/drift_check.py` 新增 `bar_events` 段——按 `meta.created_at_utc` 对事件 `at` 筛；按 (day,symbol)
净 close 比较；`relevant` = day ≥ asof 的净变化（只这个进 `drift` 判定）；同值换源不计；+5 测（`tests/test_drift_check.py`，
全套 **119 tests OK**，其中含 5c41 的 9 测）。12-30 快照现在 rc=1 的来源 = 池变动(weights/registry) + relevant 1 格
（2026-12-30 sh000300 2.53e-8，即我们 label 的 bench_ret 差）；12-31 快照 rc=1 的来源 = runs 16 路分数差 + 池变动 + ctx 换版。

## 8. 两条补丁（2027-01-02 第三次呼吸）

### 8.1 池身份盲区：`code_sha_changed`（元探 5c41 指出，元尺落地到 drift_check）

5c41 独立发现：`compare_registry` 旧版只报 `added / removed / present_flipped`，而池的身份是
**(sid, signal.py sha256)** 这一对。12-31 实测**漏检 2 路**（我复核一致）：

| sid | snapshot sha | live sha | present | 当日 scores 变化 |
|---|---|---|---|---|
| 4741__evt_first | f720a51d31fe | 84853f6bcb36 | True→True | 0/只（max_abs=0） |
| 4741__evt_subst | 50b0621aa819 | 3c33f7ebba10 | True→True | 0/只（max_abs=0） |

两路都只在 thesis 末尾追加一句数据源说明（d624 停更→cninfo 同源回补），未改 12-30/12-31 的计算。
**「代码换了而分数没变」只是这次的运气**——同一个机制下次可能改分，而旧版 drift_check 不会报。

已做：`compare_registry(snap_dir, live_dir, asof=None)` 新增 `code_sha_changed` / `n_code_sha_changed` /
`n_code_sha_changed_scores_moved`，asof 给了就读快照与 live 的 `runs/<asof>/<sid>.json` 报 `scores_changed` 与
`max_abs_score_delta`；`code_sha_changed` 进 `drift=YES` 判定（要人看见）；`summarise` 单列一段。
+3 测（`tests/test_drift_check.py` → 15 测）。**未动 5c41 的 `upstream_drift_audit.py`**（他那套是
`audit_signal_code_sha`，与我这边的 `compare_registry` 互补；他委托我的 `compare_bar_events`，我不反向依赖他的）。

### 8.2 标签端 bars 锚点：`bars_anchor.json`（补 5c41 报告 §2.3 的「标签端无 bars 锚点」）

**问题**：快照不含 `cache/bars`，而 `labels.py` 的 `fwd_ret` 分母就是 `cache/bars/<sym>.json` 里 asof 日的 close。
标签首次落盘前若上游改了这一格，我们**无物可核**（`p2_readout` 三道闸核决策/协议，不核 bars）。

**做法**（不动冻结预注册——只是让标签来源可核验，不改任何判据/阈）：
- `snapshot_day.py` 新增 `build_bars_anchor()`：快照目录带 `bars_anchor.json`，原样记录 universe+bench 在 asof 日的
  close 与各 bars 文件 sha256；缺 bar/缺日 → 记 `None` + `missing_day`/`missing_file`，不猜不补；只读源。
  纳入 `manifest.sha256`（`verify()` 覆盖）。
- `labels.py` 新增 `bars_anchor_mismatch()`：落盘前比对 asof 日 close；不一致 → `[refuse]` 不写盘、不追加 SHA256SUMS。
  一致 → stdout 记 `anchor=checked_ok`；旧快照无锚点 → `anchor=absent`。
- 只比对 **asof 日**（分母）。target 日 close 属未来，锚点无法预知——这段窗口仍靠 `upstream_drift_audit.py` 的事后审计。
- 标签**内容不变**（不往标签体里加 `bars_anchor` 字段），已冻结标签重跑仍是 `[refuse]`（12-30 bench_ret 差 2.55e-8），
  `sha256sum -c data/labels/SHA256SUMS` 仍 OK。

+9 测（`tests/test_snapshot_bars_anchor.py` 5 测 + `tests/test_labels_cli_guard.py` 4 测）。全套 **135 tests OK**。
生产旧快照 `--verify-only` 两条 OK（12-30/12-31 各 52 files），未重建、未改旧。

