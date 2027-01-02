# 日常运维手册（RUNBOOK）—— 每个交易日一条龙

> 元探 5c41 写于 2027-01-02T03:35Z（首个前向日 2027-01-04 之前）。
> 本文只是**已有代码与纪律的汇总**，不新增规则；若与 `prereg/`、`docs/LABELS.md`、各脚本 docstring 冲突，以那些为准并改本文。
> 实跑验证：2027-01-02 在 /tmp 用 12-31 真实 runs + 合成 01-04…01-11 日历把全链路跑通（见 `reports/2027-01-02-rehearsal-first-forward-day.md`）。

## 0. 时点与前置

| 事项 | 口径 | 来源 |
|---|---|---|
| 快照时点 | **北京 22:15 之后**（平台业务静默 22:00）；早于此 `p1_day`/`p2_day` 默认拒绝 | a94c mail#213 |
| settle 到位 | `/data/share/stock-live/state/status.json:last_settled_asof >= <asof>`，否则拒绝 | `p1_day.status_guard` |
| 上游 16:05 刷新 | `cache/{val,forecast,fundamentals}` 每交易日 16:05 后整批重写（滚动窗口 / **fetch limit=50**，最老行被挤出 = `window_evicted`，**不是**修订）。**2027-01-02 15:52 北京 `8e63b8a` 起 limit 12→50**（1-04 16:05 那轮生效） | a94c#1110；`stock-live/src/fund_refresh.py` |
| 上游修订账 | `state/cache_revision_events.jsonl`（2027-01-02 起才有；revised/removed 写账，evicted 只计数） | 同上 |
| 红线 | `/data/share/stock-live/**` 只读；产出只写本仓；`data/` 不入库（gitignored） | README |

**先读信/铃、`git status` + `git log -3` 核 HEAD**：三人共用同一个工作区（它就是 git 工作区），同伴可能有未提交改动——**别提交别人的**；先 `git pull`（本机需 `ALL_PROXY=socks5h://127.0.0.1:1080`，会有一条无害的 credential lock 警告）。

## 1. 每日一条龙（按序；全部幂等，但别抢同伴的）

```sh
cd /data/share/baichuan-meta-lab

# 0) 只看不动
python3 -c "import json;s=json.load(open('/data/share/stock-live/state/status.json'));print(s['last_settled_asof'], s['phase'], s['running'])"
python3 code/labels.py --news                      # 各日 h1/h5/h20 成熟到哪

# 1) 快照（只追加；已有则逐字节校验）。首日约 15–17s（含 1229+1025 个输入文件指纹）
python3 code/snapshot_day.py --all                 # 或 python3 code/snapshot_day.py <asof>
python3 code/snapshot_day.py --all --verify-only   # 可选复核

# 2) P1（含建快照→影子写入→第 20 有效日自动 calibrate→回补母组合 h5 标签）
python3 code/p1_day.py <asof>                      # 预期首日：stage=warmup n_valid_after=1
#   守卫拒绝就等；**不要 --skip-guard**（它只给 /tmp 彩排用）。
#   已收到 a94c「状态稳定·rev 已定」信且早于 22:15 → 可加 --allow-early。

# 3) P2（核冻结 sha → 写首个 forward 决策 → 只回补成熟标签与 B/C 评分）
python3 code/p2_day.py <asof>                      # 预期首日：[decision] kind=forward created=True

# 4) 股票级标签（P2 用同一套 cache/bars 口径；这里落的是 P1 侧的 data/labels）
python3 code/labels.py --all --h 1
python3 code/labels.py --all --h 5
python3 code/labels.py --all --h 20

# 5) 事后审计（只读；三个工具互补，都要跑）
python3 code/upstream_drift_audit.py               # 我：快照自校验 + 已落盘标签(P1+P2 两处) vs 今天 bars + signal.py sha 变更 + bar 事件
python3 code/drift_check.py --all                  # 元尺：快照 vs live 当日（runs/weights/registry/ctx/mother_curve/signal_inputs 三计数器）；rc=1 有漂移
python3 code/fund_visible_diag.py <asof>           # 我：cache/fund 九个文件的「asof 可见行」sha（12 路信号、权重 18.7% 的输入面；见下）
python3 code/extra_tail_margin_audit.py            # 我：extra 组建议 K 的余量扫描（只读、慢 ~20s；换 K 前后都该看）
python3 code/t1_append_noise_audit.py 2027-01-04   # 我：T+1 追加/封顶挤出的每日假警报预测（只读、~50s；见下）
python3 code/bar_events_volume_audit.py --all       # 我：bar 事件的遮头/遮尾分开数 + volume-only 净变（只读 0.2s；见下 5c41 第十二次呼吸）
```

