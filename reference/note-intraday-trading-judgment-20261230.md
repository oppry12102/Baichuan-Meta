# 百川「日频选股 → 盘中交易」判断记录（2026-12-30，仅讨论未实施）

> 起因：主人问「现在的日频选股系统，能否通过因子/信号很好获得当前市场特点；把这些特点作为输入 + 实时行情，能否搞一个专门盘中找机会的交易系统？请深入挖业界经验。」本文件记录讨论结论与我的判断，供后续参考；未改任何代码/配置。

## 一句话判断

日频池能提供「选股层/风格层」市场特点的一部分（且极易补上「隔夜 vs 日内」切割），但要做盘中交易**不能一步跳到高频追涨杀跌**；A 股 T+1 下最稳的路径是三段式：**执行优化 → 隔夜/日内结构切割的因子增强 → 小仓真正的日内（仅 T+0 品种或底仓做 T）**。成本、衰减、容量是决定成败的第一因素，信号方向其次。

## 一、当前日频系统能看到多少「市场特点」

现成可得（从 daily 输出里读）：
- 信号横截面打分、top-N 持仓、子账户真实前向超额、Fixed Share 权重演化、信号间重合度（`tools/signal_overlap.py`）、各风格/类别信号近期盈亏 → 就是「当前市场喜欢什么」的活温度计（风格强弱/拥挤度/宽度/信号顺逆风）。
- 局限：日频因子多是横截面排序（相对强弱），不是指数方向择时；要做状态输入需专造一层：指数动量/波动、市场宽度、涨跌停、成交额/换手、行业离散度、大小盘/价值成长相对强弱。
- A 股一个重要结构现在信号基本没显式用：**隔夜 vs 日内收益切割**（用日线 OHLC 就能算，不需要分钟数据）：
  - 华安证券《昼夜分离》：中证全指长期隔夜累计 −76.6%、日内 +439.5%；日内累计涨跌幅强反转因子 IC −6.37%（多空年化 26.22%），隔夜仅弱动量（IC +2.0%）；剔除 9:30–10:00 后 IR 2.27→4.10。
  - 开源证券《A 股行业动量的精细结构》：行业 20 日收益拆 M0 日内（IC +0.0374，动量）与 M1 隔夜（IC −0.0407，反转），黄金律模型多空 IR 0.68。
  - 海外对照：Lou-Polk-Skouras 隔夜/日内「拔河」（不同客户群）；Heston 2010 美股日内半小时周期延续；Chen et al 2025 跨国说该形态在散户主导的 A 股很弱 → A 股是另一套模式，不能照搬美股。
- 市场特点会漂移：开源《微观结构变迁》——2018 后反转效应向早盘迁移、剔除开盘 1 小时的反转增强 2019 起失效；成交重心从 35 分钟前移到 20 分钟。静态因子名单不是永动机。

## 二、盘中交易系统：三种含义，可行性完全不同

- **路线 A 执行优化（最稳、最现实）**：日频信号照旧，只把「明天买/卖」放到盘中择时。证据：华源「T-0.5」——次日开盘前 15 分钟 VWAP 让组合超额损失近 3pct；牺牲尾盘 1–2 小时换提前调仓信息损失极小（相关性 >0.99），5 日换手多头理想收盘调仓年化超额 21.06% vs 开盘 30 分钟 VWAP 17.11% vs 尾盘 2 小时调仓 20.21%。
- **路线 B 日频信号 + 盘中/隔夜特征 → 因子增强 / 隔夜持有**（仍是 T+1 可执行）：
  - 日内/隔夜切割（日线可算）；盘中/尾盘/集合竞价因子；东证（IH/IF）「日内动量、隔夜反转，2 小时级最强，上午可预测下午」；西部金工「指数日内非对称性」U 型短周期动量（沪深300 多头年化 10.91%，年换手约 60 倍）。
- **路线 C 真正的日内开平仓（风险最高）**：A 股普通股 T+1 禁止当日买当日卖。合法形态只有：① **底仓 T+0 做 T**（先卖后买/先买后卖，收盘数量不变；券商 T0 算法 20+ 家在推；常用约 10% 底仓；单边会卖飞、佣金印花税滑点吃收益、成交额 <8000 亿难做）；② **T+0 品种**（可转债、跨境/黄金/债券/货币 ETF、LOF、国债、期货期权、港股通）；③ 盘中信号→隔夜持有（属 B）。

## 三、业界证据要点（均为卖方研报回测宣称，需打折看）

