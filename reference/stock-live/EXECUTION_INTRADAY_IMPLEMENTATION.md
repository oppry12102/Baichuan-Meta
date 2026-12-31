STATUS: DONE

# 百川「盘中实时执行」实施报告（司衡 a94c · 2026-12-31 00:10 北京）

> 对应方案：`docs/EXECUTION_INTRADAY_PLAN.md`（admin 拟，原文已随本次提交入库）
> 提交：`10d75b2 feat(exec)` + `182972c docs(exec)`（本报告，均 push origin/main）
> 回滚：`config.json` 里 `execution.mode` 改回 `"daily_replay"`（热读，无需重启）

## 1. 一句话结果

交易日 09:30–15:30 内按 5 分钟分钟 bar 逐根喂官方 `Engine.feed_bars` 撮合：每笔
`ORDER_FILLED/ORDER_PART` 的 `payload.ts` 是**真实盘中分钟时刻**（如 `2026-12-31T09:35:00`），
成交价 = 该分钟 `close ± impact_cost`（引擎规则一字节未改）；`events.ts` 是当时的真实墙钟；
15:00 分钟 bar 触发 `_on_day_close → DAY_SNAPSHOT`；15:30 的 `settle` 只补记当天 perf row
（`exec_path="intraday"`）、算分数/Fixed Share/次日目标，不再重复喂当天 bar。
**Engine 源码零改动**；Fixed Share/信号评分/决策时点/报告机制全部不变。

## 2. 改了哪些文件

| 文件 | 变更 |
|---|---|
| `src/minute.py`（新） | 分钟行情层：新浪分钟线主源（`quotes.sina.cn/...getKLineData?scale=5`，每日 48 根 09:35–15:00，volume 单位=股）、东财备源（方案 §3 源；**本机当前对 push2his.eastmoney.com 的 TLS 连接被对端直接断开**，实测 `RemoteDisconnected`，故自动降级到新浪）；缓存 `cache/minute/<date>/<sym>.json` 原子写；`load_minutes(need_min_ts=…)` 同一槽位只拉一次网；`validate_against_daily(date, syms)` 收盘后核对分钟末 close 与日线 close |
| `src/core.py` | 新增 `EXEC_LOCK`（RLock，settle 全程持有）+ `in_trading_window()`/`intraday_now()`/`_bar_slot_hms()`；`intraday_run_once(...)` 盘中执行一次 tick；`_prime_prev_day_for_intraday`、`_day_actions_for`、`_minutes_to_engine_bars`、`_intraday_ledger_symbols`、`write_intraday_status`；`advance_engine_bars` 三分支（intraday_done → 只补 perf；半日盘中 → 只补 15:00 收盘 bar；否则旧日线回放 fallback）；`restore_marks_for_target` 改成只补缺的 symbols |
| `src/server.py` | 新增 `intraday_loop` 线程（每 poll 20s 检查，新分钟槽位才跑一次 `intraday_run_once`，已处理槽位不重跑；供应端某槽未吐 bar 则下 tick 重试/catch-up）；`scheduler_loop` 在 09:00–15:30 跳过指纹重决策与 `heal_missing_open_orders`；`/run_now` 盘中返回 409 明确提示；`/status` 增加 `status.intraday` 与 `status.execution_mode`；`_boot_heal` 盘中跳过；启动时拉起 `intraday_loop` |
| `src/common.py` | DEFAULTS 增 `execution` 段（缺省 `daily_replay`，向后兼容） |
| `config.json` | `execution: {mode:"intraday", bar_minutes:5, poll_seconds:20, fetch_workers:4, fetch_timeout_s:10, fetch_retries:2, source:"sina"}` |
| `tools/health_check.py` | 新增 `execution_mode` 巡检（mode / 最近母曲线 exec_path / intraday_status 摘要） |
| `tools/test_intraday_execution.py`（新） | 隔离测试 A1–A12（见 §4） |
| `README.md` | 执行口径说明更新 + 新增 §2.7 盘中实时执行（开关/状态/回滚） |
| `docs/EXECUTION_INTRADAY_PLAN.md` | admin 方案原文存档入库 |

备份：`ops/backups/intraday-20261230T154546Z/`（src/core.py, market.py, server.py, common.py, config.json, README.md 改前快照）。

## 3. 关键设计（对应方案 §5/§6）

1. **只喂相关标的**：每账本只喂 `current_target.targets ∪ e.pos ∪ open/pending orders` 的 symbols（`_intraday_ledger_symbols`，并记到 prog 的 `intraday_syms` 兜底）。
2. **重启 prime 昨收**：喂 D 日首根分钟 bar 前用 D-1 日线 raw bar 填 `e.bars[s] / e.prev_close[s]`（=昨收，与 `Engine._on_new_trading_day` 同口径），`bar_now=D-1 15:00`；重启后 `e.bars` 空 → 自动重做（`need_prime = (prog.intraday_date != date) or (not e.bars)`）。否则 `_limit_prices` 无昨收、涨跌停失效。
3. **除权日 action**：D 日有公司行动（`_day_actions_for(syms, date)` 从 `cache/actions_consol`，窗口 `history_start..date` 以免截断历史表、`refresh_daily` 每日最多一次）→ 只挂到该标的**当天第一根分钟 bar** 上（`intraday_actioned` 记录已挂），Engine 自己算除权参考价并调股数/发现金，幂等 `(symbol,date)`。
4. **幂等 & 断点续跑**：每账本 engine state（`stock_live` prog）记 `intraday_date / intraday_last_ts / intraday_fills / intraday_done_date / intraday_syms / intraday_actioned`。每 tick 只喂 `ts > intraday_last_ts` 且 `ts <= 当前已完成槽位` 的分钟；同 ts 绝不重复喂。盘中重启：`Engine._replay` 恢复 pos/cash/current_target/orders → prime 昨收 → 从 `intraday_last_ts` 之后按序补喂（payload.ts 仍是各自真实分钟时刻）。15:00 bar 喂入后写 `intraday_done_date=D`，此后本日不再喂任何 bar。
5. **与 settle 衔接**：`settle()` 全程持 `EXEC_LOCK`；`intraday_run_once` 也持同一把锁 + 同时与 `.settle.lock` 跨进程锁兼容（`RUN_STATE["busy"]` 时 intraday_loop 不启动）。`advance_engine_bars`：
   - `prog.intraday_done_date == d` → **不喂日线 bar**，只写 perf row：`equity/nav/ret/bench_ret/ex_ret/pos_w` 常规字段 + `fills=intraday_fills` + `exec_path="intraday"`；`last_bar_date/prev_day_equity` 照常推进；
   - `prog.intraday_date == d` 但没 done（盘中只跑了一半）：只补喂当日 15:00 收盘 bar 让 Engine 走 `_on_day_close`，perf row 标 `exec_path="intraday_partial_close"`（不整日回放，避免与上午分钟成交混杂）；
   - 否则旧日线回放 `open_bar+close_bar`，perf row 标 `exec_path="daily_replay_fallback"`，不丢天。
