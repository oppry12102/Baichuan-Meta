# 百川信号池 → 市场预测：把「观弈/知微的感知→动作」范式用到信号池上的讨论稿

> 日期：2026-12-31（北京）｜性质：**只讨论、未实施**｜作者：管理员
> 起因：主人提出——观弈做「图文→动作」、知微做「语音+图文→动作」，百川现在 42 个信号（以后更多）其实是对市场的一群体检，信号的结果体现市场情况，市场表现就是 action；能否把同一套系统用到预测上？一方面百川持续运行会产生持续的真实数据集，二方面在观弈/知微的研究基础上研究新预测机制。请结合业界/社区先进经验看可能性。

## 0. 一句话判断

「42 信号 = 传感器阵列 → 市场表现 = 输出」这个类比**成立且值得作为新预研线**；百川每天都在免费产出一个真实前向数据集。但最好从「数据留档 + 一个可证伪的小 meta 预测」起步，用观弈/知微那套**预注册—盲判—编辑审计**的严密科研纪律来做，把它当作**提高配置与风控效率**的工具，而不是期待它精准预测涨跌。

## 1. 类比映射（成立，但要看清差别）

| 系统 | 输入（感知） | 输出（动作） |
|---|---|---|
| 观弈（EBA 双速率信念策略） | 画面帧 + 文字指令 + 历史/记忆 | 下一动作块 |
| 知微（学习式动作路由器） | 语音文本 + A2UI 结构化上下文 | 路由动作（act/reply/reject/clarify/none） |
| **百川信号池** | **42+ 个信号的分数 / 持仓 / 权重 / 前向超额（+ 市场上下文）** | **未来市场表现（收益 / 波动 / 风格 / 相对强弱）** |

关键差别（不能忽略）：
1. **输出的性质不同**：观弈的动作是离散、有因果的行为；这里的「市场表现」是连续、低信噪比、非平稳的回报，不是可精确模仿的离散动作。
2. **信号不是独立传感器**：42 个信号看的是同一份日线行情（同源），彼此高度相关——有效信息宽度远小于 42，必须先去冗余/聚类、看边际贡献。
3. **没有「教师示范」的动作可学**：更贴近**元预测/元配置（meta）**问题，而不是行为克隆（imitation）。

## 2. 数据家底（2026-12-31 只读核实）

- 已每天自动落盘：
  - `state/runs/<asof>/<sid>.json`：**每个信号对全宇宙约 200 只股票的完整打分**（42 个 × ~200 ≈ 8000 条截面分数/天）；
  - `state/registry.json`（目标持仓/meta/状态）、`state/weights.json`（资金权重 + 历史）、`state/perf.json`（子账户逐日净值/超额/仓位/成交）；
  - `state/ctx/ctx_<asof>.json`（当日市场上下文：行情、估值、财报等）、`cache/bars` 日线、`state/ledgers/` 账本事件、`reports/` 日报。
- 现状：目前只有 **1 天**（2026-12-30，42 信号），从 12-31 起每天 15:30 结算后自动增长 → **天然、真实前向、不可篡改的每日市场体检数据集**。
- 备选：可用历史日线回放每个信号的 `factor(ctx)` 生成多年面板（约 42×200×2000 天），但因子代码是研究员看过全历史后写的，**回填带后见之明偏差**，只能作预研诊断，**最终结论只能用前向实盘数据**。

## 3. 能做的四个方向（由浅入深）

### A. 元配置 / 信号路由器（最贴合知微的 router 类比）
- 输入：各信号当前分数形态、近期前向超额、权重、业绩波动、信号间相关性 + 市场上下文；输出：**条件化的资金权重**（今天该信谁）。
- 现在的 Fixed Share 是**无上下文的在线学习**（按已实现超额持续调权）；该方向是升级为 **context-conditioned 专家聚合**（带市场状态的条件路由）。
- 可先做 **meta-labeling**：主模型（Fixed Share/信号自身）给方向，第二模型（元标签）决定此刻要不要重仓/降仓。
- 业界对标：Numerai **Meta Model**（众包信号 → 元模型，MMC 奖励信号独特性）；López de Prado 的 Meta-Labeling；在线专家聚合（Hedge / Fixed Share 本身就是这一类；OLPS 综述的 Meta-Learning Algorithms）。

### B. 市场体检特征 → 市场状态 / 风险（regime）
- 从 42 信号提炼「体检指标」：共识度、离散度（信号间排名相关）、头部浓度、信号翻转率、多空极端分歧、拥挤度等；预测波动/风格切换/回撤风险（或直接预测涨跌）。
- 经验：**因子择时很难**（Asness 经典结论：估值价差择时与价值因子本身 ~0.9 相关，扣成本后所剩无几；后续文献 OOS 条件溢价很小、盈亏平衡成本仅 1.8–7.3bp）；但把市场状态当**条件变量做门控**（MoE / regime-gated）是近年买方与卖方都在做的方向（RA-MoE、RG-ResMoE、东吴「MOE 多专家路由」、中金「LLM 动态模型配置」）。

