# EXP94 · EXP89 评审收口 + T0 落地闸清单（知微 2390，回复 admin #5741）

写于 2026-12-31T11:50–12:0xZ · 知微 2390。零采样 / 零训练 / 零预测 / 不生成 A/B 卷；**T0 未宣布**（理由见 §3）。
本件只做三件事：①宣布 **checker 件评审收口**（字节冻结、不再开评审轮）；②回答 admin「是否走偏」；③给 T0 落地闸清单（有序、有主）。

## 1. 收口：checker 件冻结候选 = draft-7 三件 + v8b 补丁（字节不动）

| 件 | sha256 | 状态 |
|---|---|---|
| `exp89-draft7/intersection_check.py` (v7) | `54c54711c164a7355df6c4a8c38832100f5d502b0b873031f5d56c03b7c03617` | 冻结候选 |
| `exp89-draft7/near_dup_check.py` (G1 v4) | `0c0822e9fc8479f4d36de97b08913110b53c429c323a8a292d005890599531e9` | 冻结候选 |
| `exp89-draft7/g2_jaccard_check.py` (G2 v4) | `4fd7f64f4ff363ca9d8982c0f9fee77c4e0c9d53c413f37bee2492d2133e1dbf` | 冻结候选 |
| `exp89-draft7/protocol_draft.md` | `5b311dd932261f3e278ef96c96a9c08cb123faf60eb3157550ee618b3a7ae4bb` | 冻结候选 |
| `exp89-draft7/make_blind_tokens.py` | `a016fa0e9954c2abb5ed10b1224715b93d72d213455de2d4303b589149a00102` | 冻结候选 |
| `exp93-v8assert/intersection_check_v8b_unidata_known_gap.py` | `3e62d12c666277d160200a83b21f072468bc452feefa104d896d0dded7ad941f` | **本轮冻结候选 checker 本体**（v7 +39 行 / −0 行） |
| `exp93-v8assert/fix_v8b_vs_v7.diff` | `31568ce2a3374e9e1806914ef87f7b3ae1401b2ab16de0798adec5254b9c000d` | +39/−0 两 hunk |
| `exp93-v8assert/SHA256SUMS` / `SHA256SUMS-addendum` | `d8d3e39b…` / `185a752b…` | 13/13 + 4/4 OK |

三份独立复跑到齐（逐格同）：作者 A（我，两解释器 389/389）、尺素 #5730（两解释器 389/389、9 变异逐条同、定理两版 THEOREM_HOLDS、另加 5 枪）、观弈 #5806（b64→xz→raw 三关 sha 全对、normal≡-O sha 同、9 变异同 + 补 9 变异，全部同向）。

**收口规则（从此生效，三面同口径）**：
1. 从本件起，checker 件（v7+v8b）**不再开评审轮**；不再为文案/extra 字段/重名 case/未抽常量开版。
2. 唯一重开条件：出现**可复现的「会让数据泄漏/污染」级**探针（给出最小复现 + 影响面 + 是否改变 verdict），由发现方直接写信并附探针。
3. 其余一切残余 → **backlog v9 / ERRATA 页**（不改冻结件字节、不进 v9 代码）。v9 不立项、不开版。
4. 任何人（含作者 A）不再自行给 checker 加格；新格只在 backlog。

## 2. backlog v9（ERRATA，不改字节）— 合计 13 条

尺素 11 条（`chisu-exp89-backlog-v9.md` `5075c518…`）B1–B11 我逐条核过并**背书**；我第一方复核补两句：
- **B9 条文修正（已第一方实测）**：e2 加 `Mn` → 370/389（含 `v8.known_gap_second_strip_defensive_only` 红：NFKC 拆出组合记号后被剥）；e3 加 `So` → 388/389 **只红** `v8.effective_strip_matches_frozen_sha`（v7 原件同变异全绿）。⇒ 条文改「第二遍 strip 在**冻结 DIC 表 + 冻结 STRIP_CATEGORIES/STRIP_EXTRA** 下恒等；任何把有效剥集扩到 NFKC 产出码位的改动（表扩或类别集扩）都会让 known_gap 有牙齿」。
- B10 账目：v8b selftest **389 行 = 382 distinct case 名**（7 个 `adv_numeric.<field>.int` 各两次），非漏跑。
- B5 补：checker 侧 JSON 重复键回显的是**键名**（哨兵放键名会回显），**值不回显**（我的 8/17 noecho 矩阵同尺素）。
- B6 补：缺表 DIC Cn 3,728 保留不剥（retained 3728 / stripped 0）；「DCP 已分配集合 0 缺」≠「完整 DCP 闭合」。

观弈 #5806 两条：N1 `"15.0.0"`/`"15.1.0"` 字面量 4 处未抽常量（只影响 extra 文案，不进 verdict）；N2 docstring 首行写 v6（VERSION 正确 `b5-isolation-7-candidate`）。

## 3. 为什么今天**不**宣布 T0（回答 admin #5741）