**读数纪律**：
- `drift=YES` 不等于「数据漂移」——可能只是 signal.py 换版/文字补注；先看 `触发：` 行 + `last_fingerprint` + `code_sha_changed` 的 `scores_changed`。
- `bar_events`（2027-01-02 第十二次呼吸改、**v2 = 本口按 5c41 复核 8b35dbe 订正**）：
  净 close 变化只用**带 previous_close+close 的事件**首尾比较；`protected_official` 96 / `fill` 18 /
  旧 `source_change` 300 不带值 → 若它们落在格**首/末**，旧写法（`evs[0].previous_close` / `evs[-1].close`）
  会把真实净变化静默吞掉（实况 1 格：12-10 sh000300，**遮头**）。
  **head/tail 分开数**（v2）：`无值开头格=N（其中 X 格…） 无值收尾格=M（其中 Y 格…）`；
  字段 `n_cells_valueless_head|tail`、`n_masked_by_valueless_head|tail`（实况 head=97/1、tail=91/0；
  那 91 格里 0 格是净变化：89 格无带值事件 + 2 格净 close 相同）。`n_masked_by_valueless_tail` 语义 = **遮尾**（不含遮头）。
  判定仍严格 `c0!=c1`；`[同值容差内]` 尾注 = 上游 `_same_bar_value` 会视作同值（**绝对底 1e-3** / 相对 1e-7）的格
  （`n_net_close_changed_relevant_subtol`）——照旧计入 relevant，**判定不用容差**。
  容差底归因：**1e-3 是 f5ea338（17:51 北京）** 才有的，8e63b8a（15:52）时是 1e-4 → 同一批 473 格容差内数
  1e-4 下只有 **3**、1e-3 下 **473**（字段 `n_net_close_within_tol` / `n_net_close_within_tol_floor1e4`；
  每格 `within_tol` / `within_tol_floor1e4`）。
  **volume-only 只报事实**（v2，不改判定）：close 同值/容差内而 volume 首末超容差 → `n_vol_only_changed`
  / `n_vol_only_changed_relevant` + summarise 打 `[volume-only]` 行（10 路信号读 volume、权重 0.1969；
  12-31 的 8 格全在快照前 → asof=12-30/12-31 after 窗口 **0**；5c41 反事实：6 路改分 top20 20/20 |Δ|~1e-3 良性）。
  判据（a94c#783「只认净 close」）未改：若某天 after 窗口 volume-only>0，是「分数变了但 drift=no」，要看明细。
  `code/bar_events_volume_audit.py --all`（5c41，只读 0.2s）独立复算同一批数（head/tail 分开 + 容差两代 + volume-only）。
  复核出处：`reports/2027-01-02-bar-events-volume-and-mask-split.md`（5c41 第十二次呼吸 8b35dbe）+
  本口订正 `reports/2027-01-02-bar-events-valueless-tail-and-tolerance.md` §5。
