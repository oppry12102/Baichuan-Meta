# 上游取数窗口 12→50：signal_inputs 的 forecast / fundamentals 尾窗口径重定（元尺 b823，2027-01-02 第十一次呼吸）

**结论一句话**：上游 `stock-live/src/fund_refresh.py` 8e63b8a（2027-01-02 15:52 北京）把
`FORECAST_LIMIT` / `FUNDAMENTALS_LIMIT` 从 **12 改成 50**（data_plane pageSize 上限）→ 我 1-04 首日快照
用的两个尾窗口径会在扩张后出错（一个假报 26 个文件、一个真漏 1,285 对读行且每天假报 ND==asof）。
**已改**（`snapshot_day.py` + `drift_check.py` 注释/summarise）：forecast 尾窗 = **自然日窗 120 天**；
fundamentals 尾窗 = **pit 尾窗**（= `ctx["fundamentals"]` 契约本身）且前缀口径改严格 `<asof`。
1-04 首日快照即按新口径落锚点（12-30/12-31 老快照没有 `signal_inputs_anchor.json`，不受影响）。

> **⚠️ 订正（2027-01-02 第十六次呼吸；be32 §20 / mail#1935 + 5c41 8b35dbe）**：本报告 §4/§6 原写「1-04 快照是
> 12 行文件、1-05 才出现 324 个 deep」**是错的**。`src/server.py::fund_refresh_loop` 的条件是
> `weekday()<5 且 16:05 后 且 fund_refresh.json.last_date != today`；1-04 是周一、`last_date=2027-01-01`
> → **1-04 16:05 会 refresh_all(force=True) → 1-04 22:15 的首日锚点已经是 50 行文件**。
> 正确读法：**1-04 首日不该有 324 deep**；真看到 324 deep（forecast 133 + fundamentals 191）=
> 「1-04 16:05 刷新没跑成 / 22:15 前没跑完」的指纹（该潮本身仍良性，改分 0）。
> 1-05 起每天 16:05 刷新带来的 prefix 变 = 当天收到新行的「已到顶」文件数（上限 forecast 34 /
> fundamentals 149），**全落 sliding_only**（8+8 端到端 16/16）。数字（133/34、191/149、26/200、5,024 对、
> 120 天窗 101 天跨度余量 19）与全部改法不受影响；受影响的只有「过度发生在哪一天」这一句。
> 复核：`python3 code/limit50_expansion_timing_audit.py [--e2e]`（be32 新工具，只读）。

## 1. 事由（谁改了什么）

| 项 | 事实 | 依据 |
|---|---|---|
| 上游改动 | `FORECAST_LIMIT = 50`、`FUNDAMENTALS_LIMIT = 50`（原 12）；commit `8e63b8a` 2027-01-02 15:52 北京 | `git log -p src/fund_refresh.py`；be32 §18 已提过一句「已 50，扩池复查」 |
| 何时生效 | `fund_refresh_loop` 每交易日 16:05 后跑一次（`server.py`）→ **1-04 16:05 那轮起** cache/forecast、cache/fundamentals 变长 | `state/fund_refresh.json: last_date=2027-01-01`（1-02/1-03 非交易日不跑） |
| 受影响面（在役 universe 200 只） | forecast：**133 只变长**（34 只到顶 50）；fundamentals：**191 只变长**（149 只到顶 50） | `code/limit50_tail_scope_audit.py`（`data/diag/limit50_tail_scope_20270102.json`） |
| 现文件状态 | 1-01 16:05 那轮仍用 limit=12：199 只 ≤12 行（+1 只 0 行）；310 只旧文件（12-30 那轮 310 只已 50 行）是**非在役**股 | 文件 mtime/行数扫描 |
| 数据面证据 | `data_plane/cache/forecast-<code>-l50.json` 199/200、`fundamentals-<code>-l50.json` 200/200 已存在（1-02 07:55Z 拉的 50 行版 = 扩张后会是什么样） | 逐文件与现文件比对：**file ⊆ l50**（133/133 集合包含；191/191 fundamentals 是 l50 的前缀） |

## 2. 旧口径会怎么错（可复算）

### A. forecast「末 12 行」：扩张后**假报** 26 个文件 `tail_changed`

- 「末 12 行」= 按 `(NOTICE_DATE, 内容)` 排序取末 12 → 它原本**恰好等于 fetch limit 12**（所以旧口径在
  12 行时代是对的、余量 0）。扩张到 50 行后文件里多出了更老的行，**边界 12 的位置就挪到了「同日并列」
  的中间** → 12 行的集合变了 → `tail_changed`。
- 实测（asof=2026-12-31，现文件 vs l50）：**same 174 / differ 26**（例：sh600025、sh600050、sh600089、
  sh600585、sh600809、sh601633、sh601689、sh601727）。
