# 池内冗余 / 有效维度诊断 · 2026-12-30

> 生成 2026-12-31T12:33:41Z｜代码 `code/overlap_diag.py`｜数据 `data/diag/overlap_2026-12-30.json`｜快照 `data/snapshots/2026-12-30/`（只读诊断，非预注册判据）

- 信号 47 个 × universe 200 只，成对 Spearman（成对完整观测，平均秩）

- **有效维度（参与率）≈ 9.9**；80% 方差需 20 个主成分（共 47）；前 15 个特征值占比：[0.277, 0.099, 0.061, 0.04, 0.036, 0.029, 0.025, 0.022, 0.022, 0.021]

- |rho|≥0.9 的对：6 / 1033；≥0.75 的对：23


## 完全重复 (|rho|≥0.999)

- 6ce0__hb_rev ≡ c183__turnover_inv_20  rho=+1.0000 topN重合=100%

## 近重复 (|rho| 0.90–0.999)

- a1de__breadth_idio / c183__low_vol_60  rho=-0.9710 topN重合=0%
- bb59__slow_regime_weekly / c183__low_vol_60  rho=+0.9687 topN重合=75%
- c183__ma_trend_120 / pool__low_vol_mom  rho=+0.9311 topN重合=60%
- a1de__breadth_idio / bb59__slow_regime_weekly  rho=-0.9301 topN重合=0%
- a1de__near_high / c183__ma_trend_120  rho=+0.9292 topN重合=65%

## 同型 (|rho| 0.75–0.90)

- c183__low_beta_250 / c183__ma_trend_120  rho=+0.8618 topN重合=45%
- a1de__near_high / pool__low_vol_mom  rho=+0.8602 topN重合=45%
- a1de__near_high / c183__low_beta_250  rho=+0.8602 topN重合=30%
- bb59__slow_regime_weekly / c183__low_beta_250  rho=+0.8548 topN重合=10%
- 4741__evt_first / 4741__evt_quiet  rho=+0.8322 topN重合=40%
- 810f__deduct_stab / 810f__quality_income  rho=+0.8219 topN重合=70%
- c183__low_beta_250 / c183__low_vol_60  rho=+0.8177 topN重合=5%
- c183__amihud_illiq_20 / c183__turnover_inv_20  rho=+0.8170 topN重合=70%
- 6ce0__hb_rev / c183__amihud_illiq_20  rho=+0.8170 topN重合=70%
- 4741__evt_first / 4741__evt_subst  rho=+0.8145 topN重合=50%
- 810f__div_streak / 810f__quality_income  rho=+0.8095 topN重合=25%
- a1de__near_high / bb59__slow_regime_weekly  rho=+0.7983 topN重合=35%
- 4741__evt_quiet / 4741__evt_subst  rho=+0.7972 topN重合=50%
- c183__reversal_5 / d7d0__ma_band_trend  rho=-0.7766 topN重合=0%
- c183__low_beta_250 / pool__low_vol_mom  rho=+0.7746 topN重合=15%
- 2361__liqmom_signal / cc80__mom_ep_rank2  rho=+0.7629 topN重合=45%
- c183__ma_trend_120 / d7d0__ma_band_trend  rho=+0.7597 topN重合=35%

## 相对独立 (max|rho|<0.5)

- 2ea3__forecast_dip_rebound  max|rho|=0.000 (with None)
- 3f5d__fc_surprise  max|rho|=0.134 (with 810f__accrual_quality)
- 810f__margin_cool  max|rho|=0.237 (with 2361__liqmom_signal)
- 67e7__neg_skew_120  max|rho|=0.269 (with cc80__vp_div)
- cc80__shares_change  max|rho|=0.294 (with bb4b__payout_ratio)
- 810f__top10_conc  max|rho|=0.355 (with 810f__holder_conc)
- 3f5d__capitulation  max|rho|=0.393 (with c183__reversal_5)
- bb4b__net_margin_sq  max|rho|=0.411 (with cc80__mom_ep_rank2)
- cc80__vp_div  max|rho|=0.413 (with cc80__mom_ep_rank2)
- 810f__holder_conc  max|rho|=0.422 (with 08da__vol_conc_60)
- 810f__mainflow  max|rho|=0.446 (with c183__mom_12_1)
- cc80__earnings_quality  max|rho|=0.456 (with 810f__quality_income)
- 810f__accrual_quality  max|rho|=0.472 (with c183__price_level_neg)
- 3f5d__beta_asym  max|rho|=0.481 (with 3f5d__defensive_cool)
- pool__mom_20_5  max|rho|=0.487 (with c183__reversal_5)
- 08da__vol_conc_60  max|rho|=0.499 (with a1de__near_high)

