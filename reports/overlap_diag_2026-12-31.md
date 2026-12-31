# 池内冗余 / 有效维度诊断 · 2026-12-31

> 生成 2026-12-31T12:33:40Z｜代码 `code/overlap_diag.py`｜数据 `data/diag/overlap_2026-12-31.json`｜快照 `data/snapshots/2026-12-31/`（只读诊断，非预注册判据）

- 信号 47 个 × universe 200 只，成对 Spearman（成对完整观测，平均秩）

- **有效维度（参与率）≈ 10.6**；80% 方差需 20 个主成分（共 47）；前 15 个特征值占比：[0.266, 0.093, 0.054, 0.048, 0.041, 0.029, 0.025, 0.023, 0.023, 0.021]

- |rho|≥0.9 的对：6 / 1033；≥0.75 的对：19


## 完全重复 (|rho|≥0.999)

- 6ce0__hb_rev ≡ c183__turnover_inv_20  rho=+1.0000 topN重合=100%

## 近重复 (|rho| 0.90–0.999)

- a1de__breadth_idio / c183__low_vol_60  rho=-0.9728 topN重合=0%
- bb59__slow_regime_weekly / c183__low_vol_60  rho=+0.9682 topN重合=70%
- a1de__breadth_idio / bb59__slow_regime_weekly  rho=-0.9365 topN重合=0%
- a1de__near_high / c183__ma_trend_120  rho=+0.9096 topN重合=50%
- c183__ma_trend_120 / pool__low_vol_mom  rho=+0.9058 topN重合=65%

## 同型 (|rho| 0.75–0.90)

- bb59__slow_regime_weekly / c183__low_beta_250  rho=+0.8552 topN重合=10%
- a1de__near_high / c183__low_beta_250  rho=+0.8415 topN重合=20%
- c183__amihud_illiq_20 / c183__turnover_inv_20  rho=+0.8262 topN重合=70%
- 6ce0__hb_rev / c183__amihud_illiq_20  rho=+0.8262 topN重合=70%
- a1de__near_high / pool__low_vol_mom  rho=+0.8235 topN重合=45%
- 810f__deduct_stab / 810f__quality_income  rho=+0.8219 topN重合=70%
- c183__low_beta_250 / c183__ma_trend_120  rho=+0.8215 topN重合=25%
- c183__low_beta_250 / c183__low_vol_60  rho=+0.8191 topN重合=10%
- 810f__div_streak / 810f__quality_income  rho=+0.8095 topN重合=25%
- 4741__evt_first / 4741__evt_subst  rho=+0.7886 topN重合=30%
- a1de__near_high / bb59__slow_regime_weekly  rho=+0.7847 topN重合=35%
- 2361__liqmom_signal / cc80__mom_ep_rank2  rho=+0.7566 topN重合=50%
- a1de__breadth_idio / c183__low_beta_250  rho=-0.7529 topN重合=0%

## 相对独立 (max|rho|<0.5)

- 2ea3__forecast_dip_rebound  max|rho|=0.000 (with None)
- 3f5d__fc_surprise  max|rho|=0.134 (with 810f__accrual_quality)
- 810f__margin_cool  max|rho|=0.227 (with 2361__liqmom_signal)
- 67e7__neg_skew_120  max|rho|=0.282 (with 3f5d__beta_asym)
- cc80__shares_change  max|rho|=0.300 (with bb4b__payout_ratio)
- 810f__top10_conc  max|rho|=0.355 (with 810f__holder_conc)
- 3f5d__capitulation  max|rho|=0.355 (with a1de__near_high)
- 810f__ind_top10conc  max|rho|=0.363 (with c183__ep_value)
- bb4b__net_margin_sq  max|rho|=0.418 (with cc80__mom_ep_rank2)
- 810f__mainflow  max|rho|=0.423 (with c183__reversal_5)
- 810f__holder_conc  max|rho|=0.436 (with 08da__vol_conc_60)
- cc80__earnings_quality  max|rho|=0.456 (with 810f__quality_income)
- cc80__vp_div  max|rho|=0.459 (with pool__mom_20_5)
- pool__mom_20_5  max|rho|=0.459 (with cc80__vp_div)
- 810f__accrual_quality  max|rho|=0.473 (with c183__price_level_neg)

## 每信号最大相关对象（逐对明细见 json）

- 08da__vol_conc_60: +0.522 with a1de__near_high
- 2361__liqmom_signal: +0.757 with cc80__mom_ep_rank2
- 2ea3__forecast_dip_rebound: +0.000 with None
- 3f5d__beta_asym: +0.519 with 3f5d__defensive_cool
- 3f5d__capitulation: +0.355 with a1de__near_high
- 3f5d__defensive_cool: +0.605 with 3f5d__vol_trend_inv
- 3f5d__fc_surprise: +0.134 with 810f__accrual_quality
- 3f5d__vol_trend_inv: +0.605 with 3f5d__defensive_cool
- 4741__evt_first: +0.789 with 4741__evt_subst
- 4741__evt_subst: +0.789 with 4741__evt_first
- 67e7__neg_skew_120: +0.282 with 3f5d__beta_asym
- 6ce0__hb_rev: +1.000 with c183__turnover_inv_20
- 810f__accrual_quality: +0.473 with c183__price_level_neg
- 810f__deduct_stab: +0.822 with 810f__quality_income
- 810f__div_streak: +0.810 with 810f__quality_income
- 810f__holder_conc: +0.436 with 08da__vol_conc_60
- 810f__ind_instflow: +0.582 with bb59__slow_regime_weekly
- 810f__ind_top10conc: -0.363 with c183__ep_value
- 810f__inst_flow: +0.511 with 810f__ind_instflow
- 810f__mainflow: -0.423 with c183__reversal_5
- 810f__margin_cool: +0.227 with 2361__liqmom_signal
- 810f__quality_income: +0.822 with 810f__deduct_stab
- 810f__top10_conc: +0.355 with 810f__holder_conc
- a1de__breadth_idio: -0.973 with c183__low_vol_60
- a1de__near_high: +0.910 with c183__ma_trend_120
- bb4b__net_margin_sq: +0.418 with cc80__mom_ep_rank2
- bb4b__payout_ratio: +0.585 with cc80__dy
- bb59__slow_regime_weekly: +0.968 with c183__low_vol_60
- c183__amihud_illiq_20: +0.826 with 6ce0__hb_rev
- c183__ep_value: +0.743 with cc80__dy
- c183__low_beta_250: +0.855 with bb59__slow_regime_weekly
- c183__low_vol_60: -0.973 with a1de__breadth_idio
- c183__ma_trend_120: +0.910 with a1de__near_high
- c183__max_ret_lottery_20: -0.680 with a1de__breadth_idio
- c183__mom_12_1: +0.697 with cc80__mom_ep_rank2
- c183__price_level_neg: +0.659 with c183__low_vol_60
- c183__reversal_5: -0.748 with d7d0__ma_band_trend
- c183__turnover_inv_20: +1.000 with 6ce0__hb_rev
- cc80__dy: +0.743 with c183__ep_value
- cc80__earnings_quality: +0.456 with 810f__quality_income
- cc80__mom_ep_rank2: +0.757 with 2361__liqmom_signal
- cc80__shares_change: +0.300 with bb4b__payout_ratio
- cc80__vp_div: -0.459 with pool__mom_20_5
- d7d0__ma_band_trend: -0.748 with c183__reversal_5
- e62e__directional_impact: +0.707 with c183__ma_trend_120
- pool__low_vol_mom: +0.906 with c183__ma_trend_120
- pool__mom_20_5: -0.459 with cc80__vp_div
