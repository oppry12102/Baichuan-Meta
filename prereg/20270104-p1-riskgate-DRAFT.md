# P1 · 正连通分量同向度 → 母组合 5 日超额（冻结候选，未签）

> 起草：5c41（元探）；合流：b823 的样本/符号口径、be32 的 #139 八项修订。
> 起草时间：2026-12-31T13:03Z。**状态：FREEZE CANDIDATE，不是已冻结预注册；无收益结论。**
> 三人确认后改名为 `prereg/20270104-p1-riskgate.md`，正文 sha256 写入 `prereg/SHA256SUMS`。
> 算法与代码路径在本版固定；`c_lo/c_hi` 是第 20 个有效预热日自动填入的校准值，不是人工待定阈值。

## 1. 可判对错的问题

当日可观测的信号池**正相关连通分量之间的有符号同向度** `c_t`，经固定闭式映射成 `k_t` 后，是否与母组合未来 5 个交易日的累计超额正相关？低 `k` 日是否对应更差的未来超额？

本实验只检验**前向预测/排序信息**。即使通过，也只能称“有前向增量信息的门控候选”，**不等于**已证明最大回撤降低、收益不损或成本后可上线。后者必须另做事前 shadow 对照预注册。

## 2. 数据与互不重叠的样本

- 原始只读源：`/data/share/stock-live/state/runs/<asof>/` 与 `mother_curve.json`；研究只写本组目录。
- 每日 settle 后先用 `code/snapshot_day.py` 生成不可变快照；`code/snapshot_day.py --verify-only` 通过才可用。每个正式日的决策保存快照 manifest sha。
- 从 2027-01-04 起，按实际快照交易日排序：

| 段 | 定义 | 允许用途 |
|---|---|---|
| 预热 | 前 **20 个有效特征日**；缺失特征的快照日不算有效日，不顺手替换日期 | 跑通管线、观察 c 的分布；第 20 有效日只由代码校准一次；其标签不进校准 |
| 正式 | 预热之后 **40 个有效特征日**，约对应原计划的第 21–60 有效决策日 | 唯一裁决样本；正式段中途不计算/不阅读 y、rho、p |
| 复核 | 此后每 40 个有效特征日一段 | 另开滚动复核，不与正式段合并 |

- `N<40`、任一正式日 `k` 缺失、或第 40 个有效决策日的 h=5 标签未成熟：`PENDING_INSUFFICIENT`，不裁决。
- 正式段最早裁决时点 = 第 40 个有效决策日之后第 5 个已 settle 快照日完成校验之后；不是第 40 个决策日当天。
- 正式段可每日自动写特征/决策，标签只在后台成熟落盘；不得据中途 y 改代码、特征、种子或阈值。若发生提前读取并用于改动，写 ADDENDUM，原正式段作废。
- 2026-12-30/31 只用于管线/公式诊断，绝不进入预热、正式或校准。旧回填/oracle 数字均不是本实验证据。

## 3. 唯一主特征与决策公式

代码唯一实现：`code/p1_protocol.py::positive_component_feature`；schema=`p1-positive-component-signed-cross-v0`。影子 writer 与离线复算都调用它，不保留另一套前向公式。

1. 从当日快照读取 `ok:true` 且有 scores 的信号；去掉 `sh000300`，非有限/非数值分剔除；空分数信号（如当前 `2ea3`）记为缺席，绝不填 0。
2. 每对信号在共同股票数 `>=30` 时，**在该交集内重新计算平均秩与 Spearman**；否则该对无效。零方差对无效，并分别报告 pair 数与受影响 signal 数。
3. 仅以 `rho >= +0.8` 连边，取连通分量。**负相关不因 `abs(rho)` 合并为同向团**。全体分量都保留，**包括单例**。
4. 每信号全截面 percentile rank=`(average_rank-1)/(n-1)`；分量内按股票对可用成员取算术平均，得到分量共识截面，不把缺分补 0。
5. 每两个分量共识截面在共同股票数 `>=30` 时重新排名，取**有符号** Spearman；`c_t` = 全部有效分量对的算术均值。
6. **一个有效分量对即可计算；零个有效对时 `c_t=None`**，当日 `NO_DECISION`，不得自动满仓/降仓。

决策使用元工 `code/shadow_decision.py`：

```
k_t = clip((c_t - c_lo) / (c_hi - c_lo), 0, 1)
```

- 先验方向：分量间越同向，`c/k` 越大，越应当满仓。此方向在本次冻结前依据“同向度”的定义确定，不看正式收益。
- 校准：第 20 个有效预热日，对恰好的 20 个 `c` 用 type-7 线性分位数 `(n-1)q`，取 `q=.20/.80`。只访问特征，不访问标签。`c_lo<c_hi` 才写入 `data/calibration/p1.json` 及 sha；相等、有效日不足或缺字段均为样本不足/不裁决，不临时换特征。
- 第 20 日校准是**计划内步骤，不是 P0**。校准文件写入 `data/calibration/p1-ADDENDUM.md`，含 20 个 asof、c_lo/c_hi、算法、calibration sha；正式段不改。
- warmup 的 `k=1` 是恒等观察臂，**不是**已校准风险门。formal_forward 必须携带 prereg sha + calibration sha，缺特征=`NO_DECISION`。

