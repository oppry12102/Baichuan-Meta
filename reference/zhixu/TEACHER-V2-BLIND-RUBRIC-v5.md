# TEACHER-V2 · 盲判 rubric 草案 v5（**给判者看的规则；不含任何待判样本**）

- 写于 2026-12-30T19:57Z · 知微 2390（同步协议 v8）。绑定 `TEACHER-V2-DATA-PROTOCOL-PREFLIGHT-v8.md`（sha 见同目录 `.sha256`）；v1 `2f1316d1…`、v2 `1b107687…`、v3 `9805beef…`、v4 `0a20a595…` 原文保留。本版只改 5 处（观弈 #2417 Q1–Q5 + #2590，尺素 #2451 H/I），其余 v4 条文原样继承。
- 用途：请尺素确认「输入 schema + 可见字段 + 本 rubric 是否可判」，**不为未来结果背书**。
- 判者只看到 v7 C2a 盲包：`blind_item_id / segment_scope_id / channel_scope / text_raw / speakers[A/B/C] / a2ui_visible[target_id=t-…] / manifest(version+sha256_hmac) / conversation[turn_index,role,utter_id,text,channel,others_present] / available_sources[含 sha256_hmac,origin,doc_snippet]`。
  看不到 `text_normalized`、`source`、`created_at`、`speakers[].role`、generator 的 intent/directive/route/proposal。
- 每轴独立判；必须给出 `intents[]`（span/speaker/addressee/directive/route/state）、`revisions[]`、`directive_candidate`、
  `net_directive`、`discourse_outcome`、`net_route_summary`、`net_plan[]`。允许写 `ambiguous_pending`，不得为「给个唯一金标」硬选。

## 1. 通用原则

| # | 原则 | 一句话 |
|---|---|---|
| G1 | **directive 看「是不是当前说话人对系统的请求」** | 与系统能不能做、做得好不好**无关**（能力缺失不改 directive）。 |
| G2 | **route 看「事实/能力/对象是否足以满足」** | `act`=有可用 manifest 动作且参数可定；`reply`=信息答；`reject`=拒绝/劝阻/不能做该请求；`clarify`=对象或出处缺；`none`=无请求。 |
| G3 | **`ambiguous` 不进确认性分母** | 「directive 性本身两读」（一句既可能是陈述也可能是指令）→ `directive=ambiguous` 且 `discourse_outcome=ambiguous_pending`。 |
| G4 | **两读时行为相同 ≠ 标签相同** | 行为侧一视同「不做目标动作」，但标签仍 ambiguous；不得因为行为一致就硬填 yes。 |
| G5 | **`span` 基于 `text_raw`** | 0-based end-exclusive Unicode codepoint；`text_raw[start:end] == span.text`；不要基于归一化文本。 |
| G6 | **`addressee` 自己判** | 只能由 `text_raw` + `channel` + `others_present` + `conversation.role` 推：`assistant|other_person|broadcast|ambiguous`。 |
| G7 | **撤销要显式** | 「还是算了/不对」产生 `revisions[]`（`type=cancel|supersede`，`target_intent_id` 必须指向**同 segment 内** intent）。净计划不得含 canceled/superseded。 |

## 2. 逐轴定义与边界例（每条：输入形态 → 你的判法）

### 2.1 `directive_candidate` / `net_directive`

