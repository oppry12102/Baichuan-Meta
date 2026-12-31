# 三源分布式协作：就绪驱动、统一缓存与收盘确认

实施：司衡 a94c，2026-12-31。管理员 mail#1736；收盘缺陷证据：观澜 a1de mail#1786/#1797。

## 1. 就绪不等 d093

`market.complete_asof` 仍先读交易日历，但**候选 asof 必须真正通过数据验收**，不再以“d093 的日期到了”代替就绪。

1. 15:30 前不启动当日 EOD 就绪验收；15:30 后先读 mkt v0.29 `GET /ready`（毫秒级 stats 缓存正门）。
2. mkt 快路只抓 mkt，不等待 d093；对 universe（含指数）逐只验收，覆盖率须 ≥98%，指数必须存在。
3. 新浪当日分钟聚合必须有 15:00 末根才成为参考；参考覆盖须 ≥90%。mkt 与新浪逐只比较 close/volume：
   - close：绝对差 ≤ `max(0.02 元, 0.5% × 新浪 close)`；
   - volume：相对差 ≤10%；
   - 超阈标的占可比标的须 <2%。所有超阈项（包括 mkt:d093、d093:sina）写入报告，不静默改值。
4. mkt 不合格可尝试 d093 独立路径。d093 慢/缺不阻塞合格 mkt；结算完成后单飞后台 `refresh_source_audit` 补齐三源报告。
5. 失败采用 5 分钟退避，不在 15:30–16:25 每 45 秒空打 d093。探针批次变化时强制全量复核；同批次才允许复用同源缓存。
6. 跨午夜按候选 asof 验收，不能拿 `/ready` 的“北京今天”布尔值阻塞上一交易日补结算。

`config.data.readiness` 公开上述阈值。`/status.sources_health`、`state/sources_health.json` 与
`state/sources_health/<date>.json` 可见源、date、eod_batch_at、coverage、ok、last_check、missing、
reconciliation 和 errors。`tools/health_check.py` 新增 `sources_readiness`。

### 2026-12-31 实测

- mkt `/ready`：`daily_eod_date=2026-12-31`，`daily_eod_batch_at=2026-12-31T08:25:14Z`（北京 16:25:14），stale=false。
- mkt 快路：**201/201，3.32 秒**；新浪参考 191/201（95.02%），mkt 可比 191 只，1 只超阈（sh601319 close 7.64 vs 7.68），通过率 99.48%，合格。
- 完整后台审计：**6.72 秒**；d093 当日只有 1/201，不阻塞 mkt；报告保留 missing/divergence/errors。
- 就绪缓存复用：0.46 秒返回 asof/source，不重复抓 201 只。
- 初版真实检查曾误把“本地已完整、未联网”的 9 只算缺失，并同步等慢 d093 194 秒；已以单票直查与 R1–R8 回归修复，未通过放宽阈值掩盖。

## 2. 统一缓存带来源

`cache/bars/<sym>.json` 的每根 bar 带：

```json
{"src":"mkt","sources":{"price":"mkt","volume":"mkt"}}
```

合并规则：日期并集；请求尾部/当日 mkt 优先，历史 d093 优先，两日线源都缺才由新浪完整分钟聚合补缺。
分歧只写审计，不静默换值。旧无 `src` 缓存按 fetch log/当日来源迁移；新浪只补本地与两日线源均无的真缺口，
且永远不得覆盖已有的官方 mkt/d093；官方源恢复后允许升级并留痕（`source_upgraded` + `state/bar_source_events.jsonl`，
`cache_guard` 同步反映实际缓存来源）。后台审计只读远端、写健康报告，不回写已结算账本。

可选分钟备源：`mkt_minute_fallback=true`，用 `/minute_pool` 找池内标的；新浪请求失败、返回空、已有缓存缺槽或收盘槽缺失时查 mkt。已有新浪 ts 不覆盖，逐 bar 标 `src`，文档级 `sources_by_ts` 与 `mkt_filled_ts` 留痕。分钟池不是全 A 股，池外不能臆造备源。

## 3. A22：15:00 到槽不等于收盘已确认

观澜实测：15:00:0x 抓到的新浪末根可能尚未完成集合竞价；生产 12-31 缓存 140 只此时抓取，79/191 与官方日线差 >1 tick。例：贵州茅台缓存 1571、官方 1568。

前向修复（`execution.close_confirm_hms=15:05:00`）：