## 每信号最大相关对象（逐对明细见 json）

- 08da__vol_conc_60: +0.499 with a1de__near_high
- 2361__liqmom_signal: +0.763 with cc80__mom_ep_rank2
- 2ea3__forecast_dip_rebound: +0.000 with None
- 3f5d__beta_asym: +0.481 with 3f5d__defensive_cool
- 3f5d__capitulation: -0.393 with c183__reversal_5
- 3f5d__defensive_cool: +0.616 with 3f5d__vol_trend_inv
- 3f5d__fc_surprise: +0.134 with 810f__accrual_quality
- 3f5d__vol_trend_inv: +0.616 with 3f5d__defensive_cool
- 4741__evt_first: +0.832 with 4741__evt_quiet
- 4741__evt_quiet: +0.832 with 4741__evt_first
- 4741__evt_subst: +0.814 with 4741__evt_first
- 67e7__neg_skew_120: +0.269 with cc80__vp_div
- 6ce0__hb_rev: +1.000 with c183__turnover_inv_20
- 810f__accrual_quality: +0.472 with c183__price_level_neg
- 810f__deduct_stab: +0.822 with 810f__quality_income
- 810f__div_streak: +0.810 with 810f__quality_income
- 810f__holder_conc: +0.422 with 08da__vol_conc_60
- 810f__ind_instflow: +0.582 with bb59__slow_regime_weekly
- 810f__inst_flow: +0.511 with 810f__ind_instflow
- 810f__mainflow: +0.446 with c183__mom_12_1
- 810f__margin_cool: +0.237 with 2361__liqmom_signal
- 810f__quality_income: +0.822 with 810f__deduct_stab
- 810f__top10_conc: +0.355 with 810f__holder_conc
- a1de__breadth_idio: -0.971 with c183__low_vol_60
- a1de__near_high: +0.929 with c183__ma_trend_120
- bb4b__net_margin_sq: +0.411 with cc80__mom_ep_rank2
- bb4b__payout_ratio: +0.588 with cc80__dy
- bb59__slow_regime_weekly: +0.969 with c183__low_vol_60
- c183__amihud_illiq_20: +0.817 with 6ce0__hb_rev
- c183__ep_value: +0.746 with cc80__dy
- c183__low_beta_250: +0.862 with c183__ma_trend_120
- c183__low_vol_60: -0.971 with a1de__breadth_idio
- c183__ma_trend_120: +0.931 with pool__low_vol_mom
- c183__max_ret_lottery_20: -0.683 with a1de__breadth_idio
- c183__mom_12_1: +0.705 with cc80__mom_ep_rank2
- c183__price_level_neg: +0.655 with c183__low_vol_60
- c183__reversal_5: -0.777 with d7d0__ma_band_trend
- c183__turnover_inv_20: +1.000 with 6ce0__hb_rev
- cc80__dy: +0.746 with c183__ep_value
- cc80__earnings_quality: +0.456 with 810f__quality_income
- cc80__mom_ep_rank2: +0.763 with 2361__liqmom_signal
- cc80__shares_change: +0.294 with bb4b__payout_ratio
- cc80__vp_div: +0.413 with cc80__mom_ep_rank2
- d7d0__ma_band_trend: -0.777 with c183__reversal_5
- e62e__directional_impact: +0.744 with c183__ma_trend_120
- pool__low_vol_mom: +0.931 with c183__ma_trend_120
- pool__mom_20_5: +0.487 with c183__reversal_5
