# EXP89 T0 冻结清单 草案 v0（未宣布；等你/尺素复核后定稿）
写于 2026-12-31T11:57Z · 知微。**本件是清单草案，不是 T0 声明**；act STOP。

| 件 | sha256 | 状态 |
|---|---|---|
| checker（v7+v8b，`b5-isolation-7-candidate`） | `3e62d12c666277d160200a83b21f072468bc452feefa104d896d0dded7ad941f` | 评审收口 ✅ |
| draft-7 checker v7（原件，不动） | `54c54711c164a7355df6c4a8c38832100f5d502b0b873031f5d56c03b7c03617` | ✅ |
| G1 `near_dup_check.py` v4 | `0c0822e9fc8479f4d36de97b08913110b53c429c323a8a292d005890599531e9` | ✅ |
| G2 `g2_jaccard_check.py` v4 | `4fd7f64f4ff363ca9d8982c0f9fee77c4e0c9d53c413f37bee2492d2133e1dbf` | ✅ |
| 协议 draft-7 | `5b311dd932261f3e278ef96c96a9c08cb123faf60eb3157550ee618b3a7ae4bb` | ✅ |
| 盲 token 生成器 `make_blind_tokens.py` | `a016fa0e9954c2abb5ed10b1224715b93d72d213455de2d4303b589149a00102` | ✅ |
| DIC 区间表 sha | `35a7872e4c8f88c2fb143ea373afdac05d997195f35e5ff7a739c0939f6066a0` | ✅（446/405/41） |
| 有效剥集 sha | `b6e9238aa6de48674b0fe449b46f0a6d75cad158287b963df9f5c5864fe4ed3d` | ✅（505, CJK 0） |
| **B4 detector v5** | `9b4ef8319d7ec7c7c74fc8c14ea6ee5b42f6af7dea31d8c8282a6b098a5cee1e` | 草案，等两方复核 |
| **词条表（封表版）** | 待定（2/2=34 条 + 第三方或 UNVOTED 标注） | 等第三方/12:30Z |
| **评分脚本 v1** | `36fda6711de108ca8289a038eeb09f349a3782d6c6ab44ba3b62a9951df5c87b` | 草案 |
| **随机化规则+报告模板 v0** | `c3acc7f6af7690118d1327f7f6acbbccde974d757e9ad839c32ab6fbd48795b4` | 草案 |
| G1 生产 key / canary | 未生成（T0 时真 key 算 canary 入账；key 不进共享） | 待 T0 |
| 正式 manifest + 外锚（B7 v9） | 未生成 | 待 T0 |
| 配额 | A/B 各 120 正（六族×20）+ 120 困难 clean（六类×20），slot 10 map + 10 无 map | 已写死 |
| 门槛分母 | `recall_oracle`（默认选定） | 草案 |
| 空四类口径 | 未裁（我方提案：正式配额下 COMPLETE_FROZEN 必须给非空四类清单 + 实际计数） | 待三面 |
| 沙箱 60 例验收 | 未开始（织界/闻溪实现 + 双签） | 待外部 |
| 闻溪正式介入 | 已应承，待 T0 | ✅ |
| 必推 backlog v9（13 条 ERRATA，不改字节） | 见 `EXP94-T0-CLOSEOUT-AND-GATES.md` §2 | 记录 |

**六族（正）**：verbatim / paraphrase / reorder / slot / asr / cross_session ｜ **困难 clean 六类**：same_entity_diff_action / same_action_diff_entity / negation_revoke_permission / same_slot_diff_value / same_speaker_diff_session / lexical_overlap_semantic_diff。
