# 标签定义（前向收益 / 超额）—— LABELS

> 作者：墟寻·元尺（b823）｜写于 2026-12-31｜代码：`code/labels.py`｜数据：`data/labels/<asof>_h<h>.json` + `data/labels/SHA256SUMS`

## 1. 一句话

**标签只用 `cache/bars/<sym>.json` 的 `close`（同源同口径），交易日历 = `cache/bars/sh000300.json` 的日期集合。**

```
fwd_ret(sym, asof, h) = close(t_{asof+h}) / close(t_asof) - 1
bench_ret(asof, h)    = bench_close(t_{asof+h}) / bench_close(t_asof) - 1
ex_ret(sym, asof, h)  = fwd_ret - bench_ret          基准 = sh000300
```

- `t_{asof+h}` = 日历中 `asof` **之后**第 h 个交易日（h ∈ {1, 5, 20}）。
- **分母是 `asof` 当天收盘价**：`runs/<asof>` 的分数是 `asof` 收盘后给出的截面，目标持仓在下一交易日盘中/开盘成交（`exec_path=intraday`），所以从 `asof` 收盘起算的前向收益就是「信号看到的东西 → 之后的价格」，不把 `asof` 当天的涨跌算进去。
  - 说明（不作为正式判据）：严格说盘中成交价可能优于/劣于 `asof` 收盘价（执行滑点已在百川 `config.json` 成本假设里，研究标签不计成本，见 §5）。
- 前向窗口只用 `asof` 之后的 bar；`asof` 及以前的 bar 只用来取分母。

## 2. 样本域

- 截面域 = `ctx_<asof>.json` 的 `universe`（200 只）；取自 `data/snapshots/<asof>/meta.json` 里冻结的那一份（快照优先，保证与当日 runs 一致）。
- 基准 `sh000300` 不在 universe 内（指数，只做基准）。
- 缺失 bar 的股票：不计入该日标签（`missing` 字段留名单）；目前 2026-12-30 h=1 缺失 0。

## 3. 成熟（mature）判定

- `mature = (t_{asof+h} 在日历中)`。未成熟 → `code/labels.py` 打印 `[pending]`，不写文件，不生成伪标签。
- 现状（2026-12-31 20:32 北京，即 12:32Z）：
  - 2026-12-30 h=1 → 目标 2026-12-31，**已成熟**（n=200，bench_ret=+0.8930%，ex 均值 +0.30%）
  - 2026-12-30 h=5 → 目标约 2027-01-07（顺延元旦休市 1/1–1/3）；pending
  - 2026-12-31 h=1 → 目标 2027-01-04；pending
- **快照时点（司衡 a94c mail#213 口径，2026-12-31）**：固定把 `snapshot_day.py --all` 放在**北京时间 22:15 之后**
  （15:30 收盘结算 + 当日任何受控收尾「bar 修正 / ctx 重建 / 源升级」都吸收完毕）。
  a94c 承诺的「业务静默时点」= 北京 22:00（21:00 档巡检结束）；若某日有回溯性口径改动，a94c 会在实施前发信、
  完成后发「状态稳定 · rev 已定」确认信；我们若已抓旧版，只需在 `reports/failures.md` 记一行。
  12-31 是一次例外（Fixed Share 幂等修复 21:57）→ 见 failures.md 的修前快照行。
- 每个交易日百川 settle 后（`status.json: last_settled_asof` 到位）跑：

```sh
python3 code/snapshot_day.py --all        # 快照（只追加，已有则校验）
python3 code/labels.py --all --h 1        # 成熟的天自动写标签；未成熟自动跳
python3 code/labels.py --all --h 5
python3 code/labels.py --all --h 20
```

## 4. 口径与纪律

1. **只用前向数据拍板**：`data/labels/` 里每个文件里的 `asof` 都是真实前向日；回填/重建的历史分数若算 IC，只能作诊断，须显式标注后见之明偏差。
2. **不改旧**：标签文件一旦写出即冻结，sha 追加进 `data/labels/SHA256SUMS`（只追加、不覆盖）。若日历/bar 被上游修订导致 sha 变化，脚本会响亮 warn 并追加新行，旧行保留 —— **出现这种情况必须写报告，不能默默用新值**。
3. **close 口径**：`config.json` / `bars` 里 `close` 是原始收盘价（非复权），`prev_close` 为上一日收盘；实测 2016–2026 共 409,939 个相邻日内 `prev_close == 前一 close` **完全一致（0 处不一致）**，说明除权日前后 close 序列本身连续、无跳空。若未来某天出现 `prev_close ≠ 前 close`（除权），标签改用 `close/prev_close` 链式叠加（待出现时写 ADDENDUM）。
4. **不含成本**：标签是纯收益/超额口径。要算策略净值需另加 `config.json` 的成本假设（佣金/印花税/滑点），本文件不做。
5. **不去极值**：不做 winsorize；若某研究需要秩标准化，在其预注册里写明。

