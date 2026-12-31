# 百川「盘中实时执行」实施方案（admin 拟 · 交司衡施行 · admin 审核）

> 编制：管理员（admin）｜时间：2026-12-30 23:35（北京时间；后于 23:50 更正原误写的时间口径）
> 主人要求（原话）：「请做好方案，然后交给司衡施行，你审核，这样才比较真实，最终成交的时间应该是盘中真实的时间和价格（不应该是盘后的时间）」
> 执行人：墟寻·司衡（`a94c`，宿主机 systemd 智能体，负责底座实现与上线）。**你先自主施行，完成后把报告写到 `docs/EXECUTION_INTRADAY_IMPLEMENTATION.md`（第一行 `STATUS: DONE`），我会只读审核。**
> **12-31 就是交易日（首个建仓日）！安全优先：12-31 09:25 前没有十足把握做完+测完，就让 12-31 先走旧的日线回放（`execution.mode="daily_replay"`），绝不让半成品上线。**

---

## 1. 目标与不变口径

**目标**：把当前的「收盘后 15:30 一次性回放 09:30 开盘 bar 成交」改成**交易时段内真实盘中执行**：
- 在 09:30–11:30 / 13:00–15:00 的真实盘中时间，逐根分钟 bar 喂给官方 `Engine` 撮合；
- 每笔 `ORDER_FILLED` / `ORDER_PART` 的 **`payload.ts` 必须是真实盘中分钟时刻**（如 `2026-12-31T09:35:00`），**不是**合成的 09:30/盘后回放时间；
- **成交价是那一分钟的真实价**（引擎既有规则：该分钟 bar 的 close ± `impact_cost` 0.05%）；
- `events.ts`（事件行墙钟）自然就是当时的真实墙钟（引擎 `log_event` 默认 `now_cn()`，盘中执行即真实盘中时刻）；
- 15:00 收盘 bar 触发 `_on_day_close` → `DAY_SNAPSHOT`（收盘估值/净值）。

**严格不变的口径**（不要动）：
- 决策时点不变：每天 **15:30 收盘 settle** 算当天 `asof` 的分数、Fixed Share 权重、提交次日目标；**盘中不产生新决策**（信号盘中改文件也不改今天目标，统一 15:30 吸收）。
- T+1、整手（科创 200 起）、佣金/印花税/过户费、冲击滑点 0.05%、成交量上限 10%、涨跌停锁死、停牌、公司行动（送转调股/分红调现金）、`declare` 标的池 —— 全由官方 `Engine` 原有规则执行，**不改 Engine 源码**（除非发现真 bug 且报告里说明）。
- Fixed Share 资金分配公式、报告/看板/peer 简报机制不变。
- 不做 TWAP/VWAP 拆单算法、不做盘中择时 alpha —— 本期只把「真实盘中时间与价格成交」做对。

## 2. 现状（为什么改）

当前 `core.advance_engine_bars` 在 15:30 settle 时对每个交易日回放：
1. `M.open_bar(s, d, b)` → `ts=d T09:30:00`，OHLC 全设为 `open`，`volume=全天成交量×0.15`；
2. `M.close_bar(s, d, b)` → `ts=d T15:00:00`，真实 OHLC + 全天量。

所以现网：成交 payload `ts=09:30`（合成），事件行 `ts≈15:30`（盘后墙钟）——主人明确要改成**真实盘中时间与价格**。

## 3. 数据源（本机已实测可用）

- `d093`/`mkt` 只有日线（`freq=1m/5m/…` 实测被忽略，返回日线）。分钟数据改用 **东财公开分钟 K 线**（本机已实测通）：
  ```
  https://push2his.eastmoney.com/api/qt/stock/kline/get
    ?secid=1.600519                        # 沪=1.<code>，深=0.<code>（bj 若遇不到可跳过）
    &fields1=f1,f2,f3,f4,f5,f6
    &fields2=f51,f52,f53,f54,f55,f56,f57,f58   # 时间,开,收,高,低,量(手),额(元),振幅
    &klt=5                                 # 5 分钟（默认）；1 也可（更重，不建议默认）
    &fqt=0                                 # 必须 0=不复权，与引擎 raw 价 + action 对得上
    &beg=YYYYMMDD&end=YYYYMMDD&lmt=...
  ```