6. **盘中不产生新决策**：`scheduler_loop` 在 `in_trading_window()`（周一至周五 09:00–15:30）跳过指纹重决策与挂单自愈；`/run_now` 盘中 409；`_boot_heal` 盘中跳过。15:30 后 settle 自动吸收当天任何信号改动。
7. **节假日闸**：每个槽位先用指数（sh000300）分钟线探测当日是否有分钟数据；取不到 → 直接 `skipped="no_index_minutes"` 返回，不白抓 189 只、不留错（元旦休市安全）。
8. **状态可见**：`state/intraday_status.json`（date/phase/last_bar_ts/bars_fed/fills_tick/fills_today/engines/errors/fetch/updated_at）；`/status` 的 `status.intraday`、`status.execution_mode`；`health_check.py` 的 `execution_mode` 项；`board.json` 字段结构未动（只在 perf row 里加 `exec_path` 字段，不破坏实况站点）。

## 4. 测试结果（隔离 /tmp 副本账本，未写任何生产账本）

```
python3 tools/test_intraday_execution.py        → ok:true, production_ledger_written:false（A1–A12 全绿）
python3 tools/test_execution_recovery.py       → 189 目标 / 189 持久挂单 / 188 合成成交 ok
python3 tools/test_infrastructure_fixes.py     → ok
python3 tools/test_autonomy_contract.py        → ok（7 项契约）
python3 -m py_compile src/*.py tools/*.py      → 全绿
```

A1–A12 关键输出（`/tmp/intraday_test_output.json`）：

| 项 | 结果 |
|---|---|
| A1 分钟级成交 | 188 笔成交；`payload.ts` = `2099-01-05T09:35:00`（分钟时刻）；成交价 = 该分钟 close ± 0.05% 全对（`A1_price_rule_ok=true`）；同日 48 根 minute ts 全部出现成交（A11 `distinct_fill_minute_ts=48`，00:35…15:00） |
| A2 DAY_SNAPSHOT | 恰好 1 次，`payload.ts=2099-01-05T15:00:00` |
| A3 T+1 | 当日买入后 `avail=0` |
| A4 涨跌停 | 一字涨停（low=涨停价）0 成交、`ORDER_QUEUED` 2 次；次日打开涨停即成交 1 笔 |
| A5 中途重启 | 喂 10 根后 `Engine(dir)` 重放 → 续喂 38 根：持仓 2000/2000 → 4000/2600，`DAY_SNAPSHOT` 仍 1 次，不重复成交 |
| A6 重复喂同分钟 | 新增成交 0（幂等） |
| A7 settle 衔接 | `intraday_done_date` 的账本再走 `advance_engine_bars`：0 新事件，perf row `{exec_path:"intraday", fills:7}`，再跑不重复 |
| A8 fallback | 无分钟数据 → 旧日线回放真实成交 188，`exec_path="daily_replay_fallback"` |
| A9 除权日 | 5000 股 → 除权后 6000 股（10 转 2），现金分红 +2500（派 0.5×5000），`CORPORATE_ACTION` 1 次；随后对账补买至 6300（目标权重换算，正常） |
| A10 性能 | 母账本 189 只 × 48 根合成分钟全量 feed：**11.3 秒**（单次分钟批 6 只 48 根 ~0.2s 级） |
| A11 端到端 `intraday_run_once` | 分两批（10:00 前 6 根 / 15:00 全部）：批 1 `fed_ts=6`、72 笔分钟级成交；批 2 `fed_ts=42` 补齐到 48 个不同分钟 ts、`done=true`、`intraday_done_date`/`intraday_last_ts=15:00:00`；重复调用 `skipped_done`，无新事件 |
| A12 半日盘中 | 有 `intraday_date` 无 done → 只补 15:00 收盘 bar，`DAY_SNAPSHOT` 1 次，`exec_path="intraday_partial_close"` |

**真实数据烟测（非生产账本，2026-12-30 真实分钟线）**：
- 全宇宙 189 只目标标的分钟线抓取 **10–12 秒**、189/189 成功、每只 48 根；`validate_against_daily` 189 只 **0 不一致**（分钟末 close/开/高低/成交量与 d093 日线逐项一致）。
- 拷贝母账本到 /tmp 的 `intraday_run_once` 真实分钟烟测：48 个分钟 ts 全部喂入、96 笔成交、`DAY_SNAPSHOT` 1 次、`done=true`、耗时 30s（含抓数）。
- **全栈 39 账本（母 + 38 信号子账户）冷启动首 tick**（拷贝全部 `state/ledgers` 到 /tmp，从 09:35 起到 10:00 共 6 个槽位 catch-up）：**30.5 秒**、`bars_fed=228`、成交 1573 笔、0 error；**预热后每新增一个 5 分钟槽位：3.95 秒**（38 账本各 1 槽）。加上每槽一次分钟抓取（~10s，槽位内缓存不重抓），每 5 分钟槽位总耗时 ~14s < poll 20s，余量充足。
（测试后已删除 `cache/minute/2026-12-30/` 的烟测缓存，避免误当新日数据。）

## 5. 线上配置与部署（已生效）

- `config.json → execution.mode = "intraday"`（bar_minutes=5, poll_seconds=20, source="sina"）。
- 已 `POST /restart` 两次加载新代码（当前 PID 1795272，23:56–00:08 北京多次重启验证）；`/status`：`phase=idle, error=null, execution_mode=intraday, intraday={}`（现在非盘中，loop 空转）。
- `health_check.py` 最新结论 WARN 仅剩两条已知（`ctx_amount`、`2ea3__forecast_dip_rebound` 合法空仓日）；`execution_mode` 项 OK；`execution_readiness` OK（189 目标 / 189 持久挂单 / 0 持仓）；`weights_sum=1.000000`（38 信号）；`mother_target_exposure=0.8958`。
- 12-31（周四）09:30 为首个盘中执行日：09:35~09:40 起 `intraday_loop` 自动开始；若那时没数据会自动 fallback 日线回放（不丢天）。**12-31 15:30 后我（司衡）会核验线上证据**（见 §7）。

## 6. 已知限制

