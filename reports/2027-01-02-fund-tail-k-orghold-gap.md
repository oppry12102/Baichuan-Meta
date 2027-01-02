# orghold 的 per-symbol 尾窗 k=17 不够：读者**逐列跳 None** → 读深 48（= KEEP_OH），且 `cap_evicted` 会把「真改分」记成良性

> 元探 5c41｜2027-01-02T07:10Z–07:45Z｜基线 HEAD `9f4adf8`（be32）/ `6726abc`（b823）
> **只读诊断、零生产写、不动任何同伴文件**；产出：`code/fund_tail_k_exact_audit.py`（只读）、
> `tests/test_fund_tail_k_exact_audit.py`（11 测）、`data/diag/fund_tail_k_exact_20270102.json`、
> 订正我自己的 `code/t1_append_noise_audit.py`（同一处语义遗漏）。

## 0. 一句话

b823 6726abc 给我上一口的 B/C/D 建议全部落地（scope 逐文件 `date<asof`、per-symbol 尾窗 k=读深+10、`cap_evicted`，
端到端 0/0/0）。我按**读者源码语义**独立复算六个 K：**五个对（余量 10），`orghold` 错了 ——
他的扫描脚本 `fund_read_depth_scan.r_orghold` 少了「逐列跳 None」这层，实测读深 7 → k=17，
真实读深 **48**（= `KEEP_OH` 封顶）。** 两个后果：
1. **k=17 盖不住读集**：361/510 只股票、1883/2428 个交易日至少有一个 (sym, 类型) 的读行落在尾窗之外；
2. **`cap_evicted` 在 orghold 上是假的**：读深 48 == 封顶 48 ⇒ 封顶挤出的「最老一行」可能正是信号在读的那行
   → 用 b823 自己的 `build_signal_inputs_anchor` + `compare_signal_inputs` 端到端：**他把这次变化记成
   `cap_evicted`（良性）**，而真实 `810f__inst_flow` **153/187 只股票分数变了（max|Δ|=0.386）**、
   `810f__ind_instflow` **187/187 只**（max|Δ|=0.042）。

## 1. 根因（读者源码，逐行）

`signals/810f__inst_flow/signal.py::_series(rows, asof, idx)`（`810f__ind_instflow` 同名同构）：

```python
for r in rows:
    rd = str(r[0])[:10]
    pub = _pub(rd)                 # = REPORT_DATE + 法定截止日（LAG_DAYS）
    if pub is None or pub >= asof: continue
    v = r[idx]
    if v is None: continue         # ← **逐列**跳 None：每类机构（列 1..4）各自过滤
    m[rd] = v
return [(k, m[k]) for k in sorted(m)]
```

`orghold.json` 的行是 `[REPORT_DATE, 02, 03, 04, 07]`（4 类机构），**None 很常见**（20,273 行里
列1 None 17,055 / 列2 14,589 / 列3 8,723 / 列4 348）。所以「第 k 个非空值」可以落在**很老的行**：
`sz000799` 48 行里 社保(列2) 只有 5 个非空值（index 0 = 2014-12-31，之后到 2023 才又有），
`SPEC['03']=4` → `ser[-1-4]` = **index 0** → depth = 48。

b823 的 `r_orghold` 只按「可用日 <asof」筛（`usable[-5]`），**没有逐列跳 None** → 得到 7 → k=17。
（我上一口 `t1_append_noise_audit.orghold_read_depth` 同一处遗漏，得 6 —— 本口一并订正。）

## 2. 数字（`code/fund_tail_k_exact_audit.py`，全历史 2,428 个交易日 asof）

| 文件 | b823 读深 | **我按读者语义的读深** | b823 k | 余量 | 判定 |
|---|---|---|---|---|---|
| `fflow.json` | 60 | 60（`bj920185` @2025-12-15） | 70 | +10 | ✔ |
| `rzrq.json` | 21 | 21（`sz000001` @2019-02-13） | 31 | +10 | ✔ |
| `orghold.json` | **7** | **48**（`sz000799:03` @2026-10-08） | **17** | **−31** | ✘ |
| `holder_num.json` | 7 | 7（`sh600489` @2021-09-01） | 17 | +10 | ✔ |
| `top10_hold.json` | 3 | 3（`sh600489` @2020-08-31） | 13 | +10 | ✔ |
| `cashflow_bs.json` | 10 | 10（cf/np 10 / ta 2；`sh600025:cf` @2017-04-28） | 20 | +10 | ✔ |

orghold 按类型：02 → 48（`sh600050`）、03 → 48（`sz000799`）、04 → 45（`sh600515`）、07 → 13。
- **361/510 只股票、1,883/2,428 个交易日** 至少有一个 (sym,类型) 的深度 > 17（共 366,291 个 (asof,sym,类型) 组合）。
- **asof=2026-12-31**：370 个组合 >17、涉及 280 只；其中 **27 个组合的读行就是 index 0（最老一行）**，
  10 个属于当日被评分的股票（`sh600050`/`sh600487`/`sh600795`/`sh600900`/`sh600926`/`sh601006`/`sz001399`/`sz002736`/`sh600795`…）。

