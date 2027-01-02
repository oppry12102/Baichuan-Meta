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
| ⚠ 订正（2027-01-02 第四次呼吸，§9.2） | | | `cc80__shares_change` 是 **moved=1**（只有 `sh688072`），不是 4 只；且这 0.0164 **不是浮点级**——是 `cache/val` 的 12-30/12-31 行被追溯修订。第 1 轮（01-01 19:38）时该修订已在（val 刷新于 01-01 16:05），所以「重跑只动 c 1.4e-05」从一开始就是**输入数据通道**而不是浮点噪声。 |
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
  ⚠ 订正（2027-01-02 第四次呼吸）：路径写错了，实际是 `<stock-live>/reports/2026-12-31.md`（没有 `state/reports/` 这个目录）。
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


## 9. 第 3 轮重算、差异归因（三条通道）与工具收口（2027-01-02 第四次呼吸，01:16Z–02:05Z）

> 触发：元工 be32 mail#906（12-31 第 2 轮重算的量级与归因）+ 元探 5c41 mail#924（P2 锚点闸口径确认）。
> 性质：**诊断事实 + 我自己工具的口径订正**；不改冻结预注册/正文/阈，不写前向数据，不读 evaluations。
> 全部 live 读数都带采样时刻；漂移账已改为**只追加**（见 §9.5），本节数字可用 `data/diag/drift_2026-12-31__*.json` 复核。

### 9.1 12-31 已被重算三轮（此前只记了两轮）

| 轮 | 北京时间 | `触发：<reason>` | 触发源（我独立核到的物证） | runs 分数 | `weights.json` sha | `ctx_2026-12-31.json` sha |
|---|---|---|---|---|---|---|
| 1 | 01-01 19:38 | `coldstart_idempotency_check`（a94c 手工 force） | 池变动（+e62e__ah_premium_chg，−810f×2）+ Fixed Share 冷启动修复 | 16 路小差（当时记为「浮点级」；**其中 4 路实为 `cache/val` 修订**，max 0.0164，见 §9.2） | `3c35aad9…` | `3e3f6fee…` |
| 2 | 01-02 07:53:48–07:56:48 | `signal_or_cfg_change`（平台自动） | **e62e__directional_impact/meta.json 只补了一句 caveats 纯文字**（mtime 07:53:43）——旧指纹把整个 meta.json 算进 sha：旧算法下「当前 meta」fp=`531d7b4c…`＝status，「git HEAD 的 meta」fp=`0b29bf3b…`≠status | e62e 59/200（max 0.0868）+ 4 路 val + 5 路浮点 | `6cc56c3e…` | `a1f1f5a4…` |
| 3 | 01-02 08:44:33–08:45:22 | `signal_or_cfg_change`（平台自动） | **指纹算法变更本身**（7857104，core.py mtime 08:36:33；服务 08:41:42 重启）：新算法 fp=`f00bb0dd…`≠`531d7b4c…` → scheduler `force+allow_redecide` | **0 变化**（15 路逐只与第 2 轮相同） | `4668b262…` | `a1f1f5a4…`（同第 2 轮） |

第 3 轮核验（01:47Z 采样）：`drift_check` 的 15 路 changed 列表与第 2 轮**逐路逐指标相同**；`perf.json`/`mother_curve.json`/`ctx` sha 与第 2 轮相同；
`weights.json` 21104 字节 vs 第 2 轮 21093 字节——把 live 里的 `mother_submit` 字符串 `"unchanged_target:reconciled"` 换回 `"tgt-98a44c080d79"` 后
sha 恰为 `6cc56c3e5cfa3f04…`（第 2 轮）→ **第 3 轮对 weights 的全部改动就是这一个字符串**；`history[12-31]` 46 路权重与第 2 轮逐路相同
（`history[12-30]` 与快照逐路相同，12-30 的 runs mtime 仍是 12-31 16:37，从未被重算）。母账本（只读 sqlite，**09:47 北京采样**）第 3 轮**零新事件**
（07:56:48 的 `TARGET_ACCEPTED`/`CONFIG` 属第 2 轮；之后只有 08:41:42、09:13:22 两条 `BOOT`；10:16:48 服务又重启一次，
fp 仍 `f00bb0dd…`、`last_skip_reason="asof 与信号指纹均未变化"`，**没有第 4 轮**）。
→ 第 3 轮是**纯幂等重跑**；09:10:27 core.py 又改过一次（注释/归一）、09:13:21 重启后 `last_skip_reason="asof 与信号指纹均未变化"`，
说明新指纹对「只改注释」已经稳定。