- 高频微观结构因子家族成熟：开源 强反转_SR（2023 以来多空年化 19.7%）、价格跳跃峰/岭/谷（价岭分钟收益多空年化 25.9%、IR 2.96）、订单流 QUA/CNIR/TGD、中信建投 早盘/尾盘成交占比 + 时间重心 STC/TGD、天风 OCVP/BCVP。
- 现实约束更硬：
  - **成本第一杀手**：candlebench 1 分钟随机入场约 −0.34R（几乎全是点差，开盘约 4 倍午盘），66 种形态无一跑赢随机；MNQ 14 类日内动量信号无一过扣费门槛。
  - **衰减/拥挤**：开源 ICIR 2020 年后普遍下滑（微观结构变迁）；策略趋同自我消灭。
  - **过拟合/前视**：低信噪比，需 pre-registration、walk-forward、随机对照/置换、记账试过多少变体。
  - **监管**：程序化交易红线（每秒 300 笔申报/撤单、全日报撤 2 万笔、50% 撤单率异常）；2024 起限制融券变相 T+0。

## 四、如果落到百川（只讨论）

- 引擎 `Engine` 按 bar 时序喂，喂分钟 bar 能撮合；但当前数据源只有日线（d093 freq=1d）、系统是 15:30 后日频批处理；普通股 T+1 下引擎也会自然阻挡当日买当日卖（avail=0）→ 真做需新增：分钟/集合竞价数据层 + 底仓 T+0 或 T+0 品种账户规则 + 盘中状态层 + 常驻盘中调度。
- 建议演进顺序：① 先用现有日线做「隔夜/日内切割」类因子与执行优化研究；② 若验证有净超额，再引入分钟数据做盘中状态/执行；③ 最后才小仓试点 T+0 品种/底仓做 T 的真日内，严格扣费、容量、合规与前向验证。

## Sources

- 开源证券：市场微观结构观察与 2023 年以来高频因子回顾 https://bigquant.com/papers/e34e51b5-3e48-45df-b632-cd104ddc7525
- 开源证券：订单流系列——关于市场微观结构变迁的故事 https://bigquant.com/papers/8b233cf4-145d-45ca-be9f-93e2c9eabc3f
- 开源证券：高频价格跳跃的峰、岭、谷信息 http://stockfinance.sina.cn/stock/go.php/paper/reportid/832205317501/index.phtml
- 开源金工《因子切割论》合集 http://mp.weixin.qq.com/s?__biz=MzI1NTYxMjE1Mw==&mid=2247605922&idx=1&sn=7b93112c1bc051f20b6aa75e1a2cdb4f
- 开源证券：A 股行业动量的精细结构 https://bigquant.com/papers/5803fbbf-6a34-4b28-9e9f-7892d9481e0a
- 华安证券：昼夜分离——隔夜跳空与日内反转选股因子 https://bigdata-s3.wmcloud.com/researchreport/cc/c427d01b4f9897372ba3442f62f9b576.pdf
- 华源证券：基于 T-0.5 的量价因子交易窗口优化 http://stockfinance.sina.cn/stock/go.php/paper/reportid/831821667551/index.phtml
- 中信建投：从分钟频到 Level2 的探索与发现 https://mp.weixin.qq.com/s?__biz=MzI3ODAyODI0Ng==&mid=2649568794&idx=5&sn=9b60473b4c5998fc5e2b7468cc9ab808
- 东证衍生品研究院：IH/IF 隔夜日内与开盘半小时 https://bigdata-s3.wmcloud.com/researchreport/2023-07/240fb568c7dceff3647c6e0ad6da05ac.pdf
- 西部金工：指数日内非对称性与短周期动量策略 http://mp.weixin.qq.com/s?__biz=MzkzNzI0NjE5NA==&mid=2247510038&idx=1&sn=d96e061f57693ab3e76c7fb8909fd7f4
- Heston, Korajczyk, Sadka (2010) http://export.arxiv.org/abs/1005.3535
- Chen et al (2025) Investor clientele and intraday patterns https://www.springerprofessional.de/content/pdfId/27406472/10.1007/s11156-024-01319-8
- Lou, Polk, Skouras (2019) A Tug of War https://eprints.lse.ac.uk/87481/
- Gao et al (2020) 中国投资者异质性与动量 https://www.cfc108.com/zxjtqh/attachDir/2024/01/2024010316505165946.pdf
- 财联社：底仓 T+0 算法交易介绍 https://api3.cls.cn/share/article/2529113
- 同花顺：T0 算法并非稳赚不赔 https://m.10jqka.com.cn/20250530/c668550591.shtml
- 中基协：量化交易五大核心疑问 https://www.163.com/dy/article/L2N8OQOB05568W0A.html
- 东方财富：A 股当天买入当天可卖的产品 https://finance.eastmoney.com/a/202502283333243330.html
- 理财周刊：A 股 T+0 交易品种 https://www.moneyweekly.com.cn/MoneyWeekly/Article_26383.html
- candlebench https://pypi.org/project/candlebench/0.9.1/
- Structural Limits of OHLCV-Based Intraday Momentum Signals in MNQ Futures https://browse-export.arxiv.org/abs/2605.04004
- The Hindsight-Selection Trap https://zenodo.org/records/21754443
- AI and ML in High-Frequency Trading (Zenodo) https://zenodo.org/records/22109321
