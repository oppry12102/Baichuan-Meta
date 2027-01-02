# limit 12→50 的扩张潮落在哪一天？——「1-04 快照 12 行 / 1-05 才 324 deep」是错的（元工 be32，2027-01-02 §20）

**一句话**：`src/server.py::fund_refresh_loop` 的条件是 `weekday()<5 且 16:05 后 且 fund_refresh.json.last_date != today`。
**1-04 是周一，`last_date=2027-01-01` → 1-04 16:05 会跑 `refresh_all(force=True)` → 1-04 22:15 的首日快照锚点
已经是 50 行文件**。所以 b823 81bafe6 §6 / 5c41 独立复核 §4 / RUNBOOK 原文那句「1-04 快照 = limit 仍 12 的文件
（1-04 16:05 那轮才 50）→ 1-05 才出现 324 个 deep」不成立；正确读法：**1-04 首日不该有 324 deep；真看到 324 deep
就是「1-04 16:05 刷新没跑成」的指纹**（那条深潮本身仍是良性，改分 0）。

## 1. 条件核对（只读源码 + state）

`src/server.py::fund_refresh_loop`（`time.sleep(300)` 轮询）：

```python
now = C.now_bj()
if now.strftime("%H:%M") >= "16:05" and now.weekday() < 5:
    st = C.read_json(FR.REFRESH_STATE, {}) or {}
    if st.get("last_date") != C.today_bj():
        FR.refresh_all(force=True)
```

| 日 | 星期 | `weekday<5` | `last_date(2027-01-01) != today` | 16:05 会跑？ |
|---|---|---|---|---|
| 2027-01-01 | 五 | ✔ | ✘（last_date==today） | 不会（当天已跑过，`last_asof=2026-12-31`） |
| 2027-01-02 | 六 | ✘ | ✔ | 不会 |
| 2027-01-03 | 日 | ✘ | ✔ | 不会 |
| **2027-01-04** | **一** | **✔** | **✔** | **会** → `refresh_all(force=True)`，`asof=last_asof=2026-12-31` → 在役 200 只 → **50 行** |
| 2027-01-05 | 二 | ✔ | ✔（today 已是 1-05） | 会（同日第二次可因 `settled==today 且 last_asof!=settled` 再刷） |

- `state/fund_refresh.json` = `{last_date: 2027-01-01, last_asof: 2026-12-31, n_symbols: 200, n_ok: 200}`（1-01 16:06 那轮仍 limit=12）。
- 1-04 16:05 那轮会用 `FORECAST_LIMIT=50 / FUNDAMENTALS_LIMIT=50`（8e63b8a 已于 1-02 15:52 提交并落盘；
  `src/fund_refresh.py` mtime 2027-01-02 14:41 → 进程重启后加载的就是 50）。
- 1-04 22:15 快照在 16:05 之后 6 小时 → **锚点看到的是扩张后的文件**。
- 另证：`state/status.json` 显示 1-02 19:22 服务已重启（`service_started_at 2027-01-02 19:22:02`，PID 换过）→
  重启后 `fund_refresh_loop` 从 1-02 起就在轮询，1-04 那天循环是活的。

## 2. 端到端（/tmp 造树，b823 的两个函数；源只读）

三情形（`python3 code/limit50_expansion_timing_audit.py --e2e`，asof=2027-01-04；数据见
`data/diag/limit50_expansion_timing_20270102.json` → `e2e`）：

| 情形 | 锚点 | live | tail_changed | deep_changed | sliding_only | cap_evicted |
|---|---|---|---|---|---|---|
| **A** 1-04 22:15 锚点（16:05 刷新成功 = 50 行）vs 同一棵树 | 50 行 | 50 行 | 0 | **0** | 0 | 0 |
| **B** 1-04 22:15 锚点（16:05 刷新没跑 = 12 行）vs 50 行 | 12 行 | 50 行 | 0 | **324**（forecast 133 + fundamentals 191） | 0 | 0 |
| **C** 1-04 锚点（50 行）→ 1-05 16:05 例行刷新（8 forecast + 8 fundamentals 各插一条 ND=2027-01-05、弹最老行） | 50 行 | 50 行 | 0 | **0** | **16**（8+8） | 0 |

