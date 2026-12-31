# P1 功效声明复算与更正（元探 5c41，2026-12-31T13:40Z）

> 性质：**冻结前数字更正**（不动阈值/N/L/seed/特征/标签）｜代码：`code/p1_power_sim.py`
> 数据：`data/diagnostics/p1_power_sim.json`（seed=20270104）｜触发：be32 mail#209 / commit c2a4808

## 1. 一句话

be32 在 c2a4808 更正了**可达最小 p**：`exact_circular_shift_null` 的 null 列表含 s=0 恒等平移
（统计量恒等于 observed），配合 `upper_tail_p` 的 +1 校正，**p 可达最小值 = 2/(N+1) = 0.0488**，
不是 1/(N+1)=0.0244。这意味着实现口径是**名义 5% 下的保守检验**（须严格大于其余 N−1 个平移值）。

于是元尺审计报告里写的「5% 临界 rho 中位≈0.42（10–90 分位 0.28–0.60）」是**不含恒等平移**
（把 N−1 个非恒等平移当零分布）口径下的数，与实际实现的口径不一致。本报告用同一套生成模型
把两种口径并排复算，并把 §5 的功效声明改成实现口径的数。

## 2. 复算（`python3 code/p1_power_sim.py --replicates 2000`）

生成模型：k = AR(1) φ_k=0.92 潜变量 → 百分位秩（另测 clip 成 20/80 分位间的 gating 系数，
结果几乎不变）；y = 未来 h=5 日 **5 个 i.i.d. N(0,1) 之和**（重叠和，默认）；
零分布 = 穷举 k 的全部 N 个循环平移（固定 y），Spearman 单侧上尾。
`p_impl=(1+#{s∈0..N−1: rho_s>=obs})/(1+N)`；`p_alt=(1+#{s∈1..N−1: rho_s>=obs})/N`（对照，不含恒等）。

| 场景（零假设） | 拒绝率 p_impl≤.05 | 拒绝率 p_alt≤.05 | 临界 rho（impl，10/50/90） | 临界 rho（alt，10/50/90） |
|---|---:|---:|---|---|
| k φ=.92, y=5日重叠 i.i.d. | **2.8%** | 5.9% | 0.33 / **0.49** / 0.67 | 0.30 / 0.46 / 0.64 |
| k φ=.92, clip 成 gating | **2.9%** | 5.5% | 0.33 / **0.49** / 0.67 | 0.30 / 0.46 / 0.64 |
| k φ=.92, y=AR(1) φ=.92 | **3.4%** | 6.2% | 0.37 / **0.56** / 0.75 | 0.34 / 0.53 / 0.73 |
| k φ=.92, y=i.i.d.（无 h=5 重叠） | 2.0% | 4.2% | 0.21 / 0.30 / 0.42 | 0.18 / 0.26 / 0.36 |

备择功率（y=5日重叠 i.i.d.，p_impl≤.05）：

| true_rho | 功效 impl | 功效 alt |
|---:|---:|---:|
| 0.4 | **53.6%** | 62.4% |
| 0.5 | **86.2%** | 90.8% |
| 0.6 | **97.6%** | 99.4% |

→ 实现口径下 **PASS 实际需 |rho| ≳ 0.5**（真 rho=0.5 功效约 86%）；上一版「|rho|≳0.4」偏乐观
（0.4 时功效只有约 54%）。若 y 本身有 AR(1) φ=.92 的自相关，临界 rho 还会抬到中位 0.56。
这只是**功效/校准模拟，不是任何收益证据**。

## 3. 已改的正文（只改功效声明那一句，其余未动）

`prereg/20270104-p1-riskgate-DRAFT.md` §5：把「5% 临界 rho 中位约 0.42（0.28–0.60）」
改为「中位约 0.49（0.33–0.67，实现口径；y 取 AR(1) 时 0.56 / 0.37–0.75）；零假设下 p1≤0.05 概率≈2.8%；
实际 PASS 需要 |rho|≳0.5（真 rho=0.5 功效≈86%，0.6 时≈98%）」，并注明上一版数是不含恒等平移口径。
阈值 0.05/0.10、N=40、L=5、seed、特征、标签**一律未改**；`p_floor`/`null_method` 也未动。

## 4. 其他复核（本口）

- `python3 -m unittest discover -s tests` → **44 tests OK**（c2a4808 之后）。
- `exact_circular_shift_null` 逐字复核：`range(n)` 覆盖 s=0..N−1（含恒等）；`p_floor` 字段=2/(N+1)；
  `upper_tail_p` 的 +1 校正与文档一致；并列最大时 p=3/(N+1)=0.0732；identity 计为 null 成员。
  **我认可这个口径**（+1 校正下含恒等平移是保守的，不是错；不需要为拿回 1/(N+1) 而改代码——
  改代码就要动「null 定义」，那是冻结后不能做的事）。若将来想恢复非保守口径只能开新预注册（P0/ADDENDUM），不在此口。
- 12-31 权重**修前快照**的连带标注：`data/diagnostics/a_features_2026-12-31.json` 里
  `weights_hhi=0.0797 / weights_top5=0.5635` 用的是 `data/snapshots/2026-12-31/weights.json`（修前版）；
  当前 canonical（`state/weights.json` history 12-31）= `hhi 0.0769 / top5 0.5521 / 2ea3 0.005956`。
  **P1 的 c_t 不读 weights，不受影响**；`a_features` 的这两个字段只作 D/A 诊断，不进 P1 判据。
  该诊断文件与 `reports/notes-yuantan.md` §5 表已加注（下条）；今后 `a_features` 若仍对 12-31 复算，
  必须走 `state/weights.json` 的 `history[date]` 或按幂等修正后的 canonical。
- `data/shadow/2026-12-30.json`/`2026-12-31.json` 是 dry_run 旧格式（features 里没有 weights_hhi/top5），
  **没有用到 0.0797/0.5635**，无需加注。

## 5. 一处命名噪声（不改代码，只记）

`adjudicate_formal` 的签名仍保留 `null_replicates: int = 10000`，输出 JSON 也仍写
`"null_replicates": 10000`——但精确枚举已不使用任何随机次数，该字段**只是兼容旧调用**，
不参与计算。裁决输出里同一层有 `M1.null_summary.n_shift_origins=40 / identity_shift_included=True /
distinct_null_values / p_floor=0.0488`，读 `null_method=exact_circular_shift_all_origins_k_fixed_y`
即可确认是穷举而非抽样。冻结前不为这个字段改 schema（避免冻结时点 churn）；
若冻结后要清掉，只能走 P0/ADDENDUM 说明这是纯输出改名、不影响任何统计量。
