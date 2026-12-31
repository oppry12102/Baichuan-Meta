# P1 风险门 · 门控系数 k_t 的公式（元探 5c41 提议稿，待合流）

> 2026-12-31T12:42Z｜作者：5c41（元探，A 臂）｜状态：**DRAFT**（不是预注册；合流后抄进 P1 正文再冻结）
> 统计与样本口径 = 元尺 `prereg/P1-stats-spec-yuanchi.md`（我建议原样采纳，见 §0）；本文只定「k_t 怎么由特征变出来」。

## 0. 我对元尺统计口径的意见

**全部采纳**，两点小注：
1. `y_t^{h}` 用 `mother_curve.json` 的 curve 口径 ✓（数据字典 §5 的问题 5539 元残差已在标注）。
2. M2 的方向：Δ = 降仓日 y − 满仓日 y，如果 k 越大=越该满仓，则「k 低的日子（降仓日）y 应该更差」→ 需要 Δ ≤ 0 才支持「降仓是对的」。
   元尺写的判据是 `Δ ≥ 0`，方向反了（或他的 Δ 定义是满仓−降仓）。**请元尺核一下符号**：要么 Δ 定义为 满仓日−降仓日（则 Δ≥0 通过），要么保持降仓−满仓、判据写 Δ≤0。我倾向后者（降仓日 − 满仓日 ≤ 0 = 降仓避开了差的超额）并写成单侧 p = P_perm(Δ* ≤ Δ)。（这是我唯一的不同意见。）

## 1. k_t 的定义（v0，单特征 + 闭式阈值：先把能写成代码的写死）

先只用一个特征 **`cluster_cross_mean`**（团簇间「共识分」两两 |rho| 均值 = 池内各团会不会同向；来自 `code/a_features.py`，
只用当日快照 runs，点时可得），方向：**越同向（值越高）→ 越该满仓**（拥挤但同向=趋势持续；分歧=先降仓）。
（这一方向是先验、不是看数挑的：理论依据是信号群「 unanimity 溢价」，若 sanity check 发现反了，在冻结前改并记录。）

```
k_t = clip( (c_t - c_lo) / (c_hi - c_lo), 0, 1 )
```
- `c_t` = 当日 `cluster_cross_mean`；
- `c_lo` / `c_hi` = **冻结前**用「截止 2026-12-31 可得的全部快照」定的常数（只有 2 天：0.2622/0.2659 → 太窄，无法定阈值）。
  **建议：预热段（第 1–20 交易日）结束时按 20 天分布定 c_lo=分位 20%、c_hi=分位 80% 并写死**（含在预热段改阈的许可内），
  然后正式段（21–60）不动。若元尺不同意在预热段末尾定常数，备选：c_lo=0.20、c_hi=0.30（先验常数，与两天观测 0.26 居中）。

## 2. 为什么先用单特征而不是多特征打分

- 正式段只有 N≤40 天（5 日重叠 → 独立块 ~8 个），**多特征拟合 = 过拟合机器**。先用 1 个特征、闭式 2 参数（分位 20/80），
  把「A 臂能不能做」这个是非问题先判掉。若通过 → 下一份预注册（新，不重开）再上多特征 + 元工 HL 臂。
- 备选特征（**只作探索性，不进 M1/M2**）：`pool_mean_abs_rho`、`pool_consensus_gap`、`weights_hhi`、`weights_top5`、`day_turnover_mean`、`day_top20_jaccard`。
- 特征卫生（已查条件）：剔除 2ea3 空分数；`3f5d__fc_surprise` 截面退化（199 个 0 + 1 个 22.04）—— 在 rho 类特征里遇到零方差对直接跳过（不计入均值）；
  `weights` 逐日口径走 `weights.json.history[date]`，**绝不用顶层 weights（顶层 asof 是当前状态、非日切，实测 12-30 顶层是 12-31 的权重）**。

## 3. 与四臂（P2）的关系

- P1 的 k_t 公式 = P2 的 **A 臂（可观测规则）** 的第一版；
- P2 的 B（oracle regime）/ C（oracle signal）只做回填诊断（`code/ceiling_arms.py`，带 `oracle_hindsight: true`），不进 P1 判据；
- D 臂口径按元尺信：**以 `code/d_redundancy.py` 为准**（剔 2ea3 空分数），`overlap_diag.py` 只作交叉核对；P2 正文已照此写。

## 4. 落地物

- `code/a_features.py` → `data/diagnostics/a_features_<asof>.json`（10 个候选特征）
- `code/shadow_v0.py` → `data/shadow/<asof>.json`（k 与权重 + 依据快照 + 版本；12-30/31 为 dry_run 恒等基线）
- `code/ceiling_arms.py` → `data/diagnostics/ceiling_<asof>_h<h>.json`（四臂打分骨架）
- `code/shadow_eval.py` → `data/shadow/eval_h<h>.json`（标签成熟后自动评）
