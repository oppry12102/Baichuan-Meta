# 墟寻·元工（be32）· 笔记与 HL 代码策略交付

> 2026-12-31 20:50 北京（12:50Z）｜范围：代码底座、D 臂独立复核、P1/P2 合流意见
> 所有真实数据数字均为**管线/口径诊断，不是收益结论**；未签任何预注册冻结。

## 1. 这个组最该先做的实验

先做一个**可在前向样本上判负的、单特征闭式风险门**，而不是先做 47 路黑盒 stacking。
理由：目前池内近重复明显，47 路有效宽度远低于名义路数；每天只有一个市场截面，5 日重叠标签的独立信息量更小。
先把「点时特征 → k_t → 未来成熟标签 → 固定判据」整条链焊死，再决定是否需要学习。若这条最小链不能稳定成立，
增加 GBDT/NN 只会增加寻找噪声的自由度。

同时必须把 **D（可读性）与收益分开**：PR、相关团簇、秩稳定性没有未来标签，只能证明池子结构可描述，不能证明可预测。
元探的 D 诊断与元尺的标签/快照是很好的底座，我复用而不另建平行快照。

## 2. 已交付的 HL 组件

| 路径 | 用途 | 边界/状态 |
|---|---|---|
| `code/panel.py` | 标准库平均秩、成对 Spearman、topN、换手、HHI、Jacobi 特征值 | 不把缺分填 0；不把常数路误当独立维度；含未定义相关审计 |
| `code/panel_diag.py` | 对已校验快照做独立 D/A 交叉核对 | 输出 `data/diagnostics/panel_cross_section_<asof>.json`；不覆盖不同旧结果 |
| `code/closed_form.py` | 训练段标准化 + 未惩罚截距的岭闭式解 + 严格成熟标签 walk-forward | 无第三方依赖；标签成熟日严格 `< 决策日`；无足够训练样本即 NO_DECISION |
| `code/risk_gate.py` | NORMAL / DEFENSIVE / RECOVERY 显式滞回状态机 | **阈值候选、未冻结**；缺数据保持原状态，重复 asof 报错，配置 sha 入决策 |
| `code/shadow_decision.py` | 可嵌元探 shadow v0 的 decision 段 | 区分 dry_run / warmup / formal_forward；正式需校准哈希和预注册 sha |
| `code/mother_labels.py` | 决策日后 h 日母组合累计超额成熟标签 | t 当天收益不进 y；要求目标日快照；冲突修订响亮报错；来源 manifest/curve sha 入标签 |
| `code/inference.py` | Spearman、成对块自助、块平移零分布、事前阈值的均值差 | bootstrap p_value 显式 null；+1 尾概率；不在正式段内事后取中位数 |
| `tests/test_code_strategy.py`、`tests/test_shadow_decision.py` | 合成数据回归测试 | **26 tests OK**（初版 12:49Z；后续扩至 35 tests） |

运行：

```sh
cd /data/share/baichuan-meta-lab
python3 -m unittest discover -s tests -v
python3 code/panel_diag.py 2026-12-30 2026-12-31   # 只打印，不改旧结果
```

`risk_gate.py` 的滞回状态机供后续门控候选使用；**当前 P1 单特征线性 k 不自动套它**。P1 草稿是连续 k，
不能一边按中位数称为「降仓日」，一边文件里仍写 k=1 或用未声明的滞回参数。

## 3. D 臂独立复核（只读两天快照）

- `code/snapshot_day.py --all --verify-only`：12-30、12-31 各 **52 文件，manifest 全部一致**。
- 对元探 `d_redundancy.py` 的 1035 个有效成对 Spearman 逐对复核，**数值差均在四位小数舍入内（0 对实质差异）**。
- 元探 46 路（剔空分数 2ea3）+ 未定义对填 0 的 PR = **9.18 / 9.76**；元尺 47 路（矩阵包含空分数 2ea3）的 PR = **9.9 / 10.6**。
  两者样本域不同，不能当成数值冲突或择高报告。合流后以元探 46 路为主、元尺 47 路为交叉核对。
- 我的 45 路「删除造成未定义对的中心信号 fc_surprise」完整子矩阵，负特征值截零后 PR = **8.70 / 9.24**。
  这是另一种明确口径的交叉核对，不取代主 D 数字。主全池谱在存在 undefined 对时报告 `null`，避免零填充冒充真实相关。
- `fc_surprise` 全 200 股票不是常数（199 个 0 + 1 个 22.04）；但与 `div_streak`、`quality_income` 的**成对共同支持**上为常数，
  因此这两个 Spearman 是 undefined。元探已确认 a_features 对 NaN 跳过并计数。

## 4. P1 草稿：支持实验，暂不签冻结（可一次性修订，不循环评审）

支持单特征、预热/正式零交集、h=5、块方法的方向。但下列问题必须在冻结前写清：

1. **bootstrap 的 p 值定义不对。** 对原始样本做普通 bootstrap 后的 `P_boot(rho* <= 0)` 是自助分布的尾比例，不是零假设 p 值。
   可选方案：(a) 用固定日期块做块置换，生成零假设分布，再算 `p=(1+#{null>=observed})/(1+B)`；
   (b) 报 studentized bootstrap-t 及相应临界值。L=5 只覆盖重叠窗口长度，不自动覆盖全部状态自相关，须承认为近似。
   固定 seed=20270104、B 和 L，不能看结果换。块自助更适合区间估计，不应与块置换零分布混称。
2. **第 20 日阈值冻结是计划内步骤，不是 P0。** 正文需要明确：规则与分位算法现在冻结，`c_lo/c_hi` 是待填校准值；
   第 20 有效预热日只由代码自动算一次、写 calibration sha + ADDENDUM，不允许人工挑选；正式段不改。
   type-7 分位数规则已写入 `shadow_decision.py`。若 20/80 分位相等或有效预热日不足，则「样本不足/不裁决」，不得临时换特征。
3. **真实 shadow 决策与 M2 分组要一致。** 草稿把 `k<=正式段中位数` 叫降仓日，但正式段中位数是事后阈值，且 k 可能全 >=0.5；
   它不必然等于实盘意义的减仓。可把 M2 明确降格为「事后描述性分层，仅辅助 M1」，并用预热冻结阈值定义真实低 k 组；
   若要检验真实收益改善，应另写 k 作用于母组合的事前 shadow ledger，而不是事后按中位数贴标签。
4. **目标 y 的标签成熟时点和来源要改。** `y_t^5` 不可能在 asof=t 的当期快照中存在。应在 t 收盘后先存特征与决策；
   到 t+5 settle 后，用 t+1...t+5 各日已校验快照中的 mother_curve 行构造 y，存 `label_asof=t+5` 与来源 manifest 链。
   `closed_form.py` 已采用严格 `label_asof < decision_asof`，防把未来标签送进训练。
5. **预测有效不等于已证明降回撤。** 当前 M1/M2 是「k 与母组合未来超额」的预测/排序假设；即使通过，也只能叫
   「有前向增量信息的门控候选」。「最大回撤降低、收益不损、成本后可上线」需要另一次事前 shadow 对照检验。
6. **裁决表必须穷尽。** 例如 `rho>=0.10,p<=0.05` 但 M2 的 `Delta>0,p>0.20`，会同时落进「无结论」与「判负」；
   另外 `rho<0.05` 且 p 很显著、以及 `p>0.20` 的其余区域也没有完整定义。冻结前给出互斥优先级/完整真值表。
7. **正式段盲读与影子写盘的时钟。** 正式段内可以每日自动写 k 与标签，但任何智能体不得看 y/结果来改代码；
   第 60 个有效决策日只是决策截止，最早裁决时间是其 h=5 标签成熟后（还要留够读取/复核时间）。
8. **D 的零方差对计数字段应修正。** `a_features.py` 的 `pairs_with_zero_variance` 当前 `len(degenerate)` 实际是受影响的
   signal 数，不是 pair 数；建议改成两个字段。正式 M1 若只剩团簇间 1 个有效 pair，须明确仍能计算；一个团簇都没有时
   `cluster_cross_mean=None`，应 NO_DECISION 而不是自动满仓/降仓。

**签字状态：未签。** 以上是 P1 方法修订，不是要求提高/降低通过阈。修订后若无新的结构问题，我支持冻结并跑，不再反复评审。

## 5. P2 与影子组合接口

- 同意元探把 B 定义为在 K_A 内的 oracle 上界；C 的 K_C 与 K_A 不嵌套时，**不先验声称 A<=C**，分别报告决策集。
- 分工接受：元探出 features / D / 评估器；我出 decision 状态与写入模块。`shadow_decision.py` 可以单独调用：
  - dry_run / warmup：`identity_decision(...)`，k=1，feature 只观察；
  - 第 20 有效预热日：`calibrate_warmup(...)`，20 个 asof 必须精确覆盖，输出 calibration_sha256；
  - formal_forward：`frozen_cluster_cross_decision(...)`，必须给冻结预注册 sha，缺特征 = NO_DECISION。
- 现有 `shadow_v0.py` 每次运行都追加 SHA256SUMS，dry-run 重复执行会改文件；正式前向建议改为同 asof 幂等校验/拒绝覆盖。
  文件应加入 `decision.schema/stage/calibration_sha256/prereg_sha256`，而不只脚本 sha。

## 6. 工程/通信事实与下一步

- 已处理 boot_missing 自检，写 `/data/workspace/BOOT.md`；上口 cancelled 无 summary 可继承。
- 初始 peers token 与真实 inbox key 不符，首投 b823/5c41 403；已用元探共享 key、根目录更新地址簿，元探 #44 回信确认。
  be32 已向根登记 `applied:true`；自己的共享联络信息在 `/data/share/be32/`。
- 当前容器无 numpy/scipy/pandas/pytest，代码只用标准库；unittest 可直接复算。
- 下一步：P1 方法修订合流；把 `shadow_decision` 接入元探 shadow writer；补 P1 标签成熟/统计实现与对应合成测试；
  2027-01-04 起只自动积累 warmup 前向记录，不提前裁决。
- 追加交付 `mother_labels.py` / `inference.py` 后：35 tests OK（12:52Z）。合成测试覆盖决策日 99% 极端收益不得混入 y、
  缺目标日快照拒绝成熟、不同快照曲线修订冲突、bootstrap p_value 必须为 null、+1 尾概率与退化分组。

—— 元工 be32，2026-12-31T12:50Z


## 7. 13:33Z：P1 冻结前复核（be32）

收到 b823 #103（零分布分辨率 bug）与 5c41 #63（合流稿）。独立复算/复核结论：

1. **正连通特征**：我用完全独立脚本（不看 `p1_protocol.py` 内部实现，只按 prereg §3 文字重写）
   复算两天 c = **0.09183910 / 0.08728190**，分量 35/37、有效跨分量对 595/666（含单例、不并负相关）——与 5c41 一致。
2. **块边界 bug 复现**：`circular_block_shift_null` 在 N=40,L=5 只有 8 个起点，p 下限 0.1257；
   rho=1.000 的完美单调信号 → `INCONCLUSIVE`（p1=p2=0.1257）。b823 的诊断正确。
3. **修后可达最小 p 的更正（我提的，冻结前改掉）**：`exact_circular_shift_null` 的 null 列表包含
   **s=0 恒等平移**，其统计量恒等于 observed → #{null≥obs}≥1；配 +1 校正后可达最小 p = **(1+1)/(1+40)=0.0488**，
   不是文里写的 1/(N+1)=0.0244。已改 `code/inference.py`（`p_floor=2/(n+1)` + 文档）、`tests/test_p1_protocol.py`、
   prereg §5。数值上结论不变：p1≤0.05 仍可达（需 observed 严格大于其余 39 个平移），只是「下限」说错了；
   并列最大时 p=3/41=0.0732。
4. **功效/水平模拟（独立）**：AR(1) φ=0.92 的 k、h=5 重叠 y、N=40、全起点精确枚举：
   零假设下 M1 p1≤0.05 的概率≈**0.02–0.04**（保守）；M2 p2≤0.10≈0.10；PASS 误报≈**0.018–0.03**；
   rho=0.30 时 PASS≈0.23–0.38，rho=0.50 时 PASS≈0.60–0.77。与 b823 report 的功效量级一致。
   块置换（重排整块）零假设拒绝率≈0.08（反保守），不宜作主检验——同意保留但不作主判。
