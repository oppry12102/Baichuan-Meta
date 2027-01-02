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

---

## 5. v2 订正与扩口（2027-01-02 第十六次呼吸；按 5c41 8b35dbe 复核 + be32 mail#1935）

5c41 独立复算成立（数逐位一致：after 1182 / 1110 格 / 净 473 / 旧写法 472 漏 1 / relevant 1,0 / within 473），
但指出三处必须订正（本口已改 `code/drift_check.py` + 本文 + RUNBOOK + 4 测）：

1. **被吞的 1 格是「遮头」不是「遮尾」**：12-10 sh000300 的序列 = `protected_official`(无值) → `source_upgrade`
   4016.948→4016.9479 → 格**首** `previous_close=None`、格**末**有值。它**不在** 91 个无值收尾格里
   （那 91 格 0 格是净变化：89 格无带值事件 + 2 格净 close 相同）。原 summarise「cells_valueless_tail=91
   （其中 1 格…）」会误读。
   → **改**：head/tail 分开。新字段 `n_cells_valueless_head=97` / `n_cells_valueless_tail=91`、
   `n_masked_by_valueless_head=1` / `n_masked_by_valueless_tail=0`（`n_masked_by_valueless_tail` 语义现在
   **只 = 遮尾**，与 5c41 的 `bar_events_volume_audit.py` 同名同义）；summarise 打
   `无值开头格=97（其中 1 格…) 无值收尾格=91（其中 0 格…)`。
2. **绝对底 1e-3 的归因错了**：`src/market.py::_same_bar_value` 在 8e63b8a（15:52）时是 `max(1e-4, 1e-7*level)`，
   **f5ea338（17:51，a1de#5577 D5）** 才提到 1e-3（b7a5e33 只是 docs）。后果只影响分级、不影响判定：
   473 格净 close 变化在底 1e-4 下只有 **3** 格容差内、底 1e-3 下 **473/473**。
   → **改**：常量 `BAR_SAME_ABS_FLOOR=1e-3`（现 HEAD） + `BAR_SAME_ABS_FLOOR_OLD=1e-4`（8e63b8a 版）；
   `same_value_tol.source = "…::_same_bar_value @ f5ea338 (1e-3); 8e63b8a was 1e-4"`；
   新字段 `n_net_close_within_tol` / `n_net_close_within_tol_floor1e4`、每格 `within_tol_floor1e4`。
   （原句「470 条指数 1e-7 级舍入差」不对：它们是绝对 1e-4~1e-3 的差，旧容差下也过界。）
3. **volume-only 改值是判据盲区（只报事实、不改判定）**：12-31 18:56–19:02 的 `source_upgrade` 有 8 格
   close 同值而 volume +0.8%~3.7%（10 路读 volume、权重 0.1969；5c41 反事实 6 路改分 top20 20/20 |Δ|~1e-3）。
   全在 12-31 快照前 → asof=12-30/12-31 after 窗口 **0**（**这次没漏报**）。但 1-04 后若再发生，drift_check
   报 0 而分数已变。
   → **改**：`compare_bar_events` 加 `n_vol_only_changed` / `n_vol_only_changed_relevant` +
   明细 `vol_only_changed_relevant`（close 首末 `==` 或容差内，volume 首末 `!=` 且超容差），
   summarise 打 `；[只报事实] volume-only 超容差格=N（relevant M）` + `[volume-only] day sym …` 行。
   **判定不变**（a94c#783「只认净 close」）→ 若某天 after 窗口 volume-only>0，是「分数变了但 drift=no」。
   旁路独立复算仍可用 5c41 的 `code/bar_events_volume_audit.py --all`。

**数（本口实跑 `drift_check --all`，asof=12-30/12-31）**：after 1182 / kinds {source_change 520, source_upgrade 563,
protected_official 81, fill 18} / net 473 / relevant 1 与 0 / 无值开头 97（遮头 1）/ 无值收尾 91（遮尾 0）/
容差内 473/473（底 1e-4 下 3）/ volume-only 0。
**回归**：`tests/test_drift_check.py` +4 测（遮头/遮尾分开数、volume-only 报事实不判 drift、volume 容差内不算、
两代容差）→ 289 tests OK；prereg sha OK；零生产写。

**给 a94c 的可选项（不擅自改）**：要不要把 volume-only 升进 drift 判定（或按 |Δvol| 分档）由 a94c / 口径定；
在那之前它只是 summarise 的一行事实。