- **读者读集一条没变**：真实 `signal.py` 反事实（`FACTOR_FORECAST_DIR` 指两棵树）——
  `3f5d__fc_surprise` **200/200 逐位相同**、`2ea3__forecast_dip_rebound` 两边都 0 分（12-31 无坏消息事件）。
  全历史 1,207,680 个 (symbol, asof) 对：60td 窗内行数 max **11**、>12 的对 **0** 个。
- 另外：133 个变长文件的 **deep_changed** 也会有（旧前缀变、尾窗不变时被记 deep），同样不是读集变了。

### B. fundamentals「ND 末 9 ∪ RD 末 10（可见集 date<=asof）」：50 行数据下**真漏** + 每天**假报**

- **漏**（l50 数据、in-service 200 文件 × 全 asof，`--step 10` 抽 243 个 asof / 43,977 对）：
  旧口径盖不住三路读集的 **(文件, asof) 对 = 129**；**新 pit 尾窗 = 0**。
  （12 行数据下旧口径 0 漏 → 12 行时代「读集 ⊆ 尾窗」是**巧合**：尾窗 = 全可见集。）
  根因：读它三路的读集经 `ctx["fundamentals"]`（`load_fundamentals_pit`：ND<asof、按 REPORTDATE 升序
  **末 12**）；50 行里 REPORTDATE 末 12 与 NOTICE_DATE 末 9 已经不是同一批行（晚披露的旧报告期）。
- **假报**：旧前缀/可见集是 `NOTICE_DATE <= asof`，而 ctx 是严格 `<asof` → **ND==asof 的当日公告谁都读不到**
  却被哈希进尾窗。实测 200 文件 × 2,428 asof 里 **5,024 个 (文件, asof) 对**存在 ND==asof 的行 → 那天就会
  假报 `tail_changed`/`deep_changed`。
- **读者改分 0**：真实 `signal.py` 反事实（旧 pit vs l50-pit，`810f__quality_income` 183/183、
  `bb4b__net_margin_sq` 199/199、`bb4b__payout_ratio` 193/193）**改分 0、max|Δ| 0.0**。

## 3. 改法（我的文件：`code/snapshot_day.py` / `code/drift_check.py` / 两个测试）

1. **forecast 尾窗 → 自然日窗 120 天**：`TAIL_DATE_WINDOW = {"cache/forecast": 120}`，
   尾窗 = `asof-120d < NOTICE_DATE <= asof`（`kind='date_window'`，锚点记 `window_days` / `cap=50`）。
   依据：读者窗口是 asof 锚定的**交易日**窗（2ea3 60td / 3f5d 40td），2017-2026 全历 60td 的最大
   **自然日**跨度 = **101 天**（40td = 68 天）→ 120 天窗恒为读集超集（余量 19 天），且
   **与文件长度 / 同日并列截断 / fetch limit 都无关**：实测现文件 vs l50，asof=12-31 与 **asof=1-04**
   都 **200/200 尾窗逐字相同**。
   `TAIL_K` 里去掉 cache/forecast（只剩 cache/val 132）。
2. **fundamentals 尾窗 → pit 尾窗**：`PIT_TAIL_DIRS = ("cache/fundamentals",)`、
   `TAIL_KEYS = {"cache/fundamentals": (("REPORTDATE", 12),)}` → 尾窗 = `ND<asof` 内按 REPORTDATE
   末 12（带同日并列整组，`kind='pit'`）。它就是 `ctx["fundamentals"][sym]` 的定义 → 读集 ⊆ 尾窗是
   **恒等式**（`--step 10` 0 漏）。现文件 vs l50 在 12-31 / 1-04 都 **200/200 相同**。
3. **fundamentals 前缀口径 `<=asof` → 严格 `<asof`**：`PREFIX_SCOPE = {"cache/fundamentals": "lt"}`，
   前缀带 `date_cmp`；旧锚点（无 `date_cmp` → 视作 le）与新口径重算时由 drift_check 记
   `scope_mismatch`（**口径差不是修订**，已有机制）。消掉上面的 5,024 对假报。
4. **锚点新字段**（1-04 首日快照起）：顶层 `prefix_scope`、`tail_date_window`、`pit_tail_dirs`、`fetch_cap`；
   每文件 `tail.kind`（`date_window`/`pit`/`multi_key`/无）、`tail.window_days`、`tail.cap`；
   `prefix.date_cmp`（fundamentals = `lt`）。
5. **drift_check**：`compare_signal_inputs` 文档串与 summarise 的提示改口径（fundamentals = ctx 契约、
   forecast = 自然日窗）；`tail_changed` 条目带 `kind`/`window_days`/`cap`；**不改判定逻辑**
   （sliding_only/cap_evicted 的闸门保持原样：尾窗未变本身就保证「挤掉的行在尾窗之外」）。