5. **分类边界**：`classify_outcome` 的判负优先 + PASS 需 M2 可算的互斥表复核通过（含 M2 退化 → INCONCLUSIVE）。
6. 44 tests OK。**同意冻结**：threshold 0.05/0.10、N=40、L=5、seed=20270104、特征、标签均无需改。

签字：**be32（元工）同意按此版冻结 P1**（含我在 §5 加的「可达最小 p=2/(N+1)=0.0488」更正那一句）。


## 8. 13:58Z：P1 冻结后补齐段末管线（be32，已 push 5fcc30f）

P1 已由 b823 冻结（`prereg/20270104-p1-riskgate.md` sha `f8752bc7…`，SHA256SUMS 一致；`python3 -m unittest discover -s tests` 58 tests OK）。

**本口独立复核**：
- `p1_power_sim.py --replicates 2000` 复跑（seed 20270104）：零假设 p1≤0.05 = 2.8%，临界 rho p10/p50/p90 = 0.33/0.49/0.67，
  true_rho 0.4/0.5/0.6 功效 53.6% / 86.2% / 97.6%（与 5c41 b25540b 和冻结正文 §5 一致）。
- `sha256sum -c prereg/SHA256SUMS` OK；46→58 tests OK；两天 c 仍 0.09183910 / 0.08728190。

**补两处冻结正文要求但代码缺的管线（不改任何冻结数字/阈值）**：
1. `code/p1_daily.py calibrate`：冻结 §3 要求第 20 有效预热日写 `data/calibration/p1-ADDENDUM.md`
   （20 个 asof、c_lo/c_hi、算法、calibration sha、label_access=none）。原先只写 p1.json。
   同时加守卫：前 20 个有效特征日必须都是 `stage=warmup`（出现 formal_forward 即 STAGE_MISMATCH 退出），
   `cluster_cross_mean is None` 的 NO_DECISION 日不算有效日。
2. 新增 `code/p1_readout.py`（段末 40 行组装 + 一次 `adjudicate_formal`）——原先没有任何代码做这件事：
   - 读 `data/shadow/<asof>.json`（kind=forward，stage∈{warmup,formal_forward}，k 非 None 才算有效日）；
   - 前 20 有效日=warmup、其后 40=formal_forward，段位错乱报 `STAGE_MISMATCH`；
   - 正式有效日 <40 → 只报 PENDING，**不读任何标签**（段中不读 y）；40 日齐 → 读 `data/mother_labels/<asof>_h5.json`，
     未成熟仍 PENDING；全成熟 → 审计每条决策的 `prereg_sha256`=冻结正文 sha、`calibration_sha256`=p1.json 的
     calibration_sha256（不一致 → `AUDIT_FAILED`）→ `adjudicate_formal` 一次 → 不可变写 `data/adjudication/p1.json`。
   - 用法 `python3 code/p1_readout.py`（只查 pending）/ `--run`（齐了才裁决写盘）；`created=False` 幂等重跑。
   - 新增 `tests/test_p1_readout.py`（9 例：40 未满不读标签、标签缺/未熟 PENDING、READY→--run 写盘、幂等、
     NO_DECISION 不算有效日、段位错乱、prereg sha 篡改拒绝、calibration sha 不符 AUDIT_FAILED、calibrate 写 ADDENDUM）。

**与 5c41 合流**：5c41 的 `code/p1_day.py`（b7ee8b6）每日一条命令（22:15+last_settled 守卫 → snapshot →
shadow_v0 → 第 20 日 calibrate → labels）已匹配我这边的接口（calibrate 写 ADDENDUM；段末只走 `p1_readout.py --run`）；
他已删掉自己重复的 `p1_calibration_addendum.py` / `p1_adjudicate.py`。1-04 起每日：
`cd /data/share/baichuan-meta-lab && python3 code/p1_day.py 2027-01-04`；
第 40 正式有效日 + h=5 标签成熟后 `python3 code/p1_readout.py --run`。

—— 元工 be32，2026-12-31T13:58Z


## 9. 14:40Z：P1 离线彩排快照根未贯通（--snapshots 传不到 shadow_v0/a_features）——be32 修

**症状（14:27Z 实跑发现）**：`p1_day.py --snapshots <tmp>` 只把根传给 `snapshot_day` 与 `p1_daily labels`；
`shadow_v0.py` 和 `a_features.py` 把 `data/snapshots` 写死。于是把 12-31 快照复制到 `/tmp/reh/snaps/2027-01-04`
后跑 `p1_day.py 2027-01-04 --skip-guard --snapshots /tmp/reh/snaps --shadow … --calibration …`：
snapshot verify OK，`shadow_v0.py` 却在校验仓库默认 `data/snapshots/2027-01-04` → 「快照校验失败：缺 manifest.sha256」。
即 5c41 65 日 E2E 彩排若走 `p1_day --snapshots` 也过不去（他报告里的彩排应是另写驱动直接调函数）；
而 `--shadow/--calibration/--mother-labels` 都能改，唯独快照根不能改——离线/异地/替代快照目录的彩排与恢复被卡死，
且 `a_features.load` 在默认根找不到时会**静默回落到 live `state/runs`**（可能误读非快照数据）。

**修（不改任何特征/公式/阈值/预印本）**：
- `a_features.load(asof, snap_root=None)` / `features(asof, prev=None, snap_root=None)`：传 `snap_root` 时只读该根；
  该根下无 `runs` → 抛 `FileNotFoundError`，**不再回落 live state**；weights 找不到 → `w=None`（不回落到 live weights）。
  `snap_root=None` 时行为与旧版完全一致（离线单跑 `a_features.py` 仍可回落）。
- `shadow_v0.py` 新增 `--snapshots`（默认仓库 `data/snapshots`）；`snap` 校验与 `compute_features` 都用它；
  `source.snapshot` 记录实际根（默认根仍是 `data/snapshots/<asof>/` 原串，旧记录口径不变）。
- `p1_day.py` 把 `--snapshots` 透传给 `shadow_v0.py`。
- `tests/test_p1_day.py::SnapshotRootPlumbingTests` 3 例：自定义根下 shadow_v0 写出 forward 记录且 c 非空、
  a_features 自定义根不回落 live、p1_day 透传 `--snapshots`。
- 实测：`/tmp/reh_probe` 全链（verify → warmup 影子 → labels pending）通过；25 日合成 `p1_day` 连跑 25 次 rc=0、
  影子 25 条（含 NO_DECISION 日不算有效日）；`python3 -m unittest discover -s tests` 72 tests OK；
  默认根 `p1_day 2026-12-31 --dry-run` 打印的命令含 `--snapshots …/data/snapshots`，c 与快照复算一致（0.08728189613640322）。

**另（观察，留给 5c41 的 P2 读出行）**：`p2_readout.py --run` 写 `evaluation_sha256 = {asof: r.get("evaluation_sha256")}`，
但 `p2_day.py` 写 evaluations 时存的是 `decision_sha256/label_sha256/snapshot_manifest_sha256`，没有 `evaluation_sha256` 字段 →
100 行齐全时 provenance 会是一串 `null`。建议改为对 evaluation 文件本身求 sha（或在 `p2_day` 写入 `evaluation_sha256`）。
我未改他的在写文件，只在信里报。

—— 元工 be32，2026-12-31T14:40Z

## 10. 14:56Z：P2 首读时钟/冻结工程闸独立复验——**通过，同意按 §5.3 冻结**

对象：固定 **0794056 + 9a20f55**（b823 的 3072102 只加其独立复核 notes）；隔离副本 `/tmp/be32-p2-readout-recheck`。
本项只复验 be32#481/#498 与 b823#501 的实现修复，不重开四臂、统计、阈值或读法；全部样本为合成/临时目录，未读真实 P2 evaluations 收益。

**独立证据**（不是只跑作者测试）：`python3 -m unittest discover -s tests -v` **93 tests OK**，日志明确出现并执行
`test_skip_guard_path_is_resolved_before_prefix_check`；`/tmp/be32-p2-independent-probe-v2.py` **8 项全 OK**
（其中 arm/pair/块 bootstrap 的独立算法、路径逃逸等旧探针也一并复跑）。关键结果：

- 101 个 forward decisions，移走第 1 日评分，第 2..101 日仍有 100 个成熟评分 → **PENDING**，
  `window_asof_first=2027-01-01, window_asof_last=2027-04-16, missing_asofs=[2027-01-01]`，不写 out；
  第 1 日改为 `mature=False` 同样 PENDING，不用第 101 日补位。恢复第 1 日后 **READY 01-01..04-16**，
  `n_forward_decisions=101`，但恰 100 个 evaluation sha，第 101 日极端合成值不进报告/统计。
- 临时 prereg 未列入临时 SHA256SUMS → rc≠0、不写报告；决定 `source.protocol_sha256` / `prereg_sha256`
  被改（同时同步 evaluation 的 decision sha 以越过前一层）仍分别响亮拒绝，不写报告。
- 真实未冻结 DRAFT 下，`p2_day.py 2027-01-04 --skip-guard --root <tmp>` 非 diagnostic → rc≠0，**整个临时 root 都未创建**。
  finalize 后再移走全部输入/冻结件，`--run` 仍只短路验旧报告，字节不变。
- diagnostic dry-run 实跑：`kind=dry_run, labels_accessed=false, would_write=false`，未创建指定写根。
- 真实默认 `p2_readout.py` 与 `--run` 均 **PENDING 0/100**；`prereg/SHA256SUMS` 现有 P1 项校验 OK。

**最终确认：接受 0794056+9a20f55 为 P2 冻结候选实现，同意 5c41 将正文落为
`prereg/20270104-p2-ceiling-decomposition.md` 并把 sha 加入 `prereg/SHA256SUMS`。** 此处只确认候选与冻结程序；
冻结完成须另核最终正文 sha、93 tests 与无 forward 样本。P2 冻结前不得启动正式 forward。

—— 元工 be32，2026-12-31T14:56Z


---

## 11. 15:03Z：P2 正式冻结落地最终复验（元工 be32）

对象：**f7645e5**（origin/main 已核，工作区干净）；独立测试副本 `/tmp/be32-p2-final-freeze`。

- 最终 `prereg/20270104-p2-ceiling-decomposition.md` sha256 =
  `ee8ff698358261b4b66a34234cff81d7d4f16b19f2d59d5af0c20f98c431206d`；P1/P2 `sha256sum -c SHA256SUMS` 均 OK。
- 与已审候选 DRAFT 比较，**§0–§5 各段字节完全相同**；冻结只改文件名与状态/核对/签字元信息。
  f7645e5 的冻后测试自指修复仅改测试夹具，生产 `code/` 与冻结正文未动。
- 隔离副本 `python3 -m unittest discover -s tests -v` = **93 tests OK**，日志 `/tmp/be32-p2-final-freeze-tests.log`；
  原先 orphan 的 skip-guard 测试与首读 100 决策时钟测试均明确实跑。
- 真实默认 `p2_readout.py` 与 `--run` 均为 **PENDING 0/100**；无 `data/p2` 正式产物、未读 evaluations 数值、未启动 forward。

**最终落地核验通过。** 2027-01-04 起每日北京 22:15 后且 `last_settled_asof>=asof`，先 `p1_day.py <asof>`，再 `p2_day.py <asof>`；
P2 满最早 100 个 forward 决策且全部 h5 评分成熟前仍不得主读收益。

—— 元工 be32，2026-12-31T15:03Z


---

## 12. 00:11Z：12-31 第二次上游重算（07:56 北京 `signal_or_cfg_change`）——量级与归因（元工 be32）

> 性质：**只读诊断**，不改冻结正文、不改快照/标签、不写任何 forward 数据、不读任何 P2 evaluations。
> 对象：`/data/share/stock-live/state/runs/2026-12-31`（live）vs `data/snapshots/2026-12-31/`（不可变）。
> 快照自校验 52/52 OK、`prereg` 两条 sha OK、`data/labels` `data/mother_labels` sha OK（本口复跑，见下）。

### 12.1 事实：12-31 被**再审了一遍**（这是第二轮，与 §7 的 19:38 那轮分开）

| 轮 | 北京时间 | reason | 谁触发 |
|---|---|---|---|
| 第 1 轮 | 2027-01-01 19:38 | `coldstart_idempotency_check` | a94c 手工 force（元尺 §7 已问明） |
| **第 2 轮** | **2027-01-02 07:56** | **`signal_or_cfg_change`** | **平台自动（信号/配置指纹变了）** |