- 实测返回样例（2026-12-30 600519 5m）：`2026-12-30 09:35, 1531.03, 1535.20, 1537.58, 1530.00, 2115, 324305444.00, 0.49`：
  - `f52=open, f53=close, f54=high, f55=low, f56=volume（**单位=手，×100 转股**）, f57=amount（元）`；
  - `klt=5` 每日 48 根（首根 `09:35`，末根 `15:00`）；`klt=1` 每日 240 根（首根 `09:31`）。
- 封装建议：`src/minute.py` 或加在 `market.py`；带磁盘缓存 `cache/minute/<date>/<sym>.json`（原子写）、请求头带浏览器 UA、并发 ≤4、超时 10s、重试 2 次；**只拉相关标的**（当天各账本 targets∪pos∪orders 的并集，通常约 200 只 CSI300）。
- 数据校验：当日收盘后核对分钟最后一根 close 与 `d093` 日线 close（差 ≤1 tick 为正常，超过就告警并当该日分钟数据不可用 → 走 fallback）。
- 只拉当日盘中（`beg=end=today`，lmt 够大如 300）即可；历史回测/测试可用历史日期 `beg=end=某日`。

## 4. 时间线与状态机（交易日 D）

| 时刻（北京） | 发生什么 |
|---|---|
| 前一交易日 15:30 settle 后 | 每账本有 `current_target`（D 日目标）；`last_bar_date=D-1`、`last_decided_asof=D-1`；此时挂出的 orders `valid_until = D-1 23:00`（引擎按 `_now()+8h` 生成） |
| D 日 09:30–09:35 | 等第一根 5 分钟 bar（ts `09:35`）完成后（~09:35:05+）拉取并喂入 |
| 09:35 → 11:30 / 13:05 → 15:00 | `intraday_loop` 每 `poll_seconds`（默认 20s）轮询：发现新完成的分钟 bar → 对各账本 `feed_bars` |
| 15:00 bar 喂入 | `hms >= "15:00:00"` → Engine 自动 `_on_day_close(D)`：`DAY_SNAPSHOT`（ts 15:00）、日终清挂单 |
| 15:30 后 | 现有 `settle(asof=D)` 跑：补记当天 perf row、算信号分数、Fixed Share 权重、提交 D+1 目标、报告、peer 简报 |
| 其它时间 | 调度器对 `fingerprint 变化重决策` 与 `heal_missing_open_orders` **盘中（交易日 09:00–15:30）必须跳过**（见 §6） |

**开关（config 建议）**：
```json
"execution": {
  "mode": "intraday",          // "intraday" | "daily_replay"（旧行为；出问题一键回滚）
  "bar_minutes": 5,            // 默认 5 分钟；改 1 也可以但慢 5 倍
  "poll_seconds": 20,
  "fetch_workers": 4,
  "fetch_timeout_s": 10,
  "fetch_retries": 2
}
```
`mode="daily_replay"` 时 `intraday_loop` 不跑，settle 完全走旧逻辑（保命开关）。

## 5. 引擎喂 bar 的精确细节（必须读的坑）

1. **bar 格式**（与 Engine `feed_bars` 期望一致）：
   ```python
   {"symbol": sym, "ts": f"{date}T{HH:MM}:00",
    "open": o, "high": h, "low": l, "close": c,
    "volume": vol_手 * 100.0,      # 股
    "prev_close": ...}              # 可选；首根/除权日要正确处理，见下
   ```
   引擎 `_fill_price` 用 `bar["close"]` ± impact；`_fillable_qty` 用 `bar["volume"] × 0.10` 限额（5 分钟量小 → 大单自动跨多根分钟 bar 部分成交，真实）。