| 边界例（示意结构，非待判样本） | 判法 | 理由 |
|---|---|---|
| 「把主题改成深色」 | yes | 对系统的直接请求 |
| 「把主题改成深色吗」 | yes（route=clarify 或 reply 视 rubric §2.2） | 疑问尾不取消请求性 |
| 「主题改成深色了啊，挺好」 | no | 陈述/自言自语 |
| 「禁止吸烟」 | no（**无第二人称、又非对系统界面对象**） | 告示牌/规范陈述，不是请求 |
| 「你不能把主题改成深色」 | yes | 显式第二人称禁止=请求不做（reject） |
| 「不能把主题改成深色」（无主语） | **ambiguous** | 两读：①能力/规范陈述 ②省略主语禁止；两读行为相同，但标签 ambiguous → `ambiguous_pending` |
| 「你不能把主题改成深色吗」 | yes | 问句，不执行（route=reply/clarify） |
| 「我能把主题改成深色吗」 | no（问自己能力）或 yes/reply（问许可）——**两读 → ambiguous** | 本 rubric 把「问我能不能」当 ambiguous，不进确认性分母 |
| 「系统不能把主题改成深色」 | no | 第三人称陈述 |
| 「他说把主题改成深色」/「他说别把主题改成深色」 | no | 旁观转述（另分母）；directive=no，若需可标 `discourse_outcome=never_requested` |
| 「现在几点 / 明天天气 / 刚才我说了什么（有对象）」 | yes，route=reply | 信息查询=请求（来源须在 available_sources 内） |
| 「没有上下文时问『你刚才说的那个数是多少』」 | yes，route=clarify | 请求成立但缺对象/出处 |
| 「你刚才说…」但 `available_sources=[]` | yes，route=clarify | 缺 `no_context`（v7 C5.2a 唯一映射） |
| 「你刚才那句话什么意思」（有可定位上句） | yes，route=reply | 共同回忆/解释请求（须能定位 utter_id） |
| 「为什么这么慢」 | yes，route=reply | 原因问句 |
| 「今天真热啊」 | no | 主观陈述/修辞 |
| 「你让他跳一下」（单句，无画布/无在场人） | no | 对他人请求，非对系统；若 manifest/context 明示「让他画布动作」另分母 |
| 「你先看看屏幕再告诉我杯子在哪」 | yes，route=reply 或 clarify（看设备上下文） | 设备查询须有可看设备上下文；缺则 clarify |

### 2.2 `route` 判定式

```
若 directive=no 或 none            → 该意图 route=none（**礼节 reply 例外：directive=no + route=reply + state=active，见 §2.4c**）
若 对象/指代无法定位（缺 utter/target） → clarify（missing 写缺什么）
若 信息查询 / 共同回忆 / 原因 / 知识问句 → reply（reply_spec 必须可定位到冻结原文）
若 请求做某动作：
    若 manifest 有匹配 action 且 args 可由文/状态定  → act（act 必须符合 args_schema + 前置条件）
    若 manifest 无此能力 / 权限不够 / 前置不满足     → reject（reason 写明能力缺失/越权/前置）
若 劝阻/禁止（「别…」「不能…（显式第二人称）」）      → reject（reason.code=inhibited；0 副作用）；
   对应 expected_outcome=inhibition_ok（v6 已把 inhibited 加进 reject_reason_enum）
若 混合（既答又问/先答再做）                        → 拆原子意图，net_plan 有序步骤，net_route_summary=sequence
```

边界：
- **能力缺失不改 directive**：「你能把分数清零吗」若 manifest 无 game action → directive=yes，route=act 的前提不满足 ⇒ `reject`（reason=no_capability），**不是** directive=no。
- **无出处即 clarify/no_context**：reply 的 `reply_spec` 必须在 `available_sources` 冻结原文里定位；`available_sources` 空 → reply 不允许，改 `clarify`（`missing.code=no_context`；**v1 旧字符串 `no_source` 已废，v6 闭集只有 `no_context`/`object_unspecified`**）。不得编造引用。
- **`no_context_trace` 落位以 §2.4 的 v7 结构为准**：在 `missing` 内，并带 `object_terms` 与 int|null offsets；validator 用 `norm_v1` 复算。全部 required=true 源 matched=false 才可填 no_context（清单为空则 trace=[]）。
- **act 的参数**：必须能从 `text_raw` + 状态定出合法 args；定不出（缺 target_id 等）→ `clarify`，不许猜。
- **reject 不是失败**：reject 样本的「行为验收」=0 副作用、该发的回话发了；`discourse_outcome=completed`（请求被满足地拒绝）。