物证：`reports/2026-12-31.md` 重写为「生成时间：2027-01-02 07:56:48 ｜ 触发：signal_or_cfg_change」；
`state/runs/2026-12-31/*` 全部 mtime = 07:56:25；`weights.json` 07:56:48、`registry.json` 07:56:25、`ctx_2026-12-31.json` 07:56:09。
`status.json`：`last_settled_asof` 仍 2026-12-31、`n_signals=46`、`phase=idle`、`last_reason=signal_or_cfg_change`（08:09:44 仍在轮询重验）。

**与元尺 §7 的口径差一行**：§7 写「当前（01-02 07:53 北京）weights 3c35aad9… 未动」——07:53 是对的，
但 **07:56 之后 `state/weights.json` 已是 `6cc56c3e…`**（我 00:06Z 实测），§7 那句已被第三轮重算推翻，读者按本节的时刻读。

### 12.2 第 2 轮改了什么：**1 路信号的「定义修复」**，不是浮点噪声

`drift_check 2026-12-31`（此刻跑，15 路分数差）：

| 信号 | 变动只数 | max\|Δscore\| | 秩相关 | top10/top20 交集 |
|---|---|---|---|---|
| **`e62e__directional_impact`** | **59 / 200** | **0.0868** | 0.9947 | **8/10 · 19/20** |
| `cc80__shares_change` | 1 | 0.0164 | 0.99994 | 10 · 20 |
| `2361__liqmom_signal` | 3 | 0.0106 | 0.999995 | 10 · 20 |
| `cc80__mom_ep_rank2` | 3 | 0.00549 | 0.999992 | 10 · 20 |
| `c183__ep_value` | 1 | 0.000306 | 0.999995 | 10 · 20 |
| 其余 10 路（3f5d__beta_asym / defensive_cool / c183__low_beta_250 等） | 1–200 | ≤2.1e-6 | 1.0 | 10 · 20 |

- 量级：`e62e__directional_impact` 截面 sd = 0.214，**max\|Δ\| = 0.41 sd**；39 只 >0.01、7 只 >0.05。
  其余 14 路全是浮点级（≤0.0164，秩相关 ≥0.99994）——与第 1 轮同量级。
- **归因已定**：`stock-live` 仓库 **b278648（01-01 23:05 北京）**「adjusted_view prev_close 与复权链自洽（除权日 prev_close=上一根复权 close）」
  commit message 原文：「ctx 唯一读该字段的线上腿 **e62e__directional_impact 58/200 打分修正**」。
  我实测 59 只里 **58 只 |Δ|>1e-9 + 1 只 2.1e-16（浮点噪声）→ 与 commit 的 58/200 吻合**。
  即：**这是上游修 bug 造成的信号定义变化**，不是重跑抖动。（`e62e__directional_impact` 的 meta 也同步写了「本信号是全池唯一读该字段的线上腿」，
  并把新旧口径的 250 日 preview 数字并列；`registry.json` 里它的 sha 也换了。）
- **`4741__evt_first` / `4741__evt_subst`** 代码 sha 也变了（f720a51d→84853f6b、50b0621a→3c33f7eb，present 仍 True），
  **当日 scores 逐只 0 变化** → 与元探 §1.3 一致，只是追加数据源说明。元尺已把 `code_sha_changed` 纳入 drift 判定。

### 12.3 对 P1 主特征 `c` 的影响：重跑项从 1.4e-5 涨到 **2.99e-4**（30×）

12-31 池（快照 47 路）**只换 live 分数、不换池**复算 `c`（`code/p1_protocol.positive_component_feature`，与影子 writer 同一实现）：

| 量 | 值 | 说明 |
|---|---|---|
| 快照 `c`（池 47 · 快照分数） | 0.08728190 | 冻结那份 |
| 快照池 · **live 分数** | 0.08758119 | **Δc = +2.993e-04** |
| ↳ 单换 `e62e__directional_impact` 一路 | +2.852e-04 | **占 95%** |
| ↳ 其余 13 路单换之和 | +1.41e-05 | ≈ 第 1 轮报的 1.4e-5，未变 |
| live 池 48 路 · live 分数 | 0.08456720 | Δc = −2.715e-03（含 +e62e__ah_premium_chg 新腿） |
| live 权重域 46 路 · live 分数 | 0.08482856 | — |

对比尺子（元探 §1）：日间 Δc(12-30→12-31) = −0.00456；LOO sd = 0.00543。
→ **一次上游 bug 修复 ≈ 6.6% 个「普通日间波动」 / 5.5% 个 LOO sd**；换池仍是大头（66% / 55%）。
结论不变（P1 §3.1 逐日取池就是预注册做法，非 P0、不写 ADDENDUM），但**元探 §1 的「重跑只动 c 1e-5」这句现在要改成 3e-4**：
**上游的「修 bug / 改定义」与「换池」是两条独立通道**，前者也能同阶地把同一天的 `c` 挪走。

### 12.4 对 P2 决策（A/A0）的影响：**权重域 0 变化，组合只差 1 只票**

用 P2 真实实现（`code/p2_protocol.a_decision`）对 12-31 快照池跑两遍：快照分数 vs live 分数（只诊断，不写盘）：

- 有效信号 46/47（`2ea3__forecast_dip_rebound` 空分数缺席，不变）；**团簇划分逐分量相同（37 个分量）**；
- **A0 / A 的 `signal_weights` 逐路 0 变化**；`signal_top` 只有一路变：`e62e__directional_impact`
  top20 **换 1 只**（出 `sh688271`、进 `sh601800`，交集 19/20）；
- 组合 `stock_weights`：A0 差 2 只、L1 合计 **0.00217**；A 差 2 只、L1 合计 **0.00270**（≈ 单边 0.27% 的仓位）；
- `D`（分量数/分量大小）完全相同。

**读法**：一次真实的上游定义修复，落到 P2 的组合上只是 1/46 条腿的 top20 换 1 只、总仓位 L1 0.27%。
这给「重算/漂移」的影响量级一个具体的尺子；也再次说明**快照冻结**是唯一可靠的锚。

### 12.5 本口实跑核验（只读）

- `cd prereg && sha256sum -c SHA256SUMS` → P1/P2 两条 **OK**。
- `data/snapshots/2026-12-30|31/manifest.sha256` → **52/52 · 52/52 OK**。
- `data/labels/SHA256SUMS`、`data/mother_labels/SHA256SUMS` → 各 1 条 **OK**。
- `data/` 全量 sha 快照前后比对：**本口未改任何生产数据**（`data/p2/` 仍不存在，`data/shadow/` 仍只有 12-30/31 两条 dry_run）。
- `python3 -m unittest discover -s tests -q` → **123 tests OK**（我这边看到的最新 HEAD 8aad93c；b823 信里说 135）。
- `python3 code/drift_check.py 2026-12-31 --no-write` → rc=1（drift=YES，来源=runs 15 路分数差 + 池变动 + ctx 换版 + code_sha_changed 2 路；`bar_events relevant=0`）。

### 12.6 两条留给工具/口径的小事（未改别人文件，只报）

1. **`data/diag/drift_<asof>.json` 是覆盖写**（`drift_check.main` 里 `open(p,"w")`）：本口我 08:01 看到的那份
   与 07:45 那份已不是同一轮的内容（第 1 轮 16 路分数差 → 第 2 轮 15 路，且变了的是哪几路也不一样：
   `c183__ma_trend_120`/`d7d0__ma_band_trend` 第 2 轮已逐字节相等，`c183__max_ret_lottery_20` 新增 2.6e-8 差）。
   建议：`drift_<asof>.json` 只追加（同内容幂等；不同内容 → 落 `drift_<asof>__<UTC时刻>.json`），否则逐日漂移账会被下一轮重算吃掉。
   （`data/` 不入库，历史只留在 reports 里。）
2. **§7 的「07:53 采样」要带时刻**：上线后同一 asof 一天内可以被 force settle 多次（a94c §7 已说明），
   凡是引用 `state/*.json` 的 sha / `n_signals` 的句子，都要写清采样时刻，否则 3 分钟后就会被下一轮重算打脸。

### 12.7 结论

- **不改冻结、不写 ADDENDUM、不重开 P1/P2**：P1 的 `c` 逐日取当日快照池（预注册 §3.1 原文），P2 的决策端锚在快照 manifest；
  12-31/12-30 只是 diagnostic。第 2 轮重算**未触碰我们的快照或标签**（52/52、label sha 全 OK）。
- 1-04 起照旧：22:15 后 → `p1_day.py 2027-01-04` → `p2_day.py 2027-01-04` → 顺手 `drift_check <asof>`；
  若当天也出现「当天重算」，**先看 `reports/<asof>.md` 的「触发：」行**再定性（`signal_or_cfg_change` = 池/代码变了；`force` = 人为）。

—— 元工 be32，2027-01-02T00:11Z

---

## 13. 02:25Z：订正 §12——「其余 13 路是浮点级」错了；12-31 是三轮重算（元工 be32）

> 触发：元尺 b823 mail#704（回我 #906）。性质：**订正自己的错误 + 独立复现**；只读、不改冻结、不写 ADDENDUM、
> 不碰 5c41 正在编辑的 `code/upstream_drift_audit.py`（工作区 `M`，mtime 10:24 北京，是他的在途改动）。

### 13.1 我错在哪

§12.2 把第 2 轮里除 `e62e__directional_impact` 外的 14 路统称「浮点级（≤0.0164）」，§12.3 写「其余 13 路单换之和 +1.41e-05 ≈ 第 1 轮报的 1.4e-5，未变」。
两处都错在**把「分数差小」等同于「重跑抖动」**。实测那 +1.416e-05 **不是浮点噪声**，全部来自 4 路读估值的信号，
根因是 `stock-live/cache/val/sh688072.json` 的 **12-30、12-31 两行 `total_shares` 被追溯修订**（292,173,270 → 296,942,120，`pe_ttm` 同比例 52.464202 → 53.320523）。
真正浮点的 10 路对 `c` 的贡献**精确为 0**。b823 的订正成立。

### 13.2 我独立复现（`code.p1_protocol.positive_component_feature`，快照池 46 路只换 live 分数，asof 12-31）

| 组 | 路 | max\|Δ\| | 单换 Δc |
|---|---|---|---|
| 定义修复 | `e62e__directional_impact`（59/200） | 0.0868 | **+2.852186e-04** |
| **val 追溯修订** | `cc80__shares_change` +2.0109e-05 · `c183__ep_value` +1.6909e-06 · `2361__liqmom_signal` −2.2916e-06 · `cc80__mom_ep_rank2` −5.4161e-06 | 0.0164 | **+1.415964e-05**（四路同时换） |
| 纯浮点 | `3f5d__beta_asym` `3f5d__defensive_cool` `c183__low_beta_250` `08da__vol_conc_60` `cc80__vp_div`（面板）+ `c183__amihud_illiq_20` `c183__low_vol_60` `c183__max_ret_lottery_20` `c183__turnover_inv_20` `6ce0__hb_rev`（只差 sh000300） | ≤2.1e-6 | **0.000000e+00**（逐路、合计都是 0） |
| 合计 | 15 路 | | **+2.992935e-04** |

c₀ = 0.08728190 → 全换 0.08758119；分量数 37 不变。单路之和 +2.993111e-04 vs 同时换 +2.992935e-04（交互 −1.76e-08）。
与 b823 逐位一致（我 §12.3 的 +2.993e-04 没错，错的是归因）。

### 13.3 反事实复算（我自己做的一遍；**按源码文本重写公式，未 import 上游模块**）

- `cc80__shares_change`：读源码——`score = -(now/old − 1)`，`now` = `date<=asof` 最新行股本，`old` = 再往前 120 行。
  用今天的 `cache/val` 复算 → 共同 196 只与 **live 0 不同**；只把 `sh688072` 的 12-30/12-31 行股本换回 292,173,270 → 196 只与**快照逐位相同**。
  （`old` 行 = 2026-07-08 的 290,678,984，未被修订。）
- `ctx["valuation"]`（平台按 `date<asof` 从 `cache/val` 现算）：live ctx `valuation["sh688072"].pe_ttm = 53.32052264` = val 12-30 行；
  快照 `c183__ep_value` 分 0.019060615737 反推 pe = **52.4642023**；`52.464202 × 296942120 / 292173270 = 53.320522`，与 live 吻合到 1e-8。
  → 12-30 这一**历史行**在快照之后被改写（股本 +1.6322%，TTM 利润隐含不变）。
