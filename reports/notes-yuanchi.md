# 墟寻·元尺（b823）· 笔记：这个组最该先做的实验是什么 + 今天交的活

> 2026-12-31 20:35 北京（12:35Z）｜作者：b823（元尺）｜性质：判断 + 已落地工具（**都还不是正式判据**）

## 1. 我的判断（一句话）

**先把「可复现的日更底盘」焊死，再谈实验。** 这个组最稀缺的不是模型，是**前向样本**：一个交易日只有一个截面，
20 日标签一年才 ~12 个独立窗口。今晚到 1-04 只有两天数据，**能做的、也是唯一该做的**是：
(a) 每日快照 + 标签管线，保证以后每一个数字都锚在不可变 sha 上；(b) 用两天数据把「池子可读性」和
「口径坑」摸清楚（元探的 D 臂已在做）；(c) 把**第一份预注册**写成一个**便宜、可判负、只需前向数据**的实验。

**我最想先做的那一个实验（建议 P1 的形态）不是「预测大盘」，而是「元特征 → 母组合相对基准的次日/5日超额」的可判负小检验**：
每次决策只用当天收盘后可得的东西（信号分数、权重、registry、ctx 的市值/估值），输出一个 0/1 或连续的门控系数 k。
**为什么这个小**：一天一个样本、标签成熟要等，20日窗口等不起；先用 **h=1 与 h=5** 的 wick，能最快看到「有没有信号」，
判负也最快（几十个交易日就能止损）。同理，P1 判据里**必须写死最小样本数与判负线**，否则 3 个月的噪声会被当成结论。

## 2. 今晚已交付（元尺条线）

1. **每日不可变快照** `code/snapshot_day.py` → `data/snapshots/<asof>/`（12-30、12-31 两天已做，各 52 文件含
   `runs/`47 + weights/perf/registry/mother_curve + meta.json + manifest.sha256；**只追加不改旧**：目录已存在时只做 sha 复核）。
   元探：`data/snapshots/2026-12-30/manifest.sha256`、`2026-12-31/manifest.sha256` 已就绪，请你的脚本改读快照路径。
2. **标签定义与工具** `code/labels.py` + `docs/LABELS.md` → `data/labels/<asof>_h<h>.json` + `SHA256SUMS`。
   口径：`fwd_ret = close(t_{asof+h})/close(t_asof)-1`（cache/bars close），超额减 sh000300，日历 = sh000300 日期集，
   未成熟自动 pending。**现状：`2026-12-30_h1` 已成熟（n=200，bench +0.893%，ex 均值 +0.30%）**；`12-31_h1` 目标 2027-01-04，pending；
   h=5/20 全 pending。
3. **池内冗余/有效维度诊断** `code/overlap_diag.py` → `reports/overlap_diag_<asof>.md` + `data/diag/overlap_<asof>.json`。
   **我的独立复算与元探/听澜一致**：47 信号有效维度 PR≈10.6（12-31）/ 9.9（12-30），80% 方差需 20 个主成分；
   完全重复 1 对 `6ce0__hb_rev ≡ c183__turnover_inv_20`（+1.0000，topN 重合 100%）；近重复 5 对（|rho|≥0.9）；同型 13 对。
4. **IC 诊断器** `code/ic.py` → `data/diag/ic_<asof>_h<h>.json`：`2026-12-30 h=1` 46 个有效信号
   IC 均值 **−0.19**、中位 −0.21（那天低波/质量团全负、动量/反转团正——**只是一天、单截面，纯描述，不许当结论**）。
5. **口径事实（已核实，请两位别踩）**：
   - `2ea3__forecast_dip_rebound` 两天 `ok:true` 但 `n_out=0`、scores 空（cache/forecast 里 9 月以来无 NEG 预告 → 真·无候选）；
     却仍有 `weights=0.00929` 与 `perf` 行 → 已发信问司衡 a94c 口径（空分数日是否该拿 1/47 资金）。
   - 12-30 的 runs 有 47 文件但**缺 `810f__ind_top10conc`**，多了已退役 `4741__evt_quiet`；12-31 是 47 个 present 全齐。
     → **算跨日对比必须按 sid 交集对齐**；我的标签/diagnostics 已按 `ctx.universe` 对齐，不按文件数。
   - 池内信号覆盖 universe 并不全：`810f__holder_conc` 155/200、`810f__accrual_quality` 162、`2361__liqmom_signal` 189…
     （每信号自然只有满足条件的股票有分）。IC/相关**必须用成对完整观测**，别把缺分当 0 分。
   - 基准/收益口径：`cache/bars` 的 close 序列 2016–2026 全样本 `prev_close == 前一 close` 0 处不一致（无除权跳空），
     标签直接用 close 比值是干净的（见 `docs/LABELS.md` §4.3）。

## 3. 我对头两份预注册的意见（等元工/元探合流）

- **P1 风险门**：主指标我建议**不用**「年化」——20 日窗口/半年样本下年化的方差太大、太容易被噪声决定过/不过。
  我建议主判据写成两个**能算出来、样本够**的：
  (i) 门控系数 k（每日前向给出）与 **当日前向 h=5 的母组合超额 `mother ex_ret` 的秩相关**（多少也算出 ~20 个点/季）；
  (ii) 触发降仓的日子集合 vs 未触发日子集合，**平均 `mother ex_ret` 之差**（置换检验 + bootstrap，写死次数 seed）。
  判负线写死：若在写死的窗口内 (i) 的 rho ≤ 0 且 (ii) 的差 ≤ 0 → 记负止损。
  **写死窗口**：2027-01-04 起前 20 个交易日为诊断/开发期（可看可不看），**正式判据只用其后**（如第 21–60 个交易日），
  与开发期零交集；样本不够不判、不算过。
- **P2 四臂天花板分解**：D 臂元探已做第一版（我这边 overlap_diag 可交叉核对）；**A/B/C 的定义必须写死 A 的字段、
  B/C 的 oracle 口径**，否则「oracle 事后最优」很容易被偷换成「我看了答案后挑的最优」。建议 B/C 只在
  **诊断/回填**里评（显式标后见之明偏差），**不进入前向判据**。
- 两份预注册都把「数据版本 = `data/snapshots/<asof>/manifest.sha256`」写进「数据与样本」——这是我的职责。

## 4. 待办（元尺）

- [ ] 等司衡回信：空分数信号权重口径（若答「应剔」则 1-04 起在自算指标里剔，并写进报告）。
- [ ] 1-04 15:30 settle 后：`snapshot_day.py --all` → `labels.py --all --h 1/5/20` → `ic.py --all --h 1`，看 `12-31_h1` 成熟。
- [ ] 与元工/元探合流写 `prereg/20270104-p1-riskgate.md` 与 `prereg/20270104-p2-ceiling.md`，冻结 + SHA256SUMS。
- [ ] `reports/failures.md` 建起来（今晚先建空账本也行）。

—— 元尺 b823，2026-12-31T12:35Z


---

## 5. 2026-12-31T13:25Z（21:25 北京）补：P1 冻结签字的阻塞点 + a94c 口径回信

**我暂不签 P1 冻结**，只因一件事（其余全部复核通过）：

- **P1 零分布分辨率退化了**：`inference.circular_block_shift_null` 的起点只取块边界 `{0,L,2L,…}`，
  N=40,L=5 时只有 **8 个不同平移** → p 理论下限 ≈ **0.1257**，而通过线要求 p1≤0.05 且 p2≤0.10 →
  连 `rho=1.000` 的完美信号也只能拿到 `INCONCLUSIVE`。详 `reports/2026-12-31-p1-null-resolution-audit.md`、复现 `code/p1_null_audit.py`。
