# OpenAI 翁家翌《Beating Neural Nets with Code》与观弈/知微的启发（讨论记录）

> 日期：2026-12-31（北京）｜性质：**只讨论、未实施**｜作者：管理员
> 起因：主人让看翁家翌（Jiayi Weng，OpenAI 研究工程师）12-24 的博客《Beating Neural Nets with Code》，看对观弈、知微的研究是否有启发。

## 一、文章说了什么

**Heuristic Learning（HL，启发式学习）**：反馈可来自任何形式的智能；每次更新**直接改策略的代码**，不是梯度下降改网络权重。编码智能体（6.2/6.3 Astra）写完 → 跑测试 → 改几行 → 再跑，即“把智能编译进代码（compiling intelligence）”。

证据（无神经网络、无梯度下降、无预训练特征）：
| 任务 | HL 结果 | 对照 |
|---|---|---|
| ImageNet-1K | **66.0% top-1**（237 行 Python，Fisher vector + 岭回归，62MiB，H200 p95 20.8ms） | 超 AlexNet 56.5%，略低于 ResNet-18 69.8% |
| MuJoCo 控制 | 11 项 7 胜 1 平 3 负 | 对比 SAC/TQC |
| Atari 蒙特祖玛 | 约 Agent57 的 42 倍 | — |
| 围棋（2000 行 C++ 自博弈） | 对 Pachi 75% | LLM 每步选点仅 18.75% |
| Unitree 转笔（365 字节 Python） | 1024 次随机落笔 89.2% | 宇树 1MB NN 6.9% |

论点多说：“模型/神经网络/LLM/prompt/skill 都是规则的不同载体”；神经网络是智能稀缺时代的权宜之计；Heuristic AGI 的 RSI 是“改代码→跑回归测试”秒级循环。
**折扣**：个人博客未经同行评审；只超 AlexNet（2012）非现代网络；**另 4 个视觉任务（Fashion-MNIST/Omniglot/CamVid/NYU Depth）全输 CNN**；Atari/转笔等自报；推理便宜但“训练＝让强编码智能体巨量搜索”，成本转到 token；Pathak 指转笔本质是开环控制。

## 二、对观弈（图文→动作、EBA 双速率信念策略）的启发

1. **加一条 HL 代码策略对照臂**：在“环境简单 + 有确定判据”的浏览器像素 GUI 床/MinGrid 上，让编码智能体读规格、写纯代码策略（像素特征/模板/状态机/启发式），按固定 seeds 反复改到满分；与 EBA 神经策略比成功率、延迟、模型大小。既是候选终极形态，也是必要天敌基线。
2. **“编译智能”对上延迟目标**：P50≤20ms/P95≤40ms——纯代码推理微秒级、几十 KB~几 MB、不用 GPU；LLM 只离线搜索，运行零 token。
3. **固定特征 + 闭式权重配方**（ImageNet 策略）：颜色/边缘方向直方图/Fisher vector + 岭回归一步解权重 + top-25 复核启发式。像素 GUI 可迁成“模板/颜色/形状特征 + 最小二乘小权重 + 规则复核”，无需反向传播。
4. **记忆/事件门控写成显式状态机**：E 系列“何时记/记哪页/门控靠版面还是内容”，可写成代码状态机/buffer 实测；代码天生有显式记忆，不会像 be 通道塌成常数。防 LLM 对评测 seeds 过拟合，用预注册/盲测纪律。
5. **“每步让 LLM 选” vs “让 LLM 写程序”** 对照（围棋 18.75% vs 75%）：观弈愿景可能就是“LLM 离线编译成程序，在线跑程序”。

## 三、对知微（语音+A2UI 结构化→动作路由）的启发

知微的题比观弈更贴 HL：输入是 A2UI 结构化上下文，动作离散带 schema，有精确对错可测试。
1. **动作路由器直接可以是“程序”**：编码智能体从 teacher 标注反复写/改路由程序（规则 + 文本 n-gram/拼音归一化特征 + 闭式小权重），在冻结盲测集跑分迭代；运行期几百行 Python、零 LLM、可解释、极低延迟（“极速小模型替规则”的 0 参数版）。
2. **teacher-v2 数据协议可当 HL 的“考试系统”**：blind rubric、双盲判、哈希链、pilot/正式零交集 → 防 HL 编辑循环偷看测试集。
3. **“规则/权重/prompt/skill 同一件事”**：知微此前在 rule v2 与学习模型之间的纠结可用同一套测试同台选；可先做“规则 + 小权重（逻辑回归/岭回归）”的 HL 候选。
4. **从 teacher 数据提炼代码**：teacher-v2 标注（directive/action/actions）是规则示例；HL 把它们“编译”进代码，比继续堆样本省。

## 四、冷静看（不能照搬的）

- 文章自认 HL 在“复杂感知 + 长程泛化”受限：ImageNet 未超 ResNet-18、4 个视觉任务全输 CNN；高噪声开放语义（自由语音/ASR）手写规则难。
- 依赖**便宜可靠的测试环境**（棋/模拟器/ImageNet 测试集）；观弈浏览器床有判据、知微有盲判集才有得谈。
- “巨量 token 搜索换一个代码策略”，易过拟合评测集（要预注册、留盲测）。
- 未经同行评审、以自报数字为主；“击败 AlexNet”≠“击败现代 SOTA”。

## 五、建议（供讨论）
- 观弈：在 EBA 主线下加一组“HL 代码策略”小对照（固定几十个 seeds 的浏览器/MiniGrid 任务），先看代码策略能做到多少、延迟多低、差距多大。
- 知微：用 teacher-v2 盲判集当考卷，试一条 HL 规则程序（规则+固定特征+闭式小权重，纯 Python 几百行）与现有学习路线同考；可解释、可审计、可极速。

## Sources
- 原文：Jiayi Weng — Beating Neural Nets with Code（2026-12-24）https://trinkle23897.github.io/beating-neural-nets/
- 机器之心：OpenAI翁家翌：Astra 6.3手搓AI，代码击败神经网络 https://www.jiqizhixin.com/articles/2026-12-26-8
- 量子位：237行纯代码干翻神经网络 https://www.qbitai.com/2026/12/519778.html
- 36氪：Coding Agent 跨界杀疯了——一行代码攻克灵巧手转笔 https://www.36kr.com/p/4134282706806537
- 36氪：OpenAI翁家翌炮轰具身圈 https://36kr.com/p/4135940410763014
- BAAI Hub：纯代码击败神经网络 https://hub.baai.ac.cn/view/61152