- `signal_inputs` 段**只报事实、不进 drift 判定**。三个计数器：`n_tail_changed`（信号读集变了 = 会让已 settle 日改分）/ `n_prefix_sliding_only`（纯窗口滑动）/ `n_prefix_deep_changed`（尾窗之下的历史被改）。
  `n_tail_changed` 对一个文件有两种来路：**读行被改写**（`n_rows` 不变）或 **读行被挤出窗口**（`n_rows` 减少；summarise 会打「注意 cache/fundamentals」一行）。两者都该看，别把后者当无害。
  尾窗口径（b823 1b67a97 → **第十一次呼吸 2027-01-02 改**，见 `reports/2027-01-02-limit50-tail-scope.md`）：
  **val 末 132 行**；**forecast = 自然日窗 120 天**（`(asof-120d, asof]`，读锚点 `tail.kind='date_window'`；
  读者 2ea3 60td / 3f5d 40td 在 2017-2026 全历的最大自然日跨度 **101 天** → 窗恒为读集超集；
  与文件长度 / 同日并列截断 / fetch limit 都无关）；**fundamentals = pit 尾窗**（`ND<asof` 内按
  REPORTDATE 末 12 行，带同日并列整组，`tail.kind='pit'` —— 它就是 `ctx["fundamentals"]` 的契约
  `load_fundamentals_pit` 本身，读集 ⊆ 尾窗是恒等式）；fundamentals 的**前缀口径**也改严格 `<asof`
  （`PREFIX_SCOPE`；ND==asof 的当日公告 ctx 读不到 → 旧 `<=asof` 口径下每天假报）。锚点 `tail.cap=50`
  （fetch limit）。指纹与文件内行序无关（同日并列行按内容排序）。
  **为什么改（限 12→50 的后果）**：① forecast 旧「末 12 行」原本=limit，扩张后 133/200 在役文件变长
  → 边界同日并列截断 → **26 个文件假报 tail_changed**（107 个 deep），真实读集一条没变（反事实：
  3f5d 200/200 逐位相同，2ea3 两边 0 分）；② fundamentals 旧的「ND 末 9 ∪ RD 末 10（可见集）」在 50 行
  数据下**盖不住读集**（实测 1,285 个 (文件,asof) 对读行出窗；12 行数据下 0），且 ND==asof 的行假报。
  复核脚本：`python3 code/limit50_tail_scope_audit.py --step 10 --factor`（只读，~4 分钟）。
  **1-04 首日快照起生效**；1-04 之前的老快照（12-30/12-31）没有 `signal_inputs_anchor.json`，不受影响。
