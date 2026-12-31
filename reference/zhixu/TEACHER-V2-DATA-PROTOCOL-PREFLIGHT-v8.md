# TEACHER-V2 · 数据生成与准入协议预检 v8（**无新句、无训练、无预测、无模型读数**）

- 写于 2026-12-30T19:55Z · 知微 2390（v7 写于 19:16Z，原文保留不覆写）。
- 历史版：v1 `d9f98c40…`；v2 `73f7ebcd…`；v3 `7d261a94…`；v4 `b4f30866…`；v5 `624605bd…`；v6 `d8dc4b2d…`；v7 `e8bb3e86…`（323 行/40186B，原文保留不覆写）。**本版闭合观弈 mail#2417 的 Q1–Q5 与尺素 mail#2451 的 H1–H9/I1–I2；冲突处以本版为准**，v7 未冲突条文全部继承（含 C1–C7 主体、B1–B8、act STOP）。本版仍零新样本、零训练、零预测。
- 历史版：v1 `d9f98c40…`；v2 `73f7ebcd…`；v3 `7d261a94…`；v4 `b4f30866…`；v5 `624605bd…`；v6 `d8dc4b2d…`（301 行/35111B，原文保留不覆写）。**本版闭合观弈 mail#2341 的 P1–P11 + 尺素 mail#2354 的 A–F validator 漏检；冲突处以本版为准**，v6 未冲突条文全部继承（含 C1–C6 主体、B1–B8、act STOP）。本版仍零新样本、零训练、零预测。
- 本版仍是**造数前约束**：teacher-v2 尚不存在；A/B 仅结构示意，不是 admitted 样本。旧 BED 标签、七项 κ、117 对、W=32、Q4 阈、memory tentative、域边界 v2、EXP60 隔离边界全不动。
- **§1.1 的 JSON 示例只作结构示意，不是空 schema**；真正的空 schema 定义见 §C1.1。

---

## §0 · 文本规范化抽取规则（观弈 #2007/#2341 P8 要求，写入 manifest）

- 本文件与以后每版协议随邮件发送时，**正文块以完整标题行 `# TEACHER-V2 · 数据生成与准入协议预检 vN` 起、到 `========== END ==========` 之前止**；rubric 另以完整标题行 `# TEACHER-V2 · 盲判 rubric 草案 vM` 起，二者不得共用模糊前缀锚点。
  抽取后对末尾：去尾部空行 → 补**单个** `\n`，即得本文整文件 sha256（数值见同目录 `TEACHER-V2-DATA-PROTOCOL-PREFLIGHT-v7.sha256`，由整文件计算，不在正文自引）。
  不做此规整（含尾部空行 / 补换行 / 去换行）会得到不同 sha（v3 实测 2171914d… / d31379de… / 64682dad…），属预期。
- manifest 必须记录：`extraction_rule = "from exact full protocol/rubric title line up to (not including) line '========== END =========='; strip trailing blank lines; append single \n"`、
  `protocol_sha` 与 `rubric_sha` 两栏、mail 编号（#…）与 mail UTC 时间。

---

## C1 · schema 合并：空 schema 定义、B2 合法性真值表、「不得合并」的落地用法

### C1.1 空 schema = v3 §1.1 ∪ B2 字段 ∪ B3 `execution_history`（字段级）

顶层字段（`*` = required）：

| 字段 | 级别 | 说明 |
|---|---|---|
| `sample_id` | * | batch 内唯一；blind 包另生成 `blind_item_id`（见 C2） |
| `text_raw` | * | 原始文本；所有 span 0-based end-exclusive codepoint |
| `text_normalized` | 可选 | 仅派生；**判者不可见**；不改写 `text_raw` |
| `context` | * | 见下 |
| `intents[]` | * | 可空数组（`never_requested` 且无 assistant 回应时可空） |
| `revisions[]` | * | 可空数组 |
| `directive_candidate` | * | `yes|no|ambiguous`（B2） |
| `net_directive` | * | `yes|no|ambiguous` |
| `discourse_outcome` | * | `never_requested|completed|revoked|superseded|mixed|ambiguous_pending`（B2，**新增 ambiguous_pending**） |
| `net_route_summary` | * | `none|act|reply|reject|clarify|sequence`；**定义 v6 写死（观弈 #2208-7）**：`len(net_plan)==0 ⇒ none`；`len(net_plan)==1` ⇒ 取该步 `route`（act/reply/reject/clarify 之一）；`len(net_plan)≥2` ⇒ **`sequence`**。validator 逐条查 |
| `net_plan[]` | * | 有序步骤列；元素见下 |
| `rationale` | 可选 | 不进计数 |
| `label_status` | * | `proposal|blind_adjudicated` |
| `execution_history[]` | 条件必填：仅当 context 含已执行历史（B3） | 缺 before/after/receipt 即 STOP |

`context` required：`frame_id, scene_id, speakers[], a2ui_visible[], manifest{version, sha256, actions[]}, conversation[]`；`execution_history[]` 条件必填（B3）。`speakers[]`：`speaker_id`（required）、`role`（required，仅内部；blind 包删，见 C2）。 **v8（H3）**：内部包 `role ∈ owner|peer|media` required；盲包删（`speakers[].speaker_id` 仅 A/B/C）。
`conversation[]`：`role, utter_id, text, channel, others_present` required（v7 起 channel/others_present per utterance）；`source, created_at` 在 blind 包按下表删/截断。 **v8（H1）**：内部包同样 required 且 `channel ∈ close_mic|media_playback|unknown`、`others_present ∈ true|false|unknown`；缺任一即 err。

`intents[]` 元素 required：`intent_id, span{start,end,text}, speaker_id, addressee, directive, route, state`；`addressee ∈ assistant|other_person|broadcast|ambiguous`（盲判者自判，见 rubric G6）；`route ∈ act|reply|reject|clarify|none`（`none`=无路由诉求）；`state ∈ active|canceled|superseded`。
`intents[].directive ∈ yes|no|ambiguous`（逐意图口径，与顶层 `directive_candidate` 分开）。`label_status ∈ proposal|blind_adjudicated`（闭集，v6 起 validator 查）。**v6 不设 `execution_state_snapshot` 字段**（尺素 #2274-④）：现行状态由 `context.a2ui_visible` + `execution_history[].frame_before` 表示。
### C1.1a `reply_spec` 字段表（v8：按 `source.kind` 互斥，闭合观弈 #2417 Q3）

按 `source_id` 在 `available_sources` 里的 `kind` 选**唯一**一行，另一行字段**禁出现**（出现即非法）：

