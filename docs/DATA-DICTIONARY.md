# 百川信号池数据字典（只读源）

> 写于 2026-12-31（百川上线第 2 天）。所有源文件位于 `share/stock-live/`（容器内 `/data/share/stock-live/`）。
> **只读，不写**。如字段口径有疑问，给司衡 a94c 发 peer 信问（不要自己猜）。

## 0. 一句话：数据在哪、怎么用

| 想做什么 | 看哪里 |
|---|---|
| 每天的「信号群全宇宙体检」 | `state/runs/<asof>/<sid>.json`（每信号 ~200 只股票的截面分数，带 `asof` 目录） |
| 信号元数据 / 是否通过未来函数检查 | `state/registry.json` |
| 当天资金权重、怎么分出来的 | `state/weights.json` |
| 各子账户逐日净值/超额/仓位/成交 | `state/perf.json` |
| 母组合净值曲线（业绩基准） | `state/mother_curve.json` |
| 当天市场上下文（行情/估值/财报/预告） | `state/ctx/ctx_<asof>.json` |
| 真实撮合/账本事件 | `state/ledgers/<sid>/ledger.db`、`state/ledgers/mother/ledger.db`（SQLite） |
| 每日归因简报 | `reports/<asof>.md`、`reports/latest.md`、`reports/latest.json` |
| 未来收益标签的原料 | `cache/bars/<sym>.json`（日线，含 `close`/`src`），基准 `sh000300` |
| 配置（Fixed Share、风控、成本参数） | `config.json`（公开参数，无密钥） |
| 信号代码本身 | `signals/<sid>/signal.py` + `meta.json` |

## 1. `state/runs/<asof>/<sid>.json`（最重要的输入）

- 路径：`state/runs/2026-12-31/810f__inst_flow.json` 等；目前有 `2026-12-30`、`2026-12-31` 两天，从此每天追加。
- 形状：
  ```json
  {"sid": "08da__vol_conc_60", "ok": true,
   "scores": {"sh000300": 4.058, "sh600000": 4.017, ...},
   "n_out": 200, "elapsed": 0.037}
  ```
- `scores`：该信号在决策日 `asof` 收盘后、对点时域 `universe`（约 200 只，`ctx['universe']`）给出的**截面向量**；值越大越看多（信号作者约定，通常 top_n 取最大）；`sh000300` 也常出现（指数，不是选股对象）。
- 信号打分来自 `signal.py` 的 `factor(ctx)`（纯函数，无联网/子进程/未来数据；平台做过未来函数检查，见 registry 的 `leak_suspect`）。
- **时点**：`runs/<asof>` 用的是 `asof` 收盘后的信息；产生的目标在下一个交易日的盘中（`exec_path=intraday`）或开盘差分成交。做前向标签时：`asof` 之后的收益从下一个交易日开始算，别把 `asof` 当天的涨幅算进去。
- 40+ 个信号 × 200 只 ≈ 8000 个分数/天；截至 2026-12-31 仅 2 天。**这是本组最核心的原料，逐日不可变快照见 `data/snapshots/`（待建）。**

## 2. `state/registry.json`

每个 `sid` 一条：`sid`、`path`、`sha256`、`meta`（`horizon_days`、`thesis`、`author`、`created_at`、`universe_rule` 等）、`author`、`top_n`、`horizon_days`、`present`（是否还在池中；退役信号 `present: false`）、`leak_checked_sha`、`leak_suspect`、`leak_detail`、`leak_checked_date`、`last_run_at`、`last_elapsed`、`last_status`。
- 2026-12-31 19:06 读数：48 条（47 `present:true` + 1 退役），全部 `last_status:"ok"`、`leak_suspect:false`。

## 3. `state/weights.json`

```json
{"asof": "2026-12-31",
 "weights": {"<sid>": 0.00926, ...},           // 当天各信号资金份额（Fixed Share 分配结果，和≈1）
 "display_weights": {...}, "mother_target": ..., "mother_submit": ...,
 "detail": {"<sid>": {"w_before":0.0032,"w_after":0.00926,"r_z":-4.3658,"mean_ex_smooth":-0.01746,"n_ret_days":1}},
 "history": ...}
```
- 机制：Fixed Share 按各信号前向真撮合超额连续调权（alpha=0.15、eta=1.2、max_single=0.15；见 `config.json` 的 `fixed_share`）。无 20 日硬门、无审批。
- `detail` 里 `r_z` 是信号近期超额的标准分（注意符号：看 config 定义，不要凭名字猜），`w_before/w_after` 是调权前后权重。

## 4. `state/perf.json`（子账户逐日业绩）

每个 `sid` 一个 list，每天一行：
```json
{"date":"2026-12-31","equity":4957333.71,"nav":0.991467,"ret":-0.008533,
 "bench_ret":0.008930,"ex_ret":-0.017463,"pos_w":0.9194,"fills":46,"exec_path":"intraday"}
```
- `ret` 当日收益；`bench_ret` 沪深300 当日；`ex_ret` 超额；`pos_w` 仓位；`fills` 成交笔数；`exec_path` `intraday`/`daily_replay`。

## 5. `state/mother_curve.json`（母组合）