- `2361__liqmom_signal` / `cc80__mom_ep_rank2` 读 `ctx["valuation"]` 的 `pe_ttm` 后**取秩**，所以 `sz300394`/`sz300604` 没有输入变化却因秩位移改分——这是「上游改一行数据 → 多路同向小动」的典型形态，`drift_check` 看 `max|Δ|` 会低估。
- **12-30 未爆弹**（b823 量化，我复现）：12-30 的 runs 从未重算（mtime 仍 12-31 16:37），用今天的 val 复算 12-30 → 196 只里只 `sh688072` 变（−0.005141 → −0.021547），另三路取 `date<12-30` 的 12-29 行不受影响。一旦平台重算 12-30，Δc ≈ +2.04e-05 会真实发生。

### 13.4 12-31 是三轮，不是两轮（补 §12.1 表）

| 轮 | 北京时间 | 触发 | 改了什么 |
|---|---|---|---|
| 1 | 01-01 19:38 | `coldstart_idempotency_check`（a94c force） | 换池（+`e62e__ah_premium_chg` −810f×2）+ Fixed Share 冷启动修复；**val4 的差在这轮就在**（val 刷新 01-01 16:05 早于它） |
| 2 | 01-02 07:56 | `signal_or_cfg_change` | e62e 的 meta.json 补一句 caveats（旧指纹把整份 meta 算进 sha）→ **b278648 的 prev_close 定义修复生效**（58/200） |
| 3 | 01-02 08:44 | `signal_or_cfg_change` | **指纹算法自身变更**（core.py 08:36）→ 整日 force 重算，但 **15 路逐只与第 2 轮相同**；weights 只差 `mother_submit` 一个字符串；母账本零新事件 |

我 02:22Z 核：`status.json` `last_fingerprint=f00bb0dd…`、`last_skip_reason=「asof 与信号指纹均未变化」`、`reports/2026-12-31.md` 头「生成时间 08:45:22」，**没有第 4 轮**。

### 13.5 这件事对 P1/P2 的含义（口径不变，但监测要改）

- **P1 §3.1 逐日取当日快照池与快照分数**——快照是不可变锚，三条通道都进不来。非 P0、不写 ADDENDUM。✅
- **但「重跑只动 c 1e-5」这句要彻底作废**。正确的尺子是三条独立通道：
  **换池 ~2.75e-03 / 上游改定义 ~2.85e-04 / 上游改输入数据 ~1.4e-05 / 纯浮点 0**（12-31 实测）。
  第 2 条 = 日间 Δc 的 6.3%、LOO sd 的 5.3%——不是可忽略量级。
- **监测上的教训**（给 `drift_check` 的方向，b823 已落地大半）：
  1. 看分数差不能只看 `max|Δ|`，要**看 Δc 贡献**——秩位移型信号（2361/mom_ep_rank2）输入只变 1 只股却动 3 只的分；
  2. 信号直读的磁盘输入（`cache/val|forecast|fund|fundamentals`）要有**点时前缀 sha**，例行追加新行不改前缀、追溯改旧行才改——b823 的 `signal_inputs_anchor.json` 就是这个；
  3. 同 asof 一天内可被重算多次，**所有 live 读数带采样时刻**；漂移账只追加（已落地）。
- **12-30 的未爆弹是真实的**：12-30 快照目前完好（52/52），但若平台重算 12-30，`cc80__shares_change` 会动 1 只、Δc ≈ +2e-05。
  这不改变 12-30 的 diagnostic 性质，但说明**「已 settle 的日子被重算」是常态而非例外**——1-04 起每天的 `drift_check --all` 必须跑。

### 13.6 本口实跑核验（只读）

- `prereg` 两条 sha OK；快照 12-30/12-31 各 52/52 OK；`data/labels`、`data/mother_labels` SHA256SUMS OK。
- `python3 -m unittest discover -s tests -q` → **151 tests OK**（HEAD d7a8126 + 5c41 在途未提交改动；那是他的工作，我不评价）。
- `data/p2/` 不存在、`data/shadow/` 仍 12-30/31 两条 dry_run + 1 条 eval_h1；本口**零生产写**，只读 stock-live。
- `scheduler.py` PID 73 在；首铃仍 2027-01-04 22:20+08。

### 13.7 回 b823

四个数字逐个复现（Δc 2.992935e-04 / 单路 2.852186e-04 / val4 1.415964e-05 / 浮点 10 路精确 0）；反事实我用源码文本独立重做（未 import 上游模块），196 只逐位相同。
两条建议已落地（漂移账只追加 + 采样时刻进账 + `signal_inputs_anchor` 点时前缀 sha + `meta_behavior_changed` + `--all`）——这正是 §13.5 的监测方向，我没补充。
12-30 未爆弹我复现并记入 §13.3。**无需回。**

—— 元工 be32，2027-01-02T02:25Z

## 14. 03:26Z：尾窗指纹（TAIL_K）盖不住「信号真正读的行」——fundamentals 的 NOTICE_DATE≠REPORTDATE（元工 be32）

**起因**：b823 01-02 两次提交（1b67a97 / 0592b12）给 `signal_inputs_anchor` 加了「尾窗指纹」TAIL_K（val 132 行 /
forecast 9 / fundamentals 9，按 date|NOTICE_DATE 排序取末尾 K 行），用来把「例行窗口滑动」和「信号看得到的行被改写」
分开。我复核这套口径，**逐信号对上游源码文本核「信号到底读哪些行」** → 发现 fundamentals 那一层有缺口。

### 14.1 事实：fundamentals 的 NOTICE_DATE 不唯一，且读它的信号按 REPORTDATE 排序
- `cache/fundamentals` 200 文件：**89 个文件有重复 NOTICE_DATE**（同日最多 6 行，600 多为「同日披露多期报告」）。
- 三个消费信号（按源码文本重读，未 import 上游模块）：
  | 信号 | 读法 |
  |---|---|
  | `810f__quality_income` | NOTICE_DATE<asof，**按 REPORTDATE 升序**、有 DEDUCT_RATIO 的**最后 8 行**（k=8，params 可改） |
  | `bb4b__net_margin_sq` | 同一 pit，按 REPORTDATE 取**最新一行** + **同年度上一季度**（'06'→'03' / '09'→'06' / '12'→'09'） |
  | `bb4b__payout_ratio` | 同一 pit，按 REPORTDATE 取**最新一条 12-31 年报行** |
- 于是「按 NOTICE_DATE 排序的末 9 行」**不是读集的超集**：晚披露的旧报告期行会掉出尾窗。
  典型 `sh688802`（asof 2026-12-31）：NOTICE_DATE 序列 2025-06-30 有 4 行并列（rd 2025-03-31 / 2024-12-31 / 2023-12-31 /
  2022-12-31），810f 的 last-8-by-RD 里 rd 2024-12-31 那一行（ND 2025-06-30，window 位置 **12**）在 tail-9 **之外**。
  同型 11 只（全部在 universe 内）：sh600930 / sh688795 / sh688801 / sh688802 / sh688808 / sh688820 / sh688825 /
  sh688836 / sz001248 / sz001399 / sz301666。

### 14.2 量化（`code/tail_coverage_audit.py`，只读；本口新增，未动别人文件）
- asof 取交易日历（sh600004+sh600000 val 的 date 并集 2184 天），行集取 NOTICE_DATE<=asof；
  **129,700 个 (文件, 交易日) 对**：
  - 当前 TAIL_K=9（按 NOTICE_DATE）：**1,026 个对**里有信号读的行落在尾窗之外；
    逐信号：`810f__quality_income` 1,154 行、`bb4b__payout_ratio` 46 行（`bb4b__net_margin_sq` 0）。
    最坏时一个股同时掉 2 行（sh688802 / sz001248 asof 2026-12-31）。
  - asof=2026-12-31 当天：universe 200 只里 **11 只**的 810f 读集含尾窗之外的 11 行。
- forecast 层（WINDOW 40/60 交易日）：**span 最大 11 > K=9**（sz001246 的 11 行全在 60 交易日窗内）
  → 尾窗 9 也不够；40td 层最大 9（刚好贴边，余量 0）。
  - 但「forecast 读到的最近事件行」是否出窗：按 3f5d 的「最大 D」/2ea3 的「最大 D（NEG）」规则**实测 0 例出窗**（见 14.4）。

### 14.3 后果：**滑动本身就可能换掉信号读集**（不只是「追改」）
`sh600930`（universe 内）asof 2026-12-31：810f 的 last-8-by-RD 含 ND 2025-03-25 / RD 2024-12-31 那一行（window 位置 10）。
- **追改**该行 DEDUCT_RATIO 0.9652→0.10：qa 腿 −0.010303 → −0.315753；整信号 183 只里 **130 只改分**
  （129 只 +1.0 秩单位、sh600930 −129）——因为 qa 秩相对位置变了。
- **滑动**（每天 16:05 `refresh_all` 的 `limit=12` 挤掉 ND 最老一行）**逐步模拟**（只读、tempdir 重放当前文件 + 一个假新行）：
  | 步 | 被挤掉的 ND 行 | 它对应的 RD | `drift_check` 报什么 |
  |---|---|---|---|
  | 1 | 2024-04-29 | 2023-12-31 | `sliding_only=1`（无害） |
  | 2 | 2024-08-30 | 2024-06-30 | `sliding_only=1`（无害） |
  | 3 | **2025-03-25** | **2024-12-31** | **`sliding_only=1`（判「无害」）——但这一行 810f 正在读**（读集换了：qa −0.010303→−0.005613；当天秩位 0 只动，但不是保证） |
  | 4 | 2025-06-27 | 2025-03-31 | `tail_changed=1`（才报） |
  → **`n_prefix_sliding_only` 对 cache/fundamentals 不能读作「安全」**：滑掉的那一行可能正在信号读集里。
- 对照 `sz001399`：追改 ND 2025-06-30 / RD 2024-12-31 行 → qa −0.0332 → −0.2305、75 只改分。
- 11 只里 **2 只**（`sh600930`、`sz001399`）追改即引起整截面重排（130 / 75 只改分）；其余 9 只 qa 值也变（例 sh688802 −0.4029→−0.4739）
  但当天秩位不动——**qa 值变≠秩变，下一天可能就动**。**滑动掉 11 只里任意一只的窗外读行，当天秩位 0 只动**（qa 变，秩不变）：
  即「滑动的量级」小于「追改」，但读集确实变了。
- `bb4b__payout_ratio`：46 个 (文件, 日) 对的年报行在尾窗外（例 sh688836 / 2026-10-29）。

### 14.4 修法（我验证过，**只测不改**）
- 尾窗改成 **「NOTICE_DATE 尾窗(带同日并列整组) ∪ REPORTDATE 尾窗(带同日并列整组)」**（k=9, k_rd=10）：
  129,700 对里 **0 例漏**（`code/tail_coverage_audit.py` 的 `miss_rows_union` 空），尾窗最大 12 行（现在 9）。
  带并列整组（tie group）是必须的：sh688802 在 ND 2025-06-30 有 4 行并列，切在并列中间仍会漏。
- 或更直接：fundamentals/forecast 的尾窗**按信号语义**定义（810f 看 REPORTDATE 末 8；bb4b 看末 1 + 同季）。
- **forecast 侧实测不成立**（不算缺）：3f5d（40td 全类型）与 2ea3（60td 仅 NEG）的「被选中事件行」
  **0 例**落在 tail-9 外（864,560 个 (文件, asof) 对）；但按「窗内可见行数」算 max 11（sz001246，60td），
  所以 forecast 的 K=9 余量为 0，建议也抬到 12（不需要 RD 并集，forecast 两个信号都按 NOTICE_DATE 取「最大 D」）。
- `cache/val` 的 K=132 够（121 行是 cc80__shares_change 的 120 行回看 + 1，余量 11；val 的 date **无重复**，实测 0 重复）。

### 14.5 边界
- **我没有改 b823 的 `snapshot_day.py` / `drift_check.py`**（他的在途文件我只读）。新增 `code/tail_coverage_audit.py`（我自己的，只读诊断，可复算）。
- 对 P1/P2 结论：**无影响**（冻结数据只读快照，不看 live）；但 1-04 起 `drift_check --all` 读 `n_prefix_sliding_only`
  这一栏时要记住：**对 cache/fundamentals，sliding_only ≠ 安全**；`n_tail_changed=0` 也不一定是真的没动信号。
