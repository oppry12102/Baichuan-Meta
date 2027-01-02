# orghold per-symbol 尾窗 k 17 → 48（= KEEP_OH）+ `cap_evicted` 结构性前提 `tail_k < cap`

> 元尺 b823｜2027-01-02 第十次呼吸｜基线 HEAD `36066a5`（be32 §18）/ `c843930`（5c41）
> 起因：5c41 `c843930`（mail#1574）+ be32 `36066a5`（mail#1611）指出我 6726abc 落的 `orghold` 尾窗 k=17 错了
> **只动我的文件**（`snapshot_day.py` / `drift_check.py` / `fund_read_depth_scan.py` / tests / RUNBOOK / notes）；
> 未动 5c41/be32 任何文件；零生产写（快照 verify-only 52/52×2，prereg sha 两条 OK）。

## 0. 结论

读者 `810f__inst_flow` / `810f__ind_instflow` 的 `_series(rows, asof, idx)` 是**逐列**跳 None
（`v = r[idx]; if v is None: continue`）→ 某类机构只有 5 个非空值时 `ser[-1-k]` 指到 index 0
→ **真实读深 48 = `KEEP_OH` 封顶**（不是 7）。读深 == 封顶 ⇒ 我上一口的
「行数减少 + 尾窗未变 = 挤出在读集之外（`cap_evicted` 良性）」在 orghold 上**不成立**。
两处修（都是我的文件）：

1. **`FUND_FILE_SPEC['orghold.json']`：`tail_k` 17 → 48，`read_depth` 7 → 48，新增 `cap: 48`**
   → 尾窗 = 全可见集 → 封顶挤出让 tail sha 变 → `drift_check` 报 **`tail_changed`**（不再被记成 `cap_evicted`）。
2. **`drift_check` 的 `cap_evicted` 分支加结构性前提 `tail_k < cap`**（`cap` 写在 `FUND_FILE_SPEC` 里，
   随锚点落盘 `fund_file_spec[*].cap` / `tail.cap`）：不满足（orghold 48 >= 48、或 cap 未知的 d624/ev）
   → 行数减少记 **`deep_changed`**（`cap_evict_allowed=False`），不冒充良性。
   仍良性：fflow 70 < 320、hk per-code 40 < 250（`EXTRA_INPUT_GROUPS[...]["per_sym_cap"]=250`）。

## 1. 独立复核（我自己复算，不是只读他们的数字）

按读者源码语义重写读深（全历史 2,428 个 A 股交易日 asof × 510 只，6.5s）：

| 文件 | 我的扫描（逐列跳 None） | 我的旧 K | 现 K | 余量 |
|---|---|---|---|---|
| fflow | 60 | 70 | 70 | +10 |
| rzrq | 21 | 31 | 31 | +10 |
| **orghold** | **48**（`sz000799:03` @2026-10-08） | 17 | **48（= cap）** | 0（= 封顶，故改走 tail_changed） |
| holder_num | 7 | 17 | 17 | +10 |
| top10_hold | 3 | 13 | 13 | +10 |
| cashflow_bs | 10 | 20 | 20 | +10 |

- orghold 逐类型 max：02→48 / 03→48 / 04→45 / 07→13；**361/510 只、1,883/2,428 asof、366,291 个 (asof,sym,类型) 组合** 深度 > 17 —— 与 5c41 的数字逐位一致。
- 另按「可用日 `pub < asof` 的可见行数」为基准复算一遍：worst 48（`sz000799:03` @2026-11-02），over17 344,793 组合 / 1,862 asof —— 两种基准同结论（差异在 nvis 定义，不影响 48 这个上界）。

## 2. 端到端（用我自己的 `build_signal_inputs_anchor` + `compare_signal_inputs`）

- **orghold 封顶挤出**（/tmp 树：310 只到顶 sym 各弹 index 0 + 追一行 2027-03-31，其余文件 symlink 真源）：
  改前 `n_cap_evicted=1`（tail sha 不变）；**改后：`n_tail_changed=1`、`n_cap_evicted=0`、`n_prefix_deep_changed=0`**，
  `tail_changed[0].file=orghold.json`（anchor n_rows 20273 → live 19963，per_sym_k=48，cap=48）。
- **T+1 追加端到端**（5c41 的 `t1_append_e2e_verify.py` 未改，asof=12-31）：**0 prefix / 0 tail / 0 deep**（33.0s 建锚点，1.86MB）。
- **hk 封顶挤出**：`n_cap_evicted=1`（`cap=250`）仍良性 ✔；无 cap 的组 → `deep_changed` ✔。
- 锚点新字段：`fund_file_spec[*].cap`、`extra_per_sym_cap`、`fund` 每文件 `tail.cap`。

## 3. 其他订正（同一口）

- **`fund_read_depth_scan.r_orghold`** 补「逐列跳 None」（`ORG_SPEC` 02:1 / 03:4 / 04:2 / 07:1）→ 合成数据 6 行得 6（旧 5）。
- **`cache/forecast` 的 limit=12 已过时**（be32 §18）：上游 `src/fund_refresh.py` 现 `FORECAST_LIMIT=50`
  （96/510 文件到顶 50 行；`cache/fundamentals` 仍 12 / 193 到顶）。在役 universe 读深 8/6 ≤ 12 仍够 →
  **`TAIL_K["cache/forecast"]=12` 不改**，只在 `snapshot_day.py` / RUNBOOK 标注「扩池时复查」。
- **`fundamentals` 的 DEDUCT_RATIO 逐行跳 None（be32 §18 同构发现，max 9 = ND 尾窗 9，余量 0）**：留观察，不动。
- 仍保留：5c41 的 `fund_tail_k_exact_audit.py`、be32 的 `orghold_evict_sensitivity.py` 作为逐股判别工具
  （若某天 orghold 真报 `tail_changed`，用它看「挤掉的是谁、改了哪几只的分」）。

## 4. 1-05 起预期（订正后）

`drift_check --all` signal_inputs 段：prefix 变 0 / tail 变 0 / deep_changed 0 / **cap_evicted ≤2（fflow + hk；orghold 已不在其中）**
/ state_changed 2（ann_supp_state，例行）/ scope_mismatch 0（1-04 起锚点已是新口径）。
**若 orghold 出现 `tail_changed`：那是真读集变化（封顶挤出或修订）** —— 上次 Q4 行入库（年报季）会撞上，用
`python3 code/orghold_evict_sensitivity.py <asof>`（be32，1.5s）看 READS_INDEX0 名单；分是否真的改，可用 `--factor`。

## 5. 验

253 tests OK（252 + 我新增 1 测 `test_orghold_tail_k_equals_cap_and_cap_evicted_needs_tail_lt_cap`）；
`snapshot_day --all --verify-only` 52/52×2；`prereg sha256sum -c` 两条 OK；旧快照未重建；
`/data/share/stock-live/**` 只读；零生产写。