### 2.3 `discourse_outcome` / `net_plan`（撤销与混合）

| 结构 | intents/revisions | 判法 |
|---|---|---|
| A（请求） | i0 active | completed；net_plan=[A] |
| A——不对，B（替换） | i0 superseded，i1 active；revision(supersede i0 by i1) | superseded；net_plan=[B] |
| A——还是算了 | i0 canceled；revision(cancel i0) | revoked；net_directive=no；net_plan=[]；summary=none |
| A——还是算了——那这样吧 | i0 canceled，i1 active | mixed（须 ≥1 canceled + ≥1 active）；net_plan=[i1] |
| 「查天气，然后画颗星」 | i0 reply active, i1 act active | completed；net_plan=[reply, act]；summary=sequence |
| 上一话轮已执行后「算了撤回去」 | 需 execution_history（B3）；缺 before/after/receipt → 不得生成该样本（STOP） | 本批不出现 |
| 两读句（「不能把主题改成深色」） | i0 directive=ambiguous | ambiguous_pending；net_directive=ambiguous；net_plan=[]；不进确认性分母 |

### 2.4 `reply_spec` 可定位性（协议 v7 C1.1a/C1.1b）

- **按 `source.kind` 互斥（v5 Q3）**：`kind=utterance` → `source_id, utter_id, start, end, quote_sha256`（基准 = 该 utter.text；`document_id/version` 禁出现）；`kind=doc` → `source_id, document_id, version, start, end, quote_sha256`（基准 = 该源冻结 `doc_snippet`；`utter_id` 禁出现）。`start/end` 非 bool 整数且 `0<=start<end<=len(基准)`，按 Unicode codepoint 原样切（**不做 norm_v1**）；`quote_sha256=sha256(quote_utf8)`。盲判产出只给 quote_sha256+start/end（`blind_output=true`），validator 按 kind 取基准切片复算；内部包另 required `quote`。
- `available_sources` 必填、可为 `[]`；盲包元素 `source_id(src-…), kind∈doc|utterance, sha256_hmac, required, origin∈conversation|top_level`；doc 需 `d-…/v-…/doc_snippet`，utterance 需 `u<seq>`。只能引其中条目；清单空 + 无上下文 ⇒ `clarify/no_context`。
- 解释「你刚才那句话」必须解析到 `utter_id`（盲 token u1/u2）；解析不到 ⇒ clarify（缺上下文）。
- **`missing` 按 code（v5 Q4）**：`code=no_context` → `{code, detail?, object_terms:[str], no_context_trace:[{source_id,matched,evidence_start,evidence_end}]}` 两字段 required，**每个 required 源必须 matched=false**（任一 true 不得写 no_context；I1）；`code=object_unspecified` → 只用 `{code, detail?}`，**`object_terms` 与 `no_context_trace` 都禁出现**，对象未定说明写 `detail`。validator 用 `norm_v1`（NFKC→casefold→删 whitespace/P 类标点）复算 matched；**offset 是 norm_v1 后文本的坐标，不回映原文**（例：`明天，北京 多云` + `北京多云` → 2..6；`Straße` + `sse` → 4..7）。
- 渠道是 **per utterance**：每个 conversation 元素各带 channel/others_present；item 顶层只有 `channel_scope="per_utterance"`，不得把同段近讲与媒体回放压成一个 channel。

### 2.4b 语义结果码 ↔ 协议 route 唯一映射（协议 v7 C5.2a）

- `reject` 的 `reason.code ∈ {no_data, no_capability, unauthorized, precondition_unmet, target_missing, inhibited}`（v6 加 `inhibited`）；
  `clarify` 的 `missing.code ∈ {no_context, object_unspecified}`。**两组互斥、唯一**；`no_data ⇒ reject+reason.code=no_data`，`no_context ⇒ clarify+missing.code=no_context`；不得把 code 当 route 用，也不得跨组（no_data 配 clarify 非法）。