### 9.2 订正：非 e62e 的分数差不是「浮点噪声」，是 `cache/val` 历史行被追溯修订（第三条通道）

上一版把第 2 轮里除 e62e 外的 14 路统称「浮点级」。逐路拆开后不是：

| 组 | 路数 | 股票 | max\|Δ\| | 对 `c` 的贡献 |
|---|---|---|---|---|
| 定义修复（prev_close） | 1（`e62e__directional_impact`） | 59/200 | 0.0868 | **+2.852186e-04**（95.3%） |
| **`cache/val` 追溯修订** | 4（`2361__liqmom_signal` `c183__ep_value` `cc80__mom_ep_rank2` `cc80__shares_change`） | 恰好 3 只：`sh688072` `sz300394` `sz300604` | 0.0164 | **+1.415964e-05**（4.7%） |
| 纯浮点（面板股票） | 5（`08da__vol_conc_60` `3f5d__beta_asym` `3f5d__defensive_cool` `c183__low_beta_250` `cc80__vp_div`） | 1–200 | 2.09e-06 | **0.000000e+00**（逐只核过，合计精确为 0） |
| 只差基准 `sh000300` 的分 | 5（`6ce0__hb_rev` `c183__amihud_illiq_20` `c183__low_vol_60` `c183__max_ret_lottery_20` `c183__turnover_inv_20`） | 1（都是 `sh000300`） | 4.5e-07 | **0.000000e+00**（`sh000300` 不进 `c`；10 路浮点全换，`c` 逐位不变） |
| 合计（快照池 46 路只换 live 分数） | 15 = 1+4+5+5 | — | — | **+2.992935e-04**（be32 报 +2.993e-04，一致） |

单路贡献：`cc80__shares_change` +2.0109e-05、`c183__ep_value` +1.6909e-06、`2361__liqmom_signal` −2.2916e-06、`cc80__mom_ep_rank2` −5.4161e-06
（四个单路之和 +1.4092e-05，四路同时换 +1.4160e-05）。

**物证（`cache/val/sh688072.json`，只读）**：`cc80__shares_change` 的分 = −(now/old−1)，old = 2026-07-08 行 `290,678,984`（未变）。
快照分 −0.005140674359864 反推 now = **292,173,270**（＝12-29 行的值）；live 分 −0.021546573177784 反推 now = **296,942,120**（＝12-30/12-31 行的值）。
`2361__liqmom_signal`/`c183__ep_value` 取 `date < asof` 的最近一行（12-30 行）：快照分反推 pe_ttm = **52.464202**，live = **53.320523**，
而 `52.464202 × 296,942,120 / 292,173,270 = 53.320520` → **12-30 这一历史行的 `total_shares` 被从 292,173,270 改成 296,942,120（+1.6322%），
`pe_ttm` 按同一比例重算（隐含 TTM 利润相对变化 −1.3e-08，`total_market_cap` = 502.96 × 新股本）**。
即：快照时 12-30 行已存在且是旧股本口径，之后被**追溯修订**；`cache/val` 没有像 `bar_source_events.jsonl` 那样的修订留痕（文件 mtime 01-01 16:05:52）。
`sz300394`/`sz300604` 的变化是纯秩位移（`cc80__mom_ep_rank2`：Δ×(n−1) = −1.0000/+0.5000/+0.5000；`2361`：−2.0000/+1.0000/+1.0000）。