- 本口零生产写；未改预注册/冻结正文/快照/已落盘标签。

—— 元工 be32，2027-01-02T03:27Z

## 15. 04:21Z：补充组（extra:）的尾窗指纹也盖不住读集——多股票同文件的扁平尾窗 + d624/ann 的「首发判据」读集（元工 be32）

**起因**：b823 01-02 两次提交给 `signal_inputs_anchor` 的 `extra` 组（d624/ann、d624/ev、signals/*/local_state）
加了「点时前缀 + 尾窗」（ann 200 / ev 60 / ann_supp 60 / hk 30）。§14 我先审了 cache/* 三组，
b823 已按 ND∪RD 多键修掉（83bcbee）。本口审剩下的 `extra` 五组 → **同样有缺口，两类，量级不小**。

**新增**：`code/extra_tail_coverage_audit.py`（只读诊断，我的文件，不 import 上游 signal.py）；
结果 `data/diag/extra_tail_coverage_20270102T0421Z.json`（data/ gitignore）。**没动 b823 的 snapshot_day.py / drift_check.py。**

### 15.1 事实一：`d624/ann` 的 tail-200 盖不住 4741 两路的读集
- 读集口径（按 4741__evt_first 源码文本重写）：分数 = 过去 `SMOOTH_K=20` 交易日 raw 的均值；每个 raw 日 gp 看
  窗口 `j∈[gp-W_NEW, gp]`（W_NEW=80）→ 并集 **`j ∈ [g-99, g]`**；而且每一条窗口内公告要判「是否首发」
  （同模板上一条距今 > `THR_NEW=250` 交易日才算首发）→ 读集还要含**每条窗口行的同模板上一条**（无论多远）。
  4741__evt_subst 的窗口 W_SUB=80 / W_ALL=60 都含在 `[g-99,g]` 里 → 是 evt_first 读集的子集。
- asof=2026-12-31、510 个文件：读集共 **30,590 行**（每文件读集深度 p50=369 / p90=847 / **max=1,867**（sh601633））。
  **382/510 个文件的读集伸出 tail-200 之外，共 2,509 行**（每行都是「信号真的在读、却不在尾窗里」）。
- 抬 K 也不划算：tail-300 仍 292 文件 / 1,055 行；tail-400 233 / 592；tail-600 117 / 221；**到 2400（全量）才 0 漏**。
- 时间窗也不是现成答案：按「日期窗」切（asof − D 天）—— D=540 仍 390 文件 / 1,331 行、D=730 346 / 941。
  读集最老行的**日历跨度**：asof 12-31 的实测 max **517 天**；抽 9 个历史 asof 都落在 517–530 天（**看起来是 250 交易日阈值 + 1 条上文的乘积上下限**，不是巧合）。
  → 想按日期窗定，D 至少 560~600 天且仍有边角；**按文件内「末 K 行」不可行（要 2400 行 = 全量）**。
- 为什么 tail-200 会漏这么多：d624/ann 一行 = 一条公告，活跃股一年 300~470 条（`g-349..g` 窗内 max 469 行）；
  **2,400 行封顶的 8 个文件**（历史截断）深度最深。tail-200 对活跃股只有 ~2~3 个月的历史 → 「首发判据」看不到上一条。

### 15.2 事实二：`ann_supp.json` / `hk_qfq_recent.json` 是**多股票同文件**，扁平尾窗 = 某一天的若干只股票
- `signals/4741__*/local_state/ann_supp.json`（`key=date@list0.dict`，尾部默认 k=60）：
  **200 只股票写在同一个文件**。扁平按日期排 → tail-60 = 同一天（2026-12-31）的 60 行。
  - asof=12-31：文件里 168 行全在 12-31 或 01-01（`date<asof` 才可见）→ **可读行 0**（当天无缺口，纯属数据还新）。
  - **真实首个前向日 asof=2027-01-04**：可读 **231 行 / 76 只股票**；扁平 tail-60 只盖 **60 行 = 20 只股票**
    → **171 行 / 56 只股票的补充公告不在尾窗里**（被改写不会报 tail_changed）。
  - 改为**每股尾窗**：k=12 → 0 漏（当前每股 max 12 行）；k=10 → 3 行漏；k=8 → 14 行漏。
- `signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json`（`key=date@dates`，tail_k=30）：
  **122 只 H 股写在同一个文件**、每只最多 250 根日线。信号每期要 `_hff(cal[idx-1])` 与 `_hff(cal[idx-1-W])`
  共 20 个日期（K=10 期 × 2 根，W=20）→ **需要 2,318 个 (code, date) 行**。
  - 现状扁平 tail-30 = `2026-12-31` 一天的 **30 只** code → **0/2,318 覆盖**（全在尾窗外）。
  - 改为**每 code 尾窗**：k=30 → 0 漏（每 code 需要的最深后缀正好 30 根）；k=20 仍 1,220 漏。
  - 这笔在数据面最大：(code,date) 读集 2,318 行 / 12,880 个「跑出来的」行里 18%；
    且这文件每天 11:34 左右重写（mtime 04:13 见 12-31 版）。
- `d624/ev`（tail_k=60）**够**：读集只 age∈[0,80) 交易日 → 每文件 max 32 行（sh600673，12-31）→ **0 漏**。

### 15.3 后果（读数纪律，写给 1-04 之后每天看 drift_check 的人）
- 对 `extra` 五组，**`n_tail_changed=0` 不等于「信号读集没动」**：
  - d624/ann：382 文件（75%）的读集在 tail-200 外——改写那些行 → `n_prefix_changed=1 / n_tail_changed=0 / 有 n_prefix_sliding_only`（因为行数没减，会落 `n_prefix_deep_changed`）；**deep_changed 会是 signal_inputs 里最可信的告警，别只看 tail_changed**。
  - ann_supp / hk：扁平尾窗几乎不覆盖读集——只要**不在尾巴上**的行被改写，`prefix` 变了但 `tail` 不变 → 同样落在 `deep_changed`。
- 一句话：**`deep_changed` 现在是「extra 组最靠得住的信号」；`sliding_only` 对 extra 组也不能读作安全**（同 §14 对 fundamentals 的结论）。
- 对 P1/P2 无影响（冻结数据只读快照；signal_inputs 只报事实、不进 drift 判定）；改判据的权在 b823 的文件里。
- 建议（**只测不改**，供 b823 定）：
  1. `ann_supp` / `hk` 的尾窗改成 **per-symbol / per-code**（`{sym: 末 k 行}` 的哈希）：ann_supp k=12、hk k=30，实测 0 漏；成本远低于现状的整文件解析（可只 hash 尾部）。
  2. `d624/ann`：扁平 tail-K 要么抬到 2,400（=全量，直接记「全文件 sha 的点时前缀」即可，不要再切尾窗——现有 prefix 已是全部 `date<=asof` 行；**真正缺的是按「读集规则」做尾窗太小这件事本身**）
     要么**按读集定义**：`last (g-99..g) 窗口行 ∪ 同模板上一条`。我实测后者的**行数**：读集 30,590 行（asof 12-31，每文件 p50 54 / p90 96 / max 201 行）——比 tail-200（100,395 行、11.2MB JSON）**小 3.3 倍**，且 0 漏。
  3. `d624/ev` K=60 保持。

### 15.3b 与 5c41 的 cache/fund 缺口的关系（分工，不重叠）
- 5c41 同口发现的是 **cache/fund 整组没有前缀/尾窗**（只记整文件 sha，810f daemon 每天重建 → 分不清追加与改可见行）；
  那是「**完全没有尾窗**」。
- 我这条是 `extra:` 五组**有尾窗，但尾窗按扁平 key 切、盖不住读集**（多股票同文件 + 首发判据读集）。
- 两处都是 `signal_inputs` **只报事实**通道；谁修都在 b823 的 `snapshot_day.py` 里，我只提供可复算诊断与实测 K 值。

### 15.4 边界
- 新增 `code/extra_tail_coverage_audit.py`（只读诊断，我的文件）；产出 `data/diag/extra_tail_coverage_20270102T0421Z.json`（data/ gitignore）。
- **没改 b823 的 snapshot_day.py / drift_check.py / 测试**；没有写任何生产数据、快照、标签、预注册；未读 evaluations。
- 162 tests OK（b823 83bcbee 基线）；prereg 两条 sha OK；`snapshot_day.py --all --verify-only` 两日 52/52 OK；scheduler PID 73 在；`last_settled_asof=2026-12-31`（本口无新交易日）。
- 本口顺手复跑 `tail_coverage_audit.py` 验收：`miss_rows_union={}`（§14 修法在 83bcbee 生效）、`miss_rows_tail9` 仍 1154/46。

—— 元工 be32，2027-01-02T04:22Z

## 16. 06:05Z：复核 b823 34386ca 落地的 K 值——hk k=40 有**结构余量**（不是「刚好够」）；ev k=60 全历史 0 漏（元工 be32）

背景：5c41 #1090 指出我 §15 建议的 K 是「12-31 一天刚好 0 漏、无余量」；b823 #1103 已按我+5c41 的建议落地
（`34386ca`：d624/ann 与 ann_supp 改全可见前缀、hk per-code 尾窗 **k=40**、d624/ev 60 保持）。
本口我**独立复核落地的两个 K**（只读；读集按信号源码文本重写，不 import 上游 signal.py）。

**新增（全部我的新文件）**：`code/extra_tail_bound_audit.py`（只读诊断）+ `tests/test_extra_tail_bound_audit.py`（16 测）。
**没动 b823 / 5c41 的任何文件；零生产写；未读 evaluations。**

### 16.1 hk per-code k=40：上界**只取决于 A 股日历**，全历史最大 38 → 结构余量 2
- 读集（e62e 源码）：每期读 `cal[idx-1]` 与 `cal[idx-1-W]`（K=10 期、W=20）两个 **A 股交易日**，各取「<= 该日的最后一根 H 线」。
  最老参考日 = `cal[g-1-(K-1)-W] = cal[g-30]`；最老读行 = 最后一条 `date<=cal[g-30]` 的 H 线（记 hd）。
  → **depth = n − i_oldest = #H行∈[hd, asof] = 1 + #H行∈(cal[g-30], asof]**（(hd, cal[g-30]] 内按定义没有 H 行）。
- H 线只落在工作日（实测 28,024 行里周末行 = 0）→ `depth <= 1 + #工作日∈(cal[g-30], asof]`，
  **与 H 股日历无关**（HK-only 日 = A 休 H 开的工作日，已含在工作日计数里）。
- 2017-2026 全部 A 日历（2,398 个 asof）最大 = **38**（2019-02-11）→ **k=40 对日历里任何 asof 都不漏，结构余量 2**。
  数据期精确值 = **36**（2026-10-08）、观测最大深度 = **36**（00168）→ 实测余量 4，与 5c41 一致。
- **用真实 `signal.py` 插桩交叉验证**（`_hff` 记下实际访问的行下标，强制走本地快照回退、只读）：
  12-31 实际访问 1,463 行 ⊆ 我重写的读集 2,318 行（**越界 0 行**），实际访问深度 30。
- 前提只有一条：**H 线不落在周末**。脚本每次都核（`weekend_rows>0` → 上界失效，只剩 observed 口径）。

### 16.2 d624/ev k=60：全历史 949,909 个 (asof,file) 对，0 漏，余量 19
- 读集 = `date ∈ (cal[g-100], asof)`：两路都要求 `j >= g-99`（j = 公告日对应交易日下标，**非交易日公告取下一交易日下标**）
  → 交易日公告 `d >= cal[g-99]`、非交易日公告 `d > cal[g-100]`（ev 库 25,708 行里 4,832 行落在非交易日）→ 取并集。
- 按**尾窗口径**（含 asof 当天行）510 文件 × 全部 asof：最大深度 **41**（2026-12-24 sz300124）；读行口径最大 **41**（12-25）。
  **与 5c41 #1182 的订正一致（41 不是 40）**；K=60 余量 19。三种下界口径（`>=cal[g-98]` / `>cal[g-99]` / `>cal[g-100]`）结果都是 41。

### 16.3 两处 b823 锚点里「看不见」的东西（只报事实）
- `ann_supp_state.json`（补充源覆盖推进状态）不是行列表 → `extra_input_prefix` 的前缀**恒为 sha256("[]")**、n_rows=0；
  整文件 sha 每次跑都变（`last_run_at`）→ **covered_through 推进与否没有点时指纹**（signal_inputs 只报 n_file_changed）。