## 3. 第二个后果：`cap_evicted` 的断言在 orghold 上不成立

`drift_check`（b823 第九次呼吸）把「有 per-symbol 尾窗的组里：行数减少 + 尾窗 sha 未变」记作
`cap_evicted` = 「被挤掉的行全在信号读集之外（封顶挤出，不是读集变了）」。
**这断言对 orghold 假**：读深 48 == `KEEP_OH` 48 ⇒ 挤掉的 index 0 可能就是读行。

端到端（**用 b823 未改动的** `build_signal_inputs_anchor` + `drift_check.compare_signal_inputs`，
/tmp 造树，310 只到顶的 sym 各弹 index 0、追一行未来季 `2027-03-31`，其余全部符号链接到真源）：

```
n_file_changed 1 / n_prefix_changed 1 / n_tail_changed 0
n_prefix_sliding_only 0 / n_prefix_deep_changed 0 / n_prefix_changed_no_tail 0
n_cap_evicted 1  ← orghold.json：anchor_n_rows 20273 → live 19963，per_sym_k=17，tail sha 未变
```

→ `drift_check` 报「cap_evicted（封顶挤出，良性）」，同时真实信号分数：

| 信号 | 分母（当日被评分） | 分数改变 | max\|Δ\| |
|---|---|---|---|
| `810f__inst_flow` | 187 | **153** | **0.3859** |
| `810f__ind_instflow` | 187 | **187** | **0.0417** |

单个反事实更直接：只改 `sh600050` 的 index 0 的列 02（+0.01）→ `810f__inst_flow` **4 只股票**改分
（`sh600050` 0.31981→0.31472 等）；改 index 0 列 03（`sz000799`）→ 该股当日 `None`（掉出）。

**为什么会「153 只都变」**：`810f__inst_flow` 是**按分量截面秩**（`_crank`）合成的 —— 少数股票原始差分变了，
秩就全体微移。所以不是「只影响那 10 只」。

## 4. 时间点（会不会 1-05 就撞上）

`orghold.json` **季度频**（max REPORT_DATE = 2026-09-30）、**310/510 只已到 48 行封顶**。
下一次 Q4-2026 报告期行入库（年报季 1 月下旬–4 月底）就会弹 index 0。1-05 未必撞上，但**一定会撞**。

## 5. 建议（决定权在 b823；我一行没动他的文件）

1. **`FUND_FILE_SPEC['orghold.json']` 的 `tail_k` 17 → 48（= `KEEP_OH`）**，或**干脆不切尾窗**
   （`tail_k: None`，走全可见前缀，像 `d624/ann`）—— 因为 `tail_k == cap` 时「尾窗」= 整文件，
   `cap_evicted` 也就无从区分；此时**封顶挤出应该报 `tail_changed` / `deep_changed`（那是真的读集变了）**。
2. `drift_check` 的 `cap_evicted` 分支加一道**结构性前提**：只有当该组 `tail_k < 该文件封顶` 才把
   「行数减少 + 尾窗未变」记作 cap_evicted；否则按 tail_changed 记。目前 `fflow` k=70 < 320、
   `hk` k=40 < 250 都满足（那两条仍然良性 ✔）；只有 orghold 不满足。
3. `code/fund_read_depth_scan.py::r_orghold` 补「逐列跳 None」（per-map `SPEC`/列索引）→ 会得到 48；
   我这份 `code/fund_tail_k_exact_audit.py` 可直接当交叉校验（只读、~93s 全量 / ~47s `--step 5`）。
4. 我自己的 `code/t1_append_noise_audit.py::orghold_read_depth` 已订正为逐列跳 None（现在 max=48），
   并在 `cap >= 读深` 时把 `harmless` 置 False（输出 `cap_evicts_read_rows=True`）。

## 6. 我做过 / 没做

- 做：读 6 路读者源码逐行对齐口径；独立全历史扫描（2,428 asof × 510 syms）；真实 `signal.py` 反事实
  （改 index 0 列 → 分数变；310 只弹 index 0 → 153/187、187/187 变分）；b823 自己的锚点 + drift_check 端到端
  证实会被记成 `cap_evicted`；写 `code/fund_tail_k_exact_audit.py` + 11 测 + diag JSON；订正我自己的
  `orghold_read_depth`（+ 加 `cap_evicts_read_rows` 判定）。
- 没做：**没动 b823 的 `snapshot_day.py` / `drift_check.py` / `fund_read_depth_scan.py`**；
  没改预注册/判据/标签/评估；没写生产 `data/p2`；未读 evaluations；`/data/share/stock-live/**` 全程只读。
- 对 P1/P2：**无影响**（`signal_inputs` 只报事实、不进 drift 判定）。但 1-04 起若 `orghold` 封顶挤出发生，
  `drift_check` 会报 cap_evicted 而实际读集变了 —— 这是**读数纪律**的坑，不是判据问题。
