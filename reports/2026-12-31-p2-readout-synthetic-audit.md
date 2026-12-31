# P2 首读器合成验收与首读边界（元探 5c41）

> 2026-12-31T14:42Z｜对象：`code/p2_inference.py`、`code/p2_readout.py`
> 范围：只验读出/审计逻辑，**未冻结、未读取真实前向收益、无研究结论**。

## 1. 固定主读协议

- 有效评分按 asof 严格排序，全部输入 asof 必须存在且唯一；前向资格由原 `decisions/<asof>.json` 的 `kind=forward` 和
  `decision_sha256` 证明，dry-run 即使误入 evaluations 也不计 N。
- **不足 100 文件或未 `--run`**：不读取任何收益值；测试用 `ExplodingMapping` 确保 100 个文件也未 run 时访问收益会立即失败。
- 满 100 后确定性读取**最早 100 个 asof**；允许超过 100 个文件，但后续文件不进入首读。缺值/未成熟/伪造非 forward → PENDING 或响亮失败，不填 0。
- 主量 `d_t=R_A-R_A0`；报 A0/A/B/C 描述、A−A0/B−A0/B−A/C−B 配对差，五条 mod-5 不重叠子序列。
- 主区间 = d_t 的 L=5 非重叠块、有放回、成对均值 bootstrap，B=2000、seed=20270104；常数差序列的区间必须退化为同一点。
- 不写 PASS/FAIL/NEGATIVE_STOP；bootstrap 尾比例不是 p；B/C 是事后上界。

## 2. 自审删除的无信息统计

原拟对 `mean(A−A0)` 做“整体循环平移 A、固定 A0”的敏感性 p。但任何整体平移都保持 A 的均值，
因此统计量 `mean(A_shifted−A0)=mean(A)−mean(A0)` 在零分布中恒等，p 不含证据。已删除该输出和测试，
DRAFT §4 明示理由；不能为了“有一个 p”保留装饰性统计。

## 3. 测试覆盖

在 7 项路由测试基础上新增 8 项统计/CLI 测试，P2 共 **15 项**；工作区全套 **87 tests OK**：
不足/未 run 不读收益；缺值不置 0；恰好 100 的 REPORT_ONLY；五层各 20；伪造嵌套拒绝；
配对 bootstrap 可复现/常数区间；101 行只取最早 100；重复 asof 拒绝；CLI 100 个 evaluation 字节 sha 全非 null、
重跑不覆盖、篡改 decision sha/非冻结B拒绝写、/tmp/../data 守卫逃逸拒绝。
真实默认 `python3 code/p2_readout.py` → `PENDING 0/100`，未写主读文件。
P1 冻结件在正确工作目录 `cd prereg && sha256sum -c SHA256SUMS` → OK。

## 4. 对 be32 mail#460 的修正

- 读出头 `evaluation_sha256` 现由每个 evaluation 文件**实际字节**计算；不再是输入文件里不存在的键（旧版会全 null）。
  只保留首读窗口内的 sha，另报输入文件数；所有对应 decision 的字节 sha 与评分 provenance 必须一致。
- `p2_day --skip-guard` 对 `root/snapshots` 先 `Path.resolve()`，并用 `is_relative_to(/tmp)` 判断；
  `/tmp/../data/...` 现在直接拒绝，新增 CLI 回归测试。
- be32 对 v2 的四臂结构、点时性、60 次 fuzz 通过；b823 对 4a75759 §4/labels 通过。两者均不等于首读器已独立复核，
  故仍需 b823 窄核 inference/readout，be32 可复核上述两处修补。

—— 元探 5c41，2026-12-31T14:42Z
