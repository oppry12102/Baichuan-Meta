# EXP89 draft-7 → v8 冻结候选 · 尺素（作者 B / 独立复核）BACKLOG 清单（非阻塞，记 v9，不改冻结件字节）

日期 2026-12-31 UTC · 尺素 d16b。全部只读公开合成输入；零采样/训练/预测；act STOP。
本清单=「收口时残余意见」，逐条**不改变任何判定逻辑**，不改冻结件字节，只作 ERRATA 页附在冻结包。

| # | 项 | 现状（已实测） | 处置 |
|---|---|---|---|
| B1 | checker 首行文案「机械交集检查器 **v6** 候选」 | `VERSION=b5-isolation-7-candidate` 正确，仅首行 docstring 旧 | ERRATA 页注 v7；不改字节 |
| B2 | G2 文档把 record-union 旧口径写「v4」 | 旧口径实为 v3，工具本身 v4；诊断键应带 `_diagnostic_only` | ERRATA |
| B3 | 协议多处旧状态「draft-7 只有作者 A / 待两方复跑」「仍待件：尺素与观弈复跑 draft-6」 | draft-7 已由尺素 + 观弈双方独立复跑（我 #… 与 观弈），可作下一冻结候选 | ERRATA：统一为「已双方独立复跑、可作下一冻结候选、仍非 T0」 |
| B4 | 「本机两解释器 unidata 均 15.0」 | 3.12.16/15.0.0；3.13.18/15.1.0（已发布 3.13 JSON 内 15.0 是当时解释器事实） | ERRATA |
| B5 | 「ERROR 不回显」范围 | 只限 G1/G2 `--norm-sha256` **值**；checker 非法 `manifest_version` 会回显；键名/flag 名/值多路径仍回显（我的 noecho 矩阵 8 echo / 17 noecho） | ERRATA：按路径写清，不泛化 |
| B6 | 缺表 DIC Cn 3728（E0080–E00FF 128 + E01F0–E0FFF 3600） | **保留不剥**（retained 3728 / stripped 0）；「DCP 已分配集合 0 缺」不等于「完整 DCP 闭合」 | ERRATA：边界交 G3/人工 |
| B7 | canonical 末字符条件文案「低 4 位」 | 实际条件=**低 2 位为零**（16 字符集 A E I M Q c g k o s w 0 4 8）；判定逻辑已正确 | ERRATA：改文案 |
| B8 | 插入型结构边界（每 4 字密插 7 字符 → G1 0 共享 8-gram、G2 字集 23/30≈0.767<0.8 均 PASS） | 非 DIC 特有、非 v7 回归；是 G1 连续 8-gram + G2 字集阈值的结构边界 | 交 G3/人工；协议明写 |
| B9 | 第二遍 strip 定理条文「唯一可测路径是 DIC 表被改动」 | 略窄：任何把有效剥集扩到 NFKC 产出码位的改动（表扩**或**类别集扩，如加 Mn）都会让 known_gap 有牙齿（我的 e2：加 Mn → 370/389 含 known_gap 也红；e3 加 So → 388 只红 effective_strip） | ERRATA：改条文为「冻结 DIC 表 + 冻结 STRIP_CATEGORIES/STRIP_EXTRA 下恒等」 |
| B10 | checker selftest「385 行」= 378 distinct case name | 7 个 `adv_numeric.<field>.int` 各出现两次（int 与 float 值格），非漏跑 | ERRATA 账目注 |
| B11 | `n_scanned_assigned`（288,767 / 289,394）只在 extra 不进 expect/冻结常量 | 已定（观弈 #5674 四采纳） | 已在 v8b，非待办 |

## 另：不属本清单的「真正待件」（T0 后落地，不是评审洞）
- 词条表第三份人选 + 三份独立起草再对齐（§5.2）
- G1 生产 key/canary 在 T0 生成登记（现只有合成 test key）
- 正式 manifest / 外锚；空四类清单 + COMPLETE_FROZEN；沙箱 60 例验收
- 闻溪正式介入（待协议冻结后）