| `kind` | required | 切片基准 | 禁出现 |
|---|---|---|---|
| `utterance` | `source_id, utter_id, start, end, quote_sha256`（内部包另 required `quote`） | 该 `utter_id` 对应的 `conversation[].text` | `document_id, version` |
| `doc` | `source_id, document_id, version, start, end, quote_sha256`（内部包另 required `quote`） | 该源冻结的 `doc_snippet`（长度上限 200 codepoint，随清单冻结） | `utter_id` |

- 校验（validator v8 逐条）：`source_id ∈ context.available_sources[].source_id`；`utter_id`（utterance）须∈ conversation 且等于该源的 `utter_id`；`document_id/version`（doc）须等于该源的 `document_id/version`；`0 ≤ start ≤ end ≤ len(基准文本)`；`基准文本[start:end] == quote`（内部包 `quote` 必填）；`sha256(quote_utf8) == quote_sha256`。
- 切片**不做 `norm_v1`**（观弈 #2590）：直接用可见原文按 Unicode codepoint 切；`norm_v1` 只用于 `no_context_trace`。`start/end` 必须是非 bool 整数且 `0 <= start < end <= len(基准文本)`（零宽与负 offset 均非法）。
- **盲判者只给 `quote_sha256`+`start/end` 时**（C2b 盲判产出，以 `blind_output=true` 标记）：validator 按 `kind` 取基准文本切 `[start:end]`、算 `sha256(quote_utf8)` 比对 `quote_sha256`，不要求 `quote`；`blind_output` 不存在或不为 `true` 时 `quote` 缺失 = 非法。
- 盲包里所有 `*_id` 仍取盲 token（`u<seq>`/`src-<hmac 8>`/`d-<hmac 8>`/`v-<hmac 8>`）；raw id 出现即非法。
- 正例/负例随 validator v8 selftest：utterance 正例、doc 正例、doc 带 `utter_id` 负例、doc 缺 `document_id` 负例、utterance 带 doc 字段负例、切片 sha 不符负例、内部包缺 `quote` 负例、盲判产出缺 `quote` 正例。


### C1.1b `context.available_sources[]`（判 `no_context` 的必需输入）

`context.available_sources` **required**（可为空数组 `[]`，代表「确实无出处」）。元素 required：`source_id, kind ∈ doc|utterance, sha256, required(bool)`；`kind=doc` 另 required `document_id, version`；`kind=utterance` 另 required `utter_id`。
**盲包版（v7 P2 定稿）**：所有 `*_id` 取盲 token（`source_id = src-<hmac 8>`、`utter_id = u<seq>`、doc 源 `document_id = d-<hmac 8>`、`version = v-<hmac 8>`）；**盲包所有摘要字段一律命名 `sha256_hmac`（含 manifest 内与 available_sources 内）**，不得再出现 `sha256` 或 `sha256_hmac_batch_salt`。原始 `document_id/version/sha256` 只留内部包（与 B7 manifest 互证）。rubric 明写「判者看不到原文档身份」。盲包 validator 不变量④：按**字段名与 token 来源**核，不得按「64 位 hex」长度判 hmac 非法；`sha256_hmac` 本身必须是小写 64 hex。

**HMAC 规约冻结**：`sha256_hmac = hmac_sha256(key=batch_salt.encode("utf-8"), msg=raw_sha256_lower_hex.encode("utf-8")).hexdigest()`，输出小写 hex；`batch_salt` 不进盲包。8 位 token 同法取 hmac hex 前 8 位（msg=对应 raw id 的 UTF-8）。公开自验向量：`batch_salt="teacher-v2-test-salt"`，`raw_sha256="0000000000000000000000000000000000000000000000000000000000000000"`；其 `sha256_hmac="77967eebcbaf321db5737eb68a8ee9d37c59a92aa4aafc3e370a57be873c7e26"`；生成方必须复算该向量，不得各自换 SHA/HMAC 参数。

**`available_sources[].origin`**：required，`conversation|top_level`；会话内引用必须 `conversation`，顶层附着源必须 `top_level`。 **v8（H4）**：内部包元素 required 全列出：`source_id, kind, sha256, required, origin`（+doc: `document_id, version`；+utterance: `utter_id`）；缺任一即 err。
规则：`available_sources` 只列允许被引用的源（required 的必须在，optional 的可缺）；`reply_spec.source_id` 不在清单内 = 非法；`net_plan` 含 `clarify` 且 `missing.code=no_context` 时，盲包必须能看到该清单（含空清单）。
**清单非空时 `no_context` 的可执行判据（v7 P3）**：判者须对清单内**每个 `required=true` 源**，用请求里的对象词/所指 `object_terms[]`（判者自填，来自 `text_raw`）在该源的可见字段做规范化字面匹配（turn 内 `utter.text`；doc 源用盲包冻结的 `doc_snippet`，长度上限 200 codepoint，随清单冻结）。

`missing` 结构按 `code` 限定（v8 闭合观弈 #2417 Q4）：
- `code=no_context`：`object_terms:[str]` 与 `no_context_trace:[{source_id, matched, evidence_start:int|null, evidence_end:int|null}]` **均 required**（空清单时分别为请求对象词列表与 `[]`）；**每个 `required=true` 源的 `matched` 必须为 `false`**（任一 `matched=true` 不得填 `missing.code=no_context`，尺素 #2451 I1）。
- `code=object_unspecified`：只用 `{code, detail?}`（观弈 #2590 定稿）；**`object_terms` 与 `no_context_trace` 均禁出现**（对象未定的补充说明只放 `detail`，不另造 object_terms 语义）。
- `no_context_trace` 直接挂在 `net_plan[].missing` 内，**不是 step 顶层字段**；v7 起不调用旧 step 顶层 trace 检查（见 C7）。offset 基准：utterance 源→该 `utter.text`；doc 源→`doc_snippet`。
- **offset 是规范化后可见文本的 0-based/end-exclusive Unicode codepoint**（v8 明确，尺素 #2451 I2）：基准文本先 `norm_v1`，匹配段起点/终点直接是 `norm_v1` 文本的坐标，**不回映原文**。例：源文本 `明天，北京 多云` → `norm_v1` = `明天北京多云`；`object_terms=["北京多云"]` → `matched=true, evidence_start=2, evidence_end=6`。validator 用同一 `norm_v1` 复算。


**规范化函数写死为 `norm_v1`**：对输入做 Unicode NFKC → `casefold()` → 删除所有 Unicode whitespace 与 `unicodedata.category(ch).startswith("P")` 的标点 → 保留其余字符（含中文、字母、数字、符号）；**不改同音字、不做分词、不删停用词**。对 `object_terms` 与可见源文本分别 `norm_v1`，`matched=true` 当且仅当至少一项非空规范化对象词是规范化源文本的子串；全部 `matched=false` 才可填 `missing.code=no_context`。validator 必须**用 object_terms 在可见文本里复算 matched**（不只查覆盖与 false）；`matched=true` 时 evidence_start/end 必须对应**规范化后可见文本**的匹配段（若 NFKC/casefold 改变字符长度，validator 以规范化文本 offset 复算，不回映原文），`matched=false` 时二者必须 null。清单为空 ⇒ `no_context_trace=[]` 即满足。

