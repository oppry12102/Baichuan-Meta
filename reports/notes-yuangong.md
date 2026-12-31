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