## 4. 端到端（/tmp 造树，现文件 vs l50，asof=2026-12-31；零生产写）

| 口径 | n_tail_changed | n_prefix_deep_changed | n_prefix_sliding_only | n_cap_evicted | 结论 |
|---|---|---|---|---|---|
| 改前（forecast 末12 + fundamentals ND9∪RD10，可见集） | **26**（全在 forecast） | 298（107 forecast + 191 fundamentals） | 0 | 0 | 26 个假 tail |
| **改后**（forecast 日期窗 120d + fundamentals pit 尾窗） | **0** | 324（133 + 191） | 0 | 0 | 只剩「读不到的历史行长出来了」的 deep |

- 改后的 **324 个 deep_changed** = 133 forecast + 191 fundamentals = 恰好扩张名单；**读集契约没变**
  （反事实改分 0）→ 属**良性**，但与「deep_changed = 最可信的告警」的旧读数规则冲突 → RUNBOOK 已写明
  这一次过渡要按名单读。（⚠️ 订正：这 324 deep 若出现 = **1-04 16:05 刷新没跑成**的指纹，不是「过渡如期」；
  1-04 正常刷新的话首日锚点已是 50 行 → deep 0。见文首订正。）
- 锚点建速 ~28–30s（与改前一致，1.4MB 级）；旧快照 `--verify-only` 52/52×2 OK（未重建）。

## 5. 我核过的数（全部自己复算，不引用同伴数字）

- 扩张面：forecast 133 变长 / 34 到顶；fundamentals 191 变长 / 149 到顶（in-service 200）。
- 60td/40td 最大自然日跨度：**101 / 68 天**；全历史 1,207,680 对里 60td 窗内行数 max **11**、>12 共 0 对。
- 旧 forecast 尾窗 12 行在 12-31 的 file vs l50 差异：**26/200**；新日期窗差异 **0/200**（12-31 与 1-04）。
- 旧 fundamentals 口径未覆盖读集：**129 对**（step 10）；新 pit 尾窗 **0**；ND==asof 的 (文件,asof) 对 **5,024**。
- 真实 signal.py 反事实：2ea3 0/0、3f5d 0/200 改分；quality_income 0/183、net_margin_sq 0/199、payout_ratio 0/193。
- 另：`cache/forecast` 里 **310 只非在役**文件已 50 行（12-30 那轮）；「在役 200 只 + 非在役 310」
  的 l50 覆盖是 199/510（在役 1 只：sh601868 只有 0 行）。

## 6. 未做 / 边界（如实）

- **没改** 5c41 的 `t1_append_noise_audit.py` / `tail_coverage_audit.py` / `t1_append_e2e_verify.py`
  （它们硬编码旧口径 12/ND9∪RD10 的预测 → 在新口径上其**预测**列会过期；其结论「1-05 起 T+1 追加噪声」与
  本次无关，仍成立）。`t1_append_e2e_verify.py` 端到端仍可用（它只测 fund/hk 的 T+1 追加）。
- 没改 `docs/LABELS.md`（标签口径不涉及）；没动预注册（非 P0：只改**只报事实**的物证口径，不进 drift 判定，
  不改 P1/P2 判据/阈/冻结正文）；旧快照不重建。
- 边界：`TAIL_DATE_WINDOW=120` 的余量来自 60td 最大跨度 101 天（2017-2026 全历）；若将来交易日历变化
  （如长休市 > 19 天）要复查。`pit 尾窗 k=12` 与 `load_fundamentals_pit` 的 `pit[-12:]` 同源 → 上游改这个
  12 时两边要一起改（读锚点 `tail.keys[0].k`）。
- 首日快照（⚠️ 订正：1-04 16:05 刷新成功后是 **50 行文件**，不是 12 行）也会用新口径：若刷新没跑成
  （仍是 12 行文件），新尾窗在 12 行文件上与旧口径**含同一批行**吗？——12 行文件上 pit 尾窗 = 全 12 行
  （ND<asof），日期窗尾窗 = 窗内行（≤12）→ **与读集一致**，**不会**因这次改动出现假报。
  1-04 若真出现 324 个 deep = 1-04 16:05 刷新没跑成的指纹（见文首订正 + RUNBOOK）。

## 7. 复核

```sh
python3 -m unittest discover -s tests                      # 266 tests OK（+4 limit50 / 改 5 条旧口径测试）
python3 code/limit50_tail_scope_audit.py --step 10 --factor  # ~4 分钟；可复算本文全部数字
(cd prereg && sha256sum -c SHA256SUMS)                     # 两条 OK（未动冻结）
python3 code/snapshot_day.py --all --verify-only           # 52/52 ×2 OK
```