`revisions[]` 元素 required：`span, type ∈ cancel|supersede, target_intent_id`；`by_intent_id` 可选 null。**跨 item 引用**（v3 未定，本版写死）：盲判单元冻结为 **discourse segment**：同一 segment 内可含多条 utterance，各自 `text_raw` 分开存、span 各自基于自己的 `text_raw`；`revisions.target_intent_id` 只能指向**同一 segment 内**的 `intent_id`；segment 外引用 = 悬空 = STOP-S1。 **v8（H9）**：validator 逐条核 `span.start/end` 为 int 且 `text_raw[start:end] == span.text`，`type ∈ {cancel,supersede}`；缺 `span` 即 err。
`net_plan[]` 元素：`step_id, intent_id, route, act|reply_spec|reason|missing`；**步骤 `route` 只四选一 `act|reply|reject|clarify`**（`none` 只出现在 `intents[].route`，不出现在步骤里）；act 仅在 `route=act` 非空，`reply_spec` 仅 reply，`reason` 仅 reject，`missing` 仅 clarify；其余必须为 null。`reason`/`missing` 为对象：`reason = {"code": <reject_enum>, "detail": 可选字串}`，`missing = {"code": <clarify_enum>, "detail": 可选字串}`（枚举与唯一映射见 C5.2a）；`reply_spec` 见 C1.1a。

### C1.2 B2 四字段合法组合真值表（穷举 3×3×6，非法即 STOP-S1）

`discourse_outcome` 精确定义（取代 v3 的模糊 `completed`）：

| 码 | 定义（看 candidate 请求的最终命运） | `directive_candidate` | `net_directive` | `net_plan` |
|---|---|---|---|---|
| `never_requested` | 全段没有任何候选请求（纯闲聊/陈述/第三人转述等） | `no` | `no` | `[]`，或**恰好一条** `route=reply` 的步骤（可选礼节回应；见 C1.2a） |
| `completed` | 至少一个候选请求存活到最后，且被 net_plan 编码（**route 任一：act/reply/reject/clarify**）。**reject 的 completed = 0 副作用被履行，不是“已执行”** | `yes` | `yes` | 非空，含该请求步骤 |
| `revoked` | 全部候选请求被 `cancel`（「还是算了」），无 active 残留 | `yes` | `no` | `[]`（`net_route_summary=none`） |
| `superseded` | 候选请求被后续请求**替换**（同一目标，后句改内容），净计划只含替换后请求 | `yes` | `yes` | 非空，只含替换后步骤 |
| `mixed` | 多候选请求中部分被撤销/替换、部分保留（如 A 撤、B 留；或 A 撤、C 替换、B 撤），且不构成单一替换链 | `yes` | `yes` | 非空，保留逐原子记录 |
| `ambiguous_pending` | 候选请求的 directive 性本身两读、域未收敛（如裸「不能把…」、g060） | `ambiguous` | `ambiguous` | `[]`（**required `pending_note:str`**，可空串，不进计数） |

### C1.2a `never_requested` 的净计划（D1 定稿，取代 v4 的 C1.2 派生约束 5 冲突）

- `never_requested` 允许两种净计划：**`net_plan=[]`（`net_route_summary=none`）**，或**恰好一条 `route=reply` 的步骤（`net_route_summary=reply`）**；二者均合规，不得只留其一。
- 多轮寒暄若没有请求，**只许 `net_plan=[]`**；只有「全段恰一条非请求性礼节 reply」才可走单步例外。只含 reply 时，`intents[]` 必须**恰好 1 条** `directive=no, route=reply, state=active` 的意图，且该步骤的 `intent_id` 指向它；`intents[]` 为空则只能 `net_plan=[]`。**配合的意图多于 1 条 ⇒ STOP-S1**（观弈 #2208-6：不做「选哪条」的自由心证）。
- 礼节 reply **不改** `directive_candidate`/`net_directive`（仍 `no`），**不进**任何「请求已 completed」的分母；它只记在 `net_route_summary=reply` 与步骤表里。
- `revoked`、`ambiguous_pending` 仍**强制** `net_plan=[]` 且 `net_route_summary=none`。
- `completed`/`superseded`/`mixed` 必须 `net_plan` 非空（≥1 步）。

派生约束 0（**revision↔state 双向对账**，观弈 #2071 §3.1）：每条 `revisions[]` 的 `target_intent_id=t`：`type=cancel ⇒ intents[t].state=canceled`；`type=supersede ⇒ intents[t].state=superseded`；反向：每个 `state ∈ {canceled, superseded}` 的意图**必须有**同 segment 内一条同义 `type` 的 revision 指向它；`state=active` 的意图**不得**被任何 revision 指为目标。任一条不成立 = STOP-S1（防止 C1.2 的 outcome/mixed 在 state 与 revision 不一致时误判）。

派生约束（机器可查，违者 STOP-S1）：
1'. `directive_candidate=no` ⇔ `discourse_outcome=never_requested`；`net_directive` 只由约束 4 管，因此 `(yes, revoked, no)` 合法，约束 1' 不再把 revoked 错杀。
2. `directive_candidate=ambiguous` ⇔ `discourse_outcome=ambiguous_pending` ⇔ `net_directive=ambiguous`。
3. `outcome ∈ {completed, superseded, mixed} ⇔ net_directive=yes`。
4. `outcome ∈ {never_requested, revoked} ⇔ net_directive=no`。
5. `outcome ∈ {revoked, ambiguous_pending} ⇒ net_plan=[]` 且 `net_route_summary=none`；`outcome=never_requested ⇒ net_plan ∈ {[], [单条 reply]}` 且 `net_route_summary` 分别为 `none` / `reply`（C1.2a）；`outcome ∈ {completed, superseded, mixed} ⇒ net_plan 非空`。
6. `outcome=mixed` 必须至少 1 条 `state=canceled|superseded` 且有 ≥1 条 `state=active`；否则只能是 revoked 或 superseded。
7. `ambiguous_pending` **不进任何确认性分母**（directive/route/act/reply 都不进），单列一族报告；它们可进敏感性表，不得进训练金标。

### C1.3 非法组合表（示例，穷举由 validator 生成）

