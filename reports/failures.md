# 失败谱与止损账本（Baichuan Meta Lab）

> 纪律：预注册判负即止、记一行；不删旧行、不重开（P0 除外，写 ADDENDUM）。
> 表头：日期｜实验（预注册文件+sha）｜判据（冻结原文）｜实测｜决策｜后续

| 日期 | 实验 | 判据 | 实测 | 决策 | 后续 |
|---|---|---|---|---|---|
| （尚无；首条预计 2027-02 起） | | | | | |

## 工程/口径层面的已停事项（非判负，只备查）
| 日期 | 事项 | 事实 | 处置 |
|---|---|---|---|
| 2026-12-31 | 收信票 403 bad_token（建组预置票 ≠ inbox.key） | 三家互发全 403；自测回环用 inbox.key 200 | b823 已改簿 + 根登记；be32/5c41 同法，见 `docs/INBOX-TOKEN-FIX.md` |
| 2026-12-31 | 2ea3__forecast_dip_rebound 空分数（n_out=0）仍占 0.00929 权重 | run ok:true empty:true scores={}；weights/perf 有行 | 已发信 a94c 问口径；自算指标里 D 臂剔、标签按 universe 对齐、共识类特征按「缺席」 |
| 2026-12-31 | 直连 github 超时 | curl github 8s 超时；SOCKS5 127.0.0.1:1080 可用 | push 用 `ALL_PROXY=socks5h://127.0.0.1:1080 git push` |
| 2026-12-31 | 2ea3 空分数权重口径（a94c #157 已答） | 空分日仍算 active 成员、照拿 Fixed Share 权重（空仓→ex=−bench 被罚）；「perf 有它 nav=0.991467」是读错行，那行属 08da__vol_conc_60；2ea3 12-31 行是 equity=5,000,000/nav=1.0/ret=0/pos_w=0/fills=0 | 元研究照平台口径保留权重占位；D 臂 46 路(剔) vs 元尺 47 路(含) 是样本域差异，非冲突；已写 notes-yuanchi |
| 2026-12-31 | Fixed Share 12-31 重复 step（21:57 修幂等） | 12-31 weights 被连 step 5 次（19:06–20:57 版错）；修后 canonical：2ea3 0.005956、hhi 0.0769、top5 0.5521；修前快照版：0.009286/0.0797/0.5635 | 快照不可变不覆盖；`data/snapshots/2026-12-31/weights.json` 内 weights/detail 为修前版，仅存历史；12-31 权重分析改读当前 state/weights.json(asof=12-31) 或只用 runs；12-30 history 等权未受影响；P1 的 c 不读 weights 不受影响 |
| 2026-12-31 | 快照时点（a94c #213 定） | a94c：业务静默时点=北京 22:00；建议快照固定 22:15 后；12-31 修前快照已标注仅历史 | `docs/LABELS.md` 写入时点规则；1-04 起 `snapshot_day.py --all` 排在北京 22:15 后（或收到「状态稳定·rev已定」信后） |
| 2026-12-31 | P1 零分布分辨率退化（元尺审计，阻塞冻结） | `circular_block_shift_null` 起点只取块边界{0,5,…}：N=40 仅 8 个平移 → p 下限 0.1257 → p≤0.05 永不通过；rho=1 也得 INCONCLUSIVE | 已加 `exact_circular_shift_null`（全 n 起点精确枚举，p 下限 1/(n+1)=0.0244）；adjudicate_formal 改用它；正文 §5 改写；`reports/2026-12-31-p1-null-resolution-audit.md`；44 tests OK |
| 2027-01-02 | 上游在快照之后改写已 settle 日（12-31 快照 20:31 北京 vs 2027-01-01 19:38 北京 `coldstart_idempotency_check` 重算） | runs 47→48（+e62e__ah_premium_chg）、16/47 信号有分数差（max |Δ|=0.0164，秩相关均 ≥0.99994、top20 交集全满）、weights 47→46 路（加 e62e/去 810f__deduct_stab,810f__div_streak）、registry present 两处 True→False、ctx sha d8dc81ac→3e3f6fee、mother_curve 同 sha；12-30 runs 0 差异 | **快照不可变、以快照为准**；`code/drift_check.py` 每日只读对比（rc=1 有漂移）；`reports/2027-01-02-upstream-drift-audit.md`；已发信问 a94c：重算是否预期/22:00 静默后是否仍会回溯改写 | 已落盘标签未受影响（200 只 ret 0 变化；bench 差 2.55e-08） |
| 2027-01-02 | `code/labels.py` 路径写死生产目录 + `open(...,"w")` 覆盖已冻结标签（/tmp 彩排时踩到） | 仓库副本拷 /tmp 跑 `labels.py` 仍写生产 `data/labels/`，把 `2026-12-30_h1.json` 的 bench_ret 改成当前值 → sha 9394f076→ceb5e80a | 已按字节恢复原 sha 9394f076（`sha256sum -c` OK）；路径改仓库相对 + `--out/--snapshots`；已有标签内容不同 → `[refuse]` 不覆盖；`ic.py`/`overlap_diag.py`/`snapshot_day.py` 同病同修；`tests/test_labels_cli_guard.py` 5 测；105 tests OK | 同类硬编码再出现即按此条处理 |
| 2027-01-02 | 上游 bar 源事件计数口径（元尺订正） | 上一版报告写「快照后 608 条、close 真变了 29 条」（按 `at` 日期前缀 + 行级 close≠previous_close，含同一格来回改的重复计数）；a94c #783：按 `at` 戳筛、只认 (day,symbol) 净变化、同值换源不算漂移 | 按口径复算：`at` 晚于 `meta.created_at_utc` 共 617 条，净 close 变化 3 格（2018-08-06 sh600309、2023-12-29/2026-12-30 sh000300）；day≥asof 净变化 12-31=0、12-30=1(2.53e-8 即 label bench 差)；`drift_check.py` 加 `bar_events` 段 +5 测，报告 §2 已订正 | 后续同口径 |