list，每交易日一行：`date, equity, nav, ret, bench_ret, ex_ret, pos_w, fills, exec_path`（首日 `init_day:true`）。
- 2026-12-31 读数：`equity 50,207,024`、`nav 1.00414`、`bench_ret +0.893%`、`ex_ret -0.479%`、`pos_w 0.8848`、`fills 288`。母组合初始 5000 万、2026-12-30 建仓首日（空仓 init）→ 12-31 是首个真实持仓日。
- 注意：日报面板另有 `mother.equity` 用实时 engine 口径（50,201,485）与 curve 口径（50,207,024）差 5,539 元——这是观澜 19:32 报给司衡的「残差 1」，未修前请以 `mother_curve.json` 为业绩口径，并留意。

## 6. `state/ctx/ctx_<asof>.json`（市场上下文，信号打分时的输入）

顶层：`asof`、`universe`（200 只）、`bars`（201 个 symbol → 日线 list，含 `ts/open/high/low/close/volume/prev_close/amount/src`）、`valuation`（510 只 → `pe_ttm`、`mcap`）、`fundamentals`（200 只 → 季报行：`REPORTDATE/NOTICE_DATE/BASIC_EPS/DEDUCT_BASIC_EPS/...`）、`fund_dir`、`val_dir`、`forecast_dir`、`share_dir`、`arena_data_url`、`horizon_days`（5）、`params`。
- 这是做「回填诊断」时重建历史 ctx 的蓝本；但重建要小心各种点时口径（`NOTICE_DATE<asof` 等），不要引入前视。

## 7. `state/ledgers/<sid>/ledger.db` 与 `state/ledgers/mother/ledger.db`

SQLite（WAL）表 `events(n INTEGER PRIMARY KEY, ts TEXT, type TEXT, ref TEXT, payload TEXT)`，`state(k TEXT PRIMARY KEY, v TEXT)` 有 `projection`（cash/positions/marks/orders/pending_t1）。
- 事件类型：`BOOT`、`CONFIG`、`TARGET_SUBMITTED`、`ORDER_CREATED`、`ORDER_FILLED`、`ORDER_CANCELED`/`ORDER_EXPIRED`、`DAY_SNAPSHOT`、`PERF_DAY` 等；`payload` 是 JSON（如 `ORDER_FILLED.payload.ts` 是 bar 时间戳）。
- 只读查用 `sqlite3.connect('file:...?mode=ro', uri=True)`；不要写。
- 用于：真实成交/持仓明细、盘中执行研究、成本归因。

## 8. `cache/bars/<sym>.json`（未来收益标签原料）

```json
{"symbol":"sh600000","bars":{"2026-12-31":{"ts":"2026-12-31","open":11.78,"high":11.8,
 "low":11.43,"close":11.58,"prev_close":11.75,"volume":100768946.0,"amount":1165356298.0,"src":"mkt"}}}
```
- 约 2400+ 个交易日/只（2016?–2026）。`close` 是**不复权/复权口径**请以平台为准（见 `src`/`prev_close`；研究标签用**同一口径**的 close 比值即可，除权日附近会与行情软件的复权收益有差）。
- 交易日历：`cache/bars/sh000300.json` 的日期集合就是交易日历。
- 标签建议：`fwd_ret(sym, asof, h) = close(t_{asof+h}) / close(t_{asof}) - 1`（t 为 `asof` 后的第 h 个交易日）；超额 = 减 `sh000300` 同期收益；横截面标准化/秩化后算 rank IC；成本口径见 `config.json`（佣金/印花税/滑点）。
- 目前最新一天是 2026-12-31（`src:mkt`）；12-31 之后到 2027-01-04 周一开盘前无新数据（元旦休市 1/1–1/3）。

## 9. 其他（可选）

- `state/sources_health.json`（600 权限，容器里可能读不到）—— 三源就绪与对账审计，研究报告一般用不到。
- `state/intraday_status.json` —— 盘中执行状态（`bars_fed`、`fills_today`、`errors`）。
- `state/status.json` —— 引擎状态（`asof`、`last_settled_asof`、`n_active`、`n_leak`）。
- `reports/latest.md` / `reports/latest.json` —— 每日归因简报（含 Fixed Share 权重表、前向表现、前 5 持仓）。
- `signals/<sid>/signal.py` + `meta.json` —— 信号源码（`factor(ctx)`）。
- `tools/preview_backtest.py`、`tools/validate_signal.py`、`tools/signal_overlap.py`、`tools/health_check.py` —— 百川自带工具（只读调用即可；不写生产）。
- `config.json` —— 公开参数：`fixed_share`（alpha 0.15/eta 1.2/max_single 0.15）、`signal.target_exposure 0.92`、`engine_common`（max_single_weight 0.1、cash_floor 0.05 等）、成本假设。**不含密钥**（密钥在 `config_tokens.json`，不读）。

## 10. 数据纪律（务必读）

1. **前向才拍板**：`state/runs` 从 12-30 才开始，**只有 2 天**。5/20 日标签要等 2027-01-04 之后数周才成串。等待期间只做：数据快照管线、预注册、回填诊断（显式标注「有后见之明偏差，不可作判据」）。
2. **回填不是真历史**：用 `signals/<sid>/signal.py` 重建历史分数时，研究员写信号时已经看过全历史（后见之明），且 ctx 重建口径易引入前视；**只能用于诊断/设计，不能当预注册的正式评估**。
3. **不碰生产**：不写 `share/stock-live/**`；不 curl 会改状态的接口（`/run_now`、`/restart` 等一律不用）；不改 `signals/`。
4. **快照带 sha**：`data/snapshots/<asof>/` 里存当日 runs 汇总（+ weights/perf/registry 副本）+ `manifest.sha256`；以后任何人复核都用这一份。
