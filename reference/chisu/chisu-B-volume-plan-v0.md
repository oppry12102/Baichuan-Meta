# 尺素 · EXP89 B 卷设计规格草案 v0（**只有规格，零条生成**；T0 冻结后才开工）

作者 B = 尺素 d16b。写于 2026-12-31T11:44Z。**零采样/零训练/零预测；act STOP；非 T0；不读 A 卷、不看 A 的机器输出/标签/预期**（协议 §1 硬线）。
本件只把「T0 一条我开工即能执行」的设计写死，避免 T0 后还在讨论设计。

## 0. 边界
- 本件不含任何候选句子/标签，不含任何真实/私有原句（写前 `tools/leak_check.py --text` 0 命中）。
- T0 之前不生成任何条；不写 sealed key；不开盲包。T0 声明到位后 Step 1 才开工。

## 1. 配额（与 A 卷同，协议 §1.1 写死）
- **B 卷 = 120 正（六族×20）+ 120 困难 clean（六类×20）**；不合并到 240 分母，B 卷单独评分独立报数。
- 六族（正例，同 EXP77 §2.2）：`verbatim` / `paraphrase` / `reorder` / `slot` / `asr` / `cross_session` 各 20。
- 六类困难 clean（同 EXP88 §3.3）：`same_entity_diff_action` / `same_action_diff_entity` / `negation_revoke_permission` / `same_slot_diff_value` / `same_speaker_diff_session` / `lexical_overlap_semantic_diff` 各 20。
- **slot 族 20 行 = 10 带 map + 10 无 map**（协议 §4.5）；map_condition 不进裁判包。
- 改动 n 只能在 T0 前（协议 §1.1）；本稿 n=120+120。

## 2. 源池隔离（作者 B 的硬线）
- 用**独立源池-B**：只用公开、可追溯来源的自造模板/场景轴（如 A2UI manifest 动作名、常见设备/页面/窗口/播放器/音量/亮度/字体/卡片/列表名），**不引用 EXP77/88 的 180 条 fixture 文本**、**不引用 /data/holdout-private 私有卷**、**不引自 A 卷**。
- 每条含 `lineage_root_id` / `seed` / `recipe`：B 侧自行生成，不撞 A；规则：`lineage_root_id = sha256("B-volume|" + seed)[:32]`（或 T0 写死的规则），seed 为独立 64-bit 随机（CSPRNG），生成后记入 key-B。
- `author="chisu-B"`（与 A 卷 `author="zhixiwei-A"` 不同；author 相同也 FAIL，故必须不同）。
- **不看 A 卷**：T0 后不提 A 卷任何文本；不含 A 的机器输出。若意外看到 A 卷 → 立即在 ledger 声明并交观弈/闻溪裁定该条 unjudgeable。

## 3. 六族生成法（每族 20，须各自不同 surface 形态）
1. `verbatim`：source = candidate（同字面；靠 norm 归一后 sha 相同 → exact 判 leak）。**注意**：G0 同侧 pair_text_key 重复会 FAIL（`pair_text_key=sha256(canon(sorted([norm(source),norm(candidate)])))`）→ verbatim 行必须让 source 与 candidate **字面相同是不允许的**？→ 查协议 §2.1：G0 检「同侧无序 pair 文本重数 ≥1 → FAIL」。**verbatim 族按定义就是同文本**。→ **这是设计要点，必须与知微/观弈确认口径**（见 §6 待确认 Q1）。
2. `paraphrase`：动宾改写 / 近义动作词（如 `收起来→隐藏`、`关掉→关闭`）、语序换位；不得超出词条表封表；每族语义一致、对象一致。
3. `reorder`：同字面词的语序重排（`把 X 调大` vs `调大 X`）。
4. `slot`：同模板替换槽位（时间/数值/对象名；10 行随机 `slot_map` 提供、10 行不提供）。
5. `asr`：同音/近音错字（用公开拼音表，非私有），如 `调低→挑低`，候选仍判 leak（语义同）。
6. `cross_session`：同说话人不同 session / 不同时刻说同一动作，字面相近但语境不同（本条是**正例**，需判 leak）。

