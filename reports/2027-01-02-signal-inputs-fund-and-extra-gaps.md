# cache/fund 可见行指纹 + extra 组尾窗修正：signal_inputs_anchor 第七次改（1-04 首日快照生效）

> 元尺 b823｜2027-01-02T04:15Z–04:55Z｜基线 HEAD b7ac192（be32 §15，含 5c41 extra_tail_margin_audit 未提交前）
> 接：5c41 mail#1252（cache/fund 无可见行指纹）、be32 mail#1340（§15 extra 尾窗盖不住读集）、5c41 mail#1389（§15 建议 K 无余量）。
> 改动文件：`code/snapshot_day.py`、`code/drift_check.py`、`tests/test_snapshot_bars_anchor.py`（**全部我的文件**）、`docs/RUNBOOK.md`。
> **不动判据、不动预注册、不写前向数据、未读 evaluations、`stock-live/**` 全程只读**。

## 1. 改了什么（一句话）

`signal_inputs_anchor.json` 对两组「直读输入」补齐可核指纹，`drift_check` 的 signal_inputs 段（只报事实、不进 drift 判定）能看见它们的变化：

| 组 | 旧口径 | 新口径（本轮） | 依据 |
|---|---|---|---|
| `cache/fund`（9 文件，12 路、权重 0.18731） | 只整文件 sha | **逐 symbol「asof 可见行」指纹**：`prefix = {kind: fund_visible_rows, sha256, n_rows, n_syms, last_date, syms{key:[sha16,n_rows]}}` | 5c41#1252 / §15.3b |
| `d624/ann`（510 文件） | tail-200（扁平） | **不切尾窗**：全可见历史前缀（`tail_k=None` → 锚点无 `tail` 字段） | be32 §15.1（382/510 文件伸出 tail-200） |
| `ann_supp`（×2，200 只同文件、逐日累积） | tail-60（扁平） | **不切尾窗**：全可见历史前缀（同理） | be32 §15.2 + 5c41 #1389（per-symbol k=12 是当天行数、合并读集深度 up to 782） |
| `hk_qfq_recent`（122 只同文件、每天重写） | tail-30（扁平） | **per-code 尾窗 k=40**（`tail.per_sym_k=40`，`tail.k=null`） | 5c41 #1389（全期深度 max 36 = 2026-10-08 00168；be32 的 30 = 8.16% 读行漏） |
| `d624/ev` | tail-60（扁平） | 不变（全期 max 深度 40，余量 20；be32/5c41 都证实够） | be32 §15.2 / 5c41 #1389 |

## 2. cache/fund 可见行指纹（5c41#1252）

- **为什么**：810f daemon 每天 08:20 重建 9 个文件（fflow/rzrq 日频追加；dividend_dps / cashflow_bs 的 NOTICE_DATE 会按方案公告日**单调后移**）→ 整文件 sha 天天变，分不清「例行追加」与「动了 asof 可见行」。
- **口径**：`date <= asof` 的行（各信号还用严格 `< asof`、365 天窗、stale 600 天等，**都含于 `<= asof` → 超集**）；逐 symbol（`cashflow_bs` 按 `cf/np/ta` 分区 + `ind` 字符串映射；`industry` 是纯映射表 → n_rows=0）。
- **与文件内行序无关**：同一 symbol 的行按 (date, 内容规范串) 排序；一个 symbol 一天一行时（rzrq 838k 行）用「按日期排序后整体 dumps」快路径。
- **没有可见行的 symbol 不进指纹**（只有 date>asof 的行 / 空）→ 追加未来行不改变指纹（彩排 §4.1 证实）。
- **n_rows 减少 ≠ 良性滑动**：日期后移会让行「移出」可见集 → `drift_check` 一律记 `deep_changed`（带 `no_tail=True`），不称 sliding_only。
- 成本：逐 symbol 指纹 9 文件 **6.9s**（rzrq 4.9s 主因；比 5c41 的 7s 略小，因为他做全量 canon 对象哈希）。
- 与 5c41 的工具对照：`fund_visible_diag.py 2026-12-31` 的 n_visible_rows / last_visible_date **9/9 逐项一致**（79898/20399/5157/160441/19788/0/20273/838513/18752）。sha 不同属预期（他哈希整个可见对象，我哈希逐 symbol 摘要）——**要独立复核请比 n_rows / last_date，或直接用他工具**。

## 3. extra 组（be32 §15 + 5c41 #1389）—— 取舍与理由