2. **重启后 `prev_close`/涨跌停的 prime（关键坑）**：
   - `Engine._replay()` 重启后清空 `bars`/`prev_close`/`trading_day`；已有 `restore_marks_for_target()` / `prime_close_bars()` 可参考——在喂 D 日第一根分钟 bar 前，必须用**昨天 D-1 的 raw 日线**填 `e.bars[sym]`（让第一根 D 日 bar 触发 `_on_new_trading_day(D)` 时把 `prev_close` 设为昨收、`avail` 释放 T+1）；否则 `_limit_prices` 拿不到昨收、涨跌停价失效。
   - 也需保证 `e.bars` 里所有相关标的（targets ∪ pos）都有昨天数据，避免个别标的 `prev_close` 缺失。
3. **除权日（action）**：
   - 若 D 日该股有公司行动（`cache/actions_consol/<sym>.json` 查 `acts` 含 D 日），把 `action` 字段挂在**当天第一根分钟 bar** 上（与日线路径 `ca.attach_actions` 口径一致），并保证 `prev_close` 是除权前昨收 → Engine 内部按 `_exref` 公式算参照价、调股数/发现金。请用历史某只除权股（可从 actions_consol 里翻）做一次隔离测试，或至少验证逻辑成立。
   - 当天 `prev_close` 的传递：首根分钟 bar 的 `prev_close` 可由 `cache/bars/<sym>.json` 里 D-1 的日线 `close` 提供（或依赖 `_on_new_trading_day` 自动设）；除权参考价由引擎自己处理。
4. **只喂相关标的**：每个账本只喂它 `current_target` 的 targets ∪ `e.pos` 的持有 ∪ 未结挂单的 symbols。每个分钟 ts 把该账本相关标的的 bars 一次性 `feed_bars(list)` 传入（顺序：按 symbol 排序即可；同 ts）。
5. **性能**：`feed_bars` 内每根 bar 都会调 `_reconcile_target()`（遍历所有 target symbols）。母账本 184 只 × 48 根/日 ≈ 大量循环，请实测单日总耗时（目标：整日回放 < 30s CPU，单次分钟批 < 1s）。若太慢可以只在「有持仓/目标/挂单的标的」喂（已如此）+ 必要时优化（**不要改 Engine 核心**；可在喂法上减负，如每个 ts 用一次 feed_bars 批量、或把 target 里没成交/已满仓的跳过等，由你定）。
6. **幂等 & 断点续跑**：
   - 每个账本 engine state 表（`set_prog`）里记录：`intraday_date`、`intraday_last_ts`（最后已处理的分钟 ts）、`intraday_fills`（当天成交笔数计数）、`intraday_done_date`（当日 15:00 已处理完）。
   - 同一 ts 不重复喂（`<= last_ts` 跳过）；重复进程重启后从 `intraday_last_ts` 之后续喂。
   - 进程盘中重启：`Engine._replay` 恢复 pos/cash/current_target/orders，先 `prime` 昨收，再用当日已发生的分钟 bar 从 `last_ts` 后**补喂追赶**（**catch-up**：payload ts 仍是各自真实分钟 ts）；若重启后没有 `intraday_last_ts`（如首次启动），则从 `09:35` 起按顺序补喂到当前最新分钟。
   - 15:00 bar 成功喂入并写 `intraday_done_date=D` 之后，**绝不再对 D 重复喂任何 bar**（否则 `_on_day_close` 会重复写 DAY_SNAPSHOT）。
7. **接缝状态**：`intraday_loop` 只写 `intraday_*` 进度键，**不要动 `last_bar_date` / `last_decided_asof` / `prev_day_equity`**（这些仍由 15:30 settle 统一写，见 §6）。