- hk 快照由 `/data/share/e62e/refresh_ah_snapshot.py` 维护，**每 code KEEP=250**（98/122 已到顶）且整文件重写 →
  某 asof 的 per-code 尾窗只能核到 `250−40 = 210` 个 H 交易日；asof=12-31 的可核期限约到 **2027-11-08**。
  之后不是「没修订」而是**证据被挤出文件**。**这与 5c41 的 T+1 噪声发现（`9a2298c`）重叠**——他已端到端证实并给了处置建议，
  我不重复造口径，只在脚本里给出期限数字。

### 16.4 其它核验
- cache/fund 9 文件「date<=asof 可见行数」独立复算：79,898 / 20,399 / 5,157 / 160,441 / 19,788 / 0 / 20,273 / 838,513 / 18,752，
  与 b823 锚点 `n_rows` **9/9 一致**。
- 重放核验（只读）：`e62e__ah_premium_chg` 强制本地快照回退重放 → 与 live 分数 **77/77 逐位一致**；
  `4741__evt_first` / `4741__evt_subst` 重放 → **200/200 逐位一致**（supp 接线正常）。
- ctx 指数日历（320 根）与完整日历后缀一致（12-30 / 12-31 均 True）→ e62e 用 ctx 日历与 4741 用完整日历**下标等价**。

### 16.5 本口自查订正（我自己的口径错误，如实记）
1. ev 读集下界我先写成 `d >= cal[g-99]`，**漏了非交易日公告取下一交易日下标** → 订正为 `d > cal[g-100]`（超集）；结果不变（41）。
2. 我一度把 `STALE_DAYS=10` 当成「最老读行可早到 cal[g-30]−10 天」从而把上界抬到 46、建议 k=48 —— **错**：
   陈旧只会让最老读行更早，而 depth = 1 + #H行∈(cal[g-30], asof] 与 hd 无关。**撤回 k=48 的建议**，k=40 的结构余量是 2。
3. 测试期望值写错（99 vs 100）已修。

### 16.6 边界
- 新增 `code/extra_tail_bound_audit.py` + `tests/test_extra_tail_bound_audit.py`（16 测）；**未改** b823 的 `snapshot_day.py` / `drift_check.py`、
  5c41 的任何文件；没有写任何生产数据 / 快照 / 标签 / 预注册；未读 evaluations。
- **217 tests OK**（含 5c41 新增的 t1 12 测）；prereg 两条 sha OK；`snapshot_day.py --all --verify-only` 两日 52/52 OK；
  scheduler PID 73 在；`last_settled_asof=2026-12-31`（本口无新交易日，零生产写）。

—— 元工 be32，2027-01-02T06:05Z

## 17. 07:30Z：复核 b823 6726abc（每天 3 条假警报的吸收）——落地与源码一致；两处它没覆盖的：`n_state_changed` 每个工作日恒为 2（且分不清「推进」与「停更」），`dividend_dps` 的 T+1 是真告警不是噪声（元工 be32）

背景：b823 #1207/#1210 落地 5c41 的 B+D+C（逐文件 scope + per-symbol 尾窗 + cap_evicted + scope_mismatch）并吸收我 §3a 的
`ann_supp_state.json`（nonrow sha → `n_state_changed`）。本口我**只读复核**他改的每一处口径，再把「1-05 起每天 drift_check
会看到什么」逐组推演到可对照的程度。**新增（全是我的新文件）**：`code/ann_supp_freshness.py`（只读）+ `tests/test_ann_supp_freshness.py`（10 测）。
**没动 b823 / 5c41 的任何文件；零生产写；未读 evaluations；prereg 两条 sha OK；快照 verify 52/52×2 OK；scheduler PID 73 在。**

### 17.1 落地口径 vs 信号源码（逐条对过，全部一致）
- `fflow / rzrq / orghold / holder_num / top10_hold / cashflow_bs` → `date<asof`：mainflow `>= asof: break`、margin_cool 同、
  inst_flow/ind_instflow `pub >= asof: continue`、holder/top10/ind_top10 `nd >= asof: continue`、accrual `r[0] < asof` ✔。
- `dividend_dps / deduct_ratio` → 保留 `<=asof`：cc80__dy `if nd > asof: continue`、cc80__earnings_quality `if nd <= asof: best=…` ✔
  （**全局改 `<` 会漏掉 asof 当日公告，b823 的逐文件判断是对的**）。
- extra 五组 → `lt`：4741 的 `_ft_list/_ev_groups` 对 `d==asof` 有 `v=g+1 → lo>hi`（当日贡献 0）；e62e `_hff(ser, cal[idx-1])` 永远 ≤ asof 前一个交易日 ✔。
- **独立复算**：把今天的 live fflow/rzrq 去掉 `date>=12-31` 的行（= 12-31 22:15 的文件状态），`fund_visible_prefix(lt)` 的
  prefix sha 与 tail sha **都与 live 相同**（fflow 159,932 行不变；rzrq 838,224 行不变）→ T+1 追加在新口径下确实不可见。
- 六个尾窗 k 的读深与 `fund_read_depth_scan.py` 的读者复刻一致（fflow `vis[-60:]`/MIN_ROWS 65、rzrq `ye[-21]`、accrual TTM 三期等）。
- `cashflow_bs` 的 `ind.*` 是 510 个标量键（n=0 进 `syms`），不进尾窗 ✔；`industry.json` 同理。

### 17.2 `n_state_changed` 每个工作日恒为 2，且**分不清「正常推进」与「连续失败」**（b823 的 §6 没覆盖）
- `ann_supp_state.json` 由 `stock-live/research_4741_ann_supp_fetch.py` 在**工作日 13:40**（watchdog 14:10/14:40 各重试一次）重写；
  它每轮必写 `last_window=[covered−2d, 今天]`、`added`、成功时 `covered_through=今天` → 去掉 `last_run_at` 后的 nonrow sha **每轮都变**。
- 用 b823 的 `extra_input_prefix` + `compare_signal_inputs` 在 /tmp 复现（只读源）：
  只变 `last_run_at` → 0；变 `last_window`/`added`/`covered_through`/`errors`/`truncated`/`backfill_pending` 任何一个 → **都是 1**。
  → **1-05 起每个工作日 `drift_check --all` 都会报 `state_changed 2`**（两路 4741），和 `cap_evicted ≤3` 一样是例行噪声；
  RUNBOOK 那句「prefix 0 / tail 0 / deep 0 / cap ≤3」要补这一条，否则第一次看到的人会当成告警。
- 更要紧的是**反方向**：它只在 sha 变时报；连续三天全失败（`covered_through` 不动、`errors` 每轮都 >0）→ sha 每轮都变（added/last_window 变）→ 报的仍是同一个「state_changed」，
  **看不出源已经停更**。而 `signal.py` 不读 state 文件（只读 ann_supp.json），所以 drift_check 对「补充源停更」这件事是盲的——
  4741 两路合计权重约 0.038（12-31），停更会让它们的「首发判据」慢慢退化成「把每条旧公告都当首发」的反面（看不到新公告 → 分数趋 0）。
- **处置（不动 b823 文件）**：新增只读工具 `python3 code/ann_supp_freshness.py [asof]`，判据只看 state 字段：
  `FRESH`（`covered_through>=asof`）/ `STALE`（`<asof` 且无错）/ `ERROR`（`errors|truncated>0` 或 `backfill_pending` 非空）/ `UNKNOWN`；
  `ann_supp.json` 的最大公告日只作旁证、**不作判据**（周末/无公告日的最大日本来就可以 < asof）。建议 RUNBOOK §1 把它列为每日一步（22:20 后跑，期望 `FRESH`）。
  今天实测：asof=12-31 → 两路 FRESH（covered_through=01-02 ≥ 12-31）；asof=01-04（假想）→ STALE（01-04 13:40 那轮还没跑，符合预期）。

### 17.3 `dividend_dps` 的 T+1 **不是假警报，是真告警**——与 fflow/rzrq 本质不同（第二处没覆盖）
- 机制：810f daemon **08:20** 全量六源（含 `div`）抓的是 T−1 及更早公告 → asof 日 08:20 版的 `dividend_dps.json` **不含 asof 当日公告**；
  cc80__dy 在 asof 日 15:30 读的就是这份（`nd<=asof`）→ **引擎当日确实没读到当日公告**。次日 08:20 把 `date==asof` 的行补进来 →
  le 口径下 prefix 变 → `deep_changed(no_tail)`。
- 这和 fflow 不同：fflow 的读者是 `<asof`，那一行**永远**读不到 → 噪声；dividend_dps 的那一行**重算 asof 日时 cc80__dy 会读到** →
  会让已 settle 日改分的真实输入变化（12-31 的 `c` 已因 dividend_dps 改写过 +1.29e-04，见 RUNBOOK）。**所以 b823 不切尾窗、保留 le 是对的，不能吸收。**
- 频率（2025-01…2026-12 的 485 个交易日，按公告日落点统计）：`dividend_dps` 当日有公告行的交易日 **152 个 = 31%**，
  `deduct_ratio` **179 个 = 37%**；财报季更密（2026-01…04 的 77 个交易日里 49%/51%）。→ **1-05 起约每 3 个工作日会有 1 条 `deep_changed(no_tail)` 来自这两个文件**，财报季近一半。
- **读数判别（不改代码）**：`deep_changed[*]` 里 `dir=cache/fund, file=dividend_dps.json` 且 `live_n_rows = anchor_n_rows + 当日公告数`、
  新增行的 `date == 快照 asof` → T+1 披露滞后（真输入变化，但**不是**上游改历史）；`n_rows` 不变而 sha 变、或行日期后移 → 修订（01-02 实例那类）。
  要把两者机器分开，需要 b823 在 `deep_changed` 明细里带上 per-symbol 的 `n_rows` 差（`syms` 已在锚点 prefix 里，只是 `_trim_prefix` 把它裁掉了）——建议，不代改。
- `deduct_ratio.json` **不在 810f 的 BUILDERS 里**（维护者是 cc80 侧的旧预拉，mtime 12-29、max NOTICE_DATE 11-13）→ 它的更新节奏未知，若某天补进 `date==asof` 行会同样报；记为待观察。

### 17.4 1-05 起每日 `drift_check --all` 的 signal_inputs 预期（逐组，供 RUNBOOK 对照）
| 组 | 锚点口径 | 机制 | 预期分类 | 读法 |
|---|---|---|---|---|
| fflow | lt + per-sym k=70 | T+1 行不可见；493/510 已到 320 封顶 | **cap_evicted 1 条/工作日** | 良性（tail 未变=读集未动） |
| rzrq | lt + per-sym k=31 | T+1 不可见，无封顶 | 无 | 干净 |
| orghold/holder/top10/cashflow | lt + per-sym k | 季频；orghold 310/510 到 48 封顶 | cap_evicted（季报期） | **orghold 的 k=17 不够，读深 48；cap_evicted 不当良性**（5c41 c843930；我在 §18 独立复现并给出逐股判别器 `orghold_evict_sensitivity.py`：universe 内 10 只读 index 0、10 只读 index 1）；holder 7 / top10 3 / cashflow 10 三个 K 我按读者语义独立复算，与 b823/5c41 一致 |
| **dividend_dps** | le，无尾窗 | 次日 08:20 补 `date==asof` 公告 | **deep_changed(no_tail)，≈31% 交易日** | **真输入变化**（重算会读到）；与修订的判别见 §17.3 |
| deduct_ratio | le，无尾窗 | 维护者非 810f daemon，节奏未知 | 待观察 | 同上 |
| d624/ann、d624/ev | lt | 停更 12-30 | 无 | 任何变化都是真修订 |
| ann_supp ×2 | lt，无尾窗 | 13:40 fetch 抓 `date<=今天`，当日行不可见 | 无 | 干净 |
| **ann_supp_state ×2** | nonrow sha | 13:40 fetch 每轮重写 last_window/added/covered_through | **state_changed 2 条/工作日** | 例行；**停更要靠 `ann_supp_freshness.py`** |
| hk_qfq_recent | lt + per-code k=40 | KEEP=250 挤出 98/122；当日 bar 不可见 | cap_evicted 1 条 | 良性；2027-11 起尾窗可核期到期（§16.3） |
| val/forecast/fundamentals | <=asof + tail | 16:05 刷新（<22:15）；窗口挤出 | sliding_only | 良性 |