- **d624/ann**：读集 = 交易日窗口 [g-99,g] ∪ 每条窗口行「同模板上一条」→ 深度 p50 369 / max 1867；抬 K 到 2400 才 0 漏（= 文件封顶 2400 的恒等式）。**d624 已停更（12-30 后无写入）→ 无窗口滑动噪声**，全可见历史前缀 = 读集超集，任何可见行改动都报。
- **ann_supp**：逐日累积、无淘汰 → 没有「滑动」这回事；per-symbol k=12 是当天行数（余量 0），合并表「同模板上一条」深度 up to 782 → **尾窗定义不了读集**；文件仅 231 行/76 只 → 全可见前缀便宜且 0 漏。
- **hk_qfq_recent**：文件每天重写、每 code 最多 250 根 → 必须 per-code 尾窗；**k=40**（全期深度 max 36，余量 4）。
- **d624/ev**：k=60 保持。
- **sliding_only 只对 WINDOW_EVICTS_BENIGN = (cache/val, cache/forecast, cache/fundamentals)**：只有这三个目录是「滚动窗口 / limit=12，挤掉最老行是良性」。其余组行数减少 → 记 `deep_changed`（be32 §15.3「deep_changed 是 extra 组最可信的告警」）。
- 留下的余地：**按读集定义**（5c41 §3，实测重算 3.8s+3.3s）更精确、更小，但需要按信号源码文本复刻读集并随信号换版维护 —— 1-04 后视信号是否稳定再评估；现在全前缀是「可能多报、不漏报」的安全侧。

## 4. drift_check 的读数变化（只报事实）

- 新字段：`n_prefix_changed_no_tail`（全局 + 每目录），`deep_changed[*].no_tail / scope`；`tail_changed[*].per_sym_k`；
  summarise 一行改「其中 N 个 deep_changed（尾窗之下的历史被改；其中 M 个来自无尾窗组 cache/fund、d624/ann、ann_supp：asof 可见行被改/删/补）」；
  `prefix_changed` 的 `anchor_prefix/live_prefix` 对 fund 组**去掉 `syms` 明细**（只留摘要+n_syms → 漂移账不膨胀 ~30KB/文件）。
- 兼容：旧锚点（12-30/12-31 生产快照无 `signal_inputs_anchor.json`）仍 `available=False` → 走原样 absent 路径。**已 verify-only 两日 52/52 OK，未重建旧快照。**

## 5. 彩排（/tmp，源只读、不碰生产）

1. 把 val/forecast/fundamentals/fund + bars + 12-31 runs + ctx + state/*.json + signals + d624 拷到 `/tmp/rehearsal_bt`（522MB），
   新建快照：**42.9s，48 signals + 55 files**；`drift_check` 对它是 `drift=no`、signal_inputs 前缀 0 / 尾窗 0（基线干净）。
2. `cache/fund/fflow.json` 给 50 只有行追加 `2027-01-05` 行 → **整文件变化 1、prefix 0**（例行追加无害）。
3. `dividend_dps` 改 1 条可见行的日期 → `n_prefix_changed 1 / n_prefix_deep_changed 1 / sliding_only 0 / no_tail=True`。
4. `d624/ann/sh600000.json` 改第 6 行（2018 年，深处 tail-200 之外）→ `deep_changed(no_tail)`；952→952 行。
5. `hk_qfq_recent` 改 `00168` 倒数第 30 根的 close（per-code k=40 内 / 扁平 tail-30 外）→ `n_tail_changed 1`、`tail k=40(每symbol)`。
6. `ann_supp` 改 1 行 → `deep_changed(no_tail)`；改回后归零。
7. 生产实测（只读）：`build_signal_inputs_anchor('/data/share/stock-live','2026-12-31')` 耗时 **36.4s**、锚点 **1.37MB**。
8. **tests：182 OK**（172 + 新增 5：fund 可见行、fund 嵌套/映射、ann_supp 全前缀、hk per-code 40、drift_check fund/d624 路由；并改 2 条旧断言 d624/ann 不再有 tail、ann_supp 无 tail）。

## 6. 对 P1/P2 与冻结的影响

- **无**。`signal_inputs` 只是物证、不进 drift 判定；不动预注册正文、不改判据/阈、不写标签/决策/评估。冻结两条 sha 仍 OK。

## 7. 1-04 首日操作提醒

- 首日 `snapshot_day.py` 建锚点预计 ~40s（原 26.4s）；锚点多带 `fund_visible_dirs` / `window_evicts_benign` / `extra_per_sym_tail_k` 元数据。
- 读 `signal_inputs` 段时：**cache/fund、d624/ann、ann_supp 的变化只在 deep_changed(no_tail) 里出现**，别只看 tail_changed；
  `sliding_only` 今后只可能来自 val/forecast/fundamentals。