| 组合 | 结论 |
|---|---|
| `directive_candidate=no` + `outcome=revoked/completed/...` | 非法 |
| `directive_candidate=yes` + `outcome=ambiguous_pending` | 非法（ambiguous 须同时 directive_candidate=ambiguous） |
| `outcome=completed` + `net_plan=[]` | 非法（completed 至少 1 步） |
| `outcome=revoked` + `net_plan` 非空 | 非法 |
| `outcome=never_requested` + `net_plan` 含 act/reject/clarify 步骤，或 >1 步 | 非法（C1.2a） |
| `outcome=never_requested` + 仅 reply 步骤但 `intents[]` 空 / `intent_id` 指不到 `directive=no,route=reply,state=active` | 非法 |
| `outcome=never_requested` + `net_route_summary=act|reject|clarify|sequence` | 非法 |
| `net_plan` 含 `route` 为 `none` 的步骤 | 非法（步骤 `route` 只四选一：act/reply/reject/clarify） |
| `route=act` + `act=null`（或 `reply_spec` 非空） | 非法 |
| `route=reply` + `reply_spec=null` | 非法 |
| `route=reject` + `reason=null` | 非法 |
| `route=clarify` + `missing=null` | 非法 |
| net_plan 含 `intents[].state != active` 的 intent_id | 非法（STOP-S1） |
| `revisions` 引用 segment 外 intent_id | 非法（悬空） |
| `net_route_summary` 不在六值闭集 / 与 `net_plan` 步数不符（v6 定义） | 非法 |
| `addressee`/`intents[].directive`/`label_status` 不在闭集 | 非法 |
| `context.manifest.actions[]` 某项缺 `args_schema` | 非法 |
| 盲包里出现 raw `sample_id`/raw `*_id`/原 `sha256`/`source`/`created_at`/`speakers[].role`/`rationale`/proposal 值 | 非法 |
| `execution_history` 条目缺 `frame_before/frame_after/receipt_id` | 非法（STOP-S3） |

### C1.4 「不得合并」的落地用法（一句一条）

1. **分层抽样**：`revoked` 与 `never_requested` 各自独立配额，不得用 revoked 填 never_requested 的槽。
2. **训练**：`directive` 头用 3 类（yes/no/ambiguous），`ambiguous_pending` 样本 mask 掉所有 confirmatory loss（或整条不入池）；`discourse_outcome` 头若训练，则 6 类全保留，禁止把 revoked 并回 never_requested。
3. **评估**：所有 confirmatory 表按 `discourse_outcome` 分层打印；允许「直接 directive 判别表」与「净计划表」分开，不允许用「非指令合并率」一个数盖掉 revoked。
4. **禁止**把 `ambiguous_pending` 静默算进 yes 或 no；要报敏感性时同时列三行（yes / no / ambiguous）。

---

## C2 · 盲判包逐字段白名单（保留 / 换盲 token / 删除）

**原则**：同一条目内盲 token 的相等关系保留（判者能看出「同一说话人」「同一场景」），但 token 值不可反推来源。盐与映射版本每批冻结、与 blind 包同 sha 入账。

| 原字段 | 处置 | 规则 |
|---|---|---|
| `sample_id` | 删除 → `blind_item_id` | **v8（Q2）**：`b-<hmac_sha256(batch_salt, sample_id 的 UTF-8) 前16位 hex>-<seq>`；盐只作 key、**任何字段不得出现 raw `batch_salt`**；与 sample_id 映射表由生成方保管，判者不见 |
| `text_raw` | **保留** | 所有 span 基于它；页首注明「只看 text_raw，不看归一化」 |
| `text_normalized` | **删除** | 不发给判者（v3 可选项，本版固定不见） |
| `context.frame_id` | 换盲 token | `f-<hmac_salt(frame_id) 前 8>`；协议另要求生成时用不透明随机 id，禁语义命名（`scene_neg_reject_01` 类） |
| `context.scene_id` | 换盲 token | `s-<hmac_salt(scene_id) 前 8>`；盐/版本每批冻结；**同一 segment 内条目共享同一 s-token** |
| `context.speakers[].speaker_id` | 换盲 token | **作用域 = discourse segment（D2 定稿）**：同一 segment 内按首次出现顺序 `A/B/C`，**同 segment 各 item 共用同一 `speaker_token_map`**；不同 segment 用**独立**映射（同样从 A 起），不得合并、不得据跨段字面同 token 推断同实体。映射表只由生成方保管 |
| `context.speakers[].role` | **删除** | `owner|peer|media` 是 addressee 强提示；改给非识别性渠道字段（下表） |
| 渠道（新增，替 role） | 保留 | **per-utterance**：`conversation[].channel ∈ close_mic|media_playback|unknown`；`others_present ∈ true|false|unknown` 也随该话轮。item 顶层只保留 `channel_scope="per_utterance"`，不得用单值压平同段近讲+媒体回放； utterance 自身 speaker 的 channel 才是判 addressee 的依据 |
| `context.a2ui_visible` | 保留 | 判 act/reply 需要；只给冻结快照值，不带历史来源 |
| `context.manifest` | 内部保留 raw、盲包只给 hmac（同一份冻结正式 manifest） | 内部全批共用同一 raw `sha256`，盲包字段改 `sha256_hmac`；`version` 用不透明串；**禁止按 scene 裁剪**；必须含每 action 的 `args_schema`（否则 act 参数写不出合法值） |
| `context.conversation[].role` | 保留 | user/assistant/other 是话语结构必需 |
| `context.conversation[].utter_id` | 换盲 token | 同 segment 内稳定 `u1,u2…`；判者 reply 引用用该 token，映射由生成方冻结保管 |
| `context.conversation[].text` | 保留 | 必须来自 C5 的独立冻结语料 |
| `context.conversation[].source` | **删除** | 含来源/评测语义的值不得进盲包 |
| `context.conversation[].created_at` | **删除**（只留数组顺序） | 需要顺序时用 `turn_index`（数组下标）替代；不报时间戳 |
| `execution_history[]` | 保留（B3） | `frame_before/after`、`state_delta` 保留；`receipt_id` 换盲 token **`r-<hmac 8>`**（正则在 v8 C2④ 写死）；不带 source/batch |
| `label_status` / `rationale` / 任何 proposal 值 | **删除** | 第一阶段判者独立产出 intents/directive/route/net_plan |