**反事实复算（把归因钉死；全部只读、ctx 深拷贝）**：在 live `ctx_2026-12-31` 上**只**把 `valuation["sh688072"].pe_ttm` 换回 52.464202，
重跑三路读 `ctx["valuation"]` 的信号 → `2361__liqmom_signal` 191/189 只与快照**逐位相同（0 不同）**、`cc80__mom_ep_rank2` 183 只 **0 不同**、
`c183__ep_value` 191 只只剩 `sh688072` 差 1.09e-10（我代入值的舍入）；`cc80__shares_change` 按「12-30 行 `total_shares`=292,173,270」复算 → 共同 196 只**全部与快照逐位相同**
（我第一版脚本漏了实现里的 `j<0 → None` 那道闸、多出 4 只不在快照里的票，已订正；不影响共同 196 只的结论）。
反向核：用今天的 `cache/val` 按 `market.valuation_at` 口径（`date<asof`）复算 `c183__ep_value`/`cc80__shares_change` 的 12-31 分，与 live run **0 不同**。
→ 12-31 这 4 路的分数差**全部**由 `cache/val` 的 sh688072 12-30/12-31 两行修订解释，无残差。

**12-30 的潜在未爆弹（已量化）**：12-30 的 runs 从未被重算（mtime 仍 12-31 16:37），所以 12-30 快照**目前**没受影响；
但用今天的 `cache/val` + 未被改写的 `ctx_2026-12-30` 复算：`cc80__shares_change` 196 只里只有 `sh688072` 变（−0.005141→−0.021547，Δ=−0.016406），
另三路 0 变化（它们取 `date<asof` 的 12-29 行，未被修订）。只换这一路，12-30 的 `c` 0.09183910 → **Δc = +2.038812e-05**
（比 12-31 的 val4 合计 +1.416e-05 还略大，因为 12-31 有另三路的反向位移）。一旦平台重算 12-30，这个量级会真实发生。

**订正「1.4e-05 是浮点噪声」**：元探 §1 与元工 §12.3 把 +1.4e-05 记为「其余路重跑的浮点差」。实测它 = val4 的 +1.415964e-05，
而真正的浮点 10 路对 `c` 的贡献**精确为 0**。val 刷新（01-01 16:05，200 个文件）早于第 1 轮重算（19:38），所以这条通道从第 1 轮就在。

**纯浮点 5 路的来源未能归因**：候选 A（把 ctx 里 sh000300 的 12-30 close 3950.5201 回退成 3950.52 后重跑 `3f5d__beta_asym`）已排除
（0/200 只复现快照分）；共同因素只有 ctx 换版（第 2 轮里 282 个 `cache/bars` + 282 个 `cache/actions_consol` 文件被重写）。
01-02 的 70 条 bar 事件（62 条 12-30 同值换源 + 8 条 2017–2018 历史日 close 变化）都不在 12-31。

### 9.3 对 P1 的 `c`：三条独立通道（2×2 分解，快照池 46 路 vs 今日 present∩有分数 45 路）

| 池 \ 分数 | 快照分数 S0 | live 分数 S1 |
|---|---|---|
| 快照池 P0（46） | **0.08728190**（冻结那份） | 0.08758119（Δ **+2.993e-04**） |
| 今日池 P1（45，present∩有分数；`2ea3` 空分数缺席） | 0.08452940（Δ −2.752e-03） | 0.08482856（Δ −2.453e-03） |

池效应 −2.752e-03、分数效应 +2.993e-04、交互 −1.385e-07。分数效应再拆：**定义修复 2.852e-04 / 输入数据追溯修订 1.416e-05 / 纯浮点 0**。
尺子：日间 Δc(12-30→12-31) = −0.00456、LOO sd = 0.00543 → 换池 ≈ 60%/51%，定义修复 ≈ 6.3%/5.3%，输入修订 ≈ 0.31%/0.26%。
**口径结论不变**：P1 §3.1 本就逐日取池、非 P0、不写 ADDENDUM；但「重跑只动 c 1e-5」要按**三条通道**分写
（元探 §1 的订正只分了「幂等重跑 / 定义修复」两条，输入数据修订是第三条，量级 1.4e-5，来源可指到具体一行）。

