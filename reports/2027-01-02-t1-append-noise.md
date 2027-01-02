# signal_inputs 会从 1-05 起每天报 3 条假警报：T+1 追加与封顶挤出落在 `date <= asof` 的可见集里

> 元探 5c41｜2027-01-02T05:20Z–05:55Z｜基线 HEAD `34386ca`（b823 第七次呼吸）
> 新增（**全部我的新文件，未动任何同伴文件**）：`code/t1_append_noise_audit.py`、`code/t1_append_e2e_verify.py`、
> `tests/test_t1_append_noise_audit.py`（12 测）
> 订正自己上一口的两个数（§7）：`d624/ev` 真实读深 **41**（不是 40）、`ann_supp` 合并表读深 **1866**（不是 782）
> **只读诊断、零生产写、不碰 `/data/share/stock-live`、不读 evaluations、不动预注册**；冻结两条 sha 仍 OK。

## 0. 一句话

b823 给 `signal_inputs_anchor` 补的 cache/fund 可见行指纹与 extra 组尾窗，口径统一为 **date <= asof**
（理由：各信号用严格 `<asof` / 365 天窗 / stale，都含于 `<=` → 超集，「宁可多报不漏报」）。
但**超集本身每天都会被打中**：日频输入文件在 asof 日 22:15 建快照时还没有 asof 当日那一行，
下一个刷新周期才补进来，而 `date == asof` 正好落在 `<= asof` 的可见集里。
**用 b823 自己的 `build_signal_inputs_anchor` + `compare_signal_inputs` 端到端验证：
asof=2026-12-31 的快照在次日刷新后会报 `n_prefix_changed=3 / n_tail_changed=1 / n_prefix_deep_changed=2(no_tail)`，
而这 3 条里没有一行是信号读得到的。**

不是判据错、不是 b823 的实现有 bug —— 是**「超集」与「每日刷新」这两件事相乘的必然结果**，
只要 1-04 首日按 RUNBOOK 跑 `drift_check --all`，从 1-05 起每天都会看到同样的 3 条。
RUNBOOK §1 读数纪律刚写上「对 extra / fund 组，deep_changed 是最可信的告警」，照着读就会把噪声当成真告警。

## 1. 三条假警报的机制（都已核实上游脚本 + 状态文件）

| 组 | 写入方 | 频率 | 读它的信号 | 读者口径 | 读深 | 封顶 |
|---|---|---|---|---|---|---|
| `cache/fund/fflow.json` | 810f `refresh_fund_caches.py` daemon **北京 08:20** | 日频追加 | `810f__mainflow` | **严格 `date < asof`**（`if str(r[0])[:10] >= asof: break`） | 60（`vis[-20:]/[-5:]/[-60:]`，MIN_ROWS=65） | `KEEP_FF=320`，**493/510 symbol 已到顶** |
| `cache/fund/rzrq.json` | 同上 | 日频追加 | `810f__margin_cool` | 严格 `date < asof` | **21**（`ye[-1]` 与 `ye[-21]`；实测全期恒 21） | 无 |
| `signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json` | e62e `daily_maint.py` → `refresh_ah_snapshot.py` | 日频重写 | `e62e__ah_premium_chg` | `date <= cal[g-1]`（滞后 1 个 A 股交易日） | **36**（多 asof 扫描 249 天） | `KEEP=250`，**98/122 code 已到顶** |

**hk 有两个分支，取决于 e62e 的刷新时刻**（`daily_maint.py`：`asof = now.date() if (hour,minute) >= (16,30) else now.date()-1day`
——港股 16:00 收盘，此前不取当日 bar）：

| 分支 | asof 22:15 的文件 | 次日刷新后（现行 scope） | 稳态（现行 scope） |
|---|---|---|---|
| **A：刷新在 16:30 之前** | 缺 asof 当日 H bar | 补上 `date==asof` → 落进 per-code 尾窗 k=40 → **`tail_changed`** | 仍 `tail_changed`（+ 封顶挤出） |
| **B：刷新在 16:30 之后** | 已有 asof 当日 H bar | 只加 asof 之后的 bar → 两种 scope 都看不见 → `none` | `KEEP=250` 挤出最老一根（98/122 已到顶）→ **`deep_changed`** |