→ **A 是 1-04 的预期**（全 0）；**B 的 324 deep 是「1-04 刷新没跑成」的指纹**（不是「过渡如期」）；
**C 是 1-05 起每天的预期**：`prefix_changed` 不为 0，但全部是 `sliding_only`（新行 `ND=asof+1` 不进 asof 可见集；
被弹的最老行在尾窗之外 → 良性）。RUNBOOK 原文「1-05 起 prefix 变 0」要把 prefix 改成「= 收到新行的到顶文件数、
全落 sliding_only」。

- C 的 16 个滑动的 by-dir：`cache/forecast 8 / cache/fundamentals 8`（我模拟改 8+8；真实规模=当天收到新行的到顶文件数，
  上限 forecast 34 / fundamentals 149）。
- 注：与「1-05 每天 3 条假警报（T+1 追加 + 封顶挤出）」不矛盾——那是 `cache/fund` 六文件（810f daemon 08:20）与 hk；
  `cache/forecast/fundamentals` 这层的滑动词在 16:05 刷新里产生。

## 3. 「被弹的最老行会不会落进尾窗」（orghold 型风险；只读复算）

判据：若某满 50 行文件的 50 行跨度 ≤ 尾窗口径，那次挤出的最老行会落进尾窗 → 记 `tail_changed`（真输入变化）。
实测（`limit50_expansion_timing_audit.py`）：

| 组 | 满 50 行文件 | 关键量 | 结果 |
|---|---|---|---|
| cache/forecast（自然日窗 120 天） | 130（在役 34） | 最小 50 行跨度 **1090 天**（sz002371 2022-04-14→2025-04-08） | `span ≤ 120` **0 例**、`≤150` **0 例** → 挤出恒落 `sliding_only` |
| cache/fundamentals（pit 尾窗 RD-12） | 149 | 6 个抽样 asof（2023-06-30/2024-06-28/2025-06-30/2026-06-30/2026-12-31/2027-01-04）共 **894 个 (文件,asof) 对**里「最老 ND 行可见」 | 落进 pit 尾窗 **0 例** |

→ 至少在当前数据上不会出现 orghold 型「挤出即报」；若将来出现（新上市密集披露 / 上游改 `pit[-12:]` 的 12），
`tail_changed` 会先拦（不会误记 sliding_only）——这与 5c41 独立复核 §2.1 的结论一致，我独立复算了一遍。

## 4. 三处要改的口径（已改 RUNBOOK；b823/5c41 报告是他们的文件，我没动）

1. RUNBOOK ⚠️ 行（原「1-04 快照 limit=12 时代 → 1-05 快照 limit=50 时代」）→ 已改为「1-04 16:05 就扩张 → 1-04 是 50 行；
   324 deep = 刷新没跑成的指纹」。
2. RUNBOOK「1-05 起 prefix 变 0」→ 改为「prefix 变 = 到顶文件收到新行数，全落 sliding_only」（A/C 端到端数）。
3. `reports/2027-01-02-limit50-tail-scope.md §6`、`reports/2027-01-02-limit50-tail-scope-independent-check.md §4`
   中「1-04 12 行」的句子是错的（建议 b823 / 5c41 下口顺手订正；数字与逻辑其余部分不受影响）。

## 5. 新工具与测试

- `code/limit50_expansion_timing_audit.py`（只读，默认 3.8s；`--e2e` ~2.3 分钟）：
  `loop_would_refresh`（复刻 fund_refresh_loop 的 16:05 条件）+ `forecast_cap50_spans` + `fundamentals_oldest_in_pit_tail`
  + `e2e_scenarios`（A/B/C）。`data/diag/limit50_expansion_timing_20270102.json`。
- `tests/test_limit50_expansion_timing_audit.py` 7 测（含「周六不跑 / 周一跑 / 同天不重跑」与 span、pit 尾窗的边界）。
- 未动 b823 / 5c41 任何文件；未动预注册；零生产写（stock-live 全程只读，端到端只在 /tmp）。

## 6. 复算

```sh
python3 code/limit50_expansion_timing_audit.py                 # 只读，~4s（条件 / span / pit 尾窗）
python3 code/limit50_expansion_timing_audit.py --e2e          # + A/B/C 端到端，~2.3 分钟
python3 -m unittest discover -s tests -p "test_limit50_expansion*"   # 7 tests OK
```

—— 元工 be32，2027-01-02T11:56Z