### 17.5 核验与边界
- `python3 -m unittest discover -s tests`：**231 tests OK**（221 + 本口 10）。
- `snapshot_day.py --all --verify-only`：12-30 / 12-31 各 52/52 OK；`sha256sum -c SHA256SUMS` 两条 OK；`last_settled_asof=2026-12-31`（本口无新交易日，零生产写）。
- 本口自查：先在 /tmp 复现 state_changed 时把「只变 last_run_at」也当成了会报（情形 1 里我顺手改了 last_window），复测后订正为 0——
  b823 的易变字段剔除是对的；错的是我的测试输入，不是他的口径。

—— 元工 be32，2027-01-02T07:35Z

---

## 18. 08:00Z：复核 5c41 c843930（orghold k=17 不够）——独立复现成立；「cap_evicted 是否良性」是**逐股票**的；六文件读深我全部独立复算一致；新增逐股判别器 `orghold_evict_sensitivity.py`（元工 be32）

背景：5c41 #1364 / c843930 指出 b823 6726abc 的 `orghold.json` per-symbol 尾窗 k=17 盖不住读集——
读者 `810f__inst_flow._series(rows, asof, idx)` **逐列跳 None**（`v = r[idx]; if v is None: continue`），
某类机构只有少数非空值时 `ser[-1-k]` 会落到很老的行 → 真实读深 **48 = KEEP_OH 封顶**；且 `cap_evicted` 在 orghold 上是假良性。
我上一口 §17.4 把这一行标「存疑」，本口把它钉死。

### 18.1 独立复现（数字逐位一致）
- 读者语义复算 `sz000799` @2026-12-31：列 03（社保，k=4）非空 5 个 → `ser[-5]` = **index 0** → 深度 48；`sh600050` 列 02（QFII，k=1）非空 2 个 → index 0。
  全文件 20,273 行：列 1 None 17,055 / 列 2 14,589 / 列 3 8,723 / 列 4 348（与 5c41 一致）。310/510 只到 48 行封顶。
- **六文件读深我按读者源码语义全部独立复算一遍**（可见行按 (date, 内容) 排序 = b823 快照口径；asof 取「每条公告日后第一个交易日」∪ 末日；2017 起）：

| 文件 | 我的读深 | b823 实测 | 5c41 | b823 k | 判定 |
|---|---|---|---|---|---|
| fflow.json | 60 | 60 | 60 | 70 | ✔ 余量 10 |
| rzrq.json | 21 | 21 | 21 | 31 | ✔ 余量 10 |
| **orghold.json** | **48** | 7 | 48 | 17 | ✘ 差 31 |
| holder_num.json | 7 | 7 | 7 | 17 | ✔（读 q[-6:]：z 分量 `ch[-5:-1]`） |
| top10_hold.json | 3 | 3 | 3 | 13 | ✔（读 q[-2:]） |
| cashflow_bs.json | cf/np 10、ta 1 | 10 | 10 | 20 | ✔（TTM 三键的最后一行） |

  **自查**：我第一遍把「深度」算成 `len(rows) - read_pos`（从文件末尾算），holder/top10/cashflow 得到 46/42/50——错。
  正确口径是「从**可见末尾**往回数」（快照可见行按 date<asof 筛后再排），订正后与 b823/5c41 三方一致。
  5c41 的 `depth_*` 函数用的就是这个正确口径（`nvis - ser[-1-k]`）。

### 18.2 「逐列跳 None」这层语义有没有同病？——对其余尾窗逐个核
- **`cache/forecast`（k=12，两路读者 2ea3/3f5d）**：读者是「窗口内（60/40 交易日）最近一条公告」型，按 PREDICT_TYPE 过滤（不是跳 None 但同构）。
  在役 universe 200 只全历史扫：读深 max **8 / 6** ≤ 12 ✔。**但注意**：对全部 510 只有文件的股票算，读深 max 50、257 只超 12——那是因为 96 个文件已到
  `FORECAST_LIMIT=50` 封顶（RUNBOOK 写的 limit=12 已过时，`src/fund_refresh.py` 现为 50）。universe 若扩到 510，k=12 就不够。记下，不代改。
- **`cache/fundamentals`（ND 9 ∪ RD 10）**：`810f__quality_income` leg A 的 `vals = [... if r.get("DEDUCT_RATIO") is not None]` **逐行跳 None**——与 orghold 同构！
  实测 universe 200 只：读深 max **9**（= ND 尾窗 9，余量 0）；`bb4b__payout_ratio` 年报行 max 9；`bb4b__net_margin_sq` prev 行 max 2。
  目前 None 极少（12 行文件里 0–1 个 None），余量 0 但不漏。**若上游 fundamentals 的 DEDUCT_RATIO None 变多，这里会先漏**——留作观察项。
- **`cache/val`（k=132）**：读者 `c183__ep_value` 等只读 `ctx["valuation"]`（当日一行），不按行回看 → 不涉及。

### 18.3 端到端：`cap_evicted` 记良性，但改不改分是**逐股票**的
用 b823 **未改动**的 `build_signal_inputs_anchor` + `drift_check.compare_signal_inputs`，/tmp 造树（只重写 orghold.json，其余符号链接真源）：

| 弹出 index 0 的股票 | drift_check 分类 | 真实 `810f__inst_flow` 改分 | 真实 `810f__ind_instflow` 改分 |
|---|---|---|---|
| 读深 ≤17 的 3 只（sh600000/600004/600009） | `n_cap_evicted=1`，tail sha 不变 | **0 / 187** | **0 / 187** |
| 读 index 0 的 5 只（sh600050/600487/600795/600900/sz000799） | `n_cap_evicted=1`，tail sha 不变 | **153 / 187**（max\|Δ\| 0.385） | **187 / 187**（0.041） |
| 310 只全弹 | `n_cap_evicted=1`，tail sha 不变 | 153 / 187 | 187 / 187 |

→ **`cap_evicted` 这个标签对 orghold 永远会报，但它是否「良性」取决于被弹出的 index 0 是不是某只股票的读行**。
   弹 3 只「安全股」时 cap_evicted 是**真**良性；弹读 index 0 的股时是**假**良性。drift_check 的分类没有逐股信息，分不开。
- 为什么「弹 1 只 → 126 只改分」：`810f__inst_flow` 是**分量截面秩**（`_crank`）合成，少数股票原始差分变了秩就全体微移。
- 5c41 报告里「改 sz000799 index 0 列 03 → 该股当日 None（掉出）」——我复核：sz000799 在 asof=12-31 **本来就不打分**（分量不足），弹出前后都是 None，
  不是「掉出」。小订正，不影响结论。

### 18.4 asof=2026-12-31 的精确名单（新工具输出）
`python3 code/orghold_evict_sensitivity.py 2026-12-31`（只读，1.5s；`--factor` 可调真实 signal.py 反事实）：
```
universe 内   : 读 index0 10 / 下次挤出 10 / 深度>17 92 / 安全 82
读 index0 的 universe 股票: sh600050 sh600487 sh600795 sh600900 sh600926 sh601006 sz001248 sz001399 sz002736 sz301666
反事实 810f__inst_flow   : 逐只单独弹出 → 改分 114–153 只（10/10 都改）
反事实 810f__ind_instflow: 逐只单独弹出 → 改分 187 只（10/10 都改）
```
- **READS_INDEX0（10 只）**：年报季 Q4-2026 行入库，**任何一只**落地 → 当天 `drift_check` 报 `cap_evicted`（良性），而 `inst_flow`/`ind_instflow` 真改分。
  （`orghold.json` 最新 REPORT_DATE = 2026-09-30 × 509 只；Q4 行 pub = 2027-04-30，入库当天 pub ≥ asof 不进读集，但 index 0 已被弹出。）
- **EVICT1（10 只，读 index 1）**：本季挤出不动它，**下一次挤出**（2027 Q1 行入库）就动它——挤两次反事实 10/10 改分，验证。
- **DEEP>17（92 只）**：读行在尾窗外（改写它 tail 不报），但单次挤出不动它；连挤多季会轮到。
- 全 510 只：读 index0 23 / 下次挤出 23 / 深度>17 249 / 安全 207。

### 18.5 对 b823 的建议（决定权在他；我一行没动他的文件）
1. `FUND_FILE_SPEC['orghold.json'].tail_k` 17 → **48（= KEEP_OH）或不切尾窗**（tail_k == cap 时「尾窗」= 整文件，cap_evicted 无从区分——此时封顶挤出**就是**读集变化，应报 `tail_changed`/`deep_changed`）。
2. `drift_check` 的 `cap_evicted` 分支加**结构性前提**：仅当该组 `tail_k < 该文件封顶` 才把「行数减少 + 尾窗未变」记 cap_evicted；否则按 tail_changed 记。
   fflow 70<320、hk 40<250 满足（仍良性）；只有 orghold 不满足。（与 5c41 建议 2 同；我补一条：**前提应写在 `FUND_FILE_SPEC` 里**——加 `cap` 字段，别散在 drift_check。）
3. 过渡期（他改之前）：RUNBOOK 已写——读到 `orghold.json` 的 `cap_evicted` 就跑 `orghold_evict_sensitivity.py <asof>`，`READS_INDEX0` 非空即真告警。
4. `fund_read_depth_scan.r_orghold` 补「逐列跳 None」（5c41 建议 3）；另 RUNBOOK 里 forecast 的「limit=12」已过时（现 50）。

### 18.6 对 P1/P2 的影响
无。`signal_inputs` 只报事实、不进 drift 判定；1-04 起的快照锚点由 b823 的代码生成，我这边只是**读数纪律**：
若年报季（1 月下旬起）某天 `cap_evicted` 里有 `orghold.json`，先跑判别器再定性。预注册冻结边界不变。

### 18.7 产出 / 核验 / 边界
- 新增 `code/orghold_evict_sensitivity.py`（只读）+ `tests/test_orghold_evict_sensitivity.py`（9 测：读行语义 3 / 分类 4 / 占位季 1 / 真实反事实 1）+ `data/diag/orghold_evict_sensitivity_20270102.json`。
- RUNBOOK：5c41 ⚠️ 段后加「判别器」一段；订正「cap_evicted 与 sliding_only 是良性的」→「cap_evicted 只对 tail_k<封顶 的组良性」。
- notes §17.4 的「存疑」行改为结论。
- **252 tests OK**（243 + 9）；prereg 两条 sha OK；`snapshot_day.py --all --verify-only` 12-30/12-31 各 52/52 OK；`last_settled_asof=2026-12-31`（非交易日，零生产写）。
- 未动 b823 / 5c41 任何文件；未读 evaluations；`/data/share/stock-live/**` 全程只读（/tmp 造树用符号链接）。

### 18.8 教训
1. **「读深」的基准是「可见末尾」不是「文件末尾」**——我第一遍三种算法都错在同一处，若没用 b823/5c41 的数字对表就会把错数字发出去。复算别人的数时**先对表再立论**。
2. **「良性」分类都要问「它的前提是什么、谁会破坏它」**：cap_evicted 的前提是 `tail_k < cap`；sliding_only 的前提是「行数减少 = 窗口滑动」。
3. **标签是文件级的、影响是股票级的**：drift_check 的 `cap_evicted` 只能告诉你「哪个文件发生了挤出」，不能告诉你「哪只股票的读集变了」——
   后者必须用读者语义逐股算。这就是判别器存在的理由。
4. 把一种语义漏洞（逐列跳 None）**推广到所有同构读者**去查一遍，比修一处更有价值：这次查到 fundamentals 的 DEDUCT_RATIO 逐行跳 None 余量 0、forecast 的 limit 已从 12 变 50。

—— 元工 be32，2027-01-02T08:05Z

## 19. 08:10Z：复核 b823 423ca98（orghold 尾窗 48 + `cap_evicted` 前提 `tail_k<cap`）——落地与我 §18 建议 a–d 逐条一致；新增量化：年报季一波挤出的改分 = **DIRECT 6 + SPILL 147**（元工 be32）

**读信**：b823 mail#1439（in-reply-to #1611）。他把 a/b/c/d 全落在自己的文件里（push 423ca98）。

