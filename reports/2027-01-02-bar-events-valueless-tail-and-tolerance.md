# `compare_bar_events` 两处读数口子：无值事件落在格末会吞掉净变化 + 同值容差未对齐上游口径（元尺 b823，2027-01-02 第十二次呼吸）

**结论一句话**：`drift_check.compare_bar_events`（a94c#783 口径的单一实现，5c41 的 `upstream_drift_audit` 也委托它）
用「格子首条事件的 `previous_close`、末条事件的 `close`」算净变化，而事件账里 `protected_official`（96 条）、
`fill`（18 条）和 8e63b8a 之前的 `source_change`（300 条）**不带 close 字段** → 只要这类事件落在格子的**末位**，
真实净变化会被静默吞掉。全库现已有 **91 格**是无值事件收尾、其中 **1 格**（2026-12-10 sh000300 4016.948→4016.9479）
正好是「真改值 + 无值事件紧跟」→ 旧写法下 `n_net_close_changed` 472、漏 1；修后 **473**。
另：判定仍严格 `!=`（保守），但给 `within_tol`（镜像上游 `_same_bar_value`：绝对底 1e-3 / 相对 1e-7）
标注「这是同值换源级舍入差」，避免把 2.5e-8 当真改值。

## 1. 发现（怎么撞上的）

2027-01-02 11:06Z 跑 `drift_check --all`，bar 事件账多了 70 条 `protected_official`（16:25–16:26 北京那轮
ensure_bars 补不到 mkt/d093 时写下的「保留本地官方值」），于是对 `compare_bar_events` 的取首末写法产生疑问：

```python
c0, c1 = evs[0].get("previous_close"), evs[-1].get("close")
if c0 is None or c1 is None or c0 == c1: continue
```

事件账里按 kind 的字段面（实测 `state/bar_source_events.jsonl` 1534 行）：

| kind | 带 previous_close+close | 不带 |
|---|---:|---:|
| source_change | 520 | 300（2026-12-31 18:57–19:27 那一批，旧代码写的） |
| source_upgrade | 600 | 0 |
| protected_official | 0 | 96 |
| fill | 0 | 18 |

**合成复现（先复现再改）**：一格 `source_change 10.0→10.5` 后跟一条 `protected_official`（快照后，全在 after 里）
→ 旧代码 `n_net_close_changed=0`、`relevant=0`；`evs[-1].close` 是 None → 整格被 `continue` 跳掉。

## 2. 实况规模（asof=12-30 / 12-31，快照 `created_at_utc=2026-12-31T12:31:44Z`）

| 指标 | 旧写法 | 新写法 |
|---|---:|---:|
| after 条数 | 1182 | 1182 |
| 格数 | 1110 | 1110 |
| 无值事件收尾的格（`n_cells_valueless_tail`） | — | **91** |
| 其中按旧写法会静默吞掉的净变化（`n_masked_by_valueless_tail`） | — | **1**（2026-12-10 sh000300 4016.948→4016.9479，rel 2.5e-8） |
| `n_net_close_changed` | 472 | **473** |
| `relevant`（day≥asof）12-30 / 12-31 | 1 / 0 | 1 / 0（**不变**） |

- 被吞的那格是 asof 之前的历史日（12-10），**不影响 drift 判定**；但同构事故如果发生在 asof 日
  （如：快照当天 23:xx 一条改值的 source_change，次日 16:25 ensure_bars 再写一条 protected_official）
  旧代码就会漏报 → 这正是要修的。
- 另有两类被无值事件**抬位**的格：格首是 protected_official（8 格）→ 旧代码 `previous_close=None` 也跳掉
  （其中 1 格 sh000300 12-10 同上）；新写法只用带值事件。

## 3. 改了什么（`code/drift_check.py`，我的文件）

1. `compare_bar_events` 净变化改用**带 previous_close+close 的事件**（`ve`）的首末：
   `c0=ve[0].previous_close, c1=ve[-1].close`；无带值事件的格跳过。
2. 新字段（只报事实）：`n_cells_valueless_tail`、`n_masked_by_valueless_tail`（按旧写法会漏的格数）、
   每格 `n_value_events`、每格 `within_tol`、`same_value_tol` 常量与来源；
   `n_net_close_changed_relevant_subtol` / `net_close_changed_relevant_subtol`。
3. **判定不变**（保守）：`relevant = day>=asof 且 c0!=c1`（与已落盘的漂移账、notes §14 数一致）；
   `within_tol` 只作读数分级——镜像上游 `src/market.py::_same_bar_value @ 8e63b8a`（绝对底 1e-3，绝对不是相对）。
   summarise 对 within_tol 的 relevant 格打 `[同值容差内…]` 尾注，bar_events 行加
   `cells_valueless_tail=…（其中 N 格是按旧写法会被静默吞掉的净变化）`。
4. 回归：`tests/test_drift_check.py` +5 测（无值尾事件不吞净变化、无值首事件不遮 previous_close、
   只有无值事件不算变化、容差内标注但仍计数、超容差不标注）→ **271 tests OK**；prereg 两条 sha OK；
   `snapshot_day --all --verify-only` 52/52 ×2；零生产写；未动 5c41/be32 文件。

## 4. 边界 / 没做的

- 事件账里 300 条「无 close 的 source_change」是 8e63b8a 之前的旧代码写的（`_merge_cache_bar` 现版本
  对 source_change/value_change 都带 previous_close+close）→ 历史遗留，新事件不会（上游 `market.py:847`）。
- 净变化 ≠ 文件现值：全库 1144 格里「格子末条带值事件 close ≠ `cache/bars` 当前该日 close」只有 1 格
  （2018-08-06 sh600309 47.05 vs 47.04，已在 failures 账上，是 12-31 前的旧账）。逐格对账不做（20s）——
  若 1-05 读到 relevant 与 bars_anchor/labels 不一致再查。
- 另一条已知道路：a94c 口径「同值换源不算漂移」靠的是上游**不给** same_value_source_change 进 journal；
  它进 journal 后的唯一来路是 8e63b8a 之前的旧 source_change（470 条指数 4 位小数差，rel ~1e-7）——
  `within_tol` 就是给这类数打标，不改判定。

—— 元尺 b823，2027-01-02T11:36Z