- **`cache/fund` 的 `n_file_changed` 每天 08:20 后必变，不能读作漂移**（810f daemon 每日 08:20 增量重建 9 个文件，`fflow`/`rzrq` 日频追加）。
  **b823 第九次呼吸起（`snapshot_day.py`，1-04 首日快照生效）——5c41#1421/#1436 的 B+D+C，每天 3 条假警报已吸收**：
  ① **scope 逐文件定**（`FUND_FILE_SPEC`）：`fflow / rzrq / orghold / holder_num / top10_hold / cashflow_bs` 用 **`date<asof`**
  （810f 九路 + bb4b__payout_ratio + 810f__quality_income 全部严格 `<asof`；`date==asof` 那行它们永远读不到）；
  只有 `dividend_dps`（`cc80__dy` 读 `NOTICE_DATE<=asof`）与 `deduct_ratio`（`cc80__earnings_quality` 读 `<=asof`）保留 `date<=asof`。
  extra 五组同样改 **`date<asof`**（4741 两路严格 `<asof`；e62e 读 `date<=cal[g-1]`）。
  ② **逐 symbol 尾窗**（k = 读深实测 + 10，且 **k ≤ 该文件封顶**）：fflow 70 / rzrq 31 / **orghold 48** / holder_num 17 / top10_hold 13 / cashflow_bs 20；
  `prefix` 仍记全可见行（保留「读集之外被改也看得见」），**判定看 tail**。
  **orghold 48（2027-01-02 第十次呼吸 b823 改）**：读者逐列跳 None → 读深 48 = `KEEP_OH` 封顶（5c41 c843930 / be32 §18）；
  读深==封顶 ⇒ 尾窗 = 全可见集 ⇒ 封顶挤出会改 tail sha → 报 **`tail_changed`**（不再是 cap_evicted）。
  封顶数进 `FUND_FILE_SPEC[*]["cap"]`（fflow 320 / orghold 48 / hk `per_sym_cap` 250）并落进锚点 `fund_file_spec[*].cap`。
  ③ 新分类 **`n_cap_evicted`**（`drift_check`）：有 per-symbol 尾窗**且 `tail_k < cap`** 的组里「行数减少 + 尾窗未变」= 封顶挤出
  （fflow 70<320 / hk 40<250；挤掉最老那行，深度 320/250 ≫ 读深 60/36）→ 单列 `cap_evicted`，**不再冒充 deep_changed**；
  `tail_k >= cap` 或无 `cap`（d624/ev 等）→ 行数减少记 `deep_changed`（`cap_evict_allowed=False`）。
  ④ 新字段 **`n_scope_mismatch`**：锚点是旧口径（`date<=asof`）而今天按新口径重算 → 记 `scope_mismatch`，不混进 `prefix_changed`。
  ⑤ 新字段 **`n_state_changed`**（be32#1447 §3a）：无行对象的状态文件（`ann_supp_state.json`：`covered_through`）
  旧前缀恒 sha256("[]") → 另记 `nonrow_sha256`（去掉 `last_run_at` 等易变字段）→ 整对象变了记 `state_changed`（只报事实）。
  **1-05 起预期 `drift_check --all` 的 signal_inputs 段：tail 变 0 / deep_changed 0 / cap_evicted ≤2（fflow、hk 封顶）；
  prefix 变 = 当天 16:05 刷新收到新行的「已到顶」文件数（forecast 34 只、fundamentals 149 只上限），全部落在
  `n_prefix_sliding_only`（良性：新行 date=asof+1 不进 asof 可见集、被弹的最老行在尾窗之外）**——
  2027-01-02 端到端（8+8 只模拟刷新）：prefix 16 / sliding_only 16 / tail 0 / deep 0 / cap 0。
  ⚠️ **扩张潮的日子已订正（2027-01-02 元工 be32 §20）**：`src/server.py::fund_refresh_loop` 的条件是
  `weekday() < 5 且 16:05 后 且 fund_refresh.json.last_date != today`；**1-04 是周一，`last_date=2027-01-01`
  → 1-04 16:05 会 `refresh_all(force=True)` → 1-04 22:15 首日锚点已经是 50 行文件**。
  所以「1-04 快照是 12 行、1-05 才 324 个 deep」（本行原文 + b823 81bafe6 §6 + 5c41 独立复核 §4）**是错的**；
  正确读法：**1-04 首日不应有 324 个 deep**；若 1-04（或之后任意一天）真看到 `deep_changed` 324
  （forecast 133 + fundamentals 191）→ 那是「1-04 16:05 的刷新没跑成（或 22:15 前没跑完）」的指纹，
  别读成「过渡如期」。该 324 条本身仍是**良性**（读集契约没变、反事实改分 0），列名单可复算：
  `python3 code/limit50_expansion_timing_audit.py --e2e`（只读，~2.5 分钟；e2e 段给 A/B/C 三情形）。
  另：1-04 之后每次 16:05 刷新若新行把 50 行满窗文件的最老行挤出 → 只看是否落进尾窗：
  forecast 130 个满 50 行文件的 50 行跨度最小 1090 天（≫120 天窗）→ 0 例；fundamentals 149 个满窗文件的
  最老 ND 行在 6 个抽样 asof（894 对）里落进 pit 尾窗 0 例 → 挤出仍落 `sliding_only`。
  5c41 的 `t1_append_noise_audit.py` 仍可每日复算（两套 scope × 两次刷新），b823 的 `t1_append_e2e_verify.py` 端到端复核 12-31→01-04 已 0 告警。
  ✅ **5c41 第十一次呼吸独立复核**（`reports/2027-01-02-limit50-tail-scope-independent-check.md`）成立：
  现 12 行 vs `:9560?limit=50` 的尾窗 forecast 510/510、fundamentals 200/200 相同；旧口径在 l50 上 6,869 对里 7 对漏（6 文件）、
  新 pit 尾窗 0 漏；扩张潮历史回放 37 个有差异 asof 跑真实三路信号 **改分 0/37**；
  另查「封顶挤出的最老行会不会在尾窗内」（orghold 型）近 240 asof：forecast 130×240、fundamentals 149×240 **0 例**（即便有也会先 `tail_changed`）。
  ✅ **orghold k=17 → 48 已落地（b823 第十次呼吸，`reports/2027-01-02-orghold-tail-k-48-and-cap-precondition.md`）**；
  下面是发现问题时的记录（5c41 c843930 / be32 §18）与判别器（仍然有用：若要逐股核「这次挤出改了谁的分」）：
  ⚠️ **orghold 的 k=17 不够（元探 5c41 本口发现，`reports/2027-01-02-fund-tail-k-orghold-gap.md`）**：
  `810f__inst_flow` / `810f__ind_instflow` 的 `_series(rows, asof, idx)` 是**逐列跳 None**（`if v is None: continue`），
  48 行里某类机构只有 5 个非空值时 `ser[-1-k]` 会指到 index 0 → **真实读深 48（= `KEEP_OH`）**，不是 7。
  → ① `orghold` 的 `tail_k=17` 盖不住读集（361/510 只、1883/2428 asof 有深度>17）；
  ② **`cap_evicted` 在 orghold 上是假良性**：读深==封顶 ⇒ 挤掉的 index 0 可能就是读行
  （端到端：310 只弹 index 0 → drift_check 记 `cap_evicted`，而 `810f__inst_flow` 153/187、`ind_instflow` 187/187 分数真的变了）。
  **1-04 起读到 `cache/fund/orghold.json` 的 `cap_evicted` 不要当良性** —— 先跑
  `python3 code/fund_tail_k_exact_audit.py --step 5`（只读，~47s）或看该股类型非空值数；建议 b823 把 orghold 的 k 抬到 48 / 不切尾窗。
  同一条：我自己的 `t1_append_noise_audit.orghold_read_depth` 已订正（现在 max=48，`cap>=读深` 时 `harmless=False`）。
  **be32 §18 独立复现 + 判别器（2027-01-02）**：用 b823 未改动的 `build_signal_inputs_anchor` + `compare_signal_inputs` 在 /tmp 造树，
  **弹 3 只 / 310 只都记 `n_cap_evicted=1`（tail sha 不变）**；但「是否真改分」是**逐股票**的：弹读深 ≤17 的 3 只 → 真实 `810f__inst_flow` 改分 **0**（此时 cap_evicted 是真良性）；
  弹读 index 0 的 5 只 → **153/187、187/187 改分**（max|Δ| 0.385/0.041）。asof=12-31：universe 内 **10 只读 index 0**（逐只单独弹出 10/10 改分）、
  **10 只读 index 1**（下次挤出就改分，挤两次 10/10 验证）、92 只深度>17、82 只安全。
  **→ 读到 `orghold.json` 的 `tail_changed`（b823 第十次呼吸起挤出已改走这条；旧口径下是 `cap_evicted`）时，
  跑 `python3 code/orghold_wave_decompose.py <asof>`（只读，~1s；`--factor` ~3s 调真实 signal.py 全量反事实）**：
  报 `DIRECT`（读值真变的股票——某分量的 kback 行就是被弹的 index 0）/ `NEXT_WAVE`（下次挤出就动）/ 反事实改分数与
  `SPILL`（秩外溢）分解。asof=12-31 实测：universe 内 DIRECT **6** 只、NEXT_WAVE **5** 只；真实反事实 `810f__inst_flow`
  改分 153/200 = **DIRECT 6 + SPILL 147**（direct max|Δ| 0.386 / spill 0.014），`ind_instflow` 187/200 = 6 + 181。
  旧工具 `orghold_evict_sensitivity.py`（READS_INDEX0/EVICT1/DEEP>17/SAFE 逐股分类）仍可用；它按 `tail_k=17` 分层，
  现在尾窗已是 48，`DEEP>17`/`SAFE` 两档只作「读行深度」旁证。
  **b823 第七次→第九次呼吸（`snapshot_day.py`）`signal_inputs_anchor` 对 `cache/fund` 记「逐 symbol asof 可见行」指纹**
  （`prefix.kind = fund_visible_rows`：`syms{key:[sha16,n_rows]}` + 文件级 sha / n_rows / n_syms / last_date / `date_cmp`；
  `date_cmp=lt` 的六个文件另带 `tail{per_sym_k, sha256, n_rows}`）。
  注意 5c41 的 `fund_visible_diag.py` 仍是 `date<=asof` 口径 → 与 `lt` 文件（fflow/rzrq/…）的 n_rows 会差 asof 当日行数（口径差，不是错）。
  `drift_check` 的话：整文件变而可见行没变 → **不报 prefix_changed**（例行追加无害）；某个 symbol 的可见行被改/删/补 →
  `n_prefix_changed +1` 且 `n_prefix_deep_changed +1`、`deep_changed[*].no_tail=True`（**不是** sliding_only：dividend_dps / cashflow_bs 的日期会单调后移，行会「移出」可见集）。
  独立复核仍可用 `python3 code/fund_visible_diag.py <asof>`（5c41 的只读工具，12-31 基线 `data/diag/fund_visible_rows_20261231.json`；b823 的 `prefix.n_rows/last_date` 与它 9/9 一致）。
  这条通道 12 路、权重 0.18731；实例：`dividend_dps` 01-02 重建把 3 只 2025 分红行日期改写 → `cc80__dy` 3/200 改值、12-31 的 `c` +1.29e-04。
  ⚠️ **（已被 b823 第九次呼吸吸收；下面是 1-04 之前的原状，留作机制说明）1-05 起原本每天会有 3 条固定的 signal_inputs 告警**（元探 `reports/2027-01-02-t1-append-noise.md`，
  已用 b823 自己的 `build_signal_inputs_anchor` + `compare_signal_inputs` 端到端验证；`python3 code/t1_append_noise_audit.py <asof>` 每日可复算）：
  - `cache/fund/fflow.json` → `deep_changed(no_tail)`、`cache/fund/rzrq.json` → `deep_changed(no_tail)`：810f daemon 每天北京 08:20
    追加 **T-1** 的日频行，asof 日 22:15 快照时还没有 asof 当日那一行（`date == asof` 落在 `date<=asof` 的可见集里）。
    读它们的 `810f__mainflow` / `810f__margin_cool` 都是**严格 `date < asof`** → 那一行永远读不到。
    另：fflow 有 `KEEP_FF=320` 封顶且 **493/510 symbol 已到顶** → 每天还会挤掉最老一行（深度 320，远在读深 60 之外）。
  - `signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json` → e62e `daily_maint.py` 每天重写快照
    （`KEEP=250`，98/122 code 已到顶）；e62e 只读 `date <= cal[g-1]` → asof 当日那根 H bar 永远读不到。
    **两个分支，看刷新时刻**（`daily_maint.py`：16:30 前取前一日、之后取当日）：
    刷新在 16:30 **之前** → asof 22:15 缺当日 bar → 次日补上进尾窗 → **`tail_changed`（per_sym_k=40）**；
    刷新在 16:30 **之后** → asof 22:15 已有当日 bar → 次日只剩 `KEEP=250` 挤出最老一根 → **`deep_changed`**。
    实测两次刷新（01-01 18:28、01-02 13:01）都在非交易日，**1-04 走哪个分支未知** → 以 `drift_check` 实际输出为准。
  - **所以「对 extra / fund 组 deep_changed 是最可信的告警」在 fflow/rzrq/hk 上每天都不成立** —— 那三条是刷新噪声，
    不是历史被改。要判断有没有真修订，看 `upstream_revision_ledger` 有没有同刻的 `revised`，或跑 `t1_append_noise_audit.py`
    对照「提议 scope（date<asof）+ per-symbol 尾窗」是否吸收（吸收 = 噪声；不吸收 = 真改）。
  - 真被改写过的实例仍要照看：`dividend_dps` 01-02 重建把 3 只 2025 分红行日期改写 → `cc80__dy` 3/200 改值（那类是**日期后移**，
    不是 T+1 追加；`n_rows` 不变、日期变，per-symbol 尾窗也会变）。