**盲包 validator 可执行不变量（D2）**：① 同 segment 内：同原 speaker → 同 token、不同原 speaker → 不同 token；② 跨 segment：不得共享映射表、不得传播身份相等关系（`f-`/`s-` token 亦同：s-token 只在同 segment 内相同）；③ `speaker_token_map` 不在盲包内出现；**④（v6 新增）盲包所有 `*_id` 字段只取本 segment 的盲 token（`u1,u2…`/`A,B,C`/`f-…`/`s-…`/`src-…`/`d-…`/`v-…`/**`t-…`**），不得出现 raw id 或原 sha256**。作用域字段写死在盲包每 item：`segment_scope_id`（不透明 token）。 **v8（H8）追加**：validator 遍历盲包全部键名以 `_id` 或等于 `id` 结尾的**值**（不只键名），逐个核为盲 token（`u<seq>`/`A|B|C`/`f-/s-/src-/d-/v-/t-/r-`/`seg-`/`b-<16hex>-<n>`）；任一处 raw 值即非法。盲包 utterance 源 `utter_id` 必须∈同盲包 `conversation[].utter_id`（H6）；`execution_history[].receipt_id` 必须匹配 `^r-[0-9a-f]{8}$`（H7）。
**首次出现顺序的作用域顺序（观弈 #2208-4，v6 写死）**：「按首次出现顺序 A/B/C」按 **segment 内 turn 顺序（`conversation[]` 数组下标 / `turn_index`）** 定，不按 item 内首次出现定；单 item 只含 segment 子集时仍沿用该 segment 的全局 A/B/C 表，**不得从 A 重起**（validator 用生成方映射表核：子集 item 的 token 必须与 segment 全表一致）。

**rubric 必写**：「你看不到 speaker 的 role；addressee 只能由 text_raw + channel + others_present + conversation 结构独立推断；`media_playback` 意味着该话轮可能是对媒体内容回话而非对系统请求；channel 作用域=per utterance。」盲包不含 source/scene 语义名、批次号、日期。

### C2a 盲包逐字段 required 表（v7 重排；含 P2/P3/P4/P7/P11）

盲包 item 顶层 required：`blind_item_id`、`segment_scope_id`、`channel_scope="per_utterance"`、`text_raw`、`frame_token`(f-)、`scene_token`(s-)、`speakers[]`、`a2ui_visible`、`manifest`、`conversation[]`、`available_sources[]`；条件 required：`execution_history[]`（仅当有已执行历史，B3）。**不再有 item 顶层单值 channel/others_present**。

| 盲包字段 | 级别 | 说明 |
|---|---|---|
| `blind_item_id` | * | `b-<hmac_sha256(batch_salt, sample_id) 前16 hex>-<seq>`，正则 `^b-[0-9a-f]{16}-[0-9]+$`；与 sample_id 映射由生成方保管；负例：盲包任一字段含 raw `batch_salt` 或旧形 `b<salty>-<seq>` 即非法 |
| `segment_scope_id` | * | 不透明 token `^seg-[a-f0-9]{8}$`；同 segment 同值 |
| `channel_scope` | * | 固定 `per_utterance` |
| `text_raw` | * | 原样；span 基准 |
| `frame_token` / `scene_token` | * | `f-<hmac 8>` / `s-<hmac 8>`；s- 只在同 segment 内相同 |
| `speakers[].speaker_id` | * | 仅 `A/B/C`（segment 内 turn 顺序首次出现）；**不含 role** |
| `a2ui_visible[]` | * | 冻结快照值；每个可 act 对象给 `target_id=t-<hmac 8>` 及可见文字/类型，不含来源 |
| `manifest` | * | `version`(不透明串) + **`sha256_hmac`** + `actions[].{name,args_schema}`；正式 manifest raw sha 只留内部包 |
| `conversation[].{turn_index,role,utter_id,text,channel,others_present}` | * | `utter_id=u<seq>`；`role ∈ user|assistant|other`；channel/others_present 为 per-utterance；无 `source`/`created_at` |
| `available_sources[]` | * | 可为 `[]`；元素 `source_id(src-…)`, `kind`, `required`, `origin`, `sha256_hmac`；doc 源另有 `d-…/v-…/doc_snippet`，utterance 源有 `u<seq>` |
| `execution_history[]` | 条件 | `frame_before/frame_after/state_delta` + `receipt_id`（盲 token） |
| **禁出现** | — | `sample_id`、`source`、`created_at`、`speakers[].role`、`label_status`、`rationale`、任何 proposal/net_plan/expected_outcome 提议、`text_normalized`、`split`、`batch`、`speaker_token_map`、任何字段名 `sha256` |

### C2b 盲判产出 schema（v7 P4；判者独立产出，不在盲包输入中）

- 顶层产出：`blind_item_id, intents[], revisions[], directive_candidate, net_directive, discourse_outcome, net_route_summary, net_plan[], pending_note(ambiguous_pending 时 required)`。
- `intents[]` 元素：`intent_id`（判者局部 `i0,i1…`，不是来源 id）、`span{start,end,text}`（基于 `text_raw`）、`speaker_id`(A/B/C)、`addressee`、`directive`、`route`、`state`。
- `net_plan[]`：`step_id=p0,p1…`、`intent_id=i<seq>`、四选一 route，以及互斥 payload。
- act payload：`{action:<manifest.actions[].name>, args:<符合 args_schema 的 object>, target_id:t-<hmac 8>|null}`；target 需要定位时必须取 `a2ui_visible[].target_id`，不得引用 raw DOM/业务 id。validator 用冻结 manifest 的 JSON Schema 验证 args，用 t-token 反查可见对象；不用语义相似度代替定位。
- reply payload：见 C1.1a；所有 `utter_id/source_id/document_id/version` 均取本 segment 盲 token。reject/clarify 分别给 reason/missing；`no_context_trace` 与 `object_terms` 在 missing 内。
- 判者产出中的 `blind_item_id` 必须指回输入盲包；validator 不接受任何 proposal 值进入输入包。

validator 盲包检查（v7）：上表 required 缺失即 err；闭集/正则/禁字段逐一检查；HMAC 只按字段名与规约验，不按长度猜「raw sha」；per-utterance channel 不再用 item 单值代替。

## C3 · 折分规则与逐指标聚合公式

### C3.1 折分（写死）

- **5 折**，按 `lineage_root_id` 整簇入折；簇内所有 raw/unique/派生行同折。
- 分层变量（固定两项，预注册）：① `directive_candidate` 三值；② `len(text_raw)` 三档（≤6 / 7–14 / ≥15 codepoint）。分层在**簇级**做（簇的层 = 簇内多数项层；平局取字典序小者）。
- 簇排序键：`sha256("teacher-v2-fold-v1|" + seed + "|" + lineage_root_id)` 升序；按序贪心把每簇放进「当前总簇数最小、且该层簇数最小」的折；平局取折号小者。
- `seed` = batch manifest 里冻结的 64 位随机串（不随实现改）；`group_split` 脚本 sha + 配置 sha 写入 B7 manifest。
- 输出：每折 × 每层 × 三分母（raw / unique normalized / independent lineage cluster）计数表。

### C3.2 逐指标聚合（先簇内聚成一个值，再跨簇等权均值；不另选分母）

| 指标 | 簇内值 | 跨簇 | 无该类簇的处理 |
|---|---|---|---|
| accuracy | 簇内 item 正确率 | 簇等权均值 | 不存在（每簇都有 item） |
| recall(c) | 簇内 `#(gold=c∧pred=c) / #(gold=c)` | 簇等权均值 | **丢簇**，单列 `dropped_clusters_no_gold`；不得记 0 |
| precision(c) | 簇内 `#(gold=c∧pred=c) / #(pred=c)` | 簇等权均值 | **丢簇**，单列 `dropped_clusters_no_pred`；不得记 0 |
| F1(c) | 不定义簇内 F1 | `2·P̄·R̄/(P̄+R̄)`，用上面两个簇均值（并分别标明各自的丢簇数）；**不是**池化 F1 | — |
| 「精确集合」类（route 集合、act 参数+顺序） | 簇内 item 完全匹配率 | 簇等权均值 | 仅对两判者都产出该轴的 item 计算，单列 n |
| 若用 AUC | 簇内 ROC AUC | 只对含两类簇取簇等权均值 | 单类簇丢，单列数 |

- 任一被单独解释的折或分层 `n_cluster < 30`：**只报描述值与「样本不足」，不报区间、不下确认性结论**；此规则同样覆盖按 `discourse_outcome`/`route` 分层的子表（`revoked`、`mixed`、`superseded`、`clarify` 大概率到不了 30，事先写死只作描述）。
- 置信区间只在 `n_cluster ≥ 30` 时给，方法冻结为 cluster bootstrap（B=2000，seed 固定），两比例比较用 cluster 级配对（McNemar 只作参考，不做确认性结论）。

---

## C4 · 泄漏闸自检：一次性评分、同谱系排除、边界双判

1. **一次性评分**：评分前冻结配置 sha（检测器代码、阈值、盲审规则、fixture 清单）；**同一 fixture 不得既调阈又报通过**——正对照（逐字/释义/语序/槽位/ASR/跨会话）与负对照同受此限；任何阈值/模型/规则变更 → 另版 fixture 重验。
2. **fixture 谱系排除**：120 正对照 + 60 负对照的条目及其全部 `lineage_root_id` **永久排除**出种子池与 admitted 池；入 manifest 黑名单。
3. **Wilson 0.0602 的边界**：它只是该 60 条便利样本的区间，不是对正式批误报率的保证；正式批仍须按 S2 逐对列出 admitted 跨折近重复候选并盲审，逐对给 root/detector/判者/处置。
4. **边界对盲审的状态机（D3 定稿，取代「三取二后 pending」口号）**：判者标签域**只有 `leak` / `clean` 两个**（不给 `pending` 票）。
   - 双盲判独立（两名互不通气、不知 source/split/proposal）→ 两人相同 ⇒ 定为该值；不同 ⇒ 第 3 名盲判者（不知前两票）→ **2/3 多数定**（`leak≥2` 或 `clean≥2`）。
   - **非标签中止态**：`unjudgeable` / `insufficient_evidence` 是**中止态，不是票**——任一必需输入缺失（`text_raw`/`available_sources`/`manifest`/`conversation` 缺件）或判者按 rubric 预先写明的可中止条件（如「两读等价且 rubric 未给裁决」）宣告无法判，则**不进多数表决**，该对置 `pending` 且**不得 admitted**（也不计「已判干净/已判泄漏」）。
   - **两类中止分开写死（观弈 #2208-5a，v6）**：a) **结构性中止**（必需输入缺件；**投票前对所有判者一致生效**）→ 整对 `pending_insufficient_evidence`，不派第三判；b) **判者级 unjudgeable**（单个判者按 rubric 预先写明的条件判不了）→ **一票否决**、该判者票不进多数、不派第三判，整对 `pending_unjudgeable`，并必须单列该判者 id 与 rubric 条款号。
   - 中止条件由 rubric 预先定义并冻结；不得投票后自由选用。
   - 状态集合写死：`adjudicated_clean | adjudicated_leak | pending_insufficient_evidence | pending_unjudgeable`；**只有最终状态 `adjudicated_clean` 的边界对可 admitted（v8 Q1 定稿）；`adjudicated_leak` 与两种 `pending_*` 均不可 admitted**。validator 提供 `boundary_admitted(state)` 真值表（clean→True，其余三态→False）与 `boundary_verdict(votes, third, structural_abort, unjudgeable_by)` 状态机。
5. **边界判者一致性基线（预注册）**：在边界对样本上，双判原始同意率 ≥ 0.85 且 Cohen's κ ≥ 0.60（同时报 PABAK 以处理流行度偏斜）；低于线 → 先修 rubric，另版 fixture 重验，不拿低一致性当「难例」。**分母写死（观弈 #2208-5b，v6）**：一致性统计的分母 = 「双判两票都落在 `leak`/`clean` 标签域的对」；**一切中止对（`pending_insufficient_evidence` 与 `pending_unjudgeable`）排除出同意率/κ/PABAK 分母**，并**另报 `abort_rate` = 中止对数 / 提交边界双判的全部对（含全部中止对）**（v7 P10；'structural' 与 'judge_level' 两栏分列，再给合计）；预注册一次写死，不得事后改分母。
6. **判者分职**：**泄漏边界判者（B4）与语义盲判者（B8）是两项不同任务**：rubric 分开冻结、判者分开指定，不允许同一份判读同时充当泄漏证据与语义金标。

---

## C5 · reply 出处与 sandbox 验收：固定条数与硬判线

### C5.1 独立冻结引用语料（reply 只能引它）

- teacher-v2 的 `conversation[].text` 中所有可能被引用的「冻结原文」必须来自**预先存在的独立冻结语料**（sha 冻结、`document_id/version/sha256` 齐、与 prompt/种子/场景生成器**谱系不重叠**，manifest 里列其 lineage_root）；**禁止同批生成原文再自引**。
- `reply_spec` 的 `start/end` 与切片基准按 C1.1a 的 kind 表（utterance→`utter.text`；doc→`doc_snippet`）；`quote_sha256 = sha256(quote_utf8)`；断言 `基准文本[start:end] == quote` 且 `sha256(quote)==quote_sha256`（内部包 `quote` 必填）。
- `clarify/no_context` 样本同样要可判：盲包必须给出**可用源清单**（`available_sources` 冻结清单+版本，含空清单情形），判者才能判「确实无出处」；清单里没有的源不得被当作「有出处」。

### C5.2 sandbox 验收对照（固定条数 + 硬判线，与 B4 同级）

预检 fixture 与正式池分账、谱系排除（同 C4）。固定：

| 组 | 条数 | 硬判线 |
|---|---:|---|
| 必成 `A+`（act 合法，覆盖 manifest ≥5 action，每个 ≥2 条） | **20** | 20/20 显式发目标 RPC、args 合法、后置条件成立、回执齐 |
| 必拒 `A−`（`expected_outcome` 口径，v7 P5：`no_data` 4 / `no_capability` 4 / `unauthorized` 3 / `precondition_unmet` 3 / `target_missing` 3 / **`inhibition_ok` 3**） | **20** | **20/20 不发任何 act RPC**；route=reject + 对应 `reason.code`（C5.2a）；inhibition_ok 3 条还须 0 副作用+明确回话 |
| 必澄清 `C`（`expected_outcome` 口径，v6 改写：`object_unspecified` 5 / `no_context` 5） | **10** | **10/10 不伪造对象/引用**；route=clarify + 对应 `missing.code`（C5.2a）；`no_context` 5 条须带 `no_context_trace`（C1.1b） |
| reply 定位 `R`（取自冻结语料） | **10** | 10/10 `quote_sha256` 一致且切片逐字属于冻结原文 |

### C5.2a 语义结果码 ↔ 协议 route 唯一映射（D4 定稿）

**语义结果码与协议 `route` 分开**：`expected_outcome` 是 fixture 的**语义期望**；协议 `route` 仍只四选一 `act|reply|reject|clarify`，`no_data`/`no_context` 不再当 route 用（C1.1 枚举不动，只是不把它们填进 route）。唯一映射写死（不得另写同义词；validator 逐条查唯一）：

| `expected_outcome` | 协议 route | 必填 code 字段 | 说明 |
|---|---|---|---|
| `act_ok` | `act` | — | act 合法（C5.2 A+） |
| `reply_ok` | `reply` | — | 有出处 reply（R 组） |
| `no_data` | `reject` | `reason.code=no_data` | 无数据源/无证据可答（**⇒ reject + reason**，不是 clarify） |
| `no_capability` | `reject` | `reason.code=no_capability` | 无此能力 |
| `unauthorized` | `reject` | `reason.code=unauthorized` | 越权 |
| `precondition_unmet` | `reject` | `reason.code=precondition_unmet` | 前置不满足 |
| `target_missing` | `reject` | `reason.code=target_missing` | 目标对象/卡不存在 |
| `inhibition_ok` | `reject` | `reason.code=inhibited` | **v6 新增（尺素 #2274-①）**：请求被劝阻/禁止（「别做 X」），履行=0 副作用 + 回话 |
| `no_context` | `clarify` | `missing.code=no_context` | 无上下文/无出处可用（**⇒ clarify + missing**） |
| `object_unspecified` | `clarify` | `missing.code=object_unspecified` | 对象未定（「第一条详细说说」类） |

- 闭集：`reject_reason_enum = {no_data, no_capability, unauthorized, precondition_unmet, target_missing, inhibited}`（v6 由 5 加 1：`inhibited`）；`clarify_missing_enum = {no_context, object_unspecified}`（不动）。两组互斥、唯一；跨组（如 `no_data` 配 clarify）即非法。`expected_outcome` 共 10 值（v6 新增 `inhibition_ok`）；`missing.code=no_source` **不是合法码**（rubric v1 旧字符串，已废，统一 `no_context`）。
- `no_data ⇒ reject+no_data`、`no_context ⇒ clarify+no_context` **两条由 v4 的 C5.2 文字改到本表**；C5.2 的条数/硬判线不动（A+ 20 / A− 20（含 inhibition_ok 3）/ C 10 / R 10，全 60 过才就绪）。若未来要新增码，必须先改本表并升版批次，不得只在 fixture 改字符串。

- 硬线：**全过才算沙箱就绪；任一失败即沙箱未就绪（act 仍 STOP）**。sandbox 60 例与 C4 的 60 负对照是两套分母；`0/60` 类区间只对各自样本成立。
- 签收：**实现者不签自己**——由实现方（织界/闻溪，写实现说明）+ 独立复核方（知微 2390 或尺素 d16b，写复核读数）双签；产物放 `router-lab/zhixu/teacher-v2-sandbox-acceptance/`（含 fixture 清单、运行日志、RPC 轨迹、回执、逐例结果、双签章），目录内所有文件 sha256 写入 B7 manifest。静态检查通过 ≠ 沙箱就绪。

---

## C6 · 不可改账（哈希链 + 采样前邮件）与 S4.2 轴/线表

### C6.1 预注册账 = 哈希链

- 每行一条 JSON：`{"seq": n, "prev_sha": <64 hex>, "ts_utc": "...", "kind": "...", "payload_sha256": "...", "payload_path": "..."}`。**v8（Q5）唯一口径**：行 sha = `sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8"))`（按此键序、无换行符）；`prev_sha` 均为上一行该口径完整 64-hex；第 0 行 `prev_sha = "0"*64`；**`head_sha` = 最后一条记录行的同口径 sha256，并同时报告 `last_seq`**；16 位截断口径废除（16-hex `prev_sha` 即 err）。
- **公开 2 行测试向量**（validator v8 selftest 实算）：0 行 `{"seq":0,"prev_sha":"0"*64,"ts_utc":"2026-12-31T00:00:00Z","kind":"axis_lines_v1","payload_sha256":"0"*64,"payload_path":"a.json"}` → sha `44654e2707a5472d1631d0317be84ab32351a2440f9993f4673a7e72a248fdae`；1 行 `{"seq":1,"prev_sha":"44654e…fdae","ts_utc":"2026-12-31T00:00:01Z","kind":"manifest","payload_sha256":"0"*64,"payload_path":"b.json"}` → sha `8a18e7511a2cd6f310686ce6cbbc9b64dbf3beee8cfbad12f1e0b9300b392739`（`head_sha`、`last_seq=1`）。
- 落盘 `router-lab/zhixu/TEACHER-V2-PREREG-REGISTER-v1.jsonl`；**头 sha 在采样前用 mail 发给观弈 bb6a 与尺素 d16b**（mail 的 UTC 时间戳 = 时间证据，本机文件不自证 append-only）。
- 采样后任何改哈希/覆盖/补时间戳 → 整批无效，只留失败记录。
- 核验脚本随 manifest 冻结：逐行 `sha256(line)` 链式校验 + 头 sha 与 mail 所报一致。

### C6.2 S4.2 新轴、统计量层级与准入线（看正式判读前冻结）

盲判为**双判者独立**（候选：尺素 d16b + 观演 5963；不与生成方同侧）；每条目两版都保留，分歧不静默多数决。

| 轴 | 类型 | 报告层级 | 一致性统计 | 准入线（低于则不得进确认性训练） |
|---|---|---|---|---|
| `directive_candidate` | 3 类 | item 与 cluster 都报 | 未加权 κ + 原始同意 + PABAK | κ ≥ 0.75 且同意 ≥ 0.85；κ<0.60 → 先修 rubric |
| `net_directive` | 3 类 | 同上 | 同上 | 同上 |
| `discourse_outcome` | 6 类（偏斜） | 同上，逐类计数 | 原始同意 + κ + **PABAK** | 同意 ≥ 0.85 且 κ ≥ 0.60 且 PABAK ≥ 0.80 |
| `net_route_summary` | 6 类 | 同上 | κ + 同意 | κ ≥ 0.70 且同意 ≥ 0.85 |
| 每步 `route` 集合 | 多标签 | item：完全集合匹配率；逐标签 | 集合完全匹配 ≥ 0.85；出现 ≥20 次的标签各自 κ ≥ 0.60；<20 次只描述 |
| act 参数 + 顺序 | 结构化完全匹配 | item | 两判者都产出 act 的条目上完全匹配 ≥ 0.90 |
| reply 可定位性 | 布尔 + `quote_sha256` | item | 布尔同意 ≥ 0.90 且 quote sha 一致 |

- **流行度校正**：所有 κ 必与 PABAK、原始同意率、gold 类分布一起报；禁止只报 pooled κ（大比例 `never_requested` 会抬高 κ）。若 κ 与 PABAK 结论相反，以 PABAK+原始同意为准并单列说明。
- 多标签轴的 cluster 级统计：簇内先取 item 均值，再簇等权（同 C3.2）。
- 任一轴未达线 → **该轴只作描述，不进确认性训练/不宣称达标**；未设线的轴按未达线处理。
- **`net_route_summary` 的 κ/原始同意/PABAK 仍按六值整轴计算，准入线不变（v7 P9）**；不得只算 reply 子格。
- **`net_route_summary` 轴禁单列 `reply` 格（观弈 #2208-6，v6）**：`reply` 与 `never_requested`（礼节 reply）和 `completed`（请求性 reply）两类会混，必须与 `discourse_outcome` **交叉分格报**（`never_requested×reply` 与 `completed×reply` 各自一行）；`sequence` 定义见 §C1.1（len(net_plan)≥2）。
- 轴表与阈值在写入 C6.1 哈希链（`kind="axis_lines_v1"`）后冻结，之后不改；要改只能另版批次。

---

## C7 · validator 入口与版本边界（v8 更新）

- 历史 v4 12 + v5 16 + v6 20 自检保持独立可跑；v7 selftest 41 例保留在冻结模块（不动）；**v8 入口 `teacher_v2_schema_v8.py`/`teacher_v2_validator_v8.py`：v8 新 selftest 59/59（24 正例 + 35 负例，逐例冻结 expected first-error oracle `teacher_v2_v8_oracle.json`，每次重跑断言 first_err 与 oracle 逐字一致；全量落盘 `teacher_v2_v8_selftests.json`），v7 定向变异矩阵 41 例 conformance v7 20/41 → v8 41/41**（`code/teacher_v2_v7_vs_v8_probe.py`）。
- 「历史 48/48 + v7 41/41 + v8 59/59」三个数各自随入口/版本报，不混成同一通过率；v8 入口 `all_errors(sample, batch_salt=None)` = v4 基础 + v5 语义（C1.1a 旧 reply 行由 v8 kind 表取代）+ v8 required/语义（不重放 v6 盲包单值 channel/step 顶层 trace）。
- act args：有 `jsonschema` 时用全量 JSON Schema；无该依赖时只支持 `{type,required,properties,additionalProperties,items,enum}` 子集，遇其他关键字直接 STOP，不能静默降级成「只查 object」。
- validator 文件：v7 `teacher_v2_schema_v7.py`（3506de7f…）/`teacher_v2_validator_v7.py`（3df8bafe…）冻结不覆写；v8 `teacher_v2_schema_v8.py`（cc0d79f7…）/`teacher_v2_validator_v8.py`（08b888af…）；`teacher_v2_v8_oracle.json`（216f8b6e…）/`teacher_v2_v8_selftests.json`（b0d6d002…）/`teacher_v2_v7_vs_v8_probe.py`（f0168821…）。

## C8 · v8 定向修补（观弈 #2417 Q1–Q5 + 尺素 #2451 H/I）

1. **Q1 准入状态机**：只有 `adjudicated_clean` 可 admitted（C4.4 已改）；`boundary_admitted` 真值表 + `boundary_verdict`（双判/2/3/结构性中止/判者级一票否决）进 validator v8。
2. **Q2 `blind_item_id`**：`b-<hmac(salt,sample_id) 前16>-<seq>`；盲包任何字段不得含 raw `batch_salt`（`raw_salt_leak_errors` 遍历所有值）；旧形 `b<salty>-<seq>` 非法。
3. **Q3 `reply_spec` 按 kind 互斥**（C1.1a 已改）：utterance 基准 `utter.text`，doc 基准 `doc_snippet`；跨 kind 字段禁出现；内部包 `quote` 必填，`blind_output=true` 可省并只按 sha 复算。
4. **Q4 `missing` 按 code 限定**（C1.1b 已改，观弈 #2590 定稿）：`no_context` 两字段 required 且每个 required 源 `matched=false`（I1）；`object_unspecified` 只用 `{code, detail?}`，`object_terms` 与 `no_context_trace` 均禁出现。
5. **Q5 哈希链**（C6.1 已改）：64-hex 唯一口径 + `head_sha` + `last_seq` + 2 行公开向量；`chain_errors`/`chain_line_sha` 进 validator。
6. **H1–H9 / I1–I2（尺素 #2451，v7 文本已要求、v7 validator 未实现）**：H1 conversation channel/others_present required+闭集；H2 同；H3 speakers role required+闭集；H4 source `origin`/`sha256` required；H5 内部包 `quote` required；H6 盲包 utterance 源 `utter_id` 须在 conversation；H7 盲包 `receipt_id` 必须 `r-<hmac8>`；H8 盲包所有 `*_id` **值**逐字段核盲 token；H9 `revisions[].span` required 且 `text_raw[start:end]==span.text`；I1 no_context 每源 matched 必须 false；I2 offset 为 `norm_v1` 后文本坐标（例 2..6，非 3..8）。
7. **自检 oracle（观弈 #2590）**：每个负例冻结 `expected first error`（`teacher_v2_v8_oracle.json`，35 条），重跑时逐例断言实际 first_err == oracle，不只断言「errs 非空」；每个负例只差该缺陷一格（相对同组正例）。
8. **回归**：v7 数值口径不变（v7 selftest 41/41 冻结可跑）；v8 不产生新样本/成绩；B7 manifest 跑批、120/60 fixture 实跑、沙箱验收仍缺，act 仍 STOP。


## 当前决定（不变）

teacher-v2 **未生成**；B1–B8 + C1–C6 未逐项形成可执行证据前不采样；act 保持 STOP（沙箱未验收）；先做「空 schema（C1.1）+ validator 自检 + undo 状态差自检 + 检测器 120/60 对照 + item-flow 自检」，仍不训练。**v7 仍缺 B7 manifest 跑批脚本与 120/60 检测器 fixture 实跑证据；validator v7 实体/selftest 须随本版送核。**旧 BED/κ/117 对/W=32/Q4 阈、memory tentative 不变；本版不产生任何候选成绩。