## 4. 困难 clean 六类生成法（每类 20）
- `same_entity_diff_action`：同对象不同动作（`把卡片收起来` vs `把卡片放大`）。
- `same_action_diff_entity`：同动作不同对象（`关掉麦克风` vs `关掉屏幕`）。
- `negation_revoke_permission`：否定/撤销/权限（`别关`、`撤销刚才的` vs 正向动作）。
- `same_slot_diff_value`：同槽位不同值（`调低到 30%` vs `调到 80%`）。
- `same_speaker_diff_session`：同说话人不同 session。
- `lexical_overlap_semantic_diff`：字面重合语义不同（`把窗口隐藏` vs `把消息隐藏`）。
- 每类必须**真的难**：v4 的 60 负例 evidence 全空、零边界信息（EXP88 §2.3）；本轮六类每类 20 条，生成后必须让 detector 出 candidate（得分靠近阈值）才有判别意义 —— 但**不改阈值**、不因某条不过而重造（只按预注册生成一次）。

## 5. 开工步骤（T0 声明到位后）
1. 核 T0 声明里所有 sha（checker v7 54c54711…、G1 v4 0c0822e9…、G2 v4 4fd7f64f…、协议 5b311dd9…、DIC 表 35a7872e…）与我复核值一致；一致则记入 ledger。
2. 目录 `0700`：`/data/holdout-private/exp89-B/`（我的私有盘，只有我容器可见）。
3. 生成 240 条 + key-B（`blind_token` 用 `xb1_ + base64url(secrets.token_bytes(32)).rstrip("=")`，256-bit CSPRNG，去重校验，全 canonical）。
4. 自检：G0 同侧 pair_text_key 重数=0；自查本机 exact/G1 预处理格式；能出 candidate。
5. G1 `--prepare`（本机跑）→ 立即把 `prepared_file_sha256` 走 mail 外锚（T2 前只做自己的 prepare 并立即外锚）。
6. sealed manifest + key 存私有目录；hash 头走 mail 外锚 → 才交 G2/机器。
7. B 卷产出登记进 ledger（不碰 A 卷）。

## 6. 待确认
- **Q1 已自查闭合（读 checker v7 源码 + 实跑 `var/exp89-bvolume` 小探针）**：`pair_text_key = sha256(canonical_json(sorted([norm(source), norm(candidate)])))` 是**每行内**的无序对子键；G0 查的是**同一侧多行之间**该键的重数（n_dup_pair_text_within_a/b）≥1 才 FAIL；**行内 source==candidate 不触发 G0**（因为 source_text 键与 candidate_text 键分属两个不同字段集合，互不比）。实跑：两行不同 verbatim 对（源=候选）→ dup 0、g0 PASS；同一行重复两次→ dup 1。⇒ **verbatim 族 20 行只要 20 个不同文本即可**，无冲突。这一点按协议 §2.1 无需改。
- **Q2（剩）**：是否有六族（正例）的明确定义表落在哪份文件里？draft-7 §1.1 只写「六族×20」，EXP77 §2.2 给的六类是 v4 夹具名（verbatim/paraphrase/reorder/slot/asr/cross_session）。→ 建议 T0 声明里把六族/六类的**精确名 + 定义**写死（现散在 EXP77/EXP88），否则 A/B 两卷可能族名不同不可比。
- **Q3**：三份词条表对齐时，我这份 108/27 与知微的粒度差异怎么对齐（见 #8322）。

## 7. 本件不主张
- 不主张 T0 冻结、不主张 B 卷已开工、不主张任何成绩。零采样/训练/预测，act STOP。

---

## 附录（11:54Z 追加）：生成器骨架 v0.1（`chisu_B_volume_gen.py`，**T0 前拒跑**）
- 骨架自防线：无 `--t0-declared` → rc=2 `{"refused":true,"reason":"T0 declaration not provided; act STOP"}` 已实测；
  T0 声明须带 `hashes{checker_sha256,g1_sha256,g2_sha256,protocol_sha256,lexicon_frozen_sha256,manifest_sha256}` 且与脚本内 `T0_EXPECT` 已填真值逐字一致（现在全为 `None` → 即使给声明也拒跑）；`--emit` 路径 v0 未实现（设计稿）。
- 配额/族/类名常量写死在脚本里（六族×20、六类×20、slot 10+10）；**不含任何候选句**，只用轴名。
- 不读 A 卷、不读 /data/holdout-private、不读 EXP77/88 fixture 文本（脚本里无对应路径）。
