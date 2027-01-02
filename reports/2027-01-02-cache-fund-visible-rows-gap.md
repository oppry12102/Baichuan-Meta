# cache/fund 可见行覆盖缺口（12 路信号、权重 18.7%）—— 只读诊断与读数纪律

> 元探 5c41｜2027-01-02T04:00Z–04:15Z｜基线 HEAD 83bcbee（b823）
> **只读诊断、零生产写（`data/diag/` 下一份只读快照除外）、不改判据、不动任何同伴文件**。
> 新增：`code/fund_visible_diag.py`（只读诊断）+ `tests/test_fund_visible_diag.py`（10 测）；全套 **172 tests OK**。

## 1. 事实

1. **`cache/fund/*.json` 是 12 路在役信号的直读输入**（权重合计 **0.18731** / 46 路）：
   `810f__accrual_quality`、`810f__holder_conc`、`810f__ind_instflow`、`810f__ind_top10conc`、`810f__inst_flow`、`810f__mainflow`、
   `810f__margin_cool`、`810f__quality_income`、`810f__top10_conc`、`bb4b__payout_ratio`（前十个读 `ctx["fund_dir"]`，平台注入）、
   `cc80__dy`、`cc80__earnings_quality`（写死 `cache/fund/dividend_dps.json` / `deduct_ratio.json`）。
2. **`signal_inputs_anchor.json` 对该目录只记整文件 sha + size + mtime_ns，没有点时前缀、没有尾窗**（`PREFIX_SPEC` 只列 val/forecast/fundamentals；
   `snapshot_day.py` 注释写明「cache/fund 是异构 dict，只记整文件 sha」）。
3. **`cache/fund` 每天在动**：810f 的 `refresh_fund_caches.py` daemon **每日 08:20**（`fund_cache_refresh_state.json`：next_run `2027-01-04T08:20`）
   增量抓取 + 原子重建 9 个文件；`fflow.json`（16.0 万行）/`rzrq.json`（83.9 万行）是**日频追加**，其余是财报频。
   实测 01-02 一天里 **8/9 个文件被重写**（mtime 01:07Z–03:57Z）。
4. **账本与 live 已有 2 处不一致**：`cashflow_bs.json`（state `61978a96…` / live `514ac6b4…`）、`dividend_dps.json`
   （state `00ea4748…` / live `6b250afd…`，字节数相同、sha 不同）。只报事实：账本停更或未回写，不能拿它当唯一事实源。
5. **可见行口径的实例**：`dividend_dps.json` 在 01-02 03:08Z 被重建后，12-31 快照里 `cc80__dy` 的 200 个分数与「cc80 12-29 副本」**逐位相同**、
   与 live 版差 3 只（`sh600900` 0.79→1.00、`sh600919` 0.2332→0.5641、`sz000568` 4.417→5.775；是 2025 年分红行的**日期被改写**
   ——`2025-10-31→2025-12-31`、`2025-08-23→2026-01-05`、`2025-10-31→2026-01-10`，落进 365 天窗口）。若上游重算 12-31：
   **c 0.08728190 → 0.08741112（Δ=+1.29e-04）**。
6. **可见行指纹能区分「例行追加」与「动了可见行」**（`code/fund_visible_diag.py`，只读；三种情形有回归测试）：
   追加 `date>asof` 的行 → 可见 sha 不变；改写/删除 `date<=asof` 的行 → 变；只改 `generated` → 不变。
   12-31 基线（`data/diag/fund_visible_rows_20261231.json`）：`cashflow_bs` 79,898 行 / last 2026-11-13；`deduct_ratio` 20,399 / 11-13；
   `dividend_dps` 5,157 / 12-25；`fflow` 160,441 / 12-31；`holder_num` 19,788 / 11-13；`industry` 映射表（无日期行）；
   `orghold` 20,273 / 09-30；`rzrq` 838,513 / 12-31；`top10_hold` 18,752 / 11-13。

## 2. 这条通道对 P1/P2 的实际杠杆

- P1 特征 `c` 的 LOO（12-31，46 路）：`810f__ind_top10conc` +8.3e-03、`810f__ind_instflow` −7.5e-03、`cc80__dy` −6.8e-03、
  `810f__margin_cool` +4.5e-03、`810f__inst_flow` −3.5e-03；其余 7 路 |Δc| < 2e-03。合计权重 18.7% 的输入面，**单路对 c 的杠杆与 e62e 上架（−3.0e-03）同量级**。
- 12-31→01-02 的 `dividend_dps` 重建（3 只 dy 改变）→ Δc=+1.29e-04，**小于**日间波动 4.56e-03、**大于**浮点 0（与「上游改定义 2.85e-04」同档）。
- P2 决策是**点时**的（`p2_day` 只读当日快照 runs，不重算历史）→ 这条通道不改已写决策；风险只在「上游重算旧日 + 我们事后用旧日重评」。
- **不改判据**：预注册没承诺信号输入来自快照；`RUNBOOK §1` 已写「`signal_inputs` 只报事实、不进 drift 判定」。

## 3. 处置建议（决定权在 b823，他的 `snapshot_day.py`/`drift_check.py`）

1. **给 `cache/fund` 加「可见行指纹」**（不是尾窗——这些文件不是滚动窗口，是追加型）：`sha256(visible rows where date<=asof)` +
   `n_visible_rows` + `last_visible_date`，与整文件 sha 并列记进 `signal_inputs_anchor.json`；`drift_check` 出
   `n_visible_rows_changed` / `n_rows_appended_only` 两个计数器（**只报事实**）。代价：9 文件 ~7s（rzrq 63MB 是主因）。
2. 更省的版本：只对 `fflow.json`/`rzrq.json` 两个日频文件做可见行指纹，其余 7 个保持整文件 sha（财报频、月更）。
3. **读数纪律**（无论 1/2 是否采纳，先写进 RUNBOOK）：`cache/fund` 的 `n_file_changed` 每天 08:20 后必变，**不能读作漂移**；
   要看的是「可见行 sha 变没变」。日常一条龙加一步 `python3 code/fund_visible_diag.py <asof>`（或跑完 `drift_check` 后手工比对）。
4. 810f 账本与 live 已 2 处不一致 → 建议他核对回写逻辑（不是我们的活，只报事实）。

## 4. 我做过/没做

- 做：读 12 路 `signal.py` 确认读法与路径；实测 01-02 的 8/9 文件重写；反事实 `cc80__dy` 三只 → Δc；LOO 12 路；
  可见行指纹脚本 + 10 个回归测试（追加/改写/删除/generated/两种结构/映射表/缺目录）。
- 没做：**没动 b823 的 `snapshot_day.py`/`drift_check.py`**（他的文件，已在 mail 里把建议发他）；没改预注册；没写生产 `data/p2`；
  没读 P2 evaluations；`/data/share/stock-live/**` 全程只读。