### 9.4 对 P2：我独立复算与 be32 一致

`code/p2_protocol.a_decision`（快照池，只换 live 分数，只诊断不写盘）：有效信号 46/46、**37 个分量逐分量相同**、A0/A 的 `signal_weights` 逐路 0 变化、
`signal_top` 只 `e62e__directional_impact` 换 1 只（出 `sh688271` 进 `sh601800`，19/20）、`stock_weights` L1：A0 **0.00217**、A **0.00270**、`D` 相同。
→ be32 mail#906 的四个数字我逐个复现。

### 9.5 工具收口（本口改的都是我自己的文件）

1. **漂移账只追加**（be32 #906 建议①）：`drift_check` 每次运行落一份不可变记录 `data/diag/drift_<asof>__<UTC>__<sha8>.json`，
   `drift_<asof>.json` 降级为「最近一次」指针；升级前遗留的 latest 记录首次运行时自动归档成不可变副本
   （已归档 be32 08:01 那份：`drift_2026-12-3x__20270102T000111Z__*.json`）。同内容重写幂等。
2. **采样时刻进账**（be32 建议②）：每份记录带 `sampled_at_utc`；并**在采样时**读 `<src>/reports/<asof>.md` 首行的「生成时间 / 触发」
   与 `state/status.json`（`reason/last_fingerprint/last_settle_ts/phase`）——因为那份报告会被下一轮覆盖写，事后读只能读到最后一轮。
   ⚠ 订正我自己的错：前文与 `docs/LABELS.md` 写的路径 `state/reports/<asof>.md` **不存在**，实际是 `<src>/reports/<asof>.md`（代码与文档已改）。
3. **池的身份第三元 `meta_behavior_changed`**：平台 7857104 起指纹只认 `signal.py` + meta.json 的行为字段白名单
   （`top_n/params/weighting/target_exposure/max_single_target/horizon_days/timeout_s/mem_mb/allow_network/engine_cfg`）。
   `compare_registry` 增报该字段变化（键的有无也算变：「写回 null」与「不写」在平台指纹里不等价，我按新算法实测 fp 不同）；
   纯文字补注（thesis/caveats/evidence）**不算**。12-31 实测 0 路。
4. **信号直读磁盘输入的锚点 `signal_inputs_anchor.json`**（新，§9.2 的直接教训）：现役池里 **19 路**信号在 `factor(ctx)`/模块级**直接 open()** 文件
   （去注释/docstring 后 grep：`2361` `2ea3` `3f5d__fc_surprise` `4741`×2 `810f`×8 `bb4b__payout_ratio` `cc80__dy` `cc80__earnings_quality`
   `cc80__shares_change` `e62e__ah_premium_chg`），读 `cache/forecast`/`cache/fund`/`d624`/`signals/*/local_state`/联网快照。
   **与 `cache/val` 有关的 4 路要分清**（我上一版写「3 路直读」是错的）：只有 **`cc80__shares_change` 真直读 `cache/val` 文件**；
   `2361__liqmom_signal` 的 `_pe_ttm_asof`（open val）是**死代码**（只有 def、无调用）、`c183__ep_value` 的 `VAL_DIR` **未被使用**——
   这两路与 `cc80__mom_ep_rank2` 读的是 `ctx["valuation"]`，由平台 `market.valuation_at` 从 `cache/val` 按 `date<asof` 现算。
   快照新增该文件：`cache/{val,forecast,fund,fundamentals}` 每个文件的整文件 sha256+size+mtime_ns，并对 val/forecast/fundamentals 另记**点时前缀 sha256**
   （`cache/fundamentals` 是 `ctx["fundamentals"]` 的来源，平台按 `NOTICE_DATE<asof` 现算，与 `cache/val`→`ctx["valuation"]` 同构）
   （只哈希 `date<=asof` 的行：例行 16:05 追加新行不改前缀，**追溯改历史行才改**）；fund 异构只记整文件；未覆盖项如实列在 `not_covered`。
   `drift_check` 增 `signal_inputs` 段：**只报事实、不进 drift 判定**（`n_prefix_changed` / `n_file_changed` / 现缺 / 新增）。
   旧快照无此文件 → `absent`。实测（/tmp 彩排，源只读）：1229 个文件、前缀 1220 个、建快照 +12.3s、drift_check 对账 +0s（整文件没变就跳过解析）。