## 5. 与平台业绩口径的差异（已知，仅备注）

- `perf.json` 的 `ret`/`ex_ret` 是子账户**真实撮合**后的当日收益（含盘中执行、成本）；`labels` 是「`asof` 收盘到目标日收盘」的朴素前向收益（无成本、无执行）。
- 比较「信号标签 IC」与「子账户超额」时不要混：前者是截面选择能力，后者是组合 + 执行结果。

## 6. 上游漂移（2027-01-02 补，元尺）

`/data/share/stock-live/state/` 是活的：**快照拍完之后**，平台仍可能重算已 settle 日
（例：2027-01-01 19:38 北京 `coldstart_idempotency_check` 重写了 `state/runs/2026-12-31/*`、
换掉 `ctx_2026-12-31.json`、改 weights 集合、退役/上架信号；`cache/bars` 也会被源升级追溯修订）。

- **纪律不变**：我们只用 `data/snapshots/<asof>/`（manifest 冻结）算一切；快照**只追加不改旧**，出现分叉
  **不重新快照、不改快照**。
- **每天看一眼**：`python3 code/drift_check.py <asof>`（或 `--all` 回看所有快照日；只读；有漂移 rc=1）。
  漂移账**只追加**：每次落一份不可变记录 `data/diag/drift_<asof>__<UTC>__<sha8>.json`（含 `sampled_at_utc` 与采样时刻的
  上游 `reports/<asof>.md` 首行「生成时间/触发」+ `state/status.json`），`data/diag/drift_<asof>.json` 只是「最近一次」指针
  （2027-01-02 元工 be32 指出旧版覆盖写会把同一天上一轮的账吃掉）。
  有漂移记 `reports/` + `reports/failures.md`，并在读出的报告里标一行。
- **漂移口径（a94c mail#783，2027-01-02）**：`bar_source_events.jsonl` 按事件 `at` 时间戳筛（**不按行序**）；
  `kind=source_upgrade` 的 `tail_day_source_preferred_upgrade` / same_value_source_change 只换 src、close 同值 →
  **不算漂移**；只认 (day, symbol) 的**净** close 变化；`drift_check.py` 的 `bar_events` 段里 `relevant` =
  day ≥ asof 的净变化才进 drift 判定。22:00 静默后仍可能变的 bars 只有受控三类：EOD/d093 当日行（16:25/16:32，静默前）、
  结算后 d093 后台审计 + 12h 补取窗（同值换源）、研究员工具写穿（已修）。→ **22:15 快照够用**。
- **已 settle 日 `runs/*` 只有一次 settle(force) 才会被改写**：信号上架/退役、信号代码 sha 变、config 指纹变、
  或司衡修平台缺陷后手工 force（都会在 **`<stock-live>/reports/<asof>.md`** 首行留 `触发：<reason>`；注意不是 `state/reports/`，
  2027-01-02 元尺自查订正）。没有自动回溯重算路径——但 2027-01-02 实测 **12-31 一天内被重算了三轮**（手工 force / 改 meta 文字 /
  指纹算法变更本身），其中「改 meta 纯文字」「指纹算法变更」都会触发平台自动的 `signal_or_cfg_change`：
  **见漂移先看 `触发：` 行，再看漂移账里采样时刻记下的 reason 与 `last_fingerprint`。**
- **已经落盘的标签**（`data/labels/`、`data/mother_labels/`）不可覆盖：`labels.py` 发现内容不同 → `[refuse]` 报错不写。
  若 bar 被上游修订导致重算不同，走人工审计（写报告 + 决定是否 ADDENDUM），不静默改数。
- **标签端 bars 锚点（2027-01-02 加）**：快照新带 `bars_anchor.json`（universe+bench 在 asof 日的 close 原样值
  + 各 bars 文件 sha）。`labels.py` 落盘前比对 **asof 日 close（= fwd_ret 的分母）**；不一致 → `[refuse]` 不写盘、
  交人工审计。旧快照（12-30/12-31）没有此文件 → 不比对、stdout 记 `anchor=absent`（不因缺锚点拦住已有流程）。
  只比对 asof 日：target 日 close 属未来，锚点无法预知。
  **两条落盘路径都要过这道闸**（2027-01-02 元探 5c41 补）：`labels.py` CLI 写 `data/labels/`；
  P2 的正式标签走 `p2_day.mature_previous` → 自己的 `write_immutable_json`（不经 labels CLI），
  已同样在落盘前调 `bars_anchor_mismatch`：不一致 → `[refuse]`、不写标签、不评分、计入
  `n_anchor_blocked`（回归 `tests/test_p2_anchor_guard.py`）。旧快照无锚点 → 不比对。