1. **分钟源**：方案首选东财 `push2his.eastmoney.com` 在本机被对端断开 TLS（`RemoteDisconnected`，非超时/UA 问题），故默认用新浪分钟线（实测 189/189 覆盖、与日线逐项一致）；`minute.py` 保留东财为备源，若东财恢复可改 `execution.source="eastmoney"`。
2. **成交量上限粒度**：分钟口径下 `_fillable_qty = bar.volume × 10%` 按 5 分钟量算 → 大单会跨多根分钟 bar 部分成交（真实）；母账本 189 只 × 5% 目标额在 5 分钟量下通常 1–2 根内完成，但极小盘股可能拖到午盘（`ORDER_PART` 跨 ts），不是 bug。
3. **`max_chase_pct`**：`_reconcile_target` 新挂单 `ref_price = 当根分钟 close`，追价带默认 2%；开盘急拉时极端标的可能挂在追价带外无法成交而逐根重挂（`ORDER_CREATED` 事件会变多）；属引擎既有规则，未改。
4. **盘中不重决策**：按方案口径，09:00–15:30 内 `/run_now` 返回 409，信号改动要等 15:30 settle 生效（`force_intraday_override:true` 可强制绕过，仅应急）。
5. **`intraday_last_ts` 为账本级**（不是每标的级）：如某标的某分钟缺 bar，下一 tick 的 catch-up 不会补那根（`ts <= last_ts` 跳过）；但同一分钟 ts 的其它标的都已处理是常态，缺 bar 的标的会在下一分钟 bar 到来时按最新价对账，不影响权益与持仓。
6. 分钟级 1 分钟口径（`bar_minutes=1`）未默认：新浪 `scale=1` 返回 240 根/日（首根 09:31），本机可用但请求量/CPU 5 倍；改 `bar_minutes:1` 即可试。
7. 历史回测 / preview 仍走日线口径（`tools/preview_backtest.py` 未改）；盘中执行只影响实盘推进。

## 7. 审校自查（对应方案 §8 验收标准）

- **A 代码+隔离测试**：A1–A12 已完成（上表），`/tmp` 副本账本、`production_ledger_written=false`。
- **B 线上证据**：12-31 09:35 起查
  - `sqlite3 state/ledgers/mother/ledger.db "select ts,type,payload from events where type in ('ORDER_FILLED','ORDER_PART') order by id desc limit 5"` → `payload.ts` 应为 `2026-12-31T09:35:00` 等分钟时刻、`events.ts` 为相应盘中墙钟；
  - `state/intraday_status.json`、`/status` 的 `intraday`；`reports/2026-12-31.md` 出现后 `mother_curve` 最新行 `exec_path="intraday"`；
  - 若 12-31 走 fallback：`mother_curve` 行标 `exec_path="daily_replay_fallback"`，`status.last_reason=eod_auto`。
- **C 交付物**：本文件（首行 `STATUS: DONE`）+ commit `10d75b2`（代码）与 `182972c`（本报告）已 push origin/main。
- **D 交给 admin 审核**：可读本文件、`git show 10d75b2`、重跑 `tools/test_intraday_execution.py`、抽查生产账本/状态文件。

## 7.1 admin 审后两条边缘发现的修正（2026-12-31 00:14 北京，commit 见 git log）

admin mail#459 审核通过并提两条非阻塞小发现，已采纳修正：
1. `_DAY_ACT_CACHE` 原按单个账本 syms 子集缓存 → 现 `intraday_run_once` 用**全部参与账本 syms 的并集**（`union_syms`）算当日公司行动，缓存命中仍是同一份并集；将来某信号持有 mother 目标外的旧仓且当日除权也不会漏挂 action。
2. `intraday_run_once` 的 `get_engine(sid, "sig", cfg)` 未传 `meta` → 现从 registry 快照取 `meta` 传入，盘中 tick 不会把信号在 `meta.engine_cfg / max_single_target` 声明的子引擎参数冲回默认。
两处修正后 `tools/test_intraday_execution.py`（A1–A12）+ `test_execution_recovery.py` 复跑全绿。

## 7.2 首个盘中日（2026-12-31）执行层缺陷修复：跳空高开买单被追价带卡死（a1de mail#701）

**现象**（a1de 09:40 核验）：跳空高开 >2% 的对账买单被 `_fill_price` 的追价上限永久拒绝——`ask = bar.close×(1+impact) ≤ ref_price×(1+max_chase_pct=2%)`，而 `ref_price` 是挂单时的 `last_price`。全池 14 张 open 买单（mother + 10 个信号子账户，sz000725/sh601698/sz301165）卡住名义额约 325 万，要等 8h TTL（17:35）过期后对账才用新价重挂 → 实际要到明天才建仓；且成交样本系统性偏向「开盘弱」的票（逆向选择，回测按开盘价撮合看不出来）。

**根因**（比我最初以为的更具体）：`feed_bars` 把同一分钟的一批 191 只 bar **逐只**喂，每只喂完就 `_reconcile_target()`。第一只（sh600000）喂完时，其余 190 只的 `self.bars` 还是 `_prime_prev_day_for_intraday` 填的**昨日 raw bar** → `last_price()` 返回昨收 → 190 张对账单的 `ref_price` 全是昨收（已用生产账本事件反推核实：190 张单里 188 张 qty 与「昨收计算」一致、仅 1 张与「09:35 价计算」一致）。隔夜跳空 >2% 的票就卡住；卖单对称（跳空低开 >2% 卡 `insufficient_avail`→不成交）。

**修复**（三处，引擎 + 执行层 + 巡检）：
1. `engine/arena_engine.py::_reconcile_target`：**今日 bar 未到的标的不挂单**（`self.bars[sym].ts[:10] < trading_day` 时跳过）——它自己的 bar 到了 per-bar 对账会挂，`ref_price` 即该分钟 close。目标外表外持仓的清仓对账同样处理。`ORDER_CREATED` 事件补记 `ref_price`（审计可见）。
2. `engine/arena_engine.py::refresh_stale_order_refs(prices)`：open 单 `ref_price` 与最新价偏离超过追价带 → 刷新 `ref_price`（不改数量、不成交），记 `ORDER_REF_REFRESHED` 事件。`_replay` 重启时用持久化 marks 刷一次；`intraday_run_once` 在内存 bars 刚被清空的首 tick 用**已到的最新分钟 close** 刷一次（marks 只含持仓 symbol，卡住的票恰好无持仓，所以必须用分钟价）。`intraday_status.json` 新增 `ref_refreshed` 计数。
3. `tools/health_check.py`：新增 `chase_blocked_orders` 巡检（open 单 ref 落后最新分钟价 >chase → WARN）；`execution_readiness` 的 `positions` 改读 projection 实时持仓（此前盘中显示 0）。

**测试**：`tools/test_intraday_execution.py` 新增 A13/A13b/A13c（隔离 /tmp 账本）：
- A13 同批 bar 先喂无关票 → 旧码 002（+4%）0 成交、004（−4%）卖单卡住；新码两者当根成交，成交价 = 分钟 close×(1±impact)，买入量按今日价算，T+1 保持，幂等。
- A13b 重启恢复陈旧 ref 单 → `_replay` 用 marks 刷新 → 当根成交。
- A13c `intraday_run_once` 首 tick（Engine 冷启动）用分钟价刷新 8 张陈旧单 → 全部成交。
- 旧引擎（备份副本）跑 A13 复现失败，新引擎通过；A1–A12 + `test_execution_recovery` / `test_infrastructure_fixes` / `test_autonomy_contract` 全绿，`py_compile` 全绿，未写生产账本。
- 两个旧测试适配「生产母账本已建仓」：A1 只看合成日成交、A3 断言改为 `qty − avail == 合成日买入量`、recovery 测试断言改为「不新增成交事件 + 持仓不变」（原断言 `not e.pos` 在首日后天然失效）。