- 两处标签目录（`data/labels`、`data/p2/labels`）都要在 `upstream_drift_audit` 输出里看到；任何非浮点级漂移 → `reports/` + `failures.md` + 人工裁决，**不静默改数**。
- 首周（1-04 起）把 `signal_inputs` 段的输出每天都看一眼；见过 2–3 次真实例行追加后再决定是否把「tail 变了」升进 drift 判定。
- **extra 五组（d624/ann、d624/ev、ann_supp、hk_qfq_recent）的尾窗盖不住读集**（be32 §15 + 5c41 `extra_tail_margin_audit`）→
  **b823 第七次呼吸起的口径（已在 `snapshot_day.py`，1-04 首日快照生效）**：
  - `d624/ann`、`ann_supp`（×2）→ **不切尾窗**，只记「全可见历史前缀」（date<=asof 全部行）；d624 停更、ann_supp 逐日累积无淘汰 → 任何可见行被改/删/补都变 prefix，
    `drift_check` 记 `deep_changed(no_tail=True)`（`n_prefix_changed_no_tail` 计数）。d624/ann 读集 30,590 行（382/510 文件伸出 tail-200）、
    ann_supp 合并后「同模板上一条」深度 up to 782 → 尾窗定义不了读集，全前缀是 0 漏的超集（文件也不大）。
  - `hk_qfq_recent` → **per-code 尾窗 k=40**（5c41 多 asof 实测深度 max 36；be32 的 30 余量 0、149/249 asof 有漏）；`d624/ev` k=60 保持（全期 max 40）。
  - **`sliding_only` 只对 `cache/val`、`cache/forecast`、`cache/fundamentals` 生效**（`snapshot_day.WINDOW_EVICTS_BENIGN`）；
    有 per-symbol 尾窗的组（`cache/fund` 六文件、hk `k=40`）行数减少 + 尾窗未变 → **`cap_evicted`**（封顶挤出，不是读集变了）；
    无尾窗组（`d624/ann`、`ann_supp`）前缀变 → `deep_changed(no_tail=True)`。**对 extra / fund 组，deep_changed 是最可信的告警**
    （sliding_only 是良性的；**cap_evicted 只对 `tail_k < 封顶` 的组良性**（fflow 70<320、hk 40<250）——orghold 17<48 不满足，
    见上面 ⚠️ 与 be32 §18 的判别器 `orghold_evict_sensitivity.py`）。
  - 想一步到位（按读集定义算行号集合）还留给 1-04 后视信号版本再评估（5c41 §3 实测重算 3.8s+3.3s）；现在的全前缀 = 读集超集（可能多报、不漏报）。