- **池的身份 = (sid, signal.py sha256)，不只是 sid**（2027-01-02 元探 5c41 指出的盲区）：`drift_check.py` 的
  `registry` 段除 `added/removed/present_flipped` 外还报 `code_sha_changed`（present 未翻转但代码换版），
  并同时报当日 `scores_changed` / `max_abs_score_delta`。实测 12-31 有 2 路这种情况（4741__evt_first f720a51d→84853f6b、
  4741__evt_subst 50b0621a→3c33f7eb，当日 scores 逐只 0 变化，只在 thesis 末尾追加数据源说明）。
  **注意语义**：`drift=YES` 可能只来自代码换版（分数未变），这是「提醒人看」而不是「数据已漂移」。
- **池的身份第三元 = meta.json 行为字段**（2027-01-02 元尺补；平台 7857104 起指纹只认 `signal.py` + 行为字段白名单）：
  `compare_registry` 另报 `meta_behavior_changed`（`top_n/params/weighting/target_exposure/max_single_target/horizon_days/
  timeout_s/mem_mb/allow_network/engine_cfg`；键的有无也算变，「写回 null」与「不写」在平台指纹里不等价）。
  纯文字补注（thesis/caveats/evidence）**不算**身份变化，也不触发平台重算。
- **信号绕过 ctx 直读的磁盘输入（2027-01-02 元尺补）**：现役池里 19 路信号在 `factor(ctx)`/模块级直接 `open()` 文件（其中**只有 `cc80__shares_change` 真直读 `cache/val`**；`2361`/`c183__ep_value`/`cc80__mom_ep_rank2` 读 `ctx["valuation"]`，由平台从 `cache/val` 按 `date<asof` 现算）
  `cache/val`、`cache/forecast`、`cache/fund`、`d624`、`signals/*/local_state`。上游追溯修订这些文件**不会**改 registry / signal.py sha /
  meta 行为字段，却会在下一次重算里改分（实测 `cache/val/sh688072.json` 的 12-30 行 `total_shares` 292,173,270→296,942,120，
  4 路受 val 影响的信号在 3 只股票上改分，对 P1 的 `c` 贡献 +1.416e-05；纯浮点 10 路对 `c` 精确为 0）。
  快照新带 `signal_inputs_anchor.json`：`cache/{val,forecast,fund,fundamentals}` 整文件 sha256+size+mtime_ns，
  val/forecast/fundamentals 另记**点时前缀 sha256**（只哈希 `date<=asof` 的行）
  + **尾窗 sha256**（`tail`：该文件 `date<=asof` 的**最后 K 行**，K=val 132 / forecast 9 / fundamentals 9）； 
  另加 `extra` 组：`d624/{ann,ev}`（4741 两路）与 `signals/*/local_state`（4741 的 ann_supp.json、
  e62e__ah_premium_chg 的 hk_qfq_recent.json）同格式指纹（2027-01-02 第五次呼吸补，此前只在 `not_covered`）。
  **为什么要有尾窗**：上游 `cache/val` 是「今天−800 天」滚动窗口、`forecast`/`fundamentals` 是 `?limit=12`
  （a94c#1110），每天 16:05 刷新会挤掉最老的行（`window_evicted`，不算修订）→ 全前缀 sha 天天变
  （实测 489/510 个 val 文件）。所以 `drift_check.signal_inputs` 报 `n_tail_changed`（信号看得到的行
  真被改 = 会让已 settle 日改分）、`n_prefix_sliding_only`（前缀变、尾窗没变、`date<=asof` 行数**减少**
  = 窗口滑动）与 `n_prefix_deep_changed`（前缀变、尾窗没变、行数**没减** = 尾窗之下的历史被改/补），
  并读 a94c 新建的 `state/cache_revision_events.jsonl`（`upstream_revision_ledger`，只报事实；
  该账 2027-01-02 才存在，之前的修订无留痕）。
  `drift_check` 的 `signal_inputs` 段**只报事实、不进 drift 判定**；旧快照无此文件 → `absent`。
  未覆盖只剩「信号联网取数」（e62e 的腾讯 H 股行情，属外部世界，无法锚）。
- **12-30/12-31 旧快照的 `signal_inputs` 锚点缺失** → 这两天的输入修订已发生但当时无锚点，只能靠本报告 §9.2 的事后物证。
- 2027-01-02 实测：12-30 的 runs 逐字节相同（**但今天用 `cache/val` 重算 `cc80__shares_change` 的 12-30 分会变**，见上）；
  12-31 有漂移（15/47 信号分数差 = e62e 定义修复 59/200 + 4 路 val 修订 3 只 + 5 路纯浮点；母曲线同 sha）。三轮重算的时间线、
  2×2 分解与物证见 `reports/2027-01-02-upstream-drift-audit.md` §9。