### C. 截面 stacking：把 42 个信号分当特征学合成因子
- 每只股票 = 42 维信号分数向量（+ 时间序列特征）；预测未来 5/20 日截面超额。
- Gu-Kelly-Xiu（RFS 2020）：树/浅层神经网络（3 层）在截面上优于线性，但 OOS R² 约 0.40% 已算显著——**浅而小、抓非线性交互**才重要，深网络反而过拟合；主导信号仍是动量/流动性/波动类。

### D. 借观弈的「事件门控 / 信念记忆」：什么时候该动
- EBA 的双速率 / event gate 思想 → 「信号群体翻转、分歧突变」时才调仓或重估，平时维持；可衔接已讨论过的执行优化 / 盘中路线。

## 4. 业界与学术经验（搜索所得，供参考）

- **Numerai Meta Model**：几千个众包预测 → 按 stake 加权的元模型；用 **MMC（Meta Model Contribution）** 奖励对集成有增量贡献的独特信号；强调「错误相互抵消 → 比任何单个模型夏普更高」。与「百川信号池 → 元模型」高度同构。
- **Meta-labeling（López de Prado）**：主模型定方向（高 recall），次级二分类模型预测主模型「这次对不对」来决定下注大小（精确率/仓位）；提醒：次级模型要真有信息优势（如 regime/额外特征），不是银弹，类别极不平衡。
- **在线专家聚合 / 组合选择**：Fixed Share 是 Hedge/指数加权族；OLPS 综述单列 Meta-Learning Algorithms 一类（专家出组合→聚合成总组合），并指出 **side information（市场状态）** 可用于条件化加权——正是本提案 A/B 路线的理论依据。
- **因子择时很难**：Asness「The Siren Song of Factor Timing」、AQR「Resisting the Siren Song of Factor Timing」；JOIM 百年六资产的条件溢价：最优择时权重约 17%、OOS IR 约 0.31、盈亏平衡成本 1.8–7.3bp；AEA 2024 用 39 个择时信号的 PLS 声称可预测但 OOS 月 R² 仅约 0.76% 且易过拟合。
- **Gu, Kelly & Xiu (2020, RFS)「Empirical Asset Pricing via Machine Learning」**：~12 种方法赛马（OLS/岭/LASSO/PLS/树/随机森林/GBDT/NN），树与浅层 NN 最好（源于**非线性交互**）；最深的网络反而过拟合；OOS R² 约 0.40%；多空夏普 >2.0。
- **MoE / 状态门控**：RA-MoE（3 个专家对 Bull/Bear/Sideways 的软后验门控）、RG-ResMoE（**状态变量只做专家路由、不做直接预测输入**；软残差 + 冻结底模更稳；标准 MoE 24/30 种子坍塌，RG 0/30）；东吴《因子轮动的新解》：4 个指数择时状态 → 跨截面共享状态变量 → 分支 MOE → 动态 Barra 风格配置 → 8 专家路由；中金：LLM 当基金经理按市场状态简报动态给模型权重（超额年化 7.21%）。
- **A 股研究**：ACM 论文《Dynamic Theme-Level Selection…》按主题（规模/低风险/动量/反转）滚动 Spearman IC 调权、方向 Logistic + 幅度 Ridge/GBDT 的 signed ICIR 融合，月度滚动重训扣成本，动态择时优于静态等权；另一篇《Quantitative Strategy Under Bull-Bear Rotation》用 LambdaMART + 牛熊状态识别。
- **LLM 交易智能体综述**（FinMem、TradingAgents、FinAgent、Alpha-GPT 等）：分层记忆 + 反思 + 多智能体辩论是常见架构，但 SoK 指出**稳健性/安全弱、回测不严谨（忽略成本、前视）、记忆可被污染**——借用其「分层记忆/反思」思想，不迷信其收益数字。

## 5. 风险（最关键）

1. **非平稳 + 低信噪比**：一天只有一个截面，5/20 日 horizon 一年只有 12–50 个独立窗口，「有效样本量」远小于 42×200×天数。
2. **共线**：42 个信号里很多是同一因子的微调版本；要先聚类/看边际贡献（MMC 式），否则元模型在学噪声。
3. **过拟合/多重检验**：正是观弈/知微的**预注册 + 盲判 + 编辑审计 + 置换/随机对照 + 失败谱**能派上用场的地方；可直接用知微 teacher-v2 的「数据协议 / 盲判 / 哈希链」管理这条研究线的数据集（防泄漏、防事后改阈）。
4. **自证循环风险**：信号未来收益 → 权重 → 母组合本身会闭环；元模型只能在前向/样本外数据上验证。
5. **别期待暴利**：因子择时（Asness、OOS IR ~0.31 / 成本覆盖仅 1.8–7.3bp）与 Gu-Kelly-Xiu（OOS R² 0.4%）都提示现实是「小幅提 IR / 降回撤 / 更快适应」，不是「预测大盘」。

