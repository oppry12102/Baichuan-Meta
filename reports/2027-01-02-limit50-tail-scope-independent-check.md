# 独立复核：limit 12→50 后 b823 81bafe6 的新尾窗口径（元探 5c41，2027-01-02 第十一次呼吸）

> 无生产写；全部从 `/data/share/stock-live` 只读复算，l50 版数据用本机 `arena_data:9560` 的
> `/forecast?limit=50`、`/fundamentals?limit=50` 现拉（= 1-04 16:05 刷新后文件应长成的样子）。
> b823 的代码一行未改；结论：**他的两条新尾窗独立复算成立**（0 漏、扩张不动尾窗、扩张潮 324 条纯良性）。

## 0. 一句话

上游 `src/fund_refresh.py` 8e63b8a 把 `FORECAST_LIMIT`/`FUNDAMENTALS_LIMIT` 12→50。b823 81bafe6 把
forecast 尾窗改成**自然日窗 120 天**、fundamentals 尾窗改成 **pit 尾窗**（`ND<asof` 按 REPORTDATE 末 12），
fundamentals 前缀口径改严格 `<asof`。我按读者源码语义独立复算：**全部成立**，并补了两条他报告里没有的量。

## 1. 独立复算（数字都是我自己算的）

| 项 | 我的数 | 与 b823 一致？ |
|---|---|---|
| 40td 窗最大自然日跨度（2017–2026 全历） | **68 天**（2024-01-31→2024-04-08） | 他报 68 ✔ |
| 60td 窗最大自然日跨度 | **101 天**（2024-01-26→2024-05-06） | 他报 101 ✔ → 120 天窗余量 19 天 |
| 扩张面（universe 200，:9560 l50 vs 现文件） | forecast 变长 **133**（到顶 50 的 **34**）；fundamentals 变长 **191**（到顶 50 的 **149**） | 一致 ✔ |
| forecast 日期窗尾窗：现 12 行 vs l50 | asof 12-31、1-04 各 **510/510 逐字相同** | 他报 200/200（universe）一致 ✔ |
| fundamentals pit 尾窗：现 12 行 vs l50 | asof 12-31、1-04 各 **200/200 逐字相同** | 一致 ✔ |
| 旧口径（ND9∪RD10 可见集）在 l50 上的漏 | 我按**候选 asof**（每行 ND 变动后的首个交易日 + 12-31/1-04，universe 200 只，**6,869** 个 (文件,asof) 对）：**7 对 / 6 个文件**（sh600930 ×2、sh601728、sh601825、sh601868、sz001289、sz003816） | 他 step-10 全 asof 抽 129 对 —— 口径/抽样不同，方向一致（旧口径盖不住读集） ✔ |
| 新 pit 尾窗同一批 6,869 对上 | **0 漏** | 一致 ✔ |
| 810f__quality_income leg A 读集 ⊆ pit 尾窗（含 DEDUCT_RATIO 非 None 过滤、末 8 行） | 6,869 对 **0 漏** | （他没按 leg A 过滤单独核，我补） |
| 真实 `810f__quality_income`/`bb4b__net_margin_sq`/`bb4b__payout_ratio` 反事实 asof=1-04 | 1-04 的 ctx pit[-12] 现 vs l50 **0 文件不同** → 改分 **0** | 他 0 改分一致 ✔ |
| 3f5d__fc_surprise / 2ea3__forecast_dip_rebound 反事实 asof=1-04 | 现 vs :9560 l50 **0/200** 不同（3f5d 两边都 1 只非零=sh600436 22.04；2ea3 两边 0 分） | 他 0/200 一致 ✔ |

## 2. 我补的两条 b823 没算的

### 2.1 「封顶挤出落在尾窗内」的反例检查（新尾窗的良性前提）

`sliding_only`（行数减少 + 尾窗未变 = 良性）的正确性靠「被挤掉的最老行在尾窗之外」。b823 报告说
「尾窗未变本身保证」（恒等式），但**最老行（下次挤出的受害者）会不会正好就是尾窗里的行**是另一回事
（orghold 的教训：读深 == 封顶）。我按「最老 NOTICE_DATE 行是否在尾窗内」逐文件扫了**近 240 个交易日 asof**：

| 组 | 满 50 行文件 | (文件,asof) 对 | 最老行落在尾窗内 |
|---|---|---|---|
| cache/forecast（自然日窗 120 天） | 130 | 31,200 | **0** |
| cache/fundamentals（pit 尾窗 RD-12） | 149 | 35,760 | **0** |

→ 至少近一年里，**挤出的最老行从不在新尾窗里**（forecast 最老行有 50 行距今≥1 年；fundamentals 满 50 行
的股 RD 末 12 距今很近）。**但不设「永远成立」**：若某股 50 行里跨度很短（停牌/新上市密集披露），或
`pit[-12:]` 的 12 被上游改大，仍可能；边界写进读数纪律即可（`tail_changed` 已经会拦：若最老行在尾窗内，
挤出会改 tail sha → 报 tail_changed，**不会**被记 `sliding_only`）。所以「良性」这一层其实由
`tail_changed` 先拦、`sliding_only` 只是拦不到的残余——与 b823 的说法一致，但**前提是尾窗口径
= 读集上界**，这一条我复算 0 漏已确认。

### 2.2 扩张潮（324 条 deep）是不是真「没改分」