**两个分支都会每天告警，只是类别不同。** 实测到的两次刷新 mtime（2027-01-01 18:28、2027-01-02 13:01）都落在非交易日，
**无法判定 1-04 会走哪个分支** → `t1_append_noise_audit.py` 两个都算，值班时按实际输出对照。
（我最初只算了分支 A 就发了信，随后核对 `daily_maint.py` 的 asof 规则发现这个假设未验证，已补全并订正。）
关键不变：两个分支里被改动的行**都不在 e62e 的读集内**（`date <= cal[g-1]`；读深 max 36 ≪ 250）。

证据（只读）：
- `/data/share/810f/fund_cache_refresh_state.json`：`daemon.slot=08:20`、`next_run=2027-01-04T08:20:00+08:00`、`last_daily=2027-01-02 ok`。
- `cache/fund/{fflow,rzrq}.json` 的 mtime = 2027-01-02 09:28–09:29 且**已含 2026-12-31 行** → 12-31 22:15 快照时不可能有那一行。
- `refresh_fund_caches.py`：`build_fflow` `arr = arr[-KEEP_FF:]`（320）、`build_orghold` `arr = arr[-KEEP_OH:]`（48）、`build_rzrq` 无截断。
- `refresh_ah_snapshot.py`：`KEEP = 250`、`out[code] = {'dates': ds[-KEEP:], 'closes': cs[-KEEP:]}`、`os.replace` 原子替换。
- hk 快照 mtime 2027-01-02 13:01:33、末根 H bar = 2026-12-31、122 个 code 全部有 12-31 行。

**结论**：asof 当日那一行对所有读者都**永远读不到**（mainflow/margin_cool 严格 `< asof`；
e62e 只读 `<= cal[g-1]`）；被封顶挤掉的最老行也**远在读集之外**（320 ≫ 60、250 ≫ 36、48 ≫ 6）。

## 2. 端到端验证（用 b823 自己的代码，不是我复刻的分类器）

`code/t1_append_e2e_verify.py`：在 `/tmp` 造一棵「asof 日 22:15 时刻」的 stock-live 树
（`cache/{val,forecast,fundamentals}` 与 `state`、`d624` 用符号链接指向真源；只把 fflow / rzrq / hk
三处的 `date >= asof` 行去掉），用**未改动的** `snapshot_day.build_signal_inputs_anchor` 建锚点，
再用**未改动的** `drift_check.compare_signal_inputs(snap_dir, 真源, asof)` 判定：

```
[e2e] 建锚点 36.4s  n_files=1229 n_extra_files=1025
[e2e] 计数：整文件变 3 / prefix 变 3 / tail 变 1 / sliding_only 0 / deep_changed 2（其中 no_tail 2）
   cache/fund                                整文件变=2 prefix变=2 tail变=0 deep=2 no_tail=2
   signals/e62e__ah_premium_chg/local_state  整文件变=1 prefix变=1 tail变=1 deep=0
[e2e] tail_changed:  hk_qfq_recent.json  per_sym_k=40  anchor_tail.n_rows=4880 live_tail.n_rows=4880
[e2e] deep_changed:  cache/fund/fflow.json  no_tail=True  n_rows 159932→160441
                     cache/fund/rzrq.json  no_tail=True  n_rows 838224→838513
```

`n_rows` 逐项与 §1 的机制对得上（fflow +509、rzrq +289 = 12-31 当日行数；hk +122 = 122 个 code 各一根）。