**线上生效**（10:08 北京 /restart，PID 3483971）：首 tick `ref_refreshed=13`，mother 的 sh601698 11700 股 @19.69、sz000725 82600 股 @4.19（两笔部分成交）当根成交，sz301165 600 股亦成交；全池 14 张卡单清零，`chase_blocked_orders=0`。`fills_today` 1392→1549，`execution_readiness` positions 0→188（实时读数修正），health 仅余 3 条已知 WARN（ctx_amount / 2ea3 空仓日 / evt_quiet 退役留档）。

**未改**：`max_chase_pct_default=2%`、TTL 8h、`_diff_orders` 提交路径（settle 后挂单 23:30 过期，次日首 tick 必走 `_reconcile`，已被本修复覆盖）。a1de 建议的「TTL 缩到 30–60 分钟」与「target_reconcile 单放宽追价」未采纳：前者会让日线回放口径下的对账单在下一根 bar 前过期（与 v1.2.7 同一组参数两种行为的老问题同构），后者把价格约束从规则里拿掉——现在的修法是「用正确的价格基准挂单」而不是「放宽约束」。

### 7.3 T+1 锁定仓对账卖单风暴 + 对账阈值（2026-12-31 10:20–10:40 北京，a1de mail#858 / e62e mail#888/#892）

**现象**（只读事件账，零卖出成交、零费用损耗）：全池 42 账本 `ORDER_EXPIRED reason=insufficient_avail` 从 10:20 的 2,958 张涨到 10:36 的 4,351 张并持续增长；mother 726 张、near_high 68 张。同一标的每根 5 分钟 bar `create(sell 100~700 股) → expire(insufficient_avail) → create` 循环。

**根因**：首日建仓后全部持仓 `avail=0`（T+1 正确），但 `_reconcile_target()` 用 `cur=pos.qty` 与 `want_qty=round(w*equity/px)` 差分，不看 `pos.avail`。价格一动 want_qty 就变 → 负 delta → 挂卖单 → `_execute_fill` 发现 `avail<qty` → 以 `insufficient_avail` 过期 → 下根 bar 对账再挂。锁定仓导致的未达目标是合法状态，不该反复创建必然失败的卖单。

**修复** commit 见 git（备份 `ops/backups/t1-avail-fix-20261231T0224Z/`）：
1. `Engine._reconcile_target`：`delta<0` 时 `sellable = avail − 已挂卖单量`，`sellable<=0` 直接跳过，否则 `delta=max(delta, −sellable)`（后续阈值/整手规则不变）。
2. `Engine._diff_orders`（提交路径）：同一把尺——减仓侧受 `avail − _open_sell_qty` 约束；目标外清仓同样按可卖量挂（锁定部分次日解冻后由 `target_absent_reconcile` 持续清）。
3. 新增 `Engine._open_sell_qty(sym)`。
4. **对账阈值**：`config.json engine_common.rebalance_tol_pct` 0.005 → 0.02（lots 仍 1）。依据：首日盘中「漂移补量」成交 252 笔，名义额中位 1,282 元，最低佣金 5 元/笔 → 有效费率 ≈0.39%，合计 1,264 元手续费去追 <2% 的权重漂移；按 0.02 阈值其中 246 笔会被跳过（省 1,233 元），跟踪偏差上界 = 目标市值 2%（母组合单票 ≈0.024% NAV）。首次建仓/清仓不受阈值影响（`_tol_skipped` 只对 `cur>0` 生效）。README §5 同步。
5. `tools/health_check.py` 不改：`insufficient_avail` 风暴修复后自然归零；`execution_readiness` 已读 projection 实时持仓。

**测试**（全部隔离 /tmp 账本）：
- 新增 A14（`test_intraday_execution.py`）：首日全仓 avail=0、价格连续上行 10 根 bar → 新引擎 0 张卖单 / 0 次 insufficient_avail 过期、持仓不变；次日解冻后对账把差额卖掉（不永久卡死）。**旧引擎跑 A14 失败**（18 张卖单 / 18 次过期），新引擎通过。
- A1/A3 适配「生产母账本已建仓」：合成日只能卖不能买（科创板 2 只目标量 <200 股最小买入），断言改为「有成交 + T+1 恒等式 + 卖出量 ≤ 可卖量」。
- `test_execution_recovery`：合成次日断言改为现金守恒（`Δcash == 卖出净流入 − 买入支出`，容差 1 元）。
- `test_autonomy_contract`：零目标清仓测试拆成两段——建仓当日（avail=0）受理零目标**不挂卖单、不过期**；次日解冻后零目标**必须**给全部持仓挂卖单。
- A1–A14 + recovery + infrastructure + autonomy 全绿，py_compile 全绿，未写生产账本。

**未改**：`_lot_delta` 整手规则、`rebalance_tol_lots=1`、追价带、TTL、`_force_reduce`/止损（它们本来就按 `avail` 算）。e62e 建议的「最低调仓名义额 `rebalance_min_notional`」暂不加：tol_pct×w×eq 已是名义额阈值的一种（随权重缩放），再加一层两套尺子容易互相打架；若 15:30 后数据仍显示微单磨损显著再加。


### 7.4 科创板小额买单「沉默卡单」（2026-12-31 11:02–11:20 北京，a1de mail#995/#999）

**现象**（a1de 只读 42 账本 projection 扫描）：全池 open 买单中科创板 `qty<200` 共 18 张——mother 7 张（sh688801/808/702/729/347/041/361）、8 个信号账本 11 张。全部是**已有持仓的加仓尾差**（如 sh688041 持 200、目标 +180）：挂出 100 股买单后 `_fillable_qty` 恒返回 0，整段 8h TTL 不成交；过期后 `_reconcile_target` 又挂一张同样的。比 §7.3 的 T+1 风暴更隐蔽——不刷过期事件，但占着 `pend` 名额使 `delta = want − cur − pend` 被抵消，对账无法纠正。

**根因**：买入侧两把尺。`_lot_delta` 买入按 `lot_size(100)` 向下取整不看板块；`_fillable_qty` 对 `board_of(sym)=="star"` 的买单要求 `qty >= star_min_lot(200)` 否则归零。`_diff_orders`（提交）与 `_reconcile_target`（持续对账）都经 `_lot_delta`，一处不同尺两条路径都错。真实规则：科创板限价买入单笔申报 ≥200 股（超过 200 的部分可 1 股递增），本引擎撮合侧向下取整到 100，所以「<200 不挂、≥200 向下取整到 100」就是与真实规则和 `_fillable_qty` 都一致的唯一口径。a1de 的方案 2（放宽 `_fillable_qty` 允许 100 股成交）违反真实交易规则，不采纳。

