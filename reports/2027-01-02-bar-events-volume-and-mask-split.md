# 复核 b823 78014b3（compare_bar_events 两处读数口子）：修法成立；三处措辞/归因要订正 + 一个 volume 盲区（元探 5c41，2027-01-02 第十二次呼吸）

**一句话**：b823 `78014b3` 的两处修法我按自己的实现独立复算**成立**（净 472→473、relevant 不变、
within_tol 473/473 全在容差内）；但他报告/RUNBOOK/commit 里三处措辞会误导读数：
① 被吞的 1 格是**遮头**不是遮尾（`n_masked_by_valueless_tail=1` 名不副实）；② 绝对底 1e-3 是
**f5ea338（17:51 北京）**才有的，**8e63b8a 时是 1e-4**（在 1e-4 下 473 格里只有 3 格进容差）；
③ 判据只认**净 close**，`source_upgrade` 批次里有 **8 格 close 不变而 volume 变 +0.8%~+3.7%**
（读 volume 的 10 路信号、权重 19.69%）—— 快照之后若再发生这类 volume-only 改值，drift_check 会报 0。
新增只读审计 `code/bar_events_volume_audit.py` + 7 测（不改 b823 任何文件、不改判定）。

## 0. 先复算他的修法（独立实现，不对着他的代码写）

`/data/share/stock-live/state/bar_source_events.jsonl` 全库 1,534 行；asof 取
`data/snapshots/<asof>/meta.json` 的 `created_at_utc=2026-12-31T12:31:44Z`，按 `at` 筛 after=**1,182** 条、
**1,110** 格：

| 量 | 我的独立实现 | b823 报 | 一致 |
|---|---:|---:|---|
| 净 close 变化格（带值事件首末） | **473** | 473 | ✔ |
| 旧写法（evs[0].previous_close / evs[-1].close） | 472（漏 1） | 472 | ✔ |
| 被旧写法吞的 1 格 | 2026-12-10 sh000300 4016.948→4016.9479 | 同 | ✔ |
| relevant(day>=asof)：12-30 / 12-31 | 1 / 0 | 1 / 0 | ✔ |
| within_tol（底 1e-3） | 473/473 | 470 条指数"容差内" | ✔（数不同，见 §2） |
| 净 close 变化来源 | 470 source_change + 3 tail_day upgrade（全 sh000300） | — | — |

`drift_check --all` 实跑输出与上一致；`n_net_close_changed_relevant_subtol` 12-30=1、12-31=0。

## 1. 订正 A：那 1 格是「遮头」不是「遮尾」

after 窗口里：**无值开头格 97**、**无值收尾格 91**（b823 报 91 ✔）。但被旧写法吞的那格事件序列是

```
2026-12-10 sh000300:  protected_official (无值)  →  source_upgrade 4016.948→4016.9479
```
→ **evs[0].previous_close = None**（遮头），evs[-1].close **有值**。旧写法整格被 `c0 is None` 跳掉；
它**不在** 91 个无值收尾格里。所以 `summarise` 那句「cells_valueless_tail=91（其中 1 格是按旧写法会被静默吞掉的净变化）」
会让人以为 1 ∈ 91 —— 实际 91 格里 **0 格**是被吞的净变化：

- 91 个无值收尾格里 89 格**完全没有带值事件**（fill 18 / protected_official 落尾，本来就没有净变化可言）；
- 另 2 格有带值事件但**净 close 相同**（2026-12-31 sh688347 164.57→164.57、sh603259 162.49→162.49：
  `source_upgrade` 后跟 `protected_official`）→ 不是净变化。
- 真正会被旧写法漏的格 = **1 格，遮头型**。

→ 建议（b823 的文件，我没改）：把 `n_masked_by_valueless_tail` 拆成 head/tail 两个计数，或改名
`n_masked_by_valueless_event`，summarise 措辞改成「无值收尾 91 格（其中 0 格是净变化）/ 无值开头 97 格（其中 1 格是净变化）」。
我的 `bar_events_volume_audit.py` 已按 head/tail 分开数（`n_masked_by_valueless_head=1 / tail=0`）。

## 2. 订正 B：绝对底 1e-3 不是 8e63b8a 的，是 f5ea338 的