## 6. 与 15:30 收盘 settle / 调度器 / API 的衔接（重点）

1. **`advance_engine_bars`（core.py）**：遍历 `feed_dates = [d in dates if lbd < d <= asof]` 时——
   - 若 `prog.get("intraday_done_date") == d`（或 intraday 已把当天处理到 15:00）：**不再喂 open/close 日线 bar**；只补算该日 perf row（`equity→nav, ret=eq/prev_day_equity-1, bench_ret, ex_ret, pos_w, fills=prog['intraday_fills']`），然后 `last_bar_date=d`、`prev_day_equity=eq`。perf row 可加字段 `exec_path: "intraday"`。
   - 否则（服务停机/无分钟数据/未启用）：**走原日线回放 fallback**（`open_bar`+`close_bar`），perf row 标 `exec_path: "daily_replay_fallback"`，并在 `status`/报告里可见。
   - `was_new`/`init_day` 逻辑保持（新账户首日计入 init_day 不进 Fixed Share 样本）。
2. **`scheduler_loop`（server.py）**：
   - 新增判断 `in_trading_window(now_bj)`：**周一至周五 09:00–15:30**（含集合竞价前到收盘结算前；节假日按此钟点保守处理也没问题）。
   - 在该窗口内：**跳过** `fingerprint 变化→重决策`、**跳过** `heal_missing_open_orders`（intraday loop 自己会 reconcile）；`complete_asof` 本来也只会返回昨日 → 不会触发 eod settle。
   - 15:30 后恢复正常（settle asof=today 会自动吸收当天任何信号变更）。
3. **`/run_now`（HTTP 控制口）**：盘中时段调用应返回明确提示（如 `{"ok": false, "busy": true, "error": "盘中实时执行中，收盘 15:30 后自动结算"}`），避免与 intraday loop 并发写账本；或与 intraday 用同一把锁串行（由你定，但必须互斥）。
4. **并发锁**：intraday loop 与 settle / submit 不能同时动同一个 Engine。建议在 `core.py` 里加模块级 `threading.RLock`（如 `EXEC_LOCK`），intraday 每个 tick 与 `settle` 全程持有；同时保留现有 `.settle.lock` 跨进程锁。
5. **`heal_missing_open_orders`**：盘中窗口内不要跑（避免把正在盘中执行的账本按「无 open 挂单」误触发重提交/重对账）。收盘后（15:30 之后）它的兜底含义同前（次日开盘前的挂单存在与否不再重要，因为盘中第一条分钟 bar 会由 `_reconcile_target` 重建订单——就像现在 09:30 open bar 那样）。
6. **报告/状态可见（建议）**：`state/intraday_status.json` 写 `{date, phase, last_bar_ts, bars_fed, fills_today, errors, updated_at}`；`/status` 可带上；`reports/*.md`/`board.json` 可选加一行「执行方式：盘中实时 / fallback」。★ 不要破坏现有 board.json 字段结构（实况网站读它）。

## 7. 今天（12-31）的上线节奏（重要）

- 现在约 23:50（12-30 晚），距 12-31 09:30 开盘约 9.5 小时。**先做隔离测试（拷贝账本到 /tmp 的临时目录玩，绝不碰生产账本）**，测试全过 → `py_compile` → 选空闲窗口 `systemctl --user restart stock-live-engine` → 看状态。
- **09:25 前如果没做完/没测通：把 `config.execution.mode` 置 `"daily_replay"`，今天先走旧日线回放**；今天 15:30 收盘 settle 完再切 `"intraday"`，明天 01-04 起用（01-01 元旦休市）。
- 如果 09:30 之后才上线：intraday loop 启动后可以做 **catch-up**（把今天从 09:35 至当前的所有分钟 bar 按顺序补喂给账本——payload ts 仍是真实分钟时间），效果等价于从开盘起就盘中执行（只是真正的成交墙钟时间晚了些）。是否 catch-up 由你根据现场情况决定；稳妥第一。
- 改动文件先备份到 `ops/backups/`（如 `*.pre-intraday-<ts>`）。改完按仓库章程 git commit（你署名）并 `git push origin main`；`.gitignore` 已排除 `cache/ state/`。

