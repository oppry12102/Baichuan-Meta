"""extra_tail_bound_audit 的回归（元工 be32，2027-01-02，§16）。

钉住五件事：
  1) hk 读集深度的上界**只取决于 A 股日历**（前提：H 线只落在工作日）：
     depth = 1 + #H行∈(cal[g-30], asof] <= 1 + #工作日∈(cal[g-30], asof]。
     最老读行 = 最后一条 date<=cal[g-30] 的 H 线 → (最老读行, cal[g-30]] 内按定义无 H 行；
     STALE_DAYS 陈旧判定不放大 depth。
  2) H 股在 A 股休市日（HK-only 日，工作日）也有行 → 真实深度 > 30（k=30 无余量的根因）；
     周末 H 行会让上界失效（前提不成立）→ main() 每次都核 weekend_rows。
  3) d624/ev 读集下界 d > cal[g-100]（非交易日公告取下一交易日下标 → 超集），
     深度按**尾窗口径**（含 asof 当天行）算，比「读行数」口径多至多 1。
  4) hk 每 code KEEP=250 封顶 → 尾窗可核期限 = 250 - k 个 H 交易日。
  5) 所有函数只读、不写盘；ann_supp_state.json 的前缀恒为 sha256("[]")。
"""
import bisect
import datetime
import hashlib
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import extra_tail_bound_audit as B  # noqa: E402