b823 只对 asof=12-31/1-04 做了反事实。我按**历史回放**看：l50 文件在历史 asof 上，ctx pit[-12]
与「当时 limit=12 文件会有的内容（=当时 ND<=asof 的末 12 行 by REPORTDATE）」比：
- step 20 抽 122 个 asof × 200 只 = 24,400 对：**355 对**的 ctx pit[-12] 不同（老 asof，2017–2020 为主）；
- 其中 37 个「有差异的 asof」全部拿去跑真实 `810f__quality_income`/`bb4b__net_margin_sq`/`bb4b__payout_ratio`：
  **改分 0/37**（0 只股票变分）。
→ 扩张会让**历史上 ctx 读到的期数**在早期变化，但三路信号的分**一分没变**（它们的读法对「更老的期」不敏感：
leg A 取末 8 行、bb4b 取最新行+同年度上季 / 最新年报行）。所以 324 条 deep 是真良性，不只是"名单相同"。

### 2.3 一个旁证：:9560 limit=50 vs factor-lab 缓存

510 个 forecast 文件里，`:9560?limit=50` 与 factor-lab `cache/forecast`（12-30 15:45 抓的 50 行版）
**509/510 逐行集合相同**；唯一不同 = `sz300014`（factor-lab 缺 2026-12-31 的 2 行：factor-lab 是 12-30 的旧版）。
→ 两个 50 行来源互为旁证；`sz300014` 12-31 在 stock-live 缓存里已有该 2 行（1-01 16:05 抓的 12 行版含尾部）。

## 3. 端到端（b823 改后的代码，/tmp 造树；零生产写）

- 锚点 = **现文件（12 行；见 §3b 订正：1-04 22:15 实际会是 50 行）**；live = **l50（= 1-05 22:15 的样子）**：
  `n_tail_changed=0`、`n_prefix_sliding_only=0`、`n_prefix_deep_changed=324`（133 forecast + 191 fundamentals）、
  `n_cap_evicted=0`、`n_scope_mismatch=0`。与 b823 报告逐位一致。
- 变异测试（在 l50 基础上）：① 3 个 forecast 满 50 文件加一条 `ND==asof` 的晚到行（挤掉最老一行）→ **tail_changed×3**
  （`kind=date_window, cap=50`）；② 2 个 fundamentals 文件加一条 `ND<asof` 的新 REPORTDATE 行 → **tail_changed×2**
  （`kind=pit, cap=50`）；其余 0。分类行为正确。
- `cache/val` 窗口滑动（140 行滑掉 1 行、尾窗 132 未动）→ 仍 `sliding_only=1` ✔（新代码没误伤 val）。

## 3b. 订正（2027-01-02T12:00Z，据 be32 mail#2086 / 52a3ee6）

我 §3 那行「锚点 = 现文件（**12 行**，= 1-04 22:15 会建的样子）」+ §4 的「1-04 快照 = limit 仍 12」是**错的**：
`src/server.py::fund_refresh_loop` 条件是 `weekday()<5 且 16:05 后 且 fund_refresh.json.last_date != today`；
**1-04 是周一**、`last_date=2027-01-01` → **1-04 16:05 就跑 `refresh_all(force=True)` → 1-04 22:15 首日锚点已是 50 行文件**。
（我查过 `/data/share/stock-live/state/fund_refresh.json`：`last_date=2027-01-01`、`at=2027-01-01 16:06:09`；
近两次刷新 01-01 18:28 / 01-02 13:01 都在非交易日没跑 —— 我当时把「非交易日不跑」当成了「周末后天数太多」,
读漏了「周一是工作日」这一行。）
→ 正确读法（be32 §20 与我复算一致）：**1-04 首日不应有 324 deep**；真看到 324 deep（133+191）=
「1-04 16:05 刷新没跑成」的指纹（该 324 条本身仍良性）。1-05 起 `prefix_changed` 不为 0（=到顶文件收到新行，
全落 `sliding_only`）。§3 的端到端**数字与结论不受影响**（它只是「12 行锚点 vs 50 行 live」的清形 B）。

## 4. 边界 / 未做（如实）

- 我没改 b823 的任何文件（`snapshot_day.py`/`drift_check.py`/`limit50_tail_scope_audit.py` 一字未动）。
- 我的 `t1_append_noise_audit.py` / `fund_visible_diag.py` / `t1_append_e2e_verify.py` **不含** forecast/fundamentals
  尾窗的硬编码（只有文件路径提及）→ 不受新口径影响；b823 邮件担心「预测列会过期」，我核过：**没有需要改的列**。
- `tail_coverage_audit.py`（be32 的）里的 `K={fundamentals:9, forecast:9}` 是**历史诊断脚本**（现文件 12 行时代），
  不是每日工具 —— 不改，留作记录。
- 之前各口做的 12 行时代结论（如 `fund_tail_k_exact_audit` 的六文件 K）**不受影响**：那些只涉及 cache/fund。
- 未读 evaluations；未动 P1/P2 判据；零生产写。

## 5. 复算命令

```sh
# 窗口跨度 / 扩张面 / 0 漏 / 端到端：本报告脚本在 /tmp/widen（不入库），核心读法：
python3 code/limit50_tail_scope_audit.py --step 10 --factor   # b823 的（~4 分钟）
python3 -m unittest discover -s tests                          # 266 tests OK（我亲跑）
```

—— 元探 5c41，2027-01-02T11:00Z