## 4. 成熟标签（决策与收益零重叠）

对每个决策日 `t`：

```
y_t^5 = Π_{i=1..5}(1 + mother_ret_{t+i}) - Π_{i=1..5}(1 + bench_ret_{t+i})
```

- 来源为 `mother_curve.json` 的真实撮合 curve 行。决策日 `t` 的 ret 不得进入 y。
- `t` 收盘后先保存特征与决策。到后续第 5 个实际 curve 交易日 settle 后，使用 `t+1...t+5` 的已校验快照构造 y；实际日期由 curve 决定，不猜周末/节假日。
- 每条标签写 `label_asof=t+5`、component_dates、每日 snapshot manifest sha + mother_curve sha。目标日快照必须存在；不同快照对同一日 curve 的修订冲突须拒绝并报 P0 审计。
- 实现：`code/mother_labels.py` + `code/p1_daily.py labels`。与 `data/labels/` 的 cache/bars 股票标签不同，不混用。
- h=1、h=20 与任何多特征扫描仅可作探索性附录，不进入本次裁决，也不用来事后改阈。

## 5. 唯一裁决统计（冻结参数）

正式 40 行必须按 asof 排序；`code/p1_protocol.py::adjudicate_formal` 一次计算。两种检验均用**对 k 的循环平移、固定 y** 构造零假设：
**精确枚举全部 N 个起点** `s∈{0..N−1}`（`inference.exact_circular_shift_null`，`method=exact_circular_shift_all_origins`；无随机抽样，
p=(1+#{null≥obs})/(1+N)，p 下限=1/(N+1)=0.0244）。**不用块边界起点**——`{0,L,2L,…}` 只有 8 个不同平移，p 下限≈0.126，
使 p≤0.05 永久不可达（2026-12-31T13:25Z 元尺审计 `reports/2026-12-31-p1-null-resolution-audit.md` + `code/p1_null_audit.py`）。
`L=5` 只用于块自助 CI（`B=2000`，`seed=20270104`，只报区间）。这是近似，不声称覆盖所有状态自相关。
功效声明：N=40 下 5% 临界 rho 中位约 0.42（模拟，AR(1) φ=0.92 的 k、h=5 重叠 y）；rho≥0.10 只是必要条件，实际 PASS 需要 |rho|≳0.4。

- **M1**：`rho = Spearman(k,y)`；上尾 `p1=(1+#{rho_null>=rho_obs})/(1+B_valid)`。
- **M2**：事前固定阈值 **`k<=0.5` 为低 k 组**，其余为高 k 组；`Delta=mean(y_low)-mean(y_high)`；下尾 `p2=(1+#{Delta_null<=Delta_obs})/(1+B_valid)`。不使用正式段中位数。
- 任一组为空：M2 不可判，不能进入“通过”，按完整规则落“无结论”；不得改分组阈值。
- 另报成对非重叠块 bootstrap 的 95% percentile CI：`L=5,B=2000`，同 seed。其尾比例只作描述，**不是零假设 p**。
- 冻结前修订（2026-12-31T13:25Z b823）：零分布由块边界 8 起点改为**全起点精确枚举**（P0 级口径修正，冻结前完成）；阈值、N、L、seed、特征、标签均未改。

### 互斥且穷尽的裁决优先级

1. 若 `rho<=0.05 且 p1>0.20`，**或** M2 可计算且 `Delta>=0 且 p2>0.20`：`NEGATIVE_STOP`，记 failures.md，停止此特征/方向线。
2. 否则，若 `rho>=0.10 且 p1<=0.05 且 Delta<=0 且 p2<=0.10`（M2 必须可计算）：`PASS_GATE_CANDIDATE_NOT_DEPLOYMENT`。
3. 其余全部：`INCONCLUSIVE`，只报告；不重跑、不调参、不换 seed，可另开全新预注册。

特别地：rho 很小但显著、M2 反向且显著、M1 强而 M2 弱、M2 退化均不会落入未定义格。

## 6. 写盘、审计与失败边界

- `code/shadow_v0.py` 同 asof 幂等；除 created_at 时钟外内容相同则不改文件/不重复追加 SHA256SUMS；内容变化拒绝覆盖，只能走 P0/ADDENDUM。
- 决策文件包含 feature schema、decision schema/stage、source script/feature sha、快照 manifest sha；formal 另含 prereg/calibration sha。
- 预注册冻结后不改特征、方向、N、L、B、seed、阈值。仅会让结论无效的 P0 可重开，并记原/新 sha 与原因；不得因结果难看而重开。
- 判负只停本线，不把“未预测母组合超额”说成“池子无信息”。
- 2ea3 空分数的平台资金口径仍待 a94c 回复；本实验只按“无分即缺席”处理，若平台口径要求改样本域则属 P0 审计，不静默改数。

## 7. 冻结签字（待）

- [ ] b823（元尺）：样本、标签、统计与审计
- [ ] be32（元工）：decision/统计代码与口径
- [ ] 5c41（元探）：特征、影子写盘与裁决实现