def w(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def mkcal(n, start=datetime.date(2026, 1, 5)):
    """n 个连续工作日（独立实现，不复用被测函数）。"""
    out, d = [], start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += datetime.timedelta(days=1)
    return out


def wd(a, b):
    """[a, b] 的工作日数（独立实现，不复用被测函数）。"""
    n, d = 0, a
    while d <= b:
        if d.weekday() < 5:
            n += 1
        d += datetime.timedelta(days=1)
    return n


class BoundMathTest(unittest.TestCase):
    @staticmethod
    def _g(cal, asof):
        return bisect.bisect_right(cal, asof) - 1

    def test_weekday_helpers(self):
        a = datetime.date(2026, 1, 5)      # 周一
        b = datetime.date(2026, 1, 9)      # 周五
        self.assertEqual(B.weekdays_incl(a, b), 5)
        self.assertEqual(B.weekdays_excl(a, b), 4)
        self.assertEqual(B.weekdays_incl(b, b), 1)
        self.assertEqual(B.weekdays_excl(b, b), 0)

    def test_oldest_ref_index_is_g_minus_30(self):
        self.assertEqual(B.oldest_ref_index(100), 70)          # g-1-(K-1)-W = g-30
        self.assertIsNone(B.oldest_ref_index(29))
        self.assertEqual(B.oldest_ref_index(30), 0)

    def test_structural_bound_only_depends_on_a_calendar(self):
        """上界 = 1 + 工作日(cal[g-30], asof]（独立实现复算），且与 H 股日历无关。"""
        cal = mkcal(120)
        out = B.hk_structural_bound(cal)
        best = 0
        for g in range(len(cal)):
            i = B.oldest_ref_index(g)
            if i is None:
                continue
            ref = datetime.date.fromisoformat(cal[i])
            end = datetime.date.fromisoformat(cal[g])
            best = max(best, 1 + wd(ref + datetime.timedelta(days=1), end))
        self.assertEqual(out["max_bound"], best)
        self.assertEqual(out["margin"], B.HK_TAIL_K - best)

    def test_bound_does_not_depend_on_hk_calendar(self):
        """同一个 A 日历下，H 日历换成「每个工作日都开」→ 精确值不变（都等于结构上界）。"""
        cal = mkcal(120)
        all_wd = [d for d in cal]                       # H 只在 A 交易日开
        every_wd = []
        d = datetime.date.fromisoformat(cal[0])
        end = datetime.date.fromisoformat(cal[-1])
        while d <= end:
            if d.weekday() < 5:
                every_wd.append(d.isoformat())
            d += datetime.timedelta(days=1)
        asofs = [x for x in cal if B.oldest_ref_index(bisect.bisect_right(cal, x) - 1) is not None]
        a = B.hk_exact_bound(cal, all_wd, asofs)["max_bound"]
        b = B.hk_exact_bound(cal, every_wd, asofs)["max_bound"]
        self.assertEqual(b, B.hk_structural_bound(cal)["max_bound"])
        self.assertLessEqual(a, b)

    def test_exact_bound_uses_real_hk_calendar(self):
        """精确值 = 1 + #H日∈(cal[g-30], asof]；HK-only 日（工作日、A 休 H 开）会把它推高但不超过结构上界。"""
        full = mkcal(120)
        holiday = full[60]                                   # 一个工作日，A 股休市
        cal = [d for d in full if d != holiday]
        hk = sorted(set(cal) | {holiday})                    # H 股照开 → HK-only 日
        self.assertLess(datetime.date.fromisoformat(holiday).weekday(), 5)
        asofs = [d for d in cal if B.oldest_ref_index(bisect.bisect_right(cal, d) - 1) is not None]
        out = B.hk_exact_bound(cal, hk, asofs)
        want = 0
        for asof in asofs:
            g = bisect.bisect_right(cal, asof) - 1
            ref = cal[B.oldest_ref_index(g)]
            want = max(want, 1 + sum(1 for d in hk if ref < d <= asof))
        self.assertEqual(out["max_bound"], want)
        self.assertLessEqual(out["max_bound"], B.hk_structural_bound(cal)["max_bound"])
        self.assertEqual(out["asofs_over_tail_k"], 0)
        # 只在 A 交易日开的 H 日历 → 精确值更小（HK-only 日确实推高了深度）
        self.assertLess(B.hk_exact_bound(cal, sorted(cal), asofs)["max_bound"], want)

    def test_bound_assumption_violated_by_weekend_rows(self):
        """前提不成立时（周末也有 H 行）精确值可以超过结构上界 → 这就是 main() 要核 weekend_rows 的原因。"""
        cal = mkcal(120)
        hk = sorted(set(cal) | {"2026-01-17", "2026-01-18"})     # 周六/周日 H 行（现实里没有）
        asofs = [d for d in cal if B.oldest_ref_index(bisect.bisect_right(cal, d) - 1) is not None]
        exact = B.hk_exact_bound(cal, hk, asofs)["max_bound"]
        self.assertGreater(exact, B.hk_structural_bound(cal)["max_bound"])
        weekend = sum(1 for d in hk if datetime.date.fromisoformat(d).weekday() >= 5)
        self.assertEqual(weekend, 2)

    def test_oldest_read_row_is_last_h_row_le_cal_g_minus_30(self):
        """depth = 1 + #H行∈(cal[g-30], asof]：最老读行再早也不放大 depth（(hd, cal[g-30]] 内无 H 行）。"""
        cal = mkcal(120)
        asof = cal[-1]
        g = bisect.bisect_right(cal, asof) - 1
        ref = cal[B.oldest_ref_index(g)]
        # H 行：cal[g-30] 之前有一根很老的（陈旧），之后每个工作日一根
        old = (datetime.date.fromisoformat(cal[0]) - datetime.timedelta(days=30)).isoformat()
        ds = [old] + [d for d in cal if d > ref]
        hk = {"00001": {"dates": ds, "closes": [1.0] * len(ds)}}
        out = B.hk_observed_depth(cal, hk, [asof])
        self.assertEqual(out["max_depth"], 1 + sum(1 for d in ds if ref < d <= asof))


class HkDepthTest(unittest.TestCase):
    def setUp(self):
        # 60 个 A 股交易日（工作日），中间夹 3 个 HK-only 日
        days, d = [], datetime.date(2026, 1, 5)
        while len(days) < 60:
            if d.weekday() < 5:
                days.append(d.isoformat())
            d += datetime.timedelta(days=1)
        self.cal = days
        self.hk_only = ["2026-02-14", "2026-02-15", "2026-02-16"]      # 周六/周日/周一（A 股无）
        self.hk = {"00001": {"dates": sorted(set(days) | set(self.hk_only)),
                             "closes": [1.0] * len(sorted(set(days) | set(self.hk_only)))}}

    def test_hk_only_days_inflate_observed_depth(self):
        out = B.hk_observed_depth(self.cal, self.hk, self.cal)
        self.assertGreater(out["max_depth"], 30)          # k=30 必漏
        self.assertLessEqual(out["max_depth"], B.HK_TAIL_K)

    def test_observed_depth_matches_manual_bisect(self):
        asof = self.cal[-1]
        g = bisect.bisect_right(self.cal, asof) - 1
        ds = self.hk["00001"]["dates"]
        n = bisect.bisect_right(ds, asof)
        need = set()
        for back in range(B.K_PERIODS):
            idx = g - back
            if idx - B.W_A - 1 < 0:
                continue
            for dd in (self.cal[idx - 1], self.cal[idx - 1 - B.W_A]):
                i = bisect.bisect_right(ds, dd) - 1
                if i >= 0:
                    need.add(i)
        self.assertEqual(B.hk_observed_depth(self.cal, self.hk, [asof])["max_depth"], n - min(need))

    def test_eviction_horizon_is_keep_minus_k(self):
        hkdates = sorted(set(self.cal) | set(self.hk_only))
        out = B.hk_eviction_horizon(hkdates, keep=250, k=40, asof=self.cal[-1])
        self.assertEqual(out["horizon_hk_trading_days"], 210)
        self.assertGreater(out["approx_calendar_days"], 200)


class EvDepthTest(unittest.TestCase):
    def test_tail_window_depth_includes_asof_row(self):
        with tempfile.TemporaryDirectory() as td:
            cal = mkcal(150)
            # 每天一行；asof 当天也有一行（尾窗口径要含它，读行口径不含）
            rows = [[d, "inquiry", -1] for d in cal]
            w(os.path.join(td, "sh600000.json"), {"ev": rows})
            out = B.ev_depth_scan(cal, td, tail_k=120)
            self.assertEqual(out["n_files"], 1)
            # 最老读行 d > cal[g-100]；深度 = #行 date<=asof − #行 date<=cal[g-100]
            worst = 0
            for g in range(100, len(cal)):
                asof = cal[g]
                n = bisect.bisect_right(cal, asof)
                lo = bisect.bisect_right(cal, cal[g - 100])
                worst = max(worst, n - lo)
            self.assertEqual(out["max_depth"], worst)
            self.assertEqual(out["max_depth"], 100)              # 99 个窗口内交易日 + asof 当天行
            self.assertEqual(out["max_read_rows"], 99)          # 读行口径不含 asof 当天行
            self.assertEqual(out["n_over_tail_k"], 0)

    def test_read_window_lower_bound_is_exclusive_of_cal_g_minus_100(self):
        """读集下界 d > cal[g-100]（**不含** cal[g-100] 当天）：钉住超集口径。

        两路都要求 j >= g-99（j = 公告日对应交易日下标；非交易日公告取**下一交易日**下标）：
          * 交易日公告 d：j = index(d) >= g-99 ⇔ d >= cal[g-99]；
          * 非交易日公告 d：j = bisect_left(cal, d) >= g-99 ⇔ d > cal[g-100]。
        并集（超集）= d > cal[g-100]。日历取 101 个交易日、起点为周五 → 只有 g=100 一个 asof：
        cal[g-100] = cal[0]（周五），cal[g-99] = cal[1]（周一），中间夹周末。
        """
        with tempfile.TemporaryDirectory() as td:
            cal = mkcal(101, start=datetime.date(2026, 1, 2))
            self.assertEqual(datetime.date.fromisoformat(cal[0]).weekday(), 4)      # 周五
            self.assertEqual(datetime.date.fromisoformat(cal[1]).weekday(), 0)      # 周一
            sat = (datetime.date.fromisoformat(cal[0]) + datetime.timedelta(days=1)).isoformat()
            cases = [([cal[0]], 0),                    # d = cal[g-100] → 在读集外
                     ([sat], 1),                       # 非交易日公告（下一交易日 = cal[g-99]）→ 在内
                     ([cal[1]], 1)]                    # d = cal[g-99] → 在内
            for rows, want in cases:
                w(os.path.join(td, "sh600000.json"), {"ev": [[d, "warn", -1] for d in rows]})
                r = B.ev_depth_scan(cal, td, tail_k=60)
                self.assertEqual((r["max_depth"], r["max_read_rows"], r["n_over_tail_k"]),
                                 (want, want, 0), rows)

    def test_over_tail_k_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            cal = mkcal(150)
            # 同一个交易日多行（不同类型）→ 深度可超过 tail_k
            rows = []
            for d in cal:
                for t in ("inquiry", "penalty", "warn", "invest"):
                    rows.append([d, t, -1])
            w(os.path.join(td, "sh600000.json"), {"ev": rows})
            out = B.ev_depth_scan(cal, td, tail_k=60)
            self.assertGreater(out["n_over_tail_k"], 0)
            self.assertGreater(out["max_depth"], 60)


class ReadOnlyTest(unittest.TestCase):
    def test_nothing_is_written(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "stock-live")
            share = td
            w(os.path.join(src, "cache/bars/sh000300.json"),
              {"bars": {"2026-01-05": {"close": 1.0}, "2026-01-06": {"close": 1.0}}})
            w(os.path.join(src, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
              {"00001": {"dates": ["2026-01-05", "2026-01-06"], "closes": [1.0, 1.0]}})
            w(os.path.join(share, "d624/ev/sh600000.json"), {"ev": [["2026-01-05", "warn", -1]]})
            w(os.path.join(src, "cache/fund/x.json"), {"sh600000": [["2026-01-05", 1.0]]})
            before = sorted(os.path.relpath(os.path.join(r, f), td)
                            for r, _, fs in os.walk(td) for f in fs)
            old_src, old_share = B.SRC, B.SHARE
            try:
                B.SRC, B.SHARE = src, share
                cal = B.load_cal(src)
                B.hk_structural_bound(cal)
                with open(os.path.join(
                        src, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
                        encoding="utf-8") as f:
                    hk = json.load(f)
                B.hk_observed_depth(cal, hk, cal)
                B.ev_depth_scan(cal, os.path.join(share, "d624", "ev"))
                B.fund_visible_recount(os.path.join(src, "cache", "fund"), "2026-01-06")
            finally:
                B.SRC, B.SHARE = old_src, old_share
            after = sorted(os.path.relpath(os.path.join(r, f), td)
                           for r, _, fs in os.walk(td) for f in fs)
            self.assertEqual(before, after)

    def test_fund_visible_recount_counts_date_le_asof(self):
        with tempfile.TemporaryDirectory() as td:
            w(os.path.join(td, "flat.json"), {"sh600000": [["2026-01-05", 1.0], ["2026-01-07", 2.0]],
                                              "sh600001": [["2026-01-07", 3.0]]})
            w(os.path.join(td, "nested.json"), {"generated": "x",
                                                "ff": {"sh600000": [["2026-01-05", 1.0]]},
                                                "ind": {"sh600000": "银行"}})
            out = B.fund_visible_recount(td, "2026-01-06")
            self.assertEqual(out["flat.json"], 1)
            self.assertEqual(out["nested.json"], 1)      # 字符串映射不是行，不计

    def test_ann_supp_state_prefix_is_empty_list(self):
        with tempfile.TemporaryDirectory() as td:
            src = os.path.join(td, "stock-live")
            for sid in ("4741__evt_first", "4741__evt_subst"):
                w(os.path.join(src, "signals", sid, "local_state", "ann_supp_state.json"),
                  {"covered_through": "2027-01-02", "last_run_at": "2027-01-02T08:48:27+0800"})
            out = B.ann_supp_state_audit("2026-12-31", src=src)
            for sid, st in out["files"].items():
                self.assertTrue(st["prefix_is_empty_list"], sid)
                self.assertEqual(st["prefix_n_rows"], 0)
                self.assertEqual(st["prefix_sha256"], hashlib.sha256(b"[]").hexdigest())
                self.assertEqual(st["covered_through"], "2027-01-02")


if __name__ == "__main__":
    unittest.main()