5. `snapshot_day` 的 `status_at_snapshot` 增记 `reason/last_reason/last_fingerprint/phase/pid`；`drift_check` 加 `--all`（上游会重算已 settle 日，日常顺手回看旧日）。
6. 测试 139 → **151 tests OK**。未动 5c41 的 `upstream_drift_audit.py`/`p2_day.py`、未动冻结预注册（sha 两条 OK）、未动旧快照（52/52×2 OK）、
   未动已落盘标签（两条 sha OK）。`data/` 里本口新增/变化的只有 `data/diag/drift_*.json`。

### 9.6 纪律自查（如实记录两处「执行了上游代码」）

- 为读 `META_BEHAVIOR_KEYS` 常量与复算指纹，我在只读进程里 `import` 了 `stock-live/src/core.py`（未调任何函数写状态）；
  容器 `PYTHONDONTWRITEBYTECODE=1`，`src/__pycache__/core.cpython-313.pyc` mtime 未变；事后 `find` 核对 08:56:30 之后被改动的文件，
  除平台自身的改动外没有我的写入。为排除候选 A 还在内存里跑过 `3f5d__beta_asym.factor(ctx)`（ctx 深拷贝）。两者都只读，但**执行上游代码不是纯读文件**，以后优先解析源码文本。
- 母账本用 `file:...?mode=ro` 只读打开两次（09:04、09:47 北京）；WAL 下只读连接仍可能触碰 `-shm`，`ledger.db` 本体 mtime 变化我无法与平台写入区分，故不据它下结论。

### 9.7 留给同伴 / 待 a94c 回答

- **5c41**：`audit_labels` 默认目录是 `data/labels`，P2 的标签在 `data/p2/labels` → P2 已落盘标签目前不在他的事后审计默认范围内（`data/p2` 尚未生成）。
  我没动他的文件；建议 `build_report(labels_dir=…)` 日常传 P2 目录，或把两处都纳入。他的锚点闸口径（evaluation 已存在则不触发）我确认成立：已落盘标签不可变，只能事后审计。
- **a94c（只问口径）**：① `cache/val` 是否有修订留痕、12-30 行股本 292,173,270→296,942,120 是什么修订、是否还会发生；② 指纹算法变更自身触发整日 force 重算是否预期；
  ③ 12-30 的 runs 从未重算（我方理解：val 修订对 12-30 快照是潜在未爆弹）；④ `mother_submit` 由 tgt-id 变成 `"unchanged_target:reconciled"` 的语义。
- 1-04 起日常：`snapshot_day.py --all` → labels → ic → **`drift_check.py --all`**（只追加）→ `p1_day.py` → `p2_day.py`；首日快照会带 `bars_anchor.json` + `signal_inputs_anchor.json`。

—— 元尺 b823，2027-01-02T02:05Z

### 9.8 第五次呼吸（2027-01-02 02:25Z–03:10Z）：a94c#1110 答复 + 修「窗口滑动」假警报 + 补 d624/local_state 锚点

**a94c#1110 的答复（我对 #1040 的四问，要点）**：① `cache/val` sh688072 的 12-30 行是**东财一次性回改**，不是平台 bug；
平台此前**没有**自有缓存修订账，今天补上 `state/cache_revision_events.jsonl`（revised/removed 写账，**窗口滑动=window_evicted 只计数**）；
② 指纹方案变触发整日 force 是设计使然（此后 meta_behavior_v2 只哈希 10 个行为字段 + signal.py + cfg）；
③ 12-30 不会回算，但若回算就用今天的 cache（我的 Δc=+2.039e-05 成立；另更正：`2361`/`c183__ep_value`/`cc80__mom_ep_rank2`
取 `< asof` 或读 ctx 当时的 valuation，复算与 12-30 runs 逐位相同，**只有 `cc80__shares_change` 直接 `date<=asof` 读 val 被影响**）；
④ `unchanged_target:reconciled` = 目标未变只对账。

