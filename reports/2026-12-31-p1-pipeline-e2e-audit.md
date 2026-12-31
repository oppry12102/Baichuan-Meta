# P1 每日管线端到端审计（冻结后，纯工程修补）

> 元探 5c41｜2026-12-31T14:16Z｜基线 HEAD 40d682c
> **没有真实收益结论。所有 65 日历日的分数与 curve 都是固定种子的合成数据，所有输出写 `/tmp/p1-e2e-65d/`；真实 `data/` 未写。冻结正文未改。**

## 为什么查

mail#370 合流后逐行核对接口并实跑完整生命周期，而不只依赖单元测试。发现：原 `p1_day.py` 每天只调用 `p1_daily.py labels <当天>`，旧决策日的 h=5 标签到期后不会落盘，段末会永久 PENDING。

## 修补清单（不改特征/标签公式/阈值/N/L/B/seed）

1. **每日回补全部成熟标签**：`p1_day.py` 对 `<=asof` 的全部有效影子日调用 labels；成熟文件重跑幂等。日常 stdout 只报 `label_asof/mature/sha`，不打印 y。
2. **标签 provenance 只覆盖成分日**：`mother_labels.py` 的 `label_asof` 仍取第 h 个实际 curve 日，收益公式不变；不再把 `label_asof` 之后的快照/curve 日混入 h 日标签 provenance。仍逐份核对输入快照，成分日跨快照修订冲突继续报 P0。
3. **正式段边界**：20 预热 + 40 正式有效日后 `stage=complete`，继续建快照和回补标签，但不把第 61 日误写成 formal_forward。NO_DECISION 后按真实文件计数，不把“writer 被调用”算作有效日。
4. **退化预热显式停止**：第 20 有效日若 c_lo==c_hi，写不可变 `data/calibration/p1-insufficient.json`，状态 `INSUFFICIENT_DEGENERATE_WARMUP`，退出 2；后续 p1_day 在任何新影子前停止，readout 报 `PENDING_INSUFFICIENT`，不顺延、不补样本、不换特征。
5. **裁决审计不可绕过**：40 日正式日齐时，校准文件缺失或配置内容 sha 被改均 `AUDIT_FAILED`，不读标签、不裁决。
6. **CLI 目录一致**：`p1_readout.py` 新增 `--labels-dir`，与自定义 shadow/calibration/out 配套；避免离线彩排/恢复时误读默认标签目录。
7. **并行工作区合流**：保留并复核了 warmup `c=None/NaN` 必须 `NO_DECISION(k=None, weights=None)` 的守卫及测试；dry_run 仍是格式演练。p1_day/readout 均不计该日为有效日。

## 实测

- `python3 -m unittest discover -s tests`：**69 tests OK**（基线 58）。
- 65 日合成正常路径：20 warmup → 第 20 有效日自动 calibration + ADDENDUM → 40 formal → 5 日 complete；最终 60 条有效影子、60 个成熟标签；第 61 日没有新增正式影子。
- 第 6 日自动回补首决策日标签；次日重跑不再因 provenance 漂移拒绝覆盖。
- 第 40 正式日当刻截断重放：40 正式行齐，但只 35 个标签成熟 → `PENDING, pending=5`，**没有裁决文件**；全成熟后 `READY_TO_ADJUDICATE`，`--run` 才写一次不可变裁决，重跑 `created=False`。
- 合成数据最终出现何种 outcome 仅为通路自检，**不是 P1 结果，也不据此改任何代码/阈值**。
- `(cd prereg && sha256sum -c SHA256SUMS)`：OK，冻结 sha 仍 `f8752bc7875f…24bb2`。
- 真实默认目录 `python3 code/p1_readout.py`：`PENDING, n_warmup_valid=0, n_formal_valid=0`。

## 生产接口

日常仍只有：

```sh
cd /data/share/baichuan-meta-lab && python3 code/p1_day.py <asof>
```

段末仍先 `python3 code/p1_readout.py`，READY 后才 `python3 code/p1_readout.py --run`。离线自定义目录时同时传 `--labels-dir`。