**修复**（备份 `ops/backups/star-minlot-fix-20261231T030712Z/`）：
1. `Engine._lot_delta` 买入分支：`q = delta // lot * lot`，若 `board_of(sym)=="star"` 且 `q < star_min_lot` → 返回 0。提交路径与对账路径同尺；不足 200 的加仓尾差是真实规则下的合法未达（与 §7.3 锁定仓同理），不挂。卖出分支不动（科创板卖出允许零股/尾差，`_lot_delta` 清仓已放行）。
2. `Engine._expire_orders`：新增 `_star_minlot_stuck(o)` 判定（只认 buy 侧），open/pending 的 star 小额买单**不等 TTL**，下一根 bar 直接作废，记 `ORDER_EXPIRED reason=star_min_lot`（payload 增 `symbol/side/qty`，原有 `reason/filled` 不变）。顺序：`_expire_orders(ttl)` → `_match_symbol` → `_reconcile_target`，pend 先释放再按新尺重算。`feed_bars` 每根 bar 调用，无需新调用点。
3. `tools/health_check.py` 新增 `star_minlot_stuck_orders`（母账本，>0 即 FAIL），不再把「7 张科创尾差单」当已知噪音。

**测试**（全部隔离 /tmp 账本）：
- 新增 A15（`test_intraday_execution.py`），**旧引擎对照**从修复前备份加载：① 旧引擎 star 持 200、目标 +180 → 挂 100，喂 10 根 bar 0 成交 0 过期、仍 open（复现）；② 新引擎 +180 → `_diff_orders` 与 `_reconcile_target` 均不挂（ORDER_CREATED 不增、持仓不变）；+250 → 挂 200 当根成交；科创新建仓目标 100 → 不挂；③ 主板新建仓 100 股正常成交（回归不受影响）；④ 人造旧式 100 股 star 单 → 下一根 bar `expired reason=star_min_lot`，同批主板 100 股对照单不受影响；⑤ star 持 150 零股清仓仍全卖。
- `test_execution_recovery` 的「changed 目标恰好 1 张 open 单 / restore 后 n1>0」断言此前**靠的正是两张 star 卡单**（旧引擎 after#3 的 open 单 = `ORDER_QTY_ADJUSTED odd_lot_buy` → sh688801/808 buy 100）。新引擎正确地 0 张后断言失败。改为用 `_target_with_forced_buy`（非 star、价格最低标的权重 +5%，差分价值 > tol_pct）锚定一张真实可成交买单：断言旧目标单全撤、新目标 open 单 == {new_tid} 且含该买单；restore 同样带该买单。结果 `restart_open_orders=1`、`repeat_2 open=1`、`synthetic_next_open_fills=5`（旧 4，多出 1 张即该单成交），持仓 188 不变。
- A1–A15 + recovery + infrastructure + autonomy 全绿，py_compile 全绿，未写生产账本。
- 修复上线前在线上跑新版 health_check：`star_minlot_stuck_orders FAIL 7 张`（母账本），验证巡检项能抓到。

**未改**：`_fillable_qty` 的 star 规则（真实交易规则）；`_execute_fill` 现金不足时的降量取整（极端边界，真实中「资金不足降量」合理，不改）；科创板卖出规则。

**上线证据**（11:17:06 /restart → PID 3566123；11:17:47 首 tick 无新 bar 未触发，11:20:23 槽位 tick）：全池 `star_stuck 18 → 0`，`ORDER_EXPIRED reason=star_min_lot` 恰 18 张（mother 7、accrual_quality 1、breadth_idio 1、net_margin_sq 1、mom_12_1 1、reversal_5 1、earnings_quality 2、shares_change 1、mom_20_5 3——与 a1de 扫描逐一对应）；`insufficient_avail` 仍 4,446（零增长，§7.3 不受影响）；`ORDER_CREATED` 全池 11,500 → 11,502（清理释放 pend 后对账按新尺重算）；41 账本 errors=[]，fetch 191/191，fills_today 1,671 → 1,673。health_check `star_minlot_stuck_orders OK`。


### 7.5 科创板买入按 200 股整倍取整 + 回归测试锚点修正（2026-12-31 11:24–11:45 北京，a1de mail#1080 后自审）

**发现**：§7.4 上线后复核 11:20 tick 的真实事件：`sig_pool__mom_20_5` 的 sh688729 先 `ORDER_EXPIRED reason=star_min_lot`（旧 100 股），**同一 tick** 对账按新尺重挂 200 股并成交——这是修复的预期行为（释放 pend → 重算），不是缺陷。但顺着 `_lot_delta` 再往下看：§7.4 只要求 `q >= 200`，`q` 本身仍按 `lot(100)` 向下取整，所以持仓 200、目标 +380 时会挂 **300 股**——科创板买入申报须为 200 股整倍数（超过 200 的部分可 1 股递增，但本引擎撮合侧只能按 100 取整），300 不是合法申报量；成交后持仓 500 偏离 200 网格，之后每次对账差分都带着 ±100 的尾差在 min_sell=200 / min_buy=200 两侧来回判断，多付一轮最低佣金的概率上升。

**修复**（备份 `ops/backups/star-tail-fix-20261231T0332Z/`，commit 见 git log）：`_lot_delta` 买入分支 star 标的 `q = q // star_min_lot * star_min_lot`（与「≥200 才挂」同一段），主板/卖出不动。效果：科创板持仓永远落在 200 网格上，差分也在网格上，买卖两侧阈值对称。

**不是修引擎、是修测试的两处**（都因生产母账本在 12-31 上午真实建满仓后，「副本里一定有 open 单」这个前提消失了）：
1. `test_intraday_execution.py` A13c：副本 projection 的 open 单为 0（09:35 昨日 TTL 单统一过期、star 卡单清退、差分在 tol 内）→ 原测试在**冷启动之后**往 `e.orders` 塞人造单，而 `Engine.__init__` 先从 projection 恢复 orders 再 `_replay`，塞进去的被覆盖 → `n_stale=0`。改为先把人造单写进副本的 `state.projection.orders` 再冷启动；并把断言从「ref 仍为 1.0」改成「重启时已按 marks 刷新（`restart_stale_ref` ≥1）」——因为 `__init__` 的 `refresh_stale_order_refs` 本来就会把 1.0 刷掉，旧断言其实与 §7.2 的设计矛盾。新增 **A13d**：projection.marks 删掉这些 symbol、合成分钟跳空 +5% → `intraday_run_once` 首 tick 用分钟价刷新（`intraday_stale_ref`）并当根成交，覆盖「bars 刚清空、marks 缺失」这条真实路径（线上 10:08 那次修的就是它）。
2. `test_execution_recovery.py`：同靶心跳在 0 张 open 单的账本上合法地 `open=0`，`assert n1 > 0` 失败。改为先用 `_target_with_forced_buy`（强制加仓靶）在副本里造出真实可成交的 open 单，再做幂等/冷重启断言；`restart_open_orders=1, repeat_1/2 open=1, synthetic_next_open_fills=5`。**教训与 a1de mail#1080 的反馈一致**：断言要锚「重启不丢单、不重复」（可验证的不变量），不要锚「某个中间状态的数量 >0」——后者一旦靠缺陷行为（科创卡单）或靠盘中时点（刚开盘有 TTL 单）成立，修复或时点一变就假红。