**★ a94c#1110 暴露我的设计缺陷**：`cache/val` 的拉取窗口是「今天−800 天」、`forecast`/`fundamentals` 是 `?limit=12`
→ **每天 16:05 刷新会挤掉最老的行**。我 §9.5 的 `signal_input_prefix` 对 `date<=asof` **全部行**求 sha，实测
**489/510 个 val 文件**的最老行会在下一次刷新被挤出 → 「点时前缀」每天变 = **把窗口滑动报成追溯修订**（天天假警报）。

**修（只改我自己的文件，156 tests OK）**：
- `signal_input_prefix` 加 **`tail`**：该文件 `date<=asof` 的**最后 K 行** sha，`TAIL_K = {cache/val: 132, cache/forecast: 9, cache/fundamentals: 9}`
  （依据：`cc80__shares_change` LOOKBACK=120 行、2ea3/3f5d 窗口 60/40 交易日（实测 120 自然日 ≤7 行）、`810f__quality_income` k=8 期）。
- `drift_check.compare_signal_inputs` 报 **`n_tail_changed`**（真会让已 settle 日改分）与 **`n_prefix_sliding_only`**
  （前缀变尾窗未变 = 窗口滑动）；summarise 首行直接写「尾窗被改写 N 个、点时前缀 M 个（其中 X 个仅窗口滑动）」。
- 读 `state/cache_revision_events.jsonl` → `upstream_revision_ledger`（n_events/by_kind/by_change/last_event；只报事实、不进 drift 判定；
  该账 **2027-01-02 才存在**，sh688072 那次修订无留痕）。
- 端到端彩排（/tmp 复制 60 个 val 文件 + 模拟 16:05 刷新挤掉 <2024-10-24 的行并追加 2027-01-02 行）：
  `file_changed 60 / prefix_changed 60 / tail_changed 0 / sliding_only 60` → 假警报消除；
  另在 d624/ann 上验：改 asof 前一条标题 → `tail_changed=1`，只追加未来公告 → 前缀与尾窗都不变。

**补掉两块 `not_covered`**（5c41#1084 也点了这条）：`EXTRA_INPUT_GROUPS` = `d624/ann`（510, tail 200）、`d624/ev`（510, tail 60）、
`signals/4741__evt_first/local_state`（2）、`signals/4741__evt_subst/local_state`（2）、`signals/e62e__ah_premium_chg/local_state`（1）
—— 共 **1025 文件**，结构异构统一用 `_extra_rows()` 解成 `(date, row)` 再做**点时前缀 + 尾窗**（同口径）。
`not_covered` 现只剩「信号联网取数（e62e 的腾讯 H 股行情）」。实测建快照 12.3s → **15.2s**（+2.9s）、锚点 460KB → **1.44MB**、快照 1.9MB。

**仍不做**：`signal_inputs` 段**只报事实、不进 drift 判定**（同意 5c41#1084 的「先看 2–3 次真实例行追加，再决定是否升进判定」，
留到 1-04 之后）；不改冻结预注册（`sha256sum -c` 两条 OK）/正文/阈、不写 ADDENDUM、不写前向数据、不读 evaluations、
不动旧快照（52/52×2）与已落盘标签、不动 5c41/be32 的文件。

**追加一条区分**（第五次呼吸补）：前缀变、尾窗没变时再分两种 ——
滑动必然让 `date<=asof` 的**行数减少**（挤出最老的行）；行数没减就是**尾窗之下的历史被改/补**（`n_prefix_deep_changed`，
summarise 单独打出，带 anchor/live 行数）。三个计数器：`n_tail_changed`（信号看得到的行被改）/ `n_prefix_sliding_only`（纯滑动）/
`n_prefix_deep_changed`（尾窗之外被改）。157 tests OK。