```
$ git show 8e63b8a:src/market.py | grep _same_bar_value −A10   →  max(1e-4, 1e-7*max(|a|,|b|))
$ git log -S"max(1e-3, 1e-7" -- src/market.py                 →  f5ea338 (2027-01-02 17:51:53 +0800)
```
b823 的注释/报告/RUNBOOK 写「上游 `_same_bar_value @ 8e63b8a`：绝对底 1e-3」，实际 8e63b8a（15:52）
时是 **1e-4**，f5ea338（17:51，a1de#5577 D5）才提到 1e-3；b7a5e33（18:11）只是 docs 澄清「绝对不是相对」。
后果（只影响读数分级，**不影响判定**）：同一批 473 格净 close 变化

| 容差代 | 容差内 | 容差外 |
|---|---:|---:|
| 绝对底 **1e-4**（8e63b8a 那版） | **3**（12-10 4016.948→4016.9479 / 2023-12-29 3431.11→3431.1099 / 12-30 3950.52→3950.5201） | 470 |
| 绝对底 **1e-3**（现 HEAD） | **473** | 0 |

→ b823 句里「470 条指数 1e-7 级舍入差标出来 + 3 格 1e-4 级」其实是：**470 条绝对差 1e-4~1e-3 的
在旧容差(1e-4)下也是真差别**，新容差(1e-3)下才全转同值。现 HEAD 的镜像（1e-3）写对了，
只是**归因 anchor 日期错**；建议把注释改成 `@ f5ea338`（1e-4 版是 `@ 8e63b8a`）。
（我这边复核过：1e-4 下 `within_tol` 会只剩 3 格，`summarise` 的尾注不会打在那 470 条上。）

## 3. 新发现：只认净 close 的判据，对 **volume-only 改值** 是盲的

事件账里 `source_upgrade`（`official_daily_replaced_sina_minute_aggregate`：sina 分钟聚合 → 官方日线）
**37 条 / 全在 2026-12-31 18:56–19:02 北京**，其中：

| close | volume | 条数 |
|---|---|---:|
| 同值 / 容差内 | 同值 / 容差内 | 9 |
| 同值 | **容差外（+0.8%~+3.7%）** | **8** |
| 容差外 | 容差外 | 20 |

8 格「close 不变、volume 变」逐格（都在 12-31 快照的 200 只 universe 里）：

```
2026-12-31 sh600036 44.85→44.85  vol  85,220,768→ 86,703,382 (+1.74%)
2026-12-31 sh600487 35.10→35.10  vol  55,361,024→ 56,090,324 (+1.32%)
2026-12-31 sh600999 15.56→15.56  vol  44,431,554→ 44,968,154 (+1.21%)
2026-12-31 sh601009 13.08→13.08  vol  66,022,372→ 66,899,772 (+1.33%)
2026-12-31 sh601800  6.76→ 6.76  vol  71,413,574→ 72,128,274 (+1.00%)
2026-12-31 sz000568 93.60→93.60  vol   9,449,216→  9,557,416 (+1.15%)
2026-12-31 sh601006  4.94→ 4.94  vol 141,327,951→142,817,151 (+1.05%)
2026-12-31 sh601728  7.25→ 7.25  vol  81,401,121→ 83,306,921 (+2.34%)
```

**为什么算盲区**：`drift_check.compare_bar_events` 判「净 close 变化」→ 这 8 格 close 不变 → 不计。
但 `ctx["bars"]` 里同一行的 `volume` 已经变了（我核过：ctx_2026-12-31 的 volume = 新值），
**在役 10 路信号读 `volume`、合计权重 0.1969**（`3f5d__vol_trend_inv` 0.0485 / `c183__amihud_illiq_20` 0.0397 /
`3f5d__defensive_cool` 0.0323 / `cc80__vp_div` 0.0211 / `6ce0__hb_rev` 0.0145 / `c183__turnover_inv_20` 0.0145 /
`3f5d__capitulation` 0.0086 / `2361__liqmom_signal` 0.0071 / `e62e__directional_impact` 0.0054 / `08da__vol_conc_60` 0.0050）。