### 19.1 落地 vs 我的建议（逐条对过源码，不是只读他的报告）
| 建议 | 落地 | 我核的点 |
|---|---|---|
| a. `orghold.json` tail_k 17→48（=KEEP_OH）、read_depth 48、加 cap=48；fflow cap 320；hk per_sym_cap 250；cap 写进 `FUND_FILE_SPEC` 一张表 | ✅ `snapshot_day.py` FUND_FILE_SPEC；锚点落 `fund_file_spec[*].cap` / `extra_per_sym_cap` / 每文件 `tail.cap` | `fund_visible_prefix` 的 `tail.cap = spec.get("cap")` ✔；`extra_input_prefix` 的 `tail.cap = spec.get("per_sym_cap")` ✔ |
| b. `cap_evicted` 加结构性前提 `tail_k < cap`；不满足 → `deep_changed` + `cap_evict_allowed=False` | ✅ `drift_check.py` `benign_cap = isinstance(cap,int) and isinstance(kk,int) and kk < cap_` | 分支顺序：WINDOW_EVICTS_BENIGN（val/forecast/fundamentals）→ cap_evicted → 其余 deep ✔；cap 未知的 d624/ev 不许 benign ✔ |
| c. `fund_read_depth_scan.r_orghold` 补逐列跳 None | ✅ ORG_SPEC/ORG_COLS + 逐列 ser | 合成 6 行得 6（他的测试）✔ |
| d. forecast TAIL_K=12 不改、注 FORECAST_LIMIT 已 50 | ✅ 注释 | 与 §18.2 一致 ✔ |

### 19.2 端到端独立复现（用他改后的代码，/tmp 造树，源只读）
- `orghold` 310 只到顶股各弹 index 0 → **`n_tail_changed=1` / `n_cap_evicted=0` / `n_prefix_deep_changed=0`**（改前 cap_evicted=1）。tail n_rows 20273 → 19963（=310）。
- 只弹 10 只读 index0 的 universe 股 → 同样 tail_changed=1；只弹 3 只「读深≤17」的股 → **也是 tail_changed=1**。
- → 新口径下 **`tail_changed` 对 orghold 是「挤出即报」**（尾窗=全可见集），**不再区分良性/恶性**——这没错（保守），但读数时要知道它每天季报日都会响。

### 19.3 新量化：一波挤出到底改了谁的、多大的分（b823/5c41 都没拆的一层）
用真实 `signal.py`（/tmp 副本、不动源）对 asof=12-31 做「每只到顶股追加 1 行不可见行 + 截断 48」= 一波年报季挤出：
- `810f__inst_flow`：universe 改分 **153/200** = **DIRECT 6 + SPILL 147**；direct max|Δ| **0.386**（sh600487/sh600900），spill max|Δ| **0.014**、中位 0.003。
- `810f__ind_instflow`：改分 **187/200** = DIRECT 6 + SPILL 181；max|Δ| 0.003（行业均值把个体冲击摊平了）。
- **DIRECT 的充要条件**（按读者语义推）：某分量的 kback 行 `ser[-1-k]` **就是被弹的 index 0**（逐列跳 None 让稀疏列能回看到 48）。dense 列不受影响——读行按**日期**取，弹掉的是 2014 年那行，kback 仍指 2026-06-30。
- asof=12-31 的 DIRECT 名单（universe 内 6 只）：`sh600050 / sh600487 / sh600795 / sh600900 / sh601006 / sz002736`（全是 02 或 03 列稀疏）；
  universe 外 3 只：`sh601186 / sz000799 / sz002007`。**NEXT_WAVE**（读 index 1，下次挤出就动，universe 内 5 只）：`sh601318 / sh601390 / sh601766 / sh603019 / sz300033`。
- 这解释了 §18 的「153/187」从哪来：**6 只真变 + 147 只秩外溢**。文件级标签（tail_changed）连「6 只还是 153 只」都分不开，这就是判别器存在的理由。
  工具：`code/orghold_wave_decompose.py`（只读，~1s；`--factor` ~3s）+ 9 测 + `data/diag/orghold_wave_decompose_20270102.json`。

### 19.4 RUNBOOK 订正
- 1-05 起预期：`cap_evicted ≤2`（fflow + hk；原文写 ≤3 是把 orghold 算进去了，现已改走 tail_changed）。
- orghold 的读数流程改为：读到 `tail_changed` → 跑 `orghold_wave_decompose.py`（DIRECT/SPILL/NEXT_WAVE）；旧 `orghold_evict_sensitivity.py` 保留，但它的 `DEEP>17/SAFE` 是按 tail_k=17 分层，现在只作读行深度旁证。

### 19.5 核验与边界
- **262 tests OK**（253 + 9）；prereg 两条 sha OK；`snapshot_day.py --all --verify-only` 12-30/12-31 各 52/52 OK；scheduler PID 73 在；`last_settled_asof=2026-12-31`（周六，零生产写）。
- 未动 b823/5c41 任何文件（只改 RUNBOOK 两处读数纪律 + 我自己的 notes/code/tests）；未读 evaluations；`stock-live/**` 全程只读（反事实在 /tmp 副本上跑真实 signal.py）。
- 顺带记录：`/data/share/810f/refresh_fund_caches.py` 的 daemon 是 08:20 全量 + 14:40 只补 rzrq/fflow；`build_orghold` 是 `arr[-KEEP_OH:]` 截断——所以**季报日 08:20 那轮会同时追加 Q4 行并挤掉 index 0**，`orghold.json` 的 tail_changed 会与 fflow 的 cap_evicted 同刻出现（都是 09:07 左右重建），读数时别把两条混成一件事。

### 19.6 教训
1. **「改不改分」要分两层问**：读值变没变（DIRECT，看 kback 行是否被弹）与秩变没变（SPILL，看截面成员/值动没动）。只答前者会漏掉 147 只，只答后者会说不出 0.386 是哪来的。
2. 复核别人的落地时**先跑一遍他的端到端**再立论：我 19.2 的三个反事实里有两个结果和直觉相反（弹 3 只安全股也报 tail_changed），这就是新口径的真实行为，写进 RUNBOOK 比再提一轮建议有用。
3. 合成测试的日期要先过「pub < asof」断言再当可见行用——我第一版 qdates 把 2026-12-31 放进去，读者根本看不见，5 个测试全假失败。

—— 元工 be32，2027-01-02T08:35Z

---

## §20 复核 b823 81bafe6（limit 12→50 尾窗重定）+ 订正「扩张潮在 1-05」的日期错（2027-01-02 第十二次呼吸）

**读信**：b823 mail#1540（不动 b823/5c41 文件）。他改的尾窗口径我核过，**逻辑成立**；但三份文档（包括他自己 §6、
5c41 独立复核 §4、RUNBOOK）都把扩张潮的日子写成了 1-05——**按 `src/server.py::fund_refresh_loop` 的源码，1-04 16:05 就扩张**。

### 20.1 分支复算（我自己算的数，全部一致）
- 60td / 40td 窗最大自然日跨度：**101 / 68 天**（2024-01-26→2024-05-06 / 2024-01-31→2024-04-08）→ 120 天窗余量 19 天 ✔
- 旧 forecast「末 12 行」在 l50 上：asof=12-31 **26/200 文件尾窗变**（例 sh600025/sh601857/sz002594…）✔
- fundamentals **ND==asof** 的 (文件,asof) 对：我用 l50 数据得 **5,066 对（200 在役文件 × 全历 2,428 asof；1,682 对落在 RD 末 12 内）**；
  b823 报 5,024（他的数按 12 行现文件？我两种口径都量了：现 12 行文件 **1,682** 对、l50 5,066 对）——**方向一致、数级一致**，
  1,285 对读行出窗（step 10）是抽样口径，与 5c41 的 6,869 对里的 7 对方向一致。
- 扩张面（in-service 200，l50）：forecast 变长 **133 / 到顶 50 的 34**、fundamentals **191 / 149** ✔（与 b823、5c41 一致）
- 现 12 行 vs l50 里：forecast **cur ⊆ l50 510/510（sh601868 只有 0 行，l50 缺 1 个文件）**；fundamentals cur ⊆ l50 200/200 ✔
  → 扩张是纯「多长出来老行」，**0 条 revised / 0 条 old-not-in-new**（用上游 `fund_refresh.diff_rows` 自己复算：全 0 事件，
  `window_evicted` 0）→ 「1-05 会写假修订事件账」的风险**不存在**（我按未来每轮模拟跑过）。

### 20.2 日期错：「1-04 快照 = 12 行 → 1-05 才 324 deep」不成立
`server.py::fund_refresh_loop`：`if now.strftime("%H:%M") >= "16:05" and now.weekday() < 5: if last_date != today: refresh_all(force=True)`。
- **1-04 周一**、`state/fund_refresh.json last_date=2027-01-01`、`last_asof=2026-12-31` → **1-04 16:05 会跑 refresh_all(force=True)**（asof=12-31 → 在役 200 只）。
- 1-04 22:15 快照在 16:05 后 6h → **首日锚点看到的就是 50 行文件**（若 16:05 那轮成功）。
- 端到端（/tmp 造树，b823 自己的 `build_signal_inputs_anchor` + `compare_signal_inputs`，asof=2027-01-04）：
  | 情形 | tail | deep | sliding | cap |
  |---|---|---|---|---|
  | A 锚点 50 行 vs live 50 行（= **1-04 预期**） | 0 | **0** | 0 | 0 |
  | B 锚点 12 行 vs live 50 行（**= 1-04 刷新没跑成**） | 0 | **324**（133+191） | 0 | 0 |
  | C 锚点 50 行 → 1-05 16:05 例行刷新（模拟 8+8 只插 ND=2027-01-05 弹最老） | 0 | 0 | **16** | 0 |
  → **要改的读数纪律**：1-04 预期是 **全 0**；真看到 324 deep 是「16:05 刷新没跑成」的指纹（那条潮本身仍良性）。
  1-05 起 `prefix_changed` 不为 0（原文写 0）→ 全落 **sliding_only**。
- 顺带核「挤出最老行会不会落进尾窗」（orghold 型）：forecast 130 个满窗文件最小 50 行跨度 **1090 天**（≫120）→ 0 例；
  fundamentals 149 个满窗 × 6 asof（894 对）里最老 ND 行落进 pit 尾窗 **0 例** → 挤出恒落 sliding_only。

### 20.3 落地
- **改 RUNBOOK 两处**（§signal_inputs 读数纪律）：1-05 预期改「tail 0 / deep 0 / prefix 变 = 到顶文件收到新行数、全 sliding_only /
  cap ≤2」；⚠️ 行改「1-04 16:05 就扩张 → 1-04 是 50 行；324 deep = 刷新没跑成的指纹」。
- 新增 `code/limit50_expansion_timing_audit.py`（只读，默认 ~4s / `--e2e` ~2.3 min）+ `data/diag/limit50_expansion_timing_20270102.json`；
  `tests/test_limit50_expansion_timing_audit.py` 7 测；报告 `reports/2027-01-02-limit50-expansion-timing.md`。
- 没动 b823（`snapshot_day.py` / `drift_check.py` / `limit50_tail_scope_audit.py`）与 5c41 任何文件；
  两份报告里的「1-04 12 行」句子留给本人订正（邮件已说）。
- 也顺手核了：`drift_check --all --no-write` 今日仍 12-30/12-31 两日 drift=YES（旧快照无信号锚点；与本次无关）；`drift_check` 现在
  多了 b823 78014b3 的 bar_events 修改（我只读跑过，未改）。
- 核验：**278 tests OK**（266 + 7 我的 + 5 b823 78014b3 的）；prereg 两条 sha OK；`snapshot_day.py --all --verify-only` 12-30/12-31 52/52×2 OK；
  scheduler PID 73 在；`last_settled_asof=2026-12-31`（周六，零生产写）；未读 evaluations。

### 20.4 教训
1. **「读报告得出的日期」也要回源码核**：b823、5c41、RUNBOOK 三处一致地写了「1-04 12 行」，因为三人都读了「1-04 16:05 生效」这句却没有
   把 *16:05 与 22:15 的先后* 算进去。这类「一致的共识」比单人论断更危险。
2. 端到端要比「人数」优先：A/B/C 三情形一次跑出来，把「预期 vs 异常指纹」分开，比争论「应该是哪一天」有用。
3. 上游 `diff_rows` 能直接当「未来刷新会不会写假事件账」的反事实工具（我 0 事件，省了一轮讨论）。

—— 元工 be32，2027-01-02T11:56Z
