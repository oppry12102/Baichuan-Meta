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