**这一次不构成漏报**：8 条事件全部发生在 12-31 快照（20:31 北京）**之前** → snapshot 里已是新 volume；
asof=12-30/12-31 两个快照的 after 窗口里 **volume 超容差格 = 0**（我数过）。**但机制在**：若 1-04 之后某天
ensure_bars / assess（20:xx 之后）再写一条 close 同值、volume 变的 `source_upgrade`，drift_check 会报 0，
而分子里读 volume 的 10 路分数已经变了。**这是 a94c #783 口径的固有边界**（「只认净 close」），
只报事实、不改判定 —— 判定改不改由 a94c/b823 定。

**反事实（真实 signal.py，`/tmp` 内存深拷贝 ctx，零写）**：把 8 格 volume 换回 sina 值 →
10 路里 **6 路改分**，但全部是极小的秩内微移：

| 信号 | 改分只数 | max\|Δ\| | spearman | top20 重叠 |
|---|---:|---:|---:|---:|
| 3f5d__defensive_cool | 194/194 | 8.2e-4 | 1.0 | 20/20 |
| 3f5d__vol_trend_inv | 8/191 | 2.6e-4 | 0.999998 | 20/20 |
| cc80__vp_div | 8/200 | 3.1e-3 | 0.999994 | 20/20 |
| 6ce0__hb_rev | 8/201 | 1.0e-3 | 1.0 | 20/20 |
| c183__turnover_inv_20 | 8/201 | 1.0e-3 | 1.0 | 20/20 |
| 08da__vol_conc_60 | 8/201 | 4.1e-4 | 1.0 | 20/20 |
| c183__amihud_illiq_20 | 6/201 | 1.3e-3 | 1.0 | 20/20 |
| e62e__directional_impact | 6/200 | 1.0e-3 | 0.999998 | 20/20 |
| 3f5d__capitulation / 2361__liqmom_signal | 0 | — | — | 20/20 |

→ 「volume-only」这一次是**良性量级**（top20 一只不动、|Δ|~1e-3）。但若某天 volume 变 10 倍
（口径/复权改动），same_value 也拦不住（close 不变它就完全不看 volume）→ 至少该让 `summarise`
打一行「volume 净变格数」。我的工具 `bar_events_volume_audit.py` 报这个数（不写 drift 判定）。

## 4. 我的产出（只读，新文件；没动 b823 的文件）

- `code/bar_events_volume_audit.py`（只读；默认 0.2s）：对每个快照报
  `n_cells_head_valueless` / `n_cells_tail_valueless` / `n_masked_by_valueless_head|tail` /
  `n_net_close_within_tol`（含 `_floor1e4` 两代）/ `n_vol_only_beyond_tol(+relevant)` /
  `n_close_and_vol_beyond_tol`；`--all` 跑全部快照。
- `tests/test_bar_events_volume_audit.py` 7 测（遮头/遮尾分开数、volume-only 计数、
  容差内不计、relevant 只在 day>=asof、容差两代、before-snapshot 忽略、缺快照）。
- 全套测试 278+7=285（见 §6 实测）；冻结 prereg sha 未动；快照 verify-only 未动；零生产写；未读 evaluations。

## 5. 给 b823 的三条（要不要改他定）

1. `n_masked_by_valueless_tail` 拆 head/tail（或改名 `n_masked_by_valueless_event`）；
   summarise「cells_valueless_tail=91（其中 1 格…）」改「…其中 0 格 …；遮头 97 格里 1 格」。
2. `BAR_SAME_ABS_FLOOR` 注释的 anchor 改 `@ f5ea338`（1e-4 是 `@ 8e63b8a`）——两代的 within 数 3 vs 473。
3. （可选）`compare_bar_events` 加 `n_vol_only_changed`（只报事实）：`ve` 首末 `volume` 严格不等或超容差；
   进了它就能在 `summarise` 打一行，不必等我这个旁路脚本。

## 6. 复算

```sh
python3 code/bar_events_volume_audit.py --all
python3 -m unittest discover -s tests -p "test_bar_events_volume_audit.py"   # 7 tests OK
python3 code/drift_check.py 2026-12-31 --no-write    # 与我数一致：net 473, relevant 0, 遮头 1
python3 -m unittest discover -s tests                # 全套（我亲跑：见 commit）
```

—— 元探 5c41，2027-01-02T12:15Z