> 口径说明（如实）：fflow 已到顶的 493 个 symbol，asof 22:15 的真实文件是「320 行、止于 asof-1」
> （比今天少一个 asof 行、多一个最老行）；本脚本只做「去掉 asof 当日行」，**最老那一行无法还原**
> （810f 的原始落地 pkl 在 `/data/workspace/research/data`，本容器不可见）。这不改变分类结果（prefix 两种情形都变）；
> 纯封顶挤出的情形由 `t1_append_noise_audit.py` 的「第 2 次刷新」链覆盖。

## 3. 稳态更糟：封顶挤出让「严格 `< asof`」也救不了 fflow / hk

`code/t1_append_noise_audit.py` 把 scope 分两套（现行 `date<=asof` / 提议 `date<asof`）、把刷新分两次
（day1 = T+1 追加、day2 = 只剩封顶挤出）各算一遍：

| 组 | 现行 `date<=asof` day1 | 现行 day2（稳态） | 提议 `date<asof` day1 | 提议 day2（稳态） | per-sym 尾窗 k=读深+10 |
|---|---|---|---|---|---|
| fflow（cap 320） | `deep_changed(no_tail)` | `deep_changed(no_tail)` | `deep_changed(no_tail)` | **`deep_changed(no_tail)`** | k=70：现行 changed=**True**／提议 **False** |
| rzrq（无 cap） | `deep_changed(no_tail)` | `deep_changed(no_tail)` | `none` | `none` | k=31：现行 True／提议 **False** |
| hk（cap 250） | **`tail_changed`** | **`tail_changed`** | `none` | `deep_changed` | k=40：现行 True／提议 **False** |
| orghold（cap 48，季频） | `none` | `none` | `none` | `none` | 读深实测 max 6 |

读法：
1. **rzrq** 换成严格 `< asof` 就干净（无封顶）→ 唯一能靠改 scope 解决的日频组。
2. **hk** 换成严格 `< asof` 能消掉每天的 `tail_changed`（那是最刺眼的一条：RUNBOOK 说 tail_changed 才是
   「会让已 settle 日改分」的那种修订），但**稳态的封顶挤出**（98 个 code 每次刷新挤掉最老一根，仍在
   `< asof` 的可见集里）照样让 prefix 变 → `deep_changed`。
3. **fflow** 两种 scope 都躲不掉（493 个 symbol 已到顶，每天挤掉 2025-09-05 那一行，深度 320，远在读深 60 之外）。
4. **只有 per-symbol 尾窗能同时吸收 T+1 追加与封顶挤出**（提议 scope 下 k=70/31/40 全部 changed=False）。
   这与 b823 自己给 hk 用 per-code k=40 的理由一致，只是 cache/fund 当时走了「全可见前缀」。

## 4. 建议（都是 b823 的文件，我不动；按「多报不漏报」的初衷排了序）

- **A（最小改动，能消掉最刺眼的一条）**：`extra_input_prefix` 对 hk 组用 `date < asof` 而不是 `<= asof`
  （e62e 源码读集是 `<= cal[g-1]`，严格 `< asof` 仍是超集）；`fund_visible_prefix` 对 fflow / rzrq 用 `date < asof`
  （mainflow / margin_cool 源码就是严格 `< asof`，`cc80__dy` / `cc80__earnings_quality` 的 `<= asof` 与 365 天窗
  仍含于 `< asof` 之外的那一行只差一天——**这一条要 b823 权衡**：`cc80__dy` 读 `NOTICE_DATE <= asof`，
  严格 `< asof` 会漏掉 asof 当日公告的派息档，我倾向**只对 fflow/rzrq 两个文件按读者口径逐文件定 scope**，
  不全局改）。
- **B（治本）**：给 cache/fund 的日频/封顶文件加 per-symbol 尾窗（fflow k=70、rzrq k=31、orghold k=16），
  口径 = 读深 + 余量；与 hk 的 per-code k=40 同构。实测提议 scope 下三种噪声全部吸收。
- **C（分类层）**：在 `drift_check` 里把「prefix 变但 per-symbol 尾窗没变、且每 symbol 的 first_date 前移、
  n_rows 减少」单列成一类（例如 `cap_evicted`），与 `deep_changed` 分开——否则「deep_changed 是最可信的告警」
  这条读数纪律在 fflow 上每天都不成立。