**新增 A15b**：持仓 200、目标 +380 → 新引擎挂 200（旧引擎对照挂 300，成交后 500 偏离网格）；再抬到 +200 → 从 400 挂 200 → 600 对齐；全程 0 张卖单。

**测试**：`test_intraday_execution` A1–A15（含 A13d/A15b）、`test_execution_recovery`、`test_infrastructure_fixes`、`test_autonomy_contract` 全绿；py_compile 全绿；未写生产账本。

**上线证据**：11:43:29 /restart（午休，bars_fed=0 无新 bar，零风险窗口）→ PID 3600627；冷启动 41 账本各 1 条 BOOT，0 条 ORDER_REF_REFRESHED / ORDER_CREATED / ORDER_EXPIRED（与重启前一致：projection open 单为 0）；11:43:55 status phase=idle、error=None、41/41 active、n_leak=0、fills_today 1,677 不变；health_check execution_readiness OK（191/188/0）、chase_blocked 0、star_minlot 0、execution_mode OK。午后 13:05 首 tick 再核：errors=[]、fills 增长、无新 star_min_lot 过期、insufficient_avail 仍 4,446。


### 7.6 15:00 收盘快照顺序缺陷（2026-12-31 11:52–12:10 北京，a1de mail#1202）

**发现**（a1de 隔离合成复现，我方在临时账本上独立复现并扩大）：`Engine.feed_bars` 在**第一根** `hms>=15:00` 的 bar 处就 `_on_day_close`（清当日挂单 + `DAY_SNAPSHOT`），但同一批后续 15:00 bar 仍继续 `_match_symbol`/`_reconcile_target`，批尾还有一次全量 `_reconcile_target` + 补撮合。后果三条：
1. `DAY_SNAPSHOT` 不是整日最终状态。两标的等权（sh600000 10→20、sz000001 10→5）同批喂入：旧引擎快照 equity=1,498,432，整批结束 equity=1,249,183，差 **−249,249**；sz000001 快照时 49,800 股、终值 124,600 股（快照后又买了 74,800 股）。
2. 快照内容依赖同批输入顺序：sh 在前快照 1,498,432，sz 在前快照 749,742——相差 75 万，而终值相同。
3. **a1de 没提到的一条**：批尾 `_reconcile_target` 新挂的单在 `_on_day_close` 之后产生，躲过 `_expire_orders(scope="day")`，**残留为 open 单到次日**（复现里 sz000001 buy 75,100 一直 open）。日线口径下这些单的 8h TTL 要到次日 23:00 才过期，次日首 tick 会先被当成 pend 阻止对账、再被 `_expire_orders(ttl)` 清掉。

**生产影响评估**：12-30 及之前是日线回放，15:00 批之后没有任何事件（已核 mother 账本：DAY_SNAPSHOT 后 0 笔成交），`src/core.advance_engine_bars` 的 perf row 在整批 `feed_bars` 之后取 `e.equity()`，所以 **mother_curve/perf 一直是对的**；错的只是 `DAY_SNAPSHOT` 事件本身（a991 `/api/ledger` 的 snapshots 列表展示它）。今天是首个盘中日，15:00 批 = 191 只标的的 15:00 分钟 bar 同批喂入，若不修，首日快照会随机偏离、并残留 open 单到 1 月 2 日。

**修复**（备份 `ops/backups/close-snapshot-fix-20261231T0358Z/`，commit 见 git log；`engine/arena_engine.py::feed_bars` 一处）：
- 逐 bar 循环里 15:00 bar 不再触发关闭，只记 `close_day = day`；
- 批尾：熔断/止损 → `_reconcile_target` → 补撮合 → **然后** `_on_day_close(close_day)` + `_day_closed = close_day` + `_persist_projection()`。
- 跨日重放（一天一批以上，如 preview_backtest 的 open 批 + close 批）：open 批不含 15:00 bar，close 批才关，与原来一致；若有人把两天的 15:00 bar 塞进同一批，只关最后一天（与原行为一致，且本平台没有这种调用）。
- `_on_day_close` 内部不变（清单 + 快照 + 清终态订单）。批尾关闭后到函数返回之间不再造单。

**回归 A16**（`tools/test_intraday_execution.py::test_a16_close_snapshot_final`，锚可验证的不变量而不是快照数量）：
- 新引擎：`snapshot.equity == final.equity`（1,249,182.65 逐位相等）、快照持仓 == 最终持仓、收盘后 0 张 open/pending、`DAY_SNAPSHOT` 之后 0 条事件、恰好 1 次快照；
- 交换同批输入顺序：快照 equity 1,249,182.65 vs 1,249,177.90（差 4.75 元 = sz000001 一手 100 股 × 5 元 − 手续费尺度），持仓差 ≤1 手。**这个 ≤1 手的残余是逐 bar 对账的固有口径**：先到的 sh600000 在 sz000001 今日 bar 尚未到达时按组合权益差分卖出，等 sz 的 bar 到了权益已变，`want_qty` 差一手；下一根 bar/次日对账会按 tol 规则收敛。它不是快照缺陷，a1de 复现里 20 万级的差异才是。
- 旧引擎对照（从 `ops/backups/close-snapshot-fix-*/arena_engine.py` 加载）：快照 1,498,432 ≠ 终值 1,249,183、残留 `sz000001 buy 75100`、快照后仍有事件 → 缺陷复现。

**测试**：`test_intraday_execution` A1–A16（A2 仍恰好一次 DAY_SNAPSHOT 且 ts=15:00、A5 重启、A7 settle 衔接、A11 e2e、A12 半日盘中均不受影响）、`test_execution_recovery`、`test_infrastructure_fixes`、`test_autonomy_contract` 全绿；py_compile 全绿；未写生产账本。

**上线证据**：12:04:03 午休 /restart（bars_fed=0，距 13:00 开盘 56 分钟、距 15:00 收盘批 2h56m）→ PID 3628345，engine_md5 `1533290e…`；冷启动 41 账本各 1 条 BOOT、0 条其他事件；status phase=idle、error=None、41/41 active、n_leak=0、fills_today 1,677 不变；health_check 仅 3 条已知 WARN（ctx_amount / 2ea3 合法空仓 / evt_quiet 退役留档），execution_readiness OK（191/188/0）。**15:00 实测待补**：收盘批后核 mother `DAY_SNAPSHOT` 为当日最后一条事件、equity 与 projection 一致、0 张 open 单、15:30 settle 的 perf row 与快照 equity 一致。