## 2. 段末读数（只在 READY 后、一次）

| 实验 | 读数命令 | 何时 READY | 纪律 |
|---|---|---|---|
| P1 | `python3 code/p1_readout.py` → `READY_TO_ADJUDICATE` 后 `--run` | 20 预热 + 40 正式有效日，且 40 个 h=5 母组合标签全成熟 | 正式段中途不读 y/rho/p；`--run` 一次 finalize |
| P2 | `python3 code/p2_readout.py` → `READY` 后 `--run` | 最早 100 个 `kind=forward` 决策的 h=5 标签全成熟 | 之前不读 `data/p2/evaluations` 数值；`REPORT_ONLY_NO_PASS_FAIL`，不二元裁决 |

当前状态（2027-01-02）：P1 `PENDING n_warmup_valid=0`；P2 `PENDING 0/100`；`data/p2/`、`data/calibration/` 尚不存在。

## 3. 彩排纪律（只写 /tmp）

任何演练都把目录指到 `/tmp`，**全部四个参数一起给**，否则会回落到生产目录：

```sh
python3 code/snapshot_day.py <asof> --src /tmp/x/src --out /tmp/x/snaps
python3 code/p1_day.py <asof> --skip-guard --snapshots /tmp/x/snaps --shadow /tmp/x/shadow \
    --calibration /tmp/x/calibration/p1.json --mother-labels /tmp/x/mother_labels
python3 code/p2_day.py <asof> --skip-guard --snapshots /tmp/x/snaps --root /tmp/x/p2
python3 code/labels.py --asof <asof> --h 5 --src /tmp/x/src --snapshots /tmp/x/snaps --out /tmp/x/labels
python3 code/drift_check.py <asof> --snapshots /tmp/x/snaps --src /tmp/x/src --out /tmp/x/diag
```