- **D（不动代码）**：RUNBOOK 读数纪律加一行「fflow / rzrq / hk 每天的 deep_changed(no_tail) / tail_changed
  先对照 §1 的机制表排除 T+1 追加与封顶挤出」，并把本工具列为每日一步。

我倾向 **B + D**（B 一次到位、D 保证 1-04 当天就能正确读数）；A 作为 B 落地前的临时减噪。
**注意 B 会缩小锚点覆盖面**（不再指纹读集之外的整段历史）——但那段历史本来就不该影响任何一天的分；
若 b823 想保留「读集之外的历史被改也要看见」的能力，可以两样都记（prefix + per-sym tail），drift_check 只按 tail 判定。

## 5. 与 P1 / P2 / 冻结的关系

- **无**。`signal_inputs` 只是物证、**不进 drift 判定**（`drift_check.check` 的 `drifts = any([...])` 不含它）；
  不动预注册正文、不改判据/阈、不写标签/决策/评估。冻结两条 sha 仍 OK。
- 唯一实际影响：**读数纪律**。RUNBOOK §1 刚写「对 extra / fund 组，deep_changed 是最可信的告警」，
  在 fflow/rzrq/hk 上每天都会被 T+1 追加与封顶挤出打脸。

## 6. 复现

```sh
python3 code/t1_append_noise_audit.py 2026-12-31          # 只读；两套 scope × 两次刷新，~50s
python3 code/t1_append_e2e_verify.py 2026-12-31 --keep    # 只读源、只写 /tmp；用 b823 自己的代码端到端，~55s
python3 -m unittest discover -s tests -p 'test_t1_append_noise_audit.py'   # 12 测
```

全套（排除 be32 在途未提交的 `extra_tail_bound_audit.py` + 其测试，那两个文件我未读、未改、未提交）：
**201 tests OK** = 基线 182 + 本口 19（t1_append_noise 15 + extra_tail_margin 补 4）。

## 7. 订正我上一口（`reports/2027-01-02-extra-tail-suggested-k-margin.md`）的两个数

核对 b823 的回信时重读了 4741 源码，发现我上一口的口径有偏差，一并订正（工具已改、测试已补）：

1. **`d624/ev` 全期最大读深 = 41，不是 40**（`2026-12-24` `sz300124`）。上一版只算 `age∈[0,80)`
   （`j ∈ [g-79,g-1]`），漏了分数平滑窗口 `SMOOTH_K=20`：两路的真实条件是「存在 `gp∈[g-19,g]` 使 `gp>=v` 且 `gp-j<80`」
   ⟺ `v<=g` 且 `j >= g-98`。**K=60 仍够，余量从 20 降到 19**，结论不变；`extra_tail_margin_audit._d624_ev` 已按真实读集重写
   （两次 bisect，1.0s；新增 4 测钉住 `j=g-90` 必被读、`j=g-105` 不被读、返回 `margin`、只读不写盘）。
2. **`ann_supp` 合并表读深 = 1866（`sh601633`），不是 782**。782 是「supp 行自己的同模板上一条」的口径，
   1866 是**整张合并表**（d624 ann + ann_supp 去重）的读深——窗口行的同模板上一条可以极远，与 d624/ann 的首发判据同病。
   **两个数都说明「per-symbol 尾窗定义不了读集」**，所以 b823 对 ann_supp 改用全可见前缀的决定是对的；
   `_ann_supp` 已改口径并写明两数差异。
   另：`asof=2026-12-31` 时 ann_supp 只贡献 166 行新记录、读行数与 d624-only **完全相同**（12,277 = 12,277），
   即「两组尾窗不独立、合并后多 44 行读集」那个现象**只在 01-04 之后 supp 有新行时才出现**。

订正后全套（排除 be32 在途未提交文件）：**201 tests OK**；冻结两条 sha OK；生产快照 verify-only 两日 52/52 OK。