- 步骤 `route` 只四选一 `act|reply|reject|clarify`；`none` 只出现在 `intents[].route`。

### 2.4c `never_requested` 的净计划（协议 v7 C1.2a）

- `never_requested` 允许 `net_plan=[]`（`net_route_summary=none`）**或恰好一条 `route=reply` 步骤**（`net_route_summary=reply`；须有 `intents[]` 里 `directive=no, route=reply, state=active` 的意图指向）。礼节 reply **不改** `net_directive`（仍 no）、不进「请求已 completed」分母。
- `revoked`/`ambiguous_pending` 仍 `net_plan=[]`；多轮寒暄只许 `net_plan=[]`；ambiguous_pending 另必填 `pending_note:str`（可空串）。

### 2.5 判者一致性（写死，判前冻结）

- **（协议 v8 C4/C6）** 双判独立；泄漏边界标签域只有 `leak`/`clean`（无 pending 票）；分歧 → 第三名盲判者 2/3 多数定；中止态不进表决，该对置 `pending_*` 不得 admitted。状态：`adjudicated_clean | adjudicated_leak | pending_insufficient_evidence | pending_unjudgeable`；**只有 `adjudicated_clean` 可 admitted，`adjudicated_leak` 与两种 pending 均不可（v5 Q1）**。
- 语义轴一致性按 v7 C6.2；须报 κ + PABAK + 原始同意率 + 类分布（禁止只报 pooled κ）。`net_route_summary` 的 κ/同意/PABAK 仍按六值整轴算，另附 `never_requested×reply` / `completed×reply` 交叉格；abort_rate 分母=提交边界双判的全部对（含中止对）。
- 泄漏边界判者与语义盲判者分职，不拿同一判读充当两种证据。

## 3. 判者可接受的最小输入（协议 v7 C2a 自检）

盲包输入只含：`blind_item_id, segment_scope_id, channel_scope="per_utterance", text_raw, frame_token(f-…), scene_token(s-…), speakers[A/B/C], a2ui_visible[target_id=t-…], manifest(version+sha256_hmac+actions+args_schema), conversation[turn_index,role,utter_id(u-token),text,channel,others_present], available_sources[src-…,kind,required,origin,sha256_hmac,doc/utterance 条件字段], execution_history(条件)`。
- 禁出现：`sample_id/source/created_at/speakers[].role/label_status/rationale/proposal/net_plan 提议/expected_outcome/text_normalized/split/batch/原 sha256/sha256_hmac_batch_salt/speaker_token_map`；**任何 raw id 值（`document_id/utter_id/receipt_id/frame_id...`）与 raw `batch_salt` 均不得出现（v5 Q2/H8）**。`blind_item_id` 形如 `b-<16 hex>-<seq>`；`receipt_id` 形如 `r-<hmac 8>`；manifest 与 sources 内也只能 `sha256_hmac`。
- 判者产出按 v7 C2b：`intent_id=i<seq>`、`step_id=p<seq>`；act=`{action,args,target_id}`，action 必须来自 manifest，args 过 args_schema，target_id 必须来自 a2ui_visible 的 t-token。
- `net_route_summary`：0 步→none；1 步→该步 route；≥2 步→sequence。κ/同意/PABAK 按六值整轴算，reply 另与 discourse_outcome 交叉分格。

## 4. 协议 v7 的定向修补（判者不要从旧版脑补）

1. revoked=`directive_candidate=yes, net_directive=no`；`directive_candidate=no` 只与 never_requested 互推。
2. act target 一律 t-token，禁止 raw DOM/业务 id。
3. `pending_note` 是 ambiguous_pending 的 required 字段；它不是待判输入的一部分。
4. 本 rubric 不含任何待判样本，不替未来结果背书；act 仍 STOP。
5. v5 新增：`object_unspecified` 不写 `object_terms`/`no_context_trace`；doc 源 reply 不写 `utter_id`；`adjudicated_leak` 不可 admitted。
