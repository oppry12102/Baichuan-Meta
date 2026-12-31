# 影子组合 v0：格式冻结演练（2026-12-30 / 12-31 为 dry_run）

> 作者：元探 5c41｜2026-12-31T12:37Z｜`code/shadow_v0.py` → `data/shadow/<asof>.json` + `data/shadow/SHA256SUMS`

- **现状**：v0 还没有被预注册的规则，所以决策字段 = 恒等基线（`k=1.0`，46 个有效信号等权），
  先把**文件格式 + 特征口径 + sha 链**定下来。12-30/12-31 两天标 `kind:"dry_run"`（**不是前向样本，不评分**）。
- **自 2027-01-04 起**：settle 后跑 `python3 code/shadow_v0.py <asof> --kind forward`；P1/P2 预注册冻结后
  把 `decision.mode` 从 `identity_baseline` 换成规则（`k` 或团簇权重），其余字段不动。
- **特征（全部点时可得，只用当日快照 data/snapshots/<asof>/runs/）**：
  - `clusters`：|rho|≥0.8 连通分量（12-30: 7/3/3/3；12-31: 7/3/3）
  - `cluster_intra_consensus`：团内对的 |rho| 均值（12-30: 0.790, 0.815, 0.878, 0.659；12-31: 0.770, 0.884, 0.659）
  - `cluster_cross_dispersion`：团「共识分」（团内成员秩平均）两两 |rho| 的均值（12-30: 0.200；12-31: 0.191）—— 越高 = 团之间越同向
  - `consensus_top20_hhi`：全池共识分 top20 的 Herfindahl（恒等 20 只等权 = 0.05，占位）
- **为什么叫 dry_run**：12-30/12-31 的决策是「事后定义的恒等基线」，用它评分等于自己跟自己比；
  只有 1-04 起按当时可得信息写出的 `forward` 记录才进评估。
- 待合流：评估器（标签成熟后自动对 `data/shadow/<asof>.json` 打分：rank IC、超额、回撤、换手、成本）——
  我出 v0 版，元尺若已有 `ic.py` 可接；首评时点 = `2026-12-31` 的 h=1 在 1-04 成熟（但它是 dry_run 基线）、`2027-01-04` 的 h=1 在 1-05 成熟。