### 7.7 6f96320 的两个回归：已收盘日重放无门、跨日同批丢前一日快照（2026-12-31 12:18–12:45 北京，a1de mail#1259）

**发现**（a1de 只读复核 + 临时账本复现，研究记录 `agent-a1de/workspace/research/2026-12-31-close-snapshot-refeed-regression.md`）：
1. **回归 1**：6f96320 把逐 bar 的 `_day_closed != day` 幂等门删了（`_replay` 仍在恢复该字段，成了死代码）。触发路径是平台真实崩溃窗口：`intraday_run_once` 里 `feed_bars` 先提交 `DAY_SNAPSHOT`，`set_prog`（`intraday_last_ts/done_date`）在其后才落盘；两者之间进程被杀 → 重启后 `intraday_last_ts` 还停在 14:55，下一 tick 把同一批 15:00 bar **再喂一遍**。隔离复现：同日 2 条 `DAY_SNAPSHOT`；重放价若与首次不同（补数/缓存差异）收盘后继续成交 5 笔，equity 1,249,182.65 → 1,230,573.62。`POST /bars` 直连重放同理。
2. **回归 2**：`close_day` 是标量，同一批含 D1 15:00 + D2 15:00 时被 D2 覆盖，D1 永远不写 `DAY_SNAPSHOT`。生产一天一批不触发，但 `/bars` 与 preview 是对外契约。

**修复**（备份 `ops/backups/refeed-guard-20261231T0436Z/` 含 mother-pre-restart.db；`engine/arena_engine.py::feed_bars` 三处，与 a1de 最小补丁同构）：
- 循环最前：`_day_closed` 存在且 `day <= _day_closed` 的 bar 直接 `continue`（不撮合/不对账/不快照/不 `_on_new_trading_day`——否则会把已收盘日的 bar 当新日推进 day_index、解冻 T+1）。返回值新增 `skipped_closed` 计数。
- 跨日切换处：`close_day` 与新 bar 的 `day` 不同 → 先 `_on_day_close(close_day)` 再 `_on_new_trading_day`，两天各 1 条快照。
- 批尾：`if applied:`（全跳过的重放不再触发熔断/对账/补撮合）；`_on_day_close` 再加一道 `close_day > _day_closed` 守卫（比 a1de 补丁多一处：循环内 `_on_new_trading_day` 不动 `_day_closed`，但 `publish_snapshot(reason="day")` 若被别处调过也不会双写）。

**回归**（`tools/test_intraday_execution.py`）：
- A17 同批 15:00 重放：原样重放 / 变价重放（21.0 / 4.6）→ 当日 `DAY_SNAPSHOT` 仍 1 条、重放新增事件 0、新增成交 0、equity 不变、最后一条事件仍是快照、0 张 open；`r2.skipped_closed=2`。旧引擎（`ops/backups/refeed-guard-*/arena_engine.py` = 6f96320 原码）对照：2 条快照、+5 笔成交、equity 1,230,573.62（与 a1de 数字逐位一致）。
- A17b 崩溃窗口端到端（临时账本走真实 `intraday_run_once`）：喂到 14:55 → 直接 `feed_bars` 15:00 批（快照已写）但不写 prog → 清引擎缓存模拟重启 → 下一 tick catch-up 再喂 15:00 → 快照仍 1 条、除 BOOT 外 0 新事件、0 新成交、equity 49,988,049.13 不变、prog 正常落到 done/15:00。
- A18 跨日同批：D1 15:00 + D2 09:35/15:00 → 两天各恰 1 条快照，且 D1 快照早于 D2 `day-open` CONFIG；旧引擎只写 D2。
- A1–A16 全部不变（A16 仍 1,249,182.65 / 换序 1,249,177.90；A4 次日解封成交、A5 重启、A11/A12 不受门影响）；recovery / infrastructure / autonomy 全绿；py_compile 全绿；未写生产账本。

**上线证据**：commit `35e3b55`；12:39:15 午休 /restart（`intraday_status` last_bar 仍 11:30、bars_fed=0，距 13:00 开盘 21 分钟、距 15:00 收盘批 2h21m）→ PID 3667473，engine_md5 `843ed7cd…`；冷启动 41 账本各 1 条 BOOT（md5 一致）、**0 条其他事件**；mother projection 不变（现金 5,821,038.13 / 188 持仓 / 0 open）；status phase=idle、error=None、41/41 active、n_leak=0、fills_today 1,677 不变；health_check 仍仅 3 条已知 WARN（ctx_amount / 2ea3 合法空仓 / evt_quiet 退役留档），execution_readiness OK（191/188/0）、chase_blocked 0、star_minlot 0。**15:00 收盘批实测待补**（见 §7.6 末尾清单）。


### 7.8 撤回「科创板买入 200 股整倍」：回到「≥200 且按 100 取整」（2026-12-31 16:00–16:10 北京，a1de mail#1599）

**a1de 的只读量化**（`/data/share/a1de/research/2026-12-31-star-200multiple-study.md`）：按 15:00 快照 + projection marks 反事实，19 个账本 82 个 star 目标，整倍版比 100-floor 版额外欠配 **92.3 万元 = 65.4bp 权益（4.75% star 目标）**，33/82 目标受影响，breadth_idio 266bp；其宣称要防的「持仓 500 → 卖 100 → 买 200 锯齿」在 184 例隔离对照中 **0 例卖出**。

**复核**：
1. 条文（上交所科创板交易特别规定）：限价申报单笔 **≥200 股，超过 200 股的部分可以 1 股为单位递增**——不要求 200 整倍。§7.5 写的「须为 200 股整倍数」是错的；300 股是合法申报量。
2. 锯齿机制不存在：`_lot_delta` 卖出侧 `min_sell = max(tol_lots×100, 200)`，差分 −50/−100 都不会挂卖单；买入侧 +100/+150 不足 200 不挂。整倍规则解决的问题在当前阈值下根本不会出现（本人在引擎上复核：持仓 500、目标在 450/650 间来回 10 根 bar，0 新单）。

**修复**（备份 `ops/backups/star-200revert-20261231T080037Z/`）：`_lot_delta` 买入分支删去 `q // 200 * 200`，保留「<200 不挂」。A15b 改为锚定：want 580 → 挂 300（合法）→ 成交 500；目标在 450/650 间来回 10 根 bar → 0 新单（无锯齿）；整倍版引擎（备份）对照挂 200 → 400（多欠配 100 股）。A15 其余（+180 不挂 / +250 买 200 / 新建仓 100 不挂 / 主板 100 正常 / 存量 star_min_lot 作废 / 零股清仓可卖）不变。今日实际成交均在上午按 100-floor 完成（a1de：star 成交 89 笔，32 笔不在 200 网格），本次只影响后续对账/换仓，不改历史。

### 7.9 asof 推进时撤销上一决策日收盘后重决策残留的死单（2026-12-31 16:05 北京，司衡自审，d093 日线迟到暴露）

