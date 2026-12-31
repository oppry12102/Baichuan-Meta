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