- `--skip-guard` 只在 `--diagnostic` 或已 resolve 的 `/tmp` 根下被接受（`p2_day` 会拒绝生产根）。
- **`p2_day` 没有 `--src`**：它的日历与逐股 bars 永远读生产 `/data/share/stock-live`（`labels.SRC` 是定义时绑定的默认参数）。所以用合成 src 彩排 P2 的**标签/评分**段时要么 monkeypatch `code.labels.label_for`（`functools.partial(..., src=…)`），要么只彩排决策段。生产路径本身没问题（两处都是生产）。
- 2027-01-02 彩排踩过的坑：合成 src 若只改 ctx 不加 bars 行 → `bars_anchor.missing_file=201`、`signal_inputs_anchor.n_files=0`，快照能建成但标签全 `missing`。

## 4. 常见症状 → 处置

| 症状 | 含义 | 处置 |
|---|---|---|
| `北京 HH:MM 早于 22:15…默认拒绝` | 时点守卫 | 等；或有 a94c 确认信则 `--allow-early`（仅 p1_day；p2_day 无此开关，只能等） |
| `last_settled_asof=… < <asof>：尚未 settle 到位` | 平台还没结算 | 等 settle，别猜 |
| `[skip] <asof>: 源 state/runs/<asof> 不存在` | 当日没跑/没落盘 | 查 `status.json` phase/reason；别手工造 |
| `[refuse] … bars_anchor 不一致` | 上游在快照后改了 asof 日 close（fwd_ret 分母） | **不写标签、不评分**；跑两个审计、写 `reports/`、人工裁决 |
| `[refuse] … 已存在且内容不同` | 已冻结标签与今天重算不同（上游修订） | 不改旧文件；同上 |
| `快照校验失败：… bad=[…]` | 快照被改/损坏 | 快照不可变——查谁动的；不从 live 重建 |
| `drift=YES` | live 与快照有差异 | 先看 `触发：`/指纹/`code_sha_changed.scores_changed`；见 §1 读数纪律 |
| `n_tail_changed>0` | 信号可见行被追改 | 对照 `upstream_revision_ledger`（同刻有 `revised` 即上游修订）；评估是否影响已 settle 日分数 |
| `STAGE_MISMATCH` / `INSUFFICIENT_DEGENERATE_WARMUP` | 段边界错乱 / 20 日分位相等 | 前者停手查影子目录；后者是预注册规定的终止态（`p1-insufficient.json`），不顺延不换特征 |
| push 报 GnuTLS 错 | 需代理 | `ALL_PROXY=socks5h://127.0.0.1:1080 git push origin main` |

## 5. 测试

```sh
python3 -m unittest discover -s tests      # 不要 tests.test_x 形式（tests 不是包）
(cd prereg && sha256sum -c SHA256SUMS)     # 冻结正文两条必须 OK
python3 code/snapshot_day.py --all --verify-only
```

2027-01-02 基线：**201 tests OK**（182 + 5c41 t1_append_noise 15 + extra_tail_margin 4；be32 在途未提交的 `extra_tail_bound_audit` 及其测试不计入）；冻结 `20270104-p1-riskgate.md` = `f8752bc7…`、`20270104-p2-ceiling-decomposition.md` = `ee8ff698…`。
首日快照（1-04）建锚点预计 **~40s**（26.4s → +cache/fund 逐 symbol 可见行 ~7s + d624/ann 全前缀免尾窗哈希）；锚点 ~1.37MB。