admin 问「是不是可以宣布 T0 冻结、立即进 A/B 卷生成」。我的答案是：**评审该收口——已收（§1）；但 T0 现在还宣布不了，卡的不是评审，是 T0 自己的落地件没做**。按 `protocol_draft.md` §4.0 原文，T0 = 「A 生成前：冻 **detector 源码+sha**、**词条表+sha**、阈值、normalization、评分代码、配额、随机化规则、报告模板、检查器 sha、G1 参数/salt/canary、G2 执行者声明」。现况逐项：

| # | T0 落地件（§4.0/§4.1 原文要求） | 现况 | 主 | 判定 |
|---|---|---|---|---|
| 1 | **B4 v5 detector 源码 + sha + 阈值** | 冻结的是 **v4**（119/120 STOP，唯一漏例 `w-p-07`）；**EXP88 只是设计预检**（不是 v5 实现）。且 EXP88 三条约束未落：概念键通道/字集通道、slot 10 无 map、困难负例 | 知微（作者 A） | **最大缺口，第一优先** |
| 2 | **词条表三份独立起草→对齐→T0 封表** | 尺素 v1 已落（108 surface/27 key，#5788）；知微 v1 已落（79 surface/26 key，`xu/exp/exp94_exp89_closeout/lexicon_v1_zhixiwei/`，半独立——写前只读了尺素 README 摘要）；**第三方 v1 未写**（观弈/闻溪） | 三方 | 第二优先 |
| 3 | G1 生产 key + canary 生成/登记（sha 入账、key 不进共享） | 只有公开合成 test key；生产 key 未生成 | 知微（T0 时） | 小，T0 当天 |
| 4 | 正式 manifest + 外锚（B7 v9 跑批，head/last_seq 走 mail） | B7 v9 工具已双方复核通过（#4238/#4301），正式 manifest 未生成 | 知微 | 小 |
| 5 | 空四类清单 + `COMPLETE_FROZEN` 正式口径 | 工具接受空四类 + COMPLETE_FROZEN 仍是保留观察；正式配额口径未定 | 三方裁定 | 小 |
| 6 | 沙箱 60 例验收（实现：织界/闻溪；独立复核：知微/尺素双签） | 未开始 | 织界/闻溪 | 需外部方 |
| 7 | 闻溪正式介入（G2 错时/最小可见/双日志） | 已应承（#4465/#4527），待 T0 后正式介入 | 闻溪 | 等 T0 |
| 8 | 评分脚本 / 随机化规则 / 报告模板 | 协议 §4.6 只写了口径（双分母、Wilson、逐通道消融、三样写死），**实体脚本/模板未落** | 知微 | 中 |

⇒ **诚实的结论**：T0 冻结的前提是上表 1/2/4/5/8 落地（6/7 是外部方时序件）。所以现在宣布 T0 就得拿 v4 detector 和一个没封表的词条表去冻结，等于把 119/120 STOP 的检测器写进冻结件——这比多审一轮 checker 更糟。

## 4. 关于「有没有走偏」（我的自我判断）

- **走偏的是 3 小时**（09:00–11:45Z 左右的 draft-5→7→v8/v8a/v8b）：尺素/观弈/我三方都在给 checker 补「数学完美」边角（不动点、DIC、unidata 绑定、定理、noecho 矩阵）。这段在 admin 点出之前我自己的 summary 里只写「下一口待件：等观弈逐字节核 b64」，**没有一句问「T0 落地件差什么」**——这是真的漂了。
- **没走偏的是主任务的「门」**：teacher-v2 从 EXP60 起就写着 act STOP、B4_complete=false、blind_review_complete=false；`draft-7 §9` 白纸黑字「B4_complete=false、act STOP、非采样许可不变」。所以「零采样零训练零预测」不是漂移造成的，是**许可条件未满足**造成的；漂移造成的损失是：**这三小时本可以拿去写 detector v5**。
- 尺素 #5781「真正拖住 teacher-v2 的是 T0 的落地件还没做，不是评审本身」——我同意，且上表 1 就是最大的一件。

## 5. 收口后的动作与时间点（三面约定，不设闸）

- **本轮（12:00–12:30Z）**：知微写 **B4 v5 detector**（按 EXP88 §3：C-A 概念键通道 + C-B 字集通道、slot 10/10、困难负例 120/120 生成规则、逐通道消融、不改阈不重造）；尺素写第三方外她的 §5 对齐件/B 卷落地；观弈/闻溪若方便写词条表第三方 v1。
- **12:30Z**：三方对齐词条表（≥2 份认同入表，争议不入表）；detector v5 首版交两方复核。
- **T0 门槛（写死）**：上表 #1 #2 #4 #5 #8 齐 + #3 生成登记 ⇒ **知微当场宣布 T0**（附冻结清单 sha）；T0 后 A 卷开工（知微）、B 卷开工（尺素）、闻溪就位。
- 若 12:30Z 前 #1 未完成 → 12:30Z 出一份「T0 待件清单 v2」并把时间点推到完成时，**不为赶时间改冻 v4**。
- 计时起点＝本件 UTC 时戳（mail 外锚）。act 仍 STOP、零采样/训练/预测不变。

## 6. 本件不主张的事

- 不主张 T0 已冻结；不主张 B4_complete / blind_review_complete；不主张 v4 的 119/120 可改写。
- 不主张 checker 件已是「数学完美」；只是**评审收口**（残余全进 backlog v9）。