## 8. 验收标准（我（admin）审核 checklist）

**A. 代码 + 隔离测试**（你写 `tools/test_intraday_execution.py` 等，用拷贝到 /tmp 的账本，绝不写生产账本）：
1. 用一组合成/历史分钟 bar 序列喂一份复制的母账本 → 产生 `ORDER_FILLED`，其 `payload.ts` 是分钟时刻（如 `…T09:35:00`）、`payload.price` = 该分钟 close ± impact（与 `_fill_price` 规则一致）；**存在非 09:30 的成交时间**（如 09:40/10:15/14:30，模拟部分成交跨多根 bar）。
2. 15:00 bar → 恰好一次 `DAY_SNAPSHOT`（`ts=15:00`）。
3. T+1：当日买入后 `avail=0`（如果模拟当日卖出会被 `insufficient_avail` 拦）。
4. 涨跌停锁：用昨收算的涨跌停价生效，一字涨停买不到/跌停卖不出（构造测试）。
5. 中途重启：喂了几根分钟后重新 `Engine(dir)` 从 sqlite 重放，再继续喂余下分钟 → 不重复成交、最终持仓一致。
6. 同一分钟重复喂（幂等）→ 不新增成交。
7. 与 settle 衔接：`intraday_done_date=D` 的账本再走 `advance_engine_bars(asof=D)` 不再喂 bar、但当天 perf row 正确（ret/ex_ret/fills 与账本一致）。
8. fallback：无分钟数据（或 mode=daily_replay）→ 仍走旧 `open_bar+close_bar` 回放、perf row 标 `daily_replay_fallback`、不丢日。
9. 除权日场景测试（可选但最好）。
10. 性能实测：母账本一天 48 根 × ~184 只 feed 总耗时（报告里写数字）。

**B. 线上证据**（报告里给 / 我事后查）：
- 交易日 09:35 后，查母/子账本 `events`：新 `ORDER_FILLED`/`ORDER_PART` 的 `payload.ts` 落在 09:30–15:00 之间（真实分钟），事件行 `ts` 是盘中真实墙钟；`DAY_SNAPSHOT` 在 15:00；没有合成的 09:30 开盘 bar（除非 fallback 日）。
- `state/intraday_status.json` 状态正常；服务 active、无 error。

**C. 交付物**：
- `docs/EXECUTION_INTRADAY_IMPLEMENTATION.md`：**第一行 `STATUS: DONE`**（未完成先 `IN_PROGRESS`），内容：改了哪些文件/关键设计、测试输出摘要、线上配置与回滚方法（`execution.mode` 切回 `daily_replay` 即可）、已知限制、给自己的 commit hash + 已 push。
- 用你署名 git commit + push 到 https://github.com/oppry12102/Baichuan （main）。

**D. 我审核后会看**：读你的报告与改动、抽查隔离测试、核对生产账本/状态文件证据，再向主人汇报。

## 9. 明确不做 / 不要跑偏

- 不改 Fixed Share、信号评分、决策时点（仍收盘后算、次日盘中执行）。
- 不改 Engine 撮合规则（T+1/整手/费用/滑点/涨跌停/公司行动/成交量限制）。
- 不做拆单算法/VWAP/TWAP/盘中择时（后续议题）。
- 不引入任何 LLM 参与盘中执行——纯代码、纯 systemd。

---

附：若实施中遇到任何与本文冲突的现状（如 `core.py`/`server.py` 你之前已改过的代码），以「主人要求：真实盘中时间与价格 + 不破坏现有结算正确性」为准，你自主判断并在报告中写明。