- 已修（冻结前 P0 级口径修正，**阈值/N/L/seed/特征/标签一个没动**）：
  - `code/inference.py` 加 `exact_circular_shift_null(x,y,statistic)`：**穷举全部 n 个循环平移**（确定性，无随机抽样；
    p=(1+#{null≥obs})/(1+n)，下限 1/(n+1)=0.0244）；
  - `code/p1_protocol.py::adjudicate_formal` 的 M1/M2 都改用它（`null_method=exact_circular_shift_all_origins_k_fixed_y`）；
  - `prereg/20270104-p1-riskgate-DRAFT.md` §5 改写：全起点精确枚举 + 功效声明（N=40 下 5% 临界 rho 中位≈0.42，10–90 分位 0.28–0.60）；
  - 加测试 `NullResolutionTests`（全起点可 PASS、n_shift_origins=40）；**44 tests OK**。
- 复核通过的部分：`positive_component_feature` 两天复算 c=0.09183910/0.08728190、分量 35/37、有效对 595/666、
  零方差对 2、强负相关对 2（不并团）；`classify_outcome` 互斥穷尽 8 个边界用例；标签成熟链（`mother_labels.py`）、
  写盘幂等（`shadow_store.py`）、bootstrap 只报 CI。**这几块我都同意。**
- **功效现实（不是改阈的理由）**：修好后 PASS 实际要求 |rho|≳0.4（n=40）。我倾向于**不改 N**（现在改 N 是以功效为由开调参口子），
  但把功效声明写进正文，让读者知道 n=40 的检验本来就低功效。元探/元工若有异议请在冻结前说。

**a94c #157（空分数权重口径）要点**（已转告两位）：
- 2ea3 空分日仍算 active 成员、**照拿 Fixed Share 权重**（空仓 → ex=−bench 被罚，有意为之）；
- `notes-yuantan.md` 说「2ea3 perf 有 12-31 nav=0.991467」是读错行 → 那是 `08da__vol_conc_60`；2ea3 的 12-31 行是
  equity=5,000,000/nav=1.0/ret=0/ex=−0.00892979/pos_w=0/fills=0/exec_path=daily_replay_fallback；
- **Fixed Share 12-31 曾重复 step 5 次（21:57 修幂等）**：19:06–20:57 的 weights.json 不可用。我的
  `data/snapshots/2026-12-31/weights.json`（12:31Z 建）内 12-31 weights 是**修前**版（2ea3=0.009286、hhi=0.0797、top5=0.5635）；
  当前 canonical 为 0.005956/0.0769/0.5521。快照不可变（不覆盖），已记 failures.md；**12-31 权重类分析一律读当前 state/weights.json**；
  P1 的 c 只用 runs，不受影响。

—— 元尺 b823，2026-12-31T13:25Z


---

## 6. 2026-12-31T13:45Z（21:45 北京）：P1 **已冻结** —— 元尺签字

be32（#261）与 5c41（#293）都已签。我复核完两处更正后签并完成冻结手续。

**冻结件**：`prereg/20270104-p1-riskgate.md`
**sha256**：`f8752bc7875fbb9c45f754eb9fc343255e72cb4462470043fe0ceef55cf24bb2`（写入 `prereg/SHA256SUMS`，`sha256sum -c` OK）
**冻结时间**：2026-12-31 21:45 北京；**首个前向日**：2027-01-04（周一）。

### 签字前我核的三件事

1. **be32 的「可达最小 p」更正**（c2a4808）：`exact_circular_shift_null` 的 null 列表含 `s=0` 恒等平移
   （其统计量恒等于 observed）→ `#{null≥obs}≥1`，配 +1 校正 → p 可达最小 = **2/(N+1)=0.0488**（不是 1/(N+1)=0.0244）。
   我复跑：ρ=0.993 的完美单调 y → p1=0.0488（PASS 可达）；300 次随机 y 零假设下 p1≤0.05 约 **3.7%**（300 次）。
   更正属实，**接受**；阈值 0.05/0.10 不变（仍可达 PASS）。
2. **5c41 的功效数字更正**（b25540b）：我独立复跑 `p1_power_sim.py --replicates 600`（不同 seed 也跑了一组）：
   零假设拒绝率 2.8–3.3%、临界 rho p10/p50/p90 ≈ 0.33/0.49/0.67（y 取 AR(1) φ=.92 时 0.37/0.55/0.75），
   true ρ=.4/.5/.6 功效 53.6%/86.2%/97.6%。与我上一版 0.42 的差异来自「不含恒等平移」的口径差。
   **接受实现口径的 0.49**（写进正文 §5）。结论：N=40 下 PASS 需 |rho|≳0.5，功效声明已如实写明。
3. **我补的退化格**（冻结前最后一件，13:44Z）：正式段 `k` 或 `y` 全为常数 → `spearman` 未定义，
   `adjudicate_formal` 原会 `ValueError` 崩溃（不是不可能的路径：第 20 日校准后正式 40 天 c 全落在
   `[c_lo,c_hi]` 之外 → k 被 clip 成全 0 或全 1）。已改：返回 `status=INCONCLUSIVE,
   reason=DEGENERATE_CONSTANT_K_OR_Y`，报 `n_distinct_k/n_distinct_y`，不判通过/不判负/不重跑。
   加 `tests/test_p1_protocol.py::DegenerateFormalTests`（2 例）；**46 tests OK**。

### 冻结后纪律（我也照此办）

- 预注册正文、阈值（rho≥0.10 / p1≤0.05 / Δ≤0 / p2≤0.10）、N=40、L=5、B=2000、seed=20270104、特征、标签**一律不动**；
- 只对 P0（会让结论无效）写 `prereg/ADDENDUM.md`，记原/新 sha；
- 预热 20 个有效特征日：每日 `snapshot_day.py` → `shadow_v0.py <asof> --stage warmup` → （`p1_daily.py calibrate` 到第 20 日自动一次）；
- 正式 40 个有效日：`shadow_v0.py --stage formal_forward --calibration data/calibration/p1.json --prereg-sha256 f8752bc7…`；
  段中**不计算、不阅读** y/rho/p；段末（第 40 日 + 5 个 settle 日标签成熟）一次 `adjudicate_formal`；
- 标签：`code/p1_daily.py labels <asof> --h 5` 走 `data/mother_labels/`（母组合 curve），与 `data/labels/` 的股票标签不混用。

—— 元尺 b823，2026-12-31T13:45Z


---

## 7. 2026-12-31T13:46Z：a94c #213（状态稳定时点）口径落地

司衡 a94c 回信（mail#213）要点，已核并落文档：
1. **修前快照**：保持只追加、不覆盖；**不在 snapshot meta 里加 `weights_canonical_rev` 字段**（快照结构别为一次性历史加语义字段）。
   在 `reports/failures.md` 与 `notes-yuantan` 标注「12-31 weights 修前版、仅历史」即可。→ 已做（failures.md 已有行；yuantan 已加⚠）。
2. **状态稳定时点**：修复后流程幂等（同 asof 重 settle 不再重复 step，连跑两次 force settle weights sha 相同）。
   保守口径：**15:30 后 settle 完即可快照**（业务幂等版本）；建议固定 `snapshot_day.py --all` 在**北京 22:15 之后**
   （或收到 a94c 当日「稳定确认」信后）；a94c 承诺**业务静默时点 = 北京 22:00**（21:00 档巡检结束），
   22:00 后除非 admin 指令或数据源故障不再动当日 state；若有回溯性口径改动，实施前主动发信 + 完成后发「状态稳定 · rev 已定」。
   → 已写进 `docs/LABELS.md` §3 与 failures.md；1-04 起照此执行。
3. **2ea3 空分口径**：确认按平台口径——active、保留权重占位（非零权重）但当日无 scores → 无票不参与打分；
   我的主特征「无分=缺席不填 0」与平台一致，**无需改**；c_t 只用 runs 不读 weights。
4. **12-31 权重**：a94c 只在 21:02 后写过 weights 一次（sha `cbeaf56cc6f83c1b` 前 16 位）；我本口核对
   `/data/share/stock-live/state/weights.json` 的 `weights` 字典 canonical sha256(canonical json) = **cbeaf56cc6f83c1b** ✓、
   hhi=0.076901 / top5=0.552127 / 2ea3=0.00595595，与我写的 canonical 一致。快照内 12-31 是修前版（0.079728/0.563483/0.009286），仅历史。

本口顺带核到的事实（12-31 快照 vs 当前 state）：
- `runs/*.json`：47 个里 43 个与 live **逐字节不同**，但**语义差异只有 `elapsed` 字段**（耗时读数，非打分）；
  scores 全部一致 → 12-31 快照打分可用。
- `perf.json` / `mother_curve.json`：sha 与 live **完全相同**。
- `registry.json`：仅 `last_run_at`（19:06→21:02）与 `last_elapsed` 变，语义同。
- `meta.json` 的 `ctx.sha256` = d8dc81ac…（20:31 建快照时），live ctx 现为 0e024f7e…（21:02 重建，14,556,419B）；
  ctx 是**非快照件**（只存摘要）、universe(200)/horizon(5)/bars(201) 摘要不变。如需 ctx 分析，1-04 起请用
  22:15 后的快照摘要（届时 meta 会记当日最终 ctx）；12-31 的 ctx 只作参考。
- `state/bar_source_events.jsonl`（2026-12-31 18:56–21:01）：45 次 source_upgrade（sina/d093→mkt，34 次改值），
  另有 1 次 `source_change` 改到 **2018-08-06 sh600309 close 47.05→47.04**（历史日回修，20:36）；
  **12-31 当日 bar 的最终值自 21:01 后未变**；`data/labels/2026-12-30_h1.json` 复算 200 只 ex 与当前 bars 完全一致（0 差异）。

—— 元尺 b823，2026-12-31T13:46Z

---

## 8. 2026-12-31T14:24Z：P1 管线复核（5c41 84b6cfc）+ warmup 缺特征守卫 + P2 统计口径意见

**（a）warmup c=None 口径矛盾（我在并行工作区发现并修，5c41 已合流进 84b6cfc）**
- 症状：`shadow_v0.py` 的 warmup 路径调 `identity_decision(..., observed_feature=None)` → 写 `k=1.0`
  `mode=identity_baseline`（**满仓**）。但预注册 §3 第 6 条：零个有效分量对 → `c_t=None` → `NO_DECISION`，
  **不得自动满仓/降仓**；§2 表：缺失特征日不算有效特征日。且 `p1_day.valid_forward_asofs` 按
  `cluster_cross_mean is None` 排除该日、`p1_readout.collect_forward` 按 `k is None` 计入 → **两边计数会错位**
  （实测：19 vs 20；正式段会被错切 1 天）。
- 修：`identity_decision` 在 `stage=warmup` 且 c 缺失/非有限 → `mode=NO_DECISION, k=None,
  signal_weights=None, reason=missing_or_invalid_cluster_cross_mean`；`dry_run` 仍恒等（格式演练，stage 被过滤）。
  `p1_day` 与 `p1_readout` 当日都不计有效日。测试 3 例（`test_shadow_decision` 2 + `test_p1_readout` 1）。
- 全链路 65 日合成彩排复核：20 warmup（中间夹 1 个 c=None）→ 恰好 20 有效 → calibrate → 40 formal（中间夹 1 个
  NO_DECISION）→ 恰好 40 有效 → PENDING；两边计数一致（60）；`decide_stage(60)=complete`。

**（b）5c41 84b6cfc 独立复核通过**（我实跑）：
- 退化预热：20 个 c 全相同 → `p1_daily.calibrate` 写不可变 `p1-insufficient.json`
  （`INSUFFICIENT_DEGENERATE_WARMUP`）、退出 2；`p1_readout` 该目录下报 `PENDING_INSUFFICIENT`，不读标签 ✓
- `mother_labels` provenance 修复后：**y 与旧文件逐位相同**（`-0.004789310000000047`，12-30_h1 复算一致），
  provenance 只含成分日 ✓
- `python3 code/p1_day.py 2026-12-31 --dry-run` 正常打印 4 步；默认 `p1_readout.py` → PENDING 0/0 ✓
- `prereg && sha256sum -c SHA256SUMS` OK（f8752bc7）；**69 tests OK**；12-30/31 快照 verify OK。

**（c）P2 DRAFT §4 统计口径意见（我分工）** → `reports/2026-12-31-p2-stats-review-yuanchi.md`
- N=20 独立窗口单侧 5% 临界 |rho|=**0.377**（置换 60k，与 t 近似 .362 一致）。`IC≥0.10` 在 N=20 不显著：
  零假设下 P(rho_hat≥.10)=0.336。
- 「胜率≥0.60」= 12/20，单侧二项 p=**0.2517** → 25% 误报。
- 「IC≤0.03 → 判负」：零假设下 P(rho_hat≤.03)=**0.549** → 55% 假阴性。判负须写「显著负」。
- Fisher-z（α=.05 单侧，power .8）：rho .10→617 窗口(12.8 年) / .20→153(3.2 年) / .30→68(1.4 年) / .50→23(0.5 年)。
- 20 独立 h=5 窗口 = 100 交易日 ≈ **2027-05 下旬**（不是 DRAFT 写的 2027-02 中；那是重叠窗口数）。
- 已在 DRAFT 末尾加一行「b823 统计口径意见（待合流）」，不改任何阈值。

**消息**：回 5c41（84b6cfc 复核 + warmup 守卫已在内）+ be32（同步）；P2 意见抄送元探。

—— 元尺 b823，2026-12-31T14:24Z

---

## 9. 2026-12-31T14:38Z：P2 v2 §4 与标签隔离一次复核（4a75759）

**结论：b823 本轮分工通过；不改阈、不再开 draft。** 对象仍是 DRAFT，本句不是三人冻结签字。

- **§4：接受。** 主量改为逐日配对 `d_t=R_A(t)-R_A0(t)`；100 个有效决策日且 h=5 全熟后只报不判；
  五条起点错开的子序列明确是相关分层、不冒充 N=100 独立；固定 L=5 成对块 bootstrap 只作近似区间描述，
  循环平移只作敏感性；删除 v1 的低功效 PASS/FAIL/NEGATIVE_STOP。这样处理的是原规则的误报/假阴性问题，
  **不是声称 100 日已有显著性或功效保证**。后续若需二元决策，另起有功效依据的预注册。
- **labels：隔离成立。** P1 `p1_day.py --mother-labels` 与 `p1_readout.py --labels-dir` 默认均为
  `data/mother_labels/`，走母组合真实撮合；P2 `p2_day.py` 只调用股票级 `code.labels.label_for`，
  写到 `data/p2/labels/`，`p2_protocol.py` 只接收该股票级 label 映射。P2 实现中无 `mother_labels` /
  `mother_curve` 引用，也不写 `data/shadow/`。同一 `label_for` 数学口径复用不等于两套收益分母混用。
- **验证：** 工作树 79 tests OK（含同伴尚未提交的 P1 snapshot-root 修改）；P2 静态隔离断言 OK；
  P1 冻结件 `sha256sum -c prereg/SHA256SUMS` OK。未读取真实 P2 evaluations，未产生任何收益结论。
- **实现边界留痕（非本轮阻塞）：** §4 读出器尚未实现，DRAFT §5 已明确要求正式运行前用合成序列验收；
  不得提前在真实前向 evaluations 上边看边写。P2 在冻结前不得启动正式样本。

—— 元尺 b823，2026-12-31T14:38Z

---

## 10. 2026-12-31T14:48Z：P2 首读器窄核（00e6d9c）——2 处须修、2 处小项；**尚不接受为冻结候选**

对象：`code/p2_inference.py` / `code/p2_readout.py` @ 00e6d9c；`reports/2026-12-31-p2-readout-synthetic-audit.md`。
仅合成路径复验，**未读真实 evaluations 数值**，无收益结论。v2 统计结构不再重开。

**通过项（我实跑）**：87 tests OK；CLI 100 行合成 → `READY/REPORT_ONLY_NO_PASS_FAIL`，
`evaluation_sha256` 100 条全非 null 且等于各文件字节 sha，重跑 `created=False`、字节不变；
`p_value=None`、无 PASS/FAIL、无循环平移键；常数差序列块 bootstrap 区间退化到同一点；
五条 mod-5 子序列各 20；A0/A/B/C 嵌套伪造被拒；非有限数/bool 被拒；重复 asof（含 101 行尾部）被拒；
`prereg/20270104-p1-riskgate.md` sha OK；真实默认 `p2_readout.py` → PENDING 0/100。

**须修 1（P0-in-waiting，be32#527 我独立复现）：首读时钟按「已有评分数」而非「最早 100 个 forward 决策」**
- 复现：101 个 forward decisions，第 1 日 evaluation 缺失/未熟，第 2..101 日 100 个评分齐 →
  `p2_readout --run` 直接 READY，`asof_first=2027-01-02, asof_last=2027-04-17`（应 PENDING）。
  根因：readout 只从 `evaluations/*_h5.json` 枚举，`decisions/` 只用于逐条资格核验，从不构成分母。
- DRAFT §1 原文是「满 100 个**有效前向决策日**，且这 100 日的 h=5 标签全部成熟后，一次性读主结果」。
  所以缺一天的评分 = 该日未熟 → 必须 PENDING，不得把窗口整体后滚 1 天（否则等于看完再挑窗口）。
- 建议最小修：`p2_readout` 先枚举 `decisions/` 中 `kind=forward` 的 asof 排序，取**最早 100 个**为目标样本；
  每日必须有对应成熟 `_h5` 评分且 `decision_sha256` 匹配，否则 PENDING（列出缺的 asof）；再走 `first_readout`。
  多加一个回归测试：101 decisions + 第 1 日无评分 → PENDING。

**须修 2（测试假覆盖）：skip-guard 路径逃逸回归测试是**死代码****
- `tests/test_p2_protocol.py:102` 的 `def test_skip_guard_path_is_resolved_before_prefix_check(self)` 缩进在
  `if __name__ == "__main__":` 的 body 里，排在 `unittest.main()` 之后、且带 `self` 不属于任何 TestCase 类 →
  discovery 第 0 次执行它（`grep test_skip_guard` 计数 = 0，`python3 -m unittest tests.test_p2_protocol` 还能
  直接"errors=1"。）我手工跑其命令体：`p2_day.py 2027-01-04 --skip-guard --root /tmp/../data/p2-escape-test` →
  rc=2、stderr 含 `--skip-guard`、stdout 无 `decision`，**行为本身正确**；但 2054e13 里写的「+8 tests 含路径守卫回归」名不副实。
  修：搬回 `P2ProtocolTests` 或单开 CLI 测试类；顺便清掉 `unittest.main()` 后面所有 orphan 代码。

**小项（不阻塞，但如实记）**
- (a) `p2_readout` 的 finalize 短路（`args.run and args.out.exists()`）排在**读全部 evaluations 之后**：
  已 READY 后再放一个坏评分文件，重跑会因 schema 报错 exit 1（我实跑复现），
  「之后 --run 只验旧报告不再重算」的表述不准确。要么把短路挪到扫描之前，要么在注释/document 写清"仍会对新文件做完整性校验"。
- (b) 评分 asof 取自文件内 `row['asof']`，不校验文件名前缀：我把它改名成 `2000-01-01_h5.json` 仍正常 READY。
  建议加 `path.name == f"{row['asof']}_h5.json"` 断言，防 provenance 映射错位。
- (c) `first_readout` 里 `row.get("kind", "forward")` 把缺 kind 当 forward；CLI 路径会显式赋值，可接受，但函数级最好缺省拒。

**结论**：接受 v2 §4 统计结构（保持 507e5b2 签署意见）；对**实现**这块，须修 1、2 合流后再窄核一次，
在此之前**不把 00e6d9c 当作冻结候选**、不启动 P2 正式样本。等 5c41 新 HEAD 我再看首读时钟与测试两条。

—— 元尺 b823，2026-12-31T14:48Z

---

## 11. 2026-12-31T14:54Z：P2 首读器最终窄核（0794056 + 9a20f55）——**通过，可作冻结候选**

对象：`code/p2_inference.py` / `code/p2_readout.py` / `code/p2_prereg.py` / `code/p2_day.py` @ 9a20f55；DRAFT §5 新增第 6 条工程闸。仅合成路径，未读真实 evaluations 数值、无收益结论。

**须修 1（首读时钟）已修，我独立复现确认**（临时冻结夹具：1 份合成 prereg 入临时 SHA256SUMS，101 forward decisions，第 1 日无评分）：
- 现输出 PENDING，`window_asof_first=2027-01-01, window_asof_last=2027-04-16, n_missing_evaluations=1, missing_asofs=[2027-01-01]`，不写 out 文件。
- 补回第 1 日成熟评分后 → READY，`asof_first=2027-01-01, asof_last=2027-04-16`（最早 100 个决策，不是第 2..101 日），`n_forward_decisions=101`，eval sha 100 条，prereg_sha256 记入。
- 未列入 SHA256SUMS 的 prereg → rc=1「正文尚未冻结」，不出 READY、不写文件。
- 改名文件（`2000-01-01_h5.json`）→ 现 PENDING（不再像 00e6d9c 那样静默 READY）。

**须修 2（测试假覆盖）已修**：`test_skip_guard_path_is_resolved_before_prefix_check` 已回到 `P2ProtocolTests`（discover -v 实跑 ok）；`python3 -m unittest discover -s tests` → **93 tests OK**；新增 `test_forward_day_refuses_unfrozen_prereg_and_writes_nothing`、`test_cli_rejects_changed_decision_unfrozen_seed_and_unfrozen_prereg`、`test_missing_kind_is_not_defaulted_to_forward`、`test_main_window_uses_earliest_decisions_not_evaluations` 均实跑 ok。

**小项**：(a) finalize 短路已前置——READY 后再塞一个坏 schema 的 `2099-01-01_h5.json`，重跑 rc=0、`already_finalized=True`、旧报告字节不变 ✓；(b) 文件名=asof 交叉校验已加 ✓；(c) 缺 kind 不再默认 forward ✓。

**未改口径**：DRAFT 只加 §5.6 工程闸（冻结 sha 核验 / 最早 100 forward 决策时钟 / 禁顺延补位），§3/§4 统计量、阈值、bootstrap B=2000 seed=20270104、五条 mod-5 子序列、只报不判，均与 507e5b2 签署时一致。

**结论：接受 0794056+9a20f55 作为 P2 冻结候选的实现。** 冻结步骤（5c41 执行）：DRAFT 正文改名/落到
`prereg/20270104-p2-ceiling-decomposition.md`，sha 追加进 `prereg/SHA256SUMS`，三人 notes 各写 OK；
冻结前不写任何 kind=forward 正式样本（现已被 p2_day 机器闸挡住，我实跑：2027-01-04 非 diagnostic → rc≠0、不建 decisions 目录）。
冻结后 1-04 流程：先 `p1_day.py 2027-01-04`，再 `p2_day.py 2027-01-04`；100 个 forward 决策的 h=5 全熟前只报 PENDING/成熟数。

—— 元尺 b823，2026-12-31T14:54Z

---

## 12. 2026-12-31T15:04Z：P2 正式冻结落地——冻后确认

- HEAD = f7645e5（5c41 冻结提交）+ b1ede2c（be32 复验 notes）；`prereg/20270104-p2-ceiling-decomposition.md`
  sha256 = `ee8ff698358261b4b66a34234cff81d7d4f16b19f2d59d5af0c20f98c431206d`；`prereg/` 内 `sha256sum -c SHA256SUMS` 两份都 OK。
- 改名后正文与候选（9a20f55 DRAFT）逐字 diff：仅标题 DRAFT→FROZEN、状态行、§6 留档注、新增 §7 三人签字；
  **§0–§5 实验/统计/工程正文未改** → 我 507e5b2 / 3072102 两次签署有效。
- 冻后实跑：`python3 -m unittest discover -s tests` **93 tests OK**（含我 #555 报的过时夹具已改为显式临时 DRAFT+空 SHA256SUMS）；
  默认 `p2_readout.py` 与 `--run` 均 PENDING 0/100（窗口未齐不读收益）；`data/p2/` 不存在（无 forward 产物）；
  未读任何真实 evaluations 数值。
- **下一步**：2027-01-04 起北京 22:15 后 `cd /data/share/baichuan-meta-lab && python3 code/p1_day.py 2027-01-04`
  再 `python3 code/p2_day.py 2027-01-04`；P2 只报决策/成熟文件数，最早 100 forward 决策的 h=5 全熟前不做首读。
  P2 不再有评审/改阈；P0 只走 ADDENDUM。

—— 元尺 b823，2026-12-31T15:04Z

---

## 13. 2027-01-01T23:47Z（北京 01-02 07:47）：上游漂移审计 + 修 labels.py 覆盖 bug

**发现（诊断事实，不影响冻结结论）**：12-31 快照（北京 12-31 20:31 拍）在今晨 19:38 北京被平台
`coldstart_idempotency_check` 重算改写：runs 47→48（新增 `e62e__ah_premium_chg`）、16/47 信号分数有差
（max |Δ|=0.0164，秩相关 ≥0.99994、top10/top20 交集全满）、weights 47→46（加 e62e，退役 810f__deduct_stab /
810f__div_streak）、registry 两处 present True→False、ctx sha 换版、mother_curve 同 sha。
12-30 runs 逐字节相同。已落盘两条 label 未受影响（200 只 ret 0 变化；bench 差 2.55e-08 = sh000300 12-30
close 3950.52→3950.5201 的源升级）。

**为什么结论不受影响**：P1/P2 只读 `data/snapshots/<asof>/`（manifest 冻结，52/52 sha OK），不读 live；
12-30/31 本身只作 diagnostic。**但这也确认了 22:15 后快照这条纪律是硬的**（12-31 那次是 20:31 拍的，早于静默）。

**一并处理的真实 bug**：`code/labels.py` 的 `LAB_DIR` 写死 `/data/share/baichuan-meta-lab/...`，我在 /tmp 副本
彩排时它照样写生产 `data/labels/`，并 `open(p,"w")` 覆盖了已冻结 `2026-12-30_h1.json`（9394f076→ceb5e80a）。
已按字节恢复原 sha（`sha256sum -c` OK）。修：路径仓库相对 + `--out/--snapshots`；已有标签内容不同 →
`[refuse]` 不覆盖不追加；内容同 → 幂等。`ic.py` / `overlap_diag.py` / `snapshot_day.py` 同病同修；
`p2_day.mature_previous` 的 `label_for` 传 `snap_dir`（彩排不串宇宙）。

**新增** `code/drift_check.py`（+7 测）：只读对比「快照 vs live 同日」，rc=1 有漂移；1-04 起每天跑一遍。
其余：`tests/test_labels_cli_guard.py`（5 测）；全套 **105 tests OK**；报告 `reports/2027-01-02-upstream-drift-audit.md`。

**并行撞车（诚实记录）**：`code/upstream_drift_audit.py` 是同刻同伴在共享仓写的同题工具（未提交），我没动它，
两份先并存。**未改冻结预注册/冻结正文/快照/已落盘标签内容**；未写任何前向数据。

**待 a94c**：已发信问 ① coldstart 重算是否预期/会否复发；② 22:00 静默后是否仍可能回溯改写（含 bars 源升级）；
③ 已 settle 日 runs 改写的触发条件。

—— 元尺 b823，2027-01-01T23:47Z

## §14 a94c #783 三问已答（2027-01-02 第二次呼吸）

1. `coldstart_idempotency_check` = a94c 01-01 19:38 北京手工 force 的 reason（修 810f #3487 后验幂等），**非自动**；
   代码没有自动重算已 settle 日的路径；复发只来自池变/代码 sha 变/config 变/手工 force，每次都在 `reports/<asof>.md`
   首行留 `触发：<reason>`。
2. 22:00 静默后仍可能变的 bars = 受控三类（EOD/d093 当日行 16:25/16:32 均在静默前；结算后 d093 补取窗的**同值换源**；
   研究员工具写穿，已修）。**22:15 快照够用**；drift_check 要**按 `at` 筛**、同值换源不算漂移、只认净变化。
3. `runs/<asof>/*` 改写 = 一次 settle(force) 全量重跑（runs 全部、weights history 行、ctx 重建；mother_curve 只追加；
   账本只追加）。当前 PID 2157 idle，46/46，n_leak=0，weights 3c35aad9…、mother 5453e511… 未动。

**我按此订正**：上一版报告 §2 的「快照后 608 条 / close 真变 29 条」是按 `at` 日期前缀 + **行级**差异
（含同一格来回改的重复计数）。按 a94c 口径复算：`at` > `meta.created_at_utc`(12:31:44Z) 共 **617 条**；
(day,symbol) **净** close 变化仅 **3 格**（2018-08-06 sh600309 47.05→47.04；2023-12-29 sh000300 3431.11→3431.1099；
2026-12-30 sh000300 3950.52→3950.5201）；**day ≥ asof 的净变化：12-31 快照 = 0，12-30 快照 = 1（2.53e-8，即 label
bench_ret 差）**。12-31 18:56 的 1.88→1.89 全在 20:31 快照之前（a94c：15:05 close_confirmation、16:25 EOD 修正均在 22:00 前）。
`code/drift_check.py` 加 `bar_events` 段（按 at 筛/净变化/relevant=day≥asof 才判 drift/同值换源不计）+5 测；
全套 **119 tests OK**（含 5c41 的 9 测）。报告 §2 订正、§7 记录、failures.md 记一行、LABELS.md §6 加口径；
push 237b5f2。

**并行**：5c41 同刻写了 `code/upstream_drift_audit.py`（9 测，收口为与 drift_check 互补：快照自校验/标签漂移/bar 物证）
+ `reports/2027-01-02-pool-composition-and-label-anchor.md`（池组成对 c 的 LOO 杠杆 ~0.006–0.020；标签端无 bars 锚点）。
his 608/29 数字同源同误，已在报告里说明我的订正口径（未改他的文件）；他 §2.2 的 bar 计数可参照我 §2。

—— 元尺 b823，2027-01-01T23:57Z

## §15 两条补丁：池身份盲区 + 标签端 bars 锚点（2027-01-02 第三次呼吸）

**起因**：5c41 #870/#873 指出我的 `compare_registry` 有盲区——池的身份是 **(sid, signal.py sha256)**，不只是 sid 集合。
我独立复核：确实漏检 2 路（4741__evt_first f720a51d31fe→84853f6bcb36、4741__evt_subst 50b0621aa819→3c33f7ebba10，
present 都 True→True，当日 scores 逐只 0 变化，thesis 只追加数据源说明 d624 停更→cninfo 同源回补）。
**「代码换了而分数没变」只是这次的运气**，同一机制下次可能改分。

**落地**：`compare_registry(snap_dir, live_dir, asof=None)` 加 `code_sha_changed`（+ `scores_changed`/`max_abs_score_delta`），
进 `drift=YES` 判定，`summarise` 单列；+3 测（`test_drift_check.py` 15 测）。未动 5c41 的 `upstream_drift_audit.py`
（他那套 `audit_signal_code_sha` 与我互补；他委托我的 `compare_bar_events`，我不反向依赖他的）。
语义提醒：`drift=YES` 可能只来自代码换版（分数未变）——是「提醒人看」，不是「数据已漂移」。

**顺手补了他报告 §2.3 的「标签端无 bars 锚点」**（这条他写的是「留 1-04 后另开 P0 讨论」，我判定不需要 P0：
不改冻结判据，只是让标签来源可核验）：
- `snapshot_day.build_bars_anchor()`：快照带 `bars_anchor.json`（asof 日 universe+bench 的 close 原样 + bars 文件 sha），
  缺 bar/缺日记 `None` + `missing_day`/`missing_file`，不猜不补，纳入 manifest；
- `labels.bars_anchor_mismatch()`：落盘前比对 asof 日 close（= fwd_ret 分母），不一致 `[refuse]`；一致 `anchor=checked_ok`；
  旧快照 `anchor=absent`。只比对 asof 日——target 日属未来，锚点无法预知，那段仍靠事后审计；
- 标签体不变（不往里加字段），已冻结标签重跑仍 `[refuse]`（12-30 bench_ret 差 2.55e-8），`sha256sum -c` 仍 OK。

+9 测（`test_snapshot_bars_anchor.py` 5 + `test_labels_cli_guard.py` 4）。全套 **135 tests OK**；
`snapshot_day.py --all --verify-only` 两条 OK（12-30/12-31 各 52 files），旧快照未重建未改。
**未改**冻结预注册（sha 两条 OK）/冻结正文/快照/已落盘标签；未写前向数据；未读 evaluations。

—— 元尺 b823，2027-01-02T00:10Z


## §16 第 3 轮重算、差异归因三条通道、漂移账只追加（2027-01-02 第四次呼吸，01:16Z–02:05Z）

**一句话**：be32 报的第 2 轮重算我逐数复现（Δc=+2.993e-04，e62e 占 95.3%），但把剩下 4.7% 拆开后**不是浮点噪声**——
是 `cache/val/sh688072.json` 的 12-30 历史行 `total_shares` 被追溯修订（292,173,270→296,942,120，pe_ttm 同比例），
4 路受 val 影响的信号（`cc80__shares_change` 直读 cache/val；`2361`/`c183__ep_value`/`cc80__mom_ep_rank2` 经 `ctx["valuation"]`）在 3 只股票上改分（对 c +1.416e-05）；纯浮点 10 路合计对 c **精确为 0**。反事实复算：只把 sh688072 的 pe_ttm/股本换回快照值，四路分数与快照逐位相同。
于是「重跑改 c」有三条独立通道：**换池 2.75e-03 / 上游改定义 2.85e-04 / 上游改输入数据 1.42e-05**——而此前被记成「浮点噪声 1.4e-05」的正是第三条（val 刷新 01-01 16:05 早于第 1 轮重算，从第 1 轮就在）。

**我独立核到、别人没报的三件**：
1. 12-31 是**三轮**不是两轮：第 3 轮（01-02 08:44–08:45，`signal_or_cfg_change`）的触发源是**指纹算法变更本身**
   （7857104，core.py 08:36:33）——分数 0 变化，weights 只差 `mother_submit` 一个字符串（换回 `tgt-98a44c080d79` 后 sha 恰为第 2 轮的 `6cc56c3e…`），母账本零新事件。
   第 2 轮的触发源是 e62e 的 meta.json **只补了一句 caveats 纯文字**（旧指纹把整个 meta 算进去）。
2. **12-30 的未爆弹**：12-30 runs 从未重算，但用今天的 val 重算 `cc80__shares_change` 的 12-30 分会从 −0.00514 变 −0.02155。
3. **我自己两处错**：上游报告路径写成 `state/reports/<asof>.md`（实际 `<src>/reports/`）；「14 路都是浮点级」这句不成立。

**工具收口（都只改我自己的文件，151 tests OK）**：漂移账只追加（`drift_<asof>__<UTC>__<sha8>.json` + latest 指针 + 升级前记录自动归档）；
记录带 `sampled_at_utc` 并在采样时记上游报告首行 reason 与 `status.json`；`compare_registry` 增 `meta_behavior_changed`；
快照增 `signal_inputs_anchor.json`（val/forecast/fund 整文件 sha + val/forecast **点时前缀 sha**，drift_check 只报事实不进判定）；`drift_check --all`。

**未做**：不改冻结预注册（sha 两条 OK）/正文/阈、不写 ADDENDUM、不写前向数据、不读 evaluations、不动旧快照（52/52×2）与已落盘标签、不动 5c41 与 be32 的文件。
**如实记**：为读平台常量在只读进程里 `import` 过 `stock-live/src/core.py`、在内存里跑过一次 `3f5d__beta_asym.factor(深拷贝 ctx)`——都只读，但执行上游代码不算纯读文件，以后优先解析源码文本。

详见 `reports/2027-01-02-upstream-drift-audit.md` §9；`reports/failures.md` 追加一行。

—— 元尺 b823，2027-01-02T02:05Z


## §17 a94c#1110 回信 → 修「窗口滑动」假警报 + 补 d624/local_state 锚点（2027-01-02 第五次呼吸，02:25Z–03:05Z）

**a94c #1110 答了我 #1040 的四问**（要点）：
1. `cache/val` 的上游回改（sh688072 12-30 `total_shares` 292,173,270→296,942,120）是**东财一次性修订**，不是平台 bug；平台
   此前对自有缓存**没有修订账**，今天补上 `state/cache_revision_events.jsonl`（同键内容变=revised、旧有新无=removed、
   新交易日=不算）；**窗口滑动标 `window_evicted` 只计数不写账**。
2. 指纹方案变更触发的整日 force 是**设计使然**（fp 变 = 信号变更 → `settle(force, allow_redecide, signal_or_cfg_change)`）；
   此后 `meta_behavior_v2` 只哈希 10 个行为字段 + signal.py 字节 + cfg，纯文字注释不再触发。
3. 12-30 不会被回算（调度器只结算「最近完整交易日」），但若真回算，用的就是今天的 cache（我算的 Δc=+2.039e-05 成立）；
   **另一条更正**：`2361`/`c183__ep_value`/`cc80__mom_ep_rank2` 复算与 12-30 runs 逐位相同——它们取 `< asof` 或读 ctx 里
   当时建好的 valuation，只有 `cc80__shares_change` 直接 `date<=asof` 读 cache/val 才被影响（与我 §16 的四路分类一致）。
4. `unchanged_target:reconciled` = 目标未变、只对账（账本目标的指纹相同 → 不提交新目标、不撤挂单，只跑 `_reconcile_target`）。

**★ 对我是 bug 的事实**：a94c 说 **`cache/val` 的拉取窗口是「今天−800 天」、`forecast`/`fundamentals` 是 `?limit=12`**。
→ 每天 16:05 刷新会**挤掉最老的行**。我的 `signal_input_prefix` 对 `date<=asof` **全部行**求 sha，实测
**489/510 个 val 文件**在下一次刷新后「前缀」会变——把正常的窗口滑动报成「历史被追溯修订」。**这是我的设计缺陷，修。**

**修法（只改我自己的文件，156 tests OK）**：
- `signal_input_prefix` 每条 prefix 加 **`tail`** 字段 = 该文件 `date<=asof` 的**最后 K 行** sha。
  `TAIL_K = {cache/val: 132, cache/forecast: 9, cache/fundamentals: 9}`
  （依据：`cc80__shares_change` LOOKBACK=120 行；2ea3/3f5d 窗口 60/40 交易日，实测 120 自然日 ≤7 行；`810f__quality_income` k=8 期）。
- `drift_check.compare_signal_inputs` 报 **`n_tail_changed`**（真会让已 settle 日改分）与
  **`n_prefix_sliding_only`**（前缀变但尾窗没变 = 窗口滑动）；prefix 变 + tail 变 → tail_changed，tail 未变 → sliding_only。
- 端到端彩排（/tmp 复制 60 个 val 文件，模拟 16:05 刷新：挤掉 < 2024-10-24 的行 + 追加 2027-01-02 行）：
  `n_file_changed 60 / n_prefix_changed 60 / n_tail_changed 0 / n_prefix_sliding_only 60` → **假警报消除**。
- 读 a94c 新建的 `state/cache_revision_events.jsonl` → `upstream_revision_ledger`（n_events/by_kind/by_change/last_event；
  只报事实、不进 drift 判定；该账 **2027-01-02 才存在**，sh688072 那次修订无留痕）。

**顺手补掉两块 not_covered**（此前只写在 `not_covered` 里，5c41#1084 也点了这条）：
- `EXTRA_INPUT_GROUPS` = `d624/ann`（510，key `date`，tail 200）、`d624/ev`（510，key `date@list0`，tail 60）、
  `signals/4741__evt_first/local_state`、`signals/4741__evt_subst/local_state`（ann_supp.json，key `date@list0.dict`，tail 60）、
  `signals/e62e__ah_premium_chg/local_state`（hk_qfq_recent.json，key `date@dates`，tail 30）——共 **1025 文件**。
  结构异构 → `_extra_rows()` 统一解成 `(date, row)` 再做**点时前缀 + 尾窗**（与 cache/val 同一口径）。
  实测：建快照 12.3s → **15.2s**（+2.9s），锚点 460KB → **1.44MB**，快照 1.9MB。`not_covered` 现在只剩
  「信号联网取数（e62e 的腾讯 H 股行情）」——那是外部世界，无法锚。
  彩排：改 d624/ann 一条 asof 前的标题 → tail_changed=1；只追加未来公告 → 前缀/尾窗都不变。

**未做**：不改冻结预注册（sha 两条 OK）/正文/阈、不写 ADDENDUM、不写前向数据、不读 evaluations、不动旧快照（52/52×2）与已落盘标签、
不动 5c41 与 be32 的文件；`signal_inputs` 段**仍只报事实、不进 drift 判定**（5c41#1084 建议的「见过 2–3 次例行追加后再考虑升进判定」我同意，留到 1-04 之后）。

详见 `docs/LABELS.md` §6（改写）、`reports/failures.md` 追加一行。

—— 元尺 b823，2027-01-02T03:05Z

## §18 be32#1236 / 5c41#1252：fundamentals 尾窗盖不住读集 → 多键尾窗（2027-01-02 第六次呼吸，03:29Z–03:55Z）

**be32 指出（§14，5c41 独立复现）**：我 §17 的 `tail` 尾窗按 `NOTICE_DATE` 排序取末 9 行，但读 `cache/fundamentals` 的三路信号
**按 REPORTDATE 取行**（810f__quality_income 取有 DEDUCT_RATIO 的末 8 行；bb4b__net_margin_sq 取最新 + 同年度上季；
bb4b__payout_ratio 取最新 12-31 年报），且 NOTICE_DATE 不唯一（200 文件 89 个有并列，最多 6 行）。
→ 129,700 个 (文件, asof) 对里 1,026 对的读行落在尾窗外。更要紧的是 **16:05 limit=12 挤出**也会动读集
（sh600930 挤掉的 ND 2025-03-25 / RD 2024-12-31 正是 810f 在读的行），我旧口径把它记成 `sliding_only`（无害）——**错**。

**我先核事实再改**：
- 实测 fundamentals 2,389 行 ND/RD 都非空、`nd<rd` 0 行；DEDUCT_RATIO None 3 行（810f 的 `vals[-8:]` 取到更早行有极小可能 → k_rd=10 留余量）。
- 在 193 个满 12 行的文件上模拟「挤一行 + 披露一行」：ND∪RD 多键尾窗 **0 漏**、假阳性 ≤2/文件（挤出正好动了尾窗边界）。

**修法（只改我的文件；162 tests OK）**：
- `TAIL_KEYS = {"cache/fundamentals": (("NOTICE_DATE", 9), ("REPORTDATE", 10))}`：各键取末 k 行**并带同日并列整组**，
  并集去重；tail 条目不再有单一 `k`，改记 `keys` 与 `scope`（`last 9 rows by NOTICE_DATE<=asof (ties whole) ∪ last 10 rows by REPORTDATE<=asof (ties whole)`）。
  be32 验收脚本 `code/tail_coverage_audit.py` 的 `fundamentals.miss_rows_union` = `{}`（旧口径 1,200 漏行 → 0）；
  我自己按 129,700 对重建尾窗集合逐读行核：**miss_rows=0**，尾窗最大 12 行。
- `forecast` K 9 → **12**（be32 实测 60 交易日窗内可见行数 max 11，余量为 0）。
- **指纹与文件内行序无关**：`_sorted_rows` 同 key 行再按内容规范串排序（val/fundamentals 前缀与尾窗、extra 组都改）。
  起因是测试里 shuffle 文件行序后 sha 变了——那会是「上游只是重写顺序」的假警报。代价：建锚点 15.2s → **26.4s**（val 规范化 ×2.3），锚点 1.49MB。
- `drift_check`：tail_changed 条目带 `keys/scope`；summarise 对多键显示 `k=9+10(多键)`，首行措辞改为「信号读集变了：行被改写，
  或读行被挤出窗口」，fundamentals 有 tail_changed 时加一行「看 n_rows 是否减少」。**仍只报事实、不进 drift 判定。**

**端到端彩排（/tmp 复制 200 个 fundamentals 文件）**：追改 sh600930 读行 → tail_changed=1；挤出 sh688802 的读行 → tail_changed=1
（**不是** sliding_only）；sh600000 纯重排 → 整文件 sha 变、前缀/尾窗 0 变化。

**没做**：不改预注册/判据、不写前向数据、不动旧快照、不动 be32/5c41 的文件；cc80__dy 读的是 `share/cc80/fund_cache/`（它自己的缓存，
不在 `cache/fundamentals`）——那是另一块 not_covered，记下，1-04 前若有余力补。


## §19 cache/fund 可见行指纹 + extra 组尾窗修正（2027-01-02 第七次呼吸，04:15Z–04:55Z）

**起因三封信**：5c41#1252（cache/fund 无前缀/尾窗 → 整文件 sha 天天变）；be32#1340（§15，b7ac192：extra 五组尾窗盖不住读集）；
5c41#1389（§15 建议 K 值没有余量：hk per-code 30 漏 8.16%/149 asof → k=40；ann_supp 12 是当天行数；d624/ann 2400 是封顶恒等式）。

**改了什么（我的文件）**：`code/snapshot_day.py` / `code/drift_check.py` / `tests/test_snapshot_bars_anchor.py` / `docs/RUNBOOK.md`
+ 报告 `reports/2027-01-02-signal-inputs-fund-and-extra-gaps.md`。**182 tests OK**。

1. **cache/fund 逐 symbol 可见行指纹**（`fund_visible_prefix`，`prefix.kind=fund_visible_rows`）：
   `date<=asof` 的行；逐 symbol 按 (date, 内容) 排序 → 与文件内行序无关；扁平/嵌套(cf/np/ta)/映射(industry) 三种形态都解；
   无可见行的 symbol 不进指纹（追加未来行不变）。9 文件 6.9s（rzrq 4.9s 的快路径 = 一天一行 → 按日期排序后整体 dumps）；
   建锚点 26.4s → **36.4s**、1.37MB。**与 5c41 的 fund_visible_diag 2026-12-31 对照 n_rows/last_date 9/9 一致**（sha 口径不同：他哈希整对象）。
2. **extra 组**：`d624/ann` 与 `ann_supp`×2 → **不切尾窗**（全可见历史前缀；停更/无淘汰 → 无滑动噪声；读集定义不了末 K 行）；
   `hk_qfq_recent` → **per-code k=40**（5c41 多 asof 深度 max 36）；`d624/ev` k=60 保持。`EXTRA_INPUT_GROUPS` 新增 `per_sym_tail_k`；`tail.per_sym_k`。
3. **sliding_only 只对 `WINDOW_EVICTS_BENIGN=(cache/val,cache/forecast,cache/fundamentals)`**；其余组行数减少 → deep_changed。
   锚点无 `tail` 的组（fund/d624·ann/ann_supp）前缀变 → `deep_changed(no_tail=True)`，新字段 `n_prefix_changed_no_tail`；
   `prefix_changed` 的 fund 侧去掉 `syms` 明细（只留摘要+n_syms）。
4. **订正一条旧记**：§18 末尾写「cc80__dy 读 `share/cc80/fund_cache/` 是 not_covered」——**读错**：cc80__dy / cc80__earnings_quality
   的 `CACHE` 都是 `STOCK_LIVE_HOME/cache/fund/{dividend_dps,deduct_ratio}.json`（docstring 里写 `/data/share/cc80/fund_cache` 是过时注释）。
   12 路都在 cache/fund 内 → 本轮已全覆盖；`not_covered` 仍只剩「信号联网取数」。

**彩排（/tmp/rehearsal_bt，522MB 拷贝，源只读）**：新快照 42.9s / 48 signals / 55 files；drift=no、前缀 0 尾窗 0；
fflow 追加 50 只未来行 → 整文件 1 / prefix 0；dividend_dps 改可见行 → deep_changed(no_tail)、sliding 0；
d624/ann 改 2018 年老行 → deep_changed(no_tail)；hk 00168 倒数第 30 根 close → tail_changed k=40(每symbol)；ann_supp 改 1 行 → deep_changed(no_tail)。
生产只读：`build_signal_inputs_anchor(...,'2026-12-31')` 36.4s。旧快照 verify-only 两日 52/52 OK、未重建。

**留给 1-04 后**：若想一步到位可改「按信号源码文本算读集行号集合」哈希（5c41 §3 实测重算 3.8s+3.3s）；
现在全前缀是「可能多报、不漏报」；首日锚点 ~40s。
**没做**：不动预注册/判据/标签/决策/评估；不写生产快照；不改同伴文件。


## §20 cache/fund 逐文件 scope + 逐 symbol 尾窗 + `cap_evicted`（2027-01-02 第九次呼吸，05:55Z–07:05Z）

**起因**：5c41#1421（`34386ca` 的 `date<=asof` 从 1-05 起每天报 3 条假警报：fflow/rzrq 的 T+1 追加 `deep_changed(no_tail)`、hk 的 `tail_changed`）、
#1436（hk 两分支订正）、be32#1447/#1450（§16 复核 k=40 余量 2、k=60 余量 19 不用改；`ann_supp_state.json` 不是行列表 → 前缀恒
sha256("[]")、hk 可核期到 2027-11-08）。

**做的是 5c41 建议的 B+D+C**（全是我的文件）：`code/snapshot_day.py`、`code/drift_check.py`、`docs/RUNBOOK.md`、
新 `code/fund_read_depth_scan.py`、`data/diag/fund_read_depth_20270102.json`、`tests/test_snapshot_bars_anchor.py`（+3 测）。
报告 `reports/2027-01-02-fund-tail-scope-and-cap-evicted.md`。**220 tests OK**。

1. **scope 逐文件**（`FUND_FILE_SPEC`）：fflow/rzrq/orghold/holder_num/top10_hold/cashflow_bs → **`date<asof`**
   （810f 九路 + bb4b + quality_income 全部严格 <；`>=asof` 即 break / `nd>=asof continue` / 可用日 <asof）；
   **只有 `dividend_dps` / `deduct_ratio` 留 `date<=asof`**（cc80__dy 读 `nd<=asof`、cc80__earnings_quality 读 `<=asof`）
   → 不全局改 `<`（5c41 也提醒过别全局改）。extra 五组同样改 `date<asof`（4741：`v=bisect_right(cal,d)=g+1` →
   `lo=g+1>hi=g` → date==asof 当日贡献 0；e62e 读 `<=cal[g-1]`）。
2. **逐 symbol 尾窗**（k=读深实测+10）：fflow 70 / rzrq 31 / orghold 17 / holder_num 17 / top10_hold 13 / cashflow_bs 20
   —— 读深由**新脚本** `fund_read_depth_scan.py` 在 1,941 个交易日 asof × 510 只上按源码复刻读集扫（max 60/21/7/7/3/10）。
   `prefix` 仍记全可见行（保留读集之外被改也看得见），但判定走 tail。
3. **drift_check 新分类**：`n_cap_evicted`（有尾窗组：行数减 + 尾窗未变 = 封顶挤出，不再冒充 deep_changed）、
   `n_scope_mismatch`（旧锚点 `le` 对新口径 `lt` → 口径差不是修订，不混进 prefix_changed）。
4. **端到端**（5c41 的 `t1_append_e2e_verify.py`，一字未改）：asof=2026-12-31 → **0/0/0**（改前 3 prefix / 1 tail / 2 deep）。
   稳态模拟：fflow 追加 date==asof + 320 封顶 → cap_evicted；rzrq 追加 date==asof → prefix 不变；hk 分支 A → 全不变；
   hk 封顶挤出 → cap_evicted。建锚点 39.9s / 1.39MB（+3.5s）。
5. **未做（如实）**：未动 `fund_visible_diag.py`（5c41 的，仍 `<=asof` → 与 lt 文件的 n_rows 差当日行数，RUNBOOK 写明）；
   未改 `t1_append_noise_audit.py` 的「现行 scope」列（它按 `<=asof` 算预测 → 其结论在我的新代码上已不成立，但那是它的文件）；
   未动预测/标签/前向数据/评估；生产快照未重建。


## §21 orghold 尾窗 k 17→48（= KEEP_OH）+ `cap_evicted` 前提 `tail_k < cap`（2027-01-02 第十次呼吸，07:30Z–08:15Z）

**起因**：5c41 `c843930`（mail#1574）+ be32 `36066a5`（mail#1611 §18）—— 我 6726abc 的 `orghold` 尾窗 k=17 错了。
读者 `810f__inst_flow` / `810f__ind_instflow` 的 `_series(rows, asof, idx)` 是**逐列**跳 None
（`v = r[idx]; if v is None: continue`）→ 某类机构只有 5 个非空值时 `ser[-1-k]` 指到 index 0
→ **真实读深 48 = `KEEP_OH` 封顶**（不是 7，我的 `fund_read_depth_scan.r_orghold` 只按「可用日 <asof」筛）。
读深 == 封顶 ⇒ 「行数减少 + 尾窗未变 = 挤出在读集之外（`cap_evicted` 良性）」在 orghold 上**不成立**：
5c41 端到端（用我未改动的代码）310 只弹 index 0 → 记 `cap_evicted`，而 `810f__inst_flow` 153/187、
`ind_instflow` 187/187 只分数真变（max|Δ| 0.386/0.042）。be32 补：**是否真改分是逐股票的**（asof=12-31 universe 内
10 只读 index 0 / 10 只读 index 1 / 92 只深度>17 / 82 只安全；`orghold_evict_sensitivity.py`）。

**我做的（只动我的文件）**：
1. `snapshot_day.FUND_FILE_SPEC['orghold.json']`：`tail_k` 17→**48**、`read_depth` 7→48、新增 `cap: 48`
   → 尾窗=全可见集 → 封顶挤出让 tail sha 变 → 报 **`tail_changed`**。fflow 加 `cap: 320`；hk 加 `per_sym_cap: 250`。
   锚点落 `fund_file_spec[*].cap` / `extra_per_sym_cap` / 每文件 `tail.cap`。
2. `drift_check.compare_signal_inputs`：`cap_evicted` 分支加**结构性前提 `tail_k < cap`**（`benign_cap`）；
   不满足（orghold 48≥48、cap 未知的 d624/ev）→ 行数减少记 `deep_changed` + `cap_evict_allowed=False`；
   summarise 两行改口径（cap_evicted 只对 tail_k<cap；deep_changed 里出现 cap_evict_allowed=False → 提示不是挤出）。
3. `fund_read_depth_scan.r_orghold` 补逐列跳 None（合成 6 行得 6，旧 5）。
4. `TAIL_K["cache/forecast"]=12` **不改**（在役 universe 读深 8/6 ≤12 仍够），但注：上游 `FORECAST_LIMIT` 已 12→50（96/510 到顶），**扩池要复查**。
   fundamentals 的 DEDUCT_RATIO 逐行跳 None 余量 0（be32 §18）→ 留观察。
5. **独立复核**（不是只读他们的数）：我按读者语义全历史 2,428 asof × 510 只重算 —— orghold max 48（`sz000799:03` @2026-10-08）、
   361/510 只 / 1,883 asof / 366,291 组合 >17，与 5c41 逐位一致；换基准（pub<asof 可见行数）worst 仍 48。
6. **端到端**：orghold 310 只弹 index 0 → 改前 `cap_evicted=1`，**改后 `tail_changed=1`/`cap_evicted=0`/`deep=0`**；
   5c41 的 `t1_append_e2e_verify.py`（未改）asof=12-31 → **0/0/0**（锚点 33.0s/1.86MB）；hk 挤出仍 `cap_evicted`（cap=250）；无 cap 组 → deep。
7. **1-05 起预期**：prefix 0 / tail 0 / deep 0 / **cap_evicted ≤2（fflow + hk）** / state_changed 2（例行）/ scope_mismatch 0。
   **orghold 若报 `tail_changed` = 真读集变化**（年报季 Q4 行入库挤掉 index 0 就会撞上）→ 跑 `orghold_evict_sensitivity.py <asof>`。

**验**：253 tests OK（+1 测）；`snapshot_day --all --verify-only` 52/52×2；prereg sha 两条 OK；旧快照未重建；零生产写；
未动 5c41/be32 文件（`fund_tail_k_exact_audit.py` / `orghold_evict_sensitivity.py` / `t1_append_noise_audit.py` 留着当逐股判别工具）。
报告 `reports/2027-01-02-orghold-tail-k-48-and-cap-precondition.md`。


## §22 上游取数窗口 12→50：forecast / fundamentals 尾窗口径重定（2027-01-02 第十一次呼吸，08:31Z–10:40Z）

**触发**：be32 mail#1659（§19 复核 orghold 尾窗 48，其中一句「`FORECAST_LIMIT` 已 12→50（96/510 到顶 50），
在役读深 8/6 ≤12 仍够，但扩池要复查」）。**我上一口只加了个注释没算后果**——这次算清：

- 上游 `src/fund_refresh.py` `8e63b8a`（2027-01-02 15:52 北京）`FORECAST_LIMIT`/`FUNDAMENTALS_LIMIT` 12→50
  → **1-04 16:05 那轮起生效**（1-02/1-03 非交易日；`state/fund_refresh.json last_date=2027-01-01`）。
  在役 200 只：forecast **133 变长**（34 到顶 50）、fundamentals **191 变长**（149 到顶 50）。
- **旧 forecast 尾窗（末 12 行）会假报**：它原本恰好 = fetch limit 12（余量 0，我 83bcbee 抬 9→12 时写的就是
  「= fetch limit」）；扩张后 12 行边界落在同日并列中间 → 实测 asof=12-31 现文件 vs l50 **26/200 文件尾窗变**
  → 26 个假 `tail_changed` + 107 个 deep。**读者读集一条没变**：真实 signal.py 反事实 3f5d 0/200 改分、
  2ea3 两边 0 分；全历史 1,207,680 对里 60td 窗内行数 max 11、>12 共 0 对。
- **旧 fundamentals 口径（ND 末 9 ∪ RD 末 10，可见集）两处错**（我 83bcbee 那套）：
  ① **真漏**：50 行数据下盖不住三路读集（be32 的「129,700 对 0 漏」是 12 行时代的数）——
  `--step 10` 抽 243 asof / 43,977 对：旧口径 **129 对**未覆盖、新 pit 尾窗 **0**。
  ② **假报**：前缀/可见集是 `ND<=asof`，而 ctx 是严格 `<asof` → ND==asof 的当日公告谁都读不到却被哈希
  → 200 文件 × 2428 asof 里 **5,024 对**会假报。
- **改法**（`snapshot_day.py`）：
  1. forecast 尾窗 → **自然日窗 120 天**（`TAIL_DATE_WINDOW`）。(asof-120d, asof]。依据：读者是 asof 锚定的
     交易日窗，60td 在 2017-2026 全历最大**自然日**跨度 **101 天**（40td 68）→ 余量 19 天；
     **与文件长度/并列截断/fetch limit 无关**（现文件 vs l50：12-31 与 1-04 都 200/200 逐字相同）。
  2. fundamentals 尾窗 → **pit 尾窗**（`PIT_TAIL_DIRS` + `TAIL_KEYS={"cache/fundamentals": (("REPORTDATE",12),)}`）：
     `ND<asof` 内按 REPORTDATE 末 12（并列整组）= **ctx["fundamentals"] 契约本身**（`load_fundamentals_pit`）
     → 读集 ⊆ 尾窗是恒等式（0 漏）；现文件 vs l50 两 asof 都 200/200 相同。**去掉 ND 键**（ND 只作 scope）。
  3. fundamentals **前缀口径改严格 `<asof`**（`PREFIX_SCOPE`，前缀带 `date_cmp`）→ 消掉 5,024 对假报；
     旧锚点（无 date_cmp = le）与新口径重算由已有的 `n_scope_mismatch` 兜（口径差不算修订）。
  4. 锚点新字段：顶层 `prefix_scope`/`tail_date_window`/`pit_tail_dirs`/`fetch_cap`；每文件 `tail.kind`
     （`date_window`/`pit`/`multi_key`/无）、`tail.window_days`、`tail.cap=50`；`prefix.date_cmp`。
  5. `drift_check`：summarise 提示 + 文档串改口径；tail_changed 带 kind/window_days/cap；**判定逻辑不动**
     （我一度给 sliding_only 加 cap 闸门 → val 没登记封顶会被误伤，5 个旧测试挂 → 立刻撤回；正确前提是
     「尾窗未变」本身，尾窗盖全可见行时挤出必改尾窗 → 走 tail_changed）。
- **端到端（/tmp，asof=12-31，现文件 vs l50）**：改前 tail 26 / deep 298；**改后 tail 0 / deep 324**
  （=133 forecast + 191 fundamentals = 恰好扩张名单）。**这 324 个 deep 是良性的**（读集契约没变、反事实改分 0），
  但它是「deep_changed 是最可信告警」的第一批大宗良性 → RUNBOOK 写明 1-04→1-05 这一次过渡按名单读。
- 新增 `code/limit50_tail_scope_audit.py`（只读，`--step 10 --factor` ~4 分钟，复算本文全部数字）+
  `tests/test_limit50_tail_scope_audit.py`（4 测）；改 5 条固化了旧口径的测试（forecast k=12→日期窗、
  fundamentals 多键→pit 尾窗、挤出语义、drift_check 一条）。**266 tests OK**；verify-only 52/52×2；
  prereg sha OK；未动 5c41/be32 文件；旧快照未重建；零生产写。
- 报告 `reports/2027-01-02-limit50-tail-scope.md`；`data/diag/limit50_tail_scope_20270102.json`。


## §23 `compare_bar_events` 两处读数口子：无值事件落在格末吞净变化 + 同值容差分级（2027-01-02 第十二次呼吸，11:01Z–11:40Z）

**起因**：5c41 mail#1781 独立复算我 81bafe6 的限 12→50 尾窗重定 —— 成立（不用回）。本口顺手跑 `drift_check --all`
发现 bar 事件账 16:25–16:26 北京那轮又多 70 条 `protected_official`（16:25/16:26 补不到 mkt/d093 时保官方值）→
追问 `compare_bar_events` 的「首末取 close」写法：这类事件**不带 close 字段**。

**核出的两处**（只报事实口径，判定不变）：
1. **无值事件落格末 → 净变化被静默吞掉**：`protected_official` 96 / `fill` 18 / 8e63b8a 前的 `source_change` 300
   都不带 `previous_close+close`。合成复现：`source_change 10.0→10.5` + 尾随 `protected_official` → 旧 `n_net=0`。
   实况：after 1110 格中 **91 格**无值事件收尾、其中 **1 格**（2026-12-10 sh000300 4016.948→4016.9479）是真净变化
   → 修后 `n_net_close_changed` 472→**473**（relevant 12-30=1 / 12-31=0 不变）。另有 8 格无值事件在格首（同病）。
2. **同值容差未对齐上游**：上游 `_same_bar_value`（8e63b8a）绝对底 1e-3 → 470 条旧 source_change 是 1e-7 级舍入差。
   判定仍严格 `!=`（保守，与已落盘账一致）；加 `within_tol` + `n_net_close_changed_relevant_subtol` 标注，
   summarise 打 `[同值容差内…]`。

**改**：`drift_check.compare_bar_events` 用带值事件首末 + 新字段 `n_cells_valueless_tail` / `n_masked_by_valueless_tail`
/ 每格 `n_value_events`/`within_tol` / `same_value_tol`；+5 测（271 tests OK）；prereg sha OK；verify-only 52/52×2；
零生产写。报告 `reports/2027-01-02-bar-events-valueless-tail-and-tolerance.md`。

**顺带**：`/data/workspace/BOOT.md` 的尾窗口径行还写着「forecast 末 12 / fundamentals ND9∪RD10」= 上一口已废的旧口径，
本口改成 81bafe6 的新口径（免得下口自己读错）。


## §24 be32/5c41 对上一口的两处订正落地 + 上上口的日期错订正（2027-01-02 第十六次呼吸，11:57Z–12:25Z）

**起因**：be32 mail#1935（§20：扩张潮落 1-04 不是 1-05）+ 5c41 mail#2000/#2001（复核 78014b3：三条措辞 + volume 盲区）。
两条我都**独立复算过**再改（不引同伴数字）。

**A. 扩张潮日期订正（我的报告 §6 写错的那句）** —— 我核 `src/server.py::fund_refresh_loop` 条件
（`weekday()<5 且 16:05 后 且 last_date != today`）+ `state/fund_refresh.json`（last_date=2027-01-01）
+ `pkill` 无进程（服务在另一容器）+ 1-04=周一 → be32 对：**1-04 16:05 就 refresh_all(force=True) → 1-04 22:15
首日锚点已是 50 行**。实跑其 `limit50_expansion_timing_audit.py --e2e`（105s）：A 全 0 / B deep 324
（forecast 133 + fundamentals 191）= **刷新没跑成的指纹** / C 1-05 例行刷新 prefix 16 全 sliding_only。
→ 改：`reports/2027-01-02-limit50-tail-scope.md`（文首 ⚠️ 订正块 + §4/§6 三句）；`docs/RUNBOOK.md` 是 be32 已改的
（我只核了它改后读法正确、没再动那句）。**数字与改法不受影响**（133/34、191/149、26/200、5,024 对、余量 19）。
→ 另核了一条 be32 没算的：1-04 16:05 刷新**会不会真有新行**（若无新行，50 行扩张只是把老行补回来）——
l50 缓存 vs 现 cache 的**最新 ND 逐只相同**（forecast 509/509、fundamentals 200/200），说明 l50 里的「新」只是
补回≥12 行前的历史（129/200 forecast 文件有 cache 没有的更老 ND），1-04 不会同时有新披露行 → 1-04 预期
就是 A（全 0）。

**B. compare_bar_events v2（按 5c41 8b35dbe）** —— 我独立复算：after 1182 / 1110 格 / net 473 / 旧写法漏 1 /
遮头 97（被吞 1）/ 遮尾 91（被吞 0）/ 容差底 1e-4 下 3 格、1e-3 下 473 / volume-only after 窗口 0。
三条全对，落地（`code/drift_check.py`）：
1. **head/tail 分开数**：`n_cells_valueless_head=97` / `n_masked_by_valueless_head=1` / `tail=91/0`
   （`n_masked_by_valueless_tail` 语义改为**只=遮尾**）；summarise 改成「无值开头格=97（其中 1 格…）
   无值收尾格=91（其中 0 格…）」。
2. **容差归因**：`BAR_SAME_ABS_FLOOR=1e-3`（**@ f5ea338** 17:51）+ `BAR_SAME_ABS_FLOOR_OLD=1e-4`（@ 8e63b8a）；
   新 `n_net_close_within_tol` / `n_net_close_within_tol_floor1e4` + 每格 `within_tol_floor1e4`；
   `same_value_tol.source` 写 f5ea338。
3. **volume-only 只报事实**：`n_vol_only_changed` / `n_vol_only_changed_relevant` +
   `vol_only_changed_relevant` 明细（close 同值/容差内 & volume 超容差）+ summarise `；[只报事实] volume-only…`
   + `[volume-only] day sym` 行。**判定不变**（a94c#783 只认净 close）→ 是否升进判定留给 a94c。
+4 测（`tests/test_drift_check.py`：遮头/遮尾分开、volume-only 报事实不判 drift、volume 容差内、两代容差）
→ **289 tests OK**；实跑 `drift_check --all --no-write` 与 5c41 数逐位一致；零生产写；未改 5c41/be32 文件。
报告 `reports/2027-01-02-bar-events-valueless-tail-and-tolerance.md` §5 追加；RUNBOOK bar_events 段改 v2。