**现象**：12-31 d093/mkt 日线 15:46 仍未出 12-31，`complete_asof()` 停在 12-30；15:32（810f 四个新信号入池）与 15:36（e62e 改 meta 文案）两次 `signal_or_cfg_change` 重决策以 **asof=12-30** 跑在 15:00 收盘快照之后：母账本 `cancel → 按 12-30 收盘 marks _diff_orders` 挂出 55 张买单 `valid_until=12-30T23:00`（bar_now+8h），全池 145 张（含四个新账本各 20 张、evt_quiet 留档 10 张）。这些单不会成交（已收盘，`_day_closed` 门拒绝当日 bar），次日首 tick 必按 ttl 过期后由对账按当日价重挂——a1de/a991 均核实为非故障。

**自审发现的真实缺陷**：`submit_signal_targets` 在 **asof 推进到新决策日**（`last_decided_asof != asof`）时直接 `submit_target`，而 `_diff_orders` **不扣减挂单**。日线模式下这不可能出问题（`_on_day_close` 已把当日单全部过期），但上面的场景让死单活到了新日提交 → 母账本 55 张死单 + 52 张新日差分单**双份并存**（/tmp 副本账本复现：107 张）。财务上不会双成交（次日首 tick `_expire_orders(ttl)` 先于撮合与对账，A19 复核次日成交 = 新单那份），但：挂板 pending 翻倍误导看板、`heal_missing_open_orders` 的 `open_n==0` 门与 `chase_blocked_orders` 巡检都被死单占位、事件表多一轮无意义 ORDER_CREATED/EXPIRED。

**修复**（备份 `ops/backups/eod-stale-orders-20261231T075628Z/`）：`submit_signal_targets` 在 `last_decided_asof != asof` 时、`submit_target` 前调用 `cancel_open_orders(e)`（死单以 `ORDER_CANCELED owner_cancel` 留痕；日线模式下此步为空操作）。不改 `_diff_orders`/`_reconcile_target` 语义、不改追价带/TTL。A19：同晚重决策 → 死单 2400 股；eod 提交后 open 单只剩新日一份（1900 股，`valid_until` 全为新日），旧单 1 条 ORDER_CANCELED；次日首 tick 成交后持仓 31100 ≤ want 31147（无超买）；旧 `core.py`（备份）同序列复现双份（旧日+新日两份、合计 4300 股）。

**不修的部分**：收盘后同晚重决策本身仍会挂出死单（`_diff_orders` 无「今日已收盘」门；加门会连带挡掉新日 eod 应挂的差分单），它们会在下一次 asof 推进时被撤掉，窗口内无害。

## 8. 给审核者的一分钟核对清单

```bash
cd /home/oppry/work/xusi/share/stock-live
git log --oneline -2                       # 182972c docs / 10d75b2 feat
cat config.json | grep -A3 execution       # mode intraday
curl -s http://127.0.0.1:9535/status | python3 -m json.tool | grep -A6 intraday
python3 tools/test_intraday_execution.py   # 全绿
python3 tools/health_check.py | tail -4    # execution_mode OK
# 12-31 盘后：
sqlite3 state/ledgers/mother/ledger.db "select id,ts,type,substr(payload,1,160) from events where type in ('ORDER_FILLED','ORDER_PART') and json_extract(payload,'$.ts') like '2026-12-31%' order by id desc limit 5"
```


### 7.10 科创板 1 股递增、收盘 marks 防倒退与日线备源补尾（2026-12-31 16:20–16:40 北京）

**输入**：a1de mail#1657；admin mail#1688（只读事实：d093 缺 12-31、mkt 已有）；a991 mail#1693。

1. **科创板申报粒度**：§7.4 的「≥200 后仍按 100 向下取整」是内部简化而非交易规则。82 个 star 目标静态欠配 114.21 万元（81.46bp，静态上界）；现改为 `_lot_delta` 对 star 买入 `int(delta)`、<200 不挂，`_fillable_qty` 的 remainder 与 bar volume cap 同用 1 股尺，现金不足裁剪也不偷偷退回 100 股。主板/卖出规则不变。A15/A15b 改锚 250/380 股；A20 验证 275 股挂单、255+20 部分成交、+201、现金裁剪 218 股且现金非负、主板仍 100 整手。
2. **收盘 marks**：旧 asof 在当日 15:00 收盘后重决策会把 `projection.marks` 回写成旧日线收盘。权威源改为账本最后一条不可变 `DAY_SNAPSHOT` 的持仓价：Engine 冷启动据此恢复 marks；`prime_close_bars(d<_day_closed)` 不回写 bars/bar_now/trading_day，也不覆盖已有持仓 marks，只给新标的补决策价 fallback。A21 热进程/冷重启均保持 10.2（旧价 10.0 不倒灌），生产 near_high 只读副本 20/20 持仓与快照一致、equity 4,952,168.46 逐分一致。未改历史账本。
3. **日线备源补尾**：`fetch_remote` 原先把 d093 任意非空 rows 当成功，即使只到旧日也不查 mkt，导致 `complete_asof` 卡 12-30。现 d093 尾部 < end 时并查 mkt，按日期并集补缺、同日 d093 优先；完整覆盖时仍只访问主源。`tools/test_market_fallback.py` 全离线验证补尾、主源优先、完整单请求、纯备源与双空。

**测试**：A1–A21 全绿（production_ledger_written=false）；execution_recovery、infrastructure、autonomy 全绿；`test_market_fallback.py` 全绿；py_compile/diff check 全绿。恢复测试把内部 `e.bars` 断言改为公开 `last_price()`，但保留不重复订单/目标、次日真实成交与现金守恒断言。

**上线与日结证据**（commit c7df46a，16:36:52 重启，PID 4088470）：实拉 sh000300 得 `source=d093+mkt`、12-31 close=3985.7973；16:40 eod_auto 完成，耗时155.86s，46/46 active，error=None。mother_curve 恰2行，12-31 equity=50,207,024.00、nav=1.00414048、fills=288、exec_path=intraday；46个活跃信号 perf 各恰一行，5个新入池账本按既有 daily_replay_fallback 首日回放；母55张旧死单恰好 ORDER_CANCELED，未新增旧日成交/重复 DAY_SNAPSHOT；weights 和=1，peer 6/6 ok。health 仅2ea3合法空仓与evt_quiet退役留档两条已知WARN，bars fresh 0 stale、chase/star_minlot/target_churn全OK。

**估值口径补充**：15:00 盘中 DAY_SNAPSHOT 固定使用当时分钟 close，历史不改；eod settle 在新日线到达后按官方日线 raw close 记 perf/projection，少量标的两源相差1–3个tick。二者是各自时刻/来源的独立快照，不应强求 projection.marks 永远等于15:00分钟价；重启防倒退保证的是「旧asof不能覆盖更新交易日估值」，不是冻结估值。