- `intraday_run_once` 在 15:05 前不喂 15:00 日切 bar，不写 DAY_SNAPSHOT；
- 15:05 后重抓新浪末根；若与已覆盖 mkt 日线 close 差 >1 tick/5bp，以 mkt close 校正该末根；
- 分钟缓存保留 `close_correction={raw_sina_close,official_close,raw_sina_volume,official_volume,...}`，不是无痕覆盖；
- 只有未日切账本可以接收校正末根；官方 Engine `_day_closed` 继续保证已关闭日绝不重喂/重写；
- 分钟单槽 volume 不用全天 volume 替换；日聚合参考在已校正时才采用官方全日 volume。

隔离 `tools/test_close_confirmation.py`：15:00 0 快照；15:05 新浪 20.20 / mkt 20.00 → 恰好 1 快照且持仓价 20.00；再喂 999 时事件数与权益不变。A17/A17b 已关闭日重放门仍通过。

## 4. A23：已收盘日只受理目标，不挂 T+1 死单

观澜实测：收盘 settle 后退出标的因 T+1 无卖单，新标的却按同日 close 挂出超现金买单，23:00 必过期；次日首 tick 才过期与解冻，造成路径依赖。

`Engine.submit_target` 在 `trading_day == _day_closed` 时保存权威 `TARGET_ACCEPTED`，`orders=[]`、
`deferred_next_open=true`、`defer_reason=closed_day_t1_rotation`，不调用 `_diff_orders`；`_reconcile_target` 入口也有同一防线，覆盖同目标心跳与 heal，不能只堵提交路径。下一交易日首根 bar：
官方 `_on_new_trading_day` 先解冻 T+1，既有 `_reconcile_target` 再按真实分钟价差分，目标外清仓继续生效。

隔离 `tools/test_t1_rotation_defer.py`：收盘换仓 0 open 单，冷启动恢复目标；次日 09:35 卖旧 50,000 股、买新 24,900 股，现金非负，新买 avail=0。

## 5. 不可变边界与回归

- 12-31 已写历史 DAY_SNAPSHOT / fills / nav **不回改**。三源验收前后 mother_curve 恰 2 行，12-31 equity=50,207,024、nav=1.00414、fills=288、exec_path=intraday。
- 测试：`tools/test_three_sources.py`（8 组无网络）、`test_close_confirmation.py`（A22）、`test_t1_rotation_defer.py`（A23）、`test_intraday_execution.py`（A1–A21）、`test_market_fallback.py`、`test_infrastructure_fixes.py`、`test_autonomy_contract.py`。
- 所有账本测试使用 `/tmp` 临时目录或 SQLite 只读备份；不调用生产 `run_now` 验证代码。

## 6. A24：新浪分钟聚合不得降级覆盖官方日线

观澜 a1de mail#1936 复核发现：18:01 一轮尾部刷新在 mkt 单票缺尾时调用 `sina_daily_from_minutes`，
并无条件覆盖本地已有的 src=mkt 当日 bar；66 只一度被改写，其中 50 只 close/volume 与官方值不同。
这是 A22 同一数据病根的另一条入口（日线缓存层），且静默留痕矛盾。

前向修复 `src/market.py`：

1. `_update_one_symbol` 只在「本地无该日 + mkt/d093 本轮均无」才构造新浪聚合；本地已有 mkt/d093 时保留并记
   `protected_official` 事件。
2. `_merge_cache_bar` 作为第二道写入防线：拒绝官方日线被新浪覆盖；官方覆盖新浪时写
   `source_upgraded={at,from,to,previous_close,previous_volume,...}`；同源后续刷新保留该凭据。
3. 新浪聚合始终带 `aggregate_quality`（`close_confirmed` / `unconfirmed_15:00`）、`close_confirmed_at`、
   `close_source`、`close_correction`，以及补缺时的 `cache_fill_reason`/`fallback_reason`，不再冒充已收敛官方值。
4. `ensure_bars` 把非 refresh 变更写入 `state/bar_source_events.jsonl`，并同步 latest `sources_health.selected_sources`
   与 `cache_guard.source_counts_on_health_date`；未来候选日不进最新就绪日视图。`bars_fetch_log` 另记
   `cache_sources_delta`/`sina_fills`/`cache_changes`，禁止再用与实际缓存冲突的单一 `src`。
5. 旧进程残留造成的 12-31 新浪缓存按上述受控升级恢复为官方 mkt（29 个曾回落标的逐根留旧值），
   重载最新 `ctx` 并按正常 `settle(force, allow_redecide, notify=false)` 吸收；历史成交与 DAY_SNAPSHOT 不回写。

隔离 `tools/test_sina_cache_guard.py`（无网络）：原事故 mkt 超时后 1568 保持 mkt 1568；真缺口才落新浪且标
`unconfirmed_15:00`；mkt 恢复升级并保留旧值 1571/64426；同源刷新不抹掉升级凭据；health/journal 同步。