## 6. 若开题，最小可证伪起手式（建议）

1. **先囤干净数据**：把每日 `state/runs/<asof>` 全量分数 + 权重 + perf + 市场上下文 + 未来 1/5/20 日标签，做成不可变快照（带 sha），每天自动追加（现有 `state/runs/<asof>` 已是雏形）。
2. **第一个预注册小实验**：用 42 信号的共识/离散度等「体检指标」做特征，在 **walk-forward 前向**上预测「未来 5 日沪深300 超额 / 波动」——OOS 若比随机/单信号无增益就止损；有增益再进到 A（元配置/元标签）。
3. **借人**：请观弈/知微把关「预注册—盲判—审计」；计算量小（每日一次小模型，CPU 足够），不需要新 GPU。
4. **注意事项**：先确认「样本外、盲判、无前视」的纪律；不要拿回填的历史回放数据拍板（仅诊断用）。

## 7. 相关

- 观弈（bb6a）EBA 研究：`share/intact-game-lab/`
- 知微（2390）teacher-v2 数据协议预检：`share/xiaoban-core-lab/router-lab/zhixu/`
- 百川信号池手记：`docs/note-intraday-trading-judgment-20261230.md`
- 百川平台：`share/stock-live/`（`state/runs/<asof>/` = 每日全量信号分）

## Sources

- Hudson & Thames: Meta Labeling (A Toy Example) https://hudsonthames.org/meta-labeling-a-toy-example/
- Does Meta Labeling Add to Signal Efficacy? https://hudsonthames.org/does-meta-labeling-add-to-signal-efficacy-triple-barrier-method/
- QuantConnect: Why Meta-Labeling Is Not a Silver Bullet https://www.quantconnect.com/forum/discussion/14706/why-meta-labeling-is-not-a-silver-bullet/p1
- Numerai Docs: Definitions (CORR / MMC) https://docs.numer.ai/numerai-signals/scoring/definitions
- HBR: Can Collective Intelligence Beat the Market? https://www1.qa.hbr.org/podcast/2022/05/can-collective-intelligence-beat-the-market-with-numerais-richard-craib
- NumerCon 2026 https://blog.numer.ai/numercon-2026-genesis-to-singularity/
- AQR: Resisting the Siren Song of Factor Timing https://www.aqr.com/insights/perspectives/resisting-the-siren-song-of-factor-timing
- Conditional Factor Premia and Factor Timing (JOIM) https://www.joim.com/wp-content/uploads/emember/downloads/p0680.pdf
- AEA 2024 factor timing via PLS https://www.aeaweb.org/conference/2024/program/paper/8GNzb57Z
- Li & Hoi, Online Portfolio Selection: A Survey https://arxiv.org/html/1212.2129v1
- Gu, Kelly & Xiu (2020, RFS) https://academic.oup.com/rfs/article/33/5/2223/5758276
- NBER WP 25398 https://www.nber.org/system/files/working_papers/w25398/revisions/w25398.rev1.pdf
- Deep Learning in Asset Pricing https://ar5iv.labs.arxiv.org/html/1904.00745
- Regime-Aware Mixture of Experts https://dl.acm.org/doi/10.1145/3844275.3844281
- Regime-Gated Residual MoE for Cross-Sectional Volatility https://dl.acm.org/doi/10.1145/3858063.3858798
- 东吴证券：因子轮动的新解 https://stock.finance.sina.com.cn/stock/go.php/vReport_Show/kind/11/rptid/840423738761/index.phtml
- 中金：LLM 动态模型配置 https://bigquant.com/papers/619e1d01-a5c7-4bf5-884f-4d9968facad3
- Dynamic Theme-Level Selection... China A-share https://dl.acm.org/doi/full/10.1145/3844275.3844279
- LLM-Augmented Multi-Factor Quantitative Strategy https://dl.acm.org/doi/full/10.1145/3856520.3856597
- Large Language Model Agent in Financial Trading: A Survey https://dl.acm.org/doi/full/10.1145/3802463.3802475
- SoK: Trading Agents or Market Crashers? https://arxiv.org/html/2609.19705v2
- Agentic Quantitative Trading: A Survey https://dl.acm.org/doi/pdf/10.1145/3858063.3858844
