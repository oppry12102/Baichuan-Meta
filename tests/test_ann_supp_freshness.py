"""ann_supp_freshness 的回归（元工 be32，2027-01-02，§17）。

钉住五件事：
  1) 判据只看 state 文件的字段：covered_through >= asof → FRESH；< asof 且无错误 → STALE；
     errors/truncated > 0 或 backfill_pending 非空 → ERROR；文件缺/无 covered_through → UNKNOWN。
  2) ann_supp.json 的最大公告日只是旁证，**不参与判定**（最大日 < asof 也可以是 FRESH：
     周末/无公告日不能被判成「漏了」）。
  3) ERROR 压过 STALE：covered_through 没推进且当轮有错 → ERROR（看日志，不是等下一轮）。
  4) 两路取最差：一路 FRESH 一路 STALE → 总体 STALE。
  5) 只读：audit 不写盘（对源目录的文件清单+mtime 前后一致）。
"""
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import ann_supp_freshness as F  # noqa: E402


def w(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def mk_src(td, states, supp=None):
    src = os.path.join(td, "stock-live")
    w(os.path.join(src, "cache", "bars", "sh000300.json"),
      {"bars": {"2026-12-30": {"close": 1.0}, "2026-12-31": {"close": 1.0}, "2027-01-04": {"close": 1.0}}})
    for sid, st in states.items():
        w(os.path.join(src, "signals", sid, "local_state", "ann_supp_state.json"), st)
        w(os.path.join(src, "signals", sid, "local_state", "ann_supp.json"),
          supp or {"sh600000": [["2027-01-01", "关于回购股份的进展公告"]]})
    return src


class ClassifyTests(unittest.TestCase):
    def test_covered_ge_asof_is_fresh(self):
        st = {"covered_through": "2027-01-04", "last_run_at": "x", "last_window": ["a", "b"],
              "added": 3, "errors": 0, "truncated": 0, "backfilled": [], "backfill_pending": []}
        s, r = F.classify(st, "2027-01-04")
        self.assertEqual(s, "FRESH")
        self.assertTrue(any("covered_through" in x for x in r))

    def test_covered_gt_asof_is_fresh(self):
        s, _ = F.classify({"covered_through": "2027-01-05"}, "2027-01-04")
        self.assertEqual(s, "FRESH")

    def test_covered_lt_asof_without_errors_is_stale(self):
        s, r = F.classify({"covered_through": "2027-01-02", "errors": 0, "truncated": 0,
                           "backfill_pending": []}, "2027-01-04")
        self.assertEqual(s, "STALE")
        self.assertTrue(any("< asof" in x for x in r))

    def test_errors_make_it_error_even_if_covered_is_behind(self):
        s, r = F.classify({"covered_through": "2027-01-02", "errors": 3}, "2027-01-04")
        self.assertEqual(s, "ERROR")
        self.assertIn("errors=3", r)

    def test_truncated_and_backfill_pending_are_errors(self):
        self.assertEqual(F.classify({"covered_through": "2027-01-04", "truncated": 1}, "2027-01-04")[0], "ERROR")
        self.assertEqual(F.classify({"covered_through": "2027-01-04", "backfill_pending": ["sh600000"]},
                                    "2027-01-04")[0], "ERROR")
        self.assertEqual(F.classify({"covered_through": "2027-01-04", "backfilled": ["sh600000"]},
                                    "2027-01-04")[0], "FRESH")   # 回补成功只是记录，不是错

    def test_missing_or_malformed_is_unknown(self):
        self.assertEqual(F.classify(None, "2027-01-04")[0], "UNKNOWN")
        self.assertEqual(F.classify({"last_run_at": "x"}, "2027-01-04")[0], "UNKNOWN")
        self.assertEqual(F.classify([1, 2], "2027-01-04")[0], "UNKNOWN")


class AuditTests(unittest.TestCase):
    def test_two_sids_worst_wins_and_supp_max_date_is_not_a_criterion(self):
        with tempfile.TemporaryDirectory() as td:
            src = mk_src(td, {"4741__evt_first": {"covered_through": "2027-01-04"},
                              "4741__evt_subst": {"covered_through": "2027-01-02"}})
            out = F.audit("2027-01-04", src=src)
            self.assertEqual(out["files"]["4741__evt_first"]["status"], "FRESH")
            self.assertEqual(out["files"]["4741__evt_subst"]["status"], "STALE")
            self.assertEqual(out["status"], "STALE")
            # 旁证：ann_supp.json 最大公告日 2027-01-01 < asof，但 FRESH 那路仍是 FRESH
            self.assertEqual(out["files"]["4741__evt_first"]["supp"]["max_date"], "2027-01-01")
            self.assertEqual(out["files"]["4741__evt_first"]["supp"]["n_rows"], 1)

    def test_default_asof_is_last_calendar_day(self):
        with tempfile.TemporaryDirectory() as td:
            src = mk_src(td, {sid: {"covered_through": "2027-01-04"} for sid in F.SIDS})
            out = F.audit(None, src=src)
            self.assertEqual(out["asof"], "2027-01-04")
            self.assertEqual(out["status"], "FRESH")

    def test_audit_is_read_only(self):
        with tempfile.TemporaryDirectory() as td:
            src = mk_src(td, {sid: {"covered_through": "2027-01-02"} for sid in F.SIDS})
            before = {}
            for root, _, files in os.walk(src):
                for fn in files:
                    p = os.path.join(root, fn)
                    before[p] = (os.stat(p).st_mtime_ns, os.stat(p).st_size)
            out = F.audit("2027-01-04", src=src)
            self.assertEqual(out["status"], "STALE")
            after = {}
            for root, _, files in os.walk(src):
                for fn in files:
                    p = os.path.join(root, fn)
                    after[p] = (os.stat(p).st_mtime_ns, os.stat(p).st_size)
            self.assertEqual(before, after)

    def test_state_file_missing_is_unknown_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            src = mk_src(td, {})
            out = F.audit("2027-01-04", src=src)
            self.assertEqual(out["status"], "UNKNOWN")
            self.assertFalse(out["files"][F.SIDS[0]]["supp"]["available"])   # ann_supp.json 也没有 → 旁证 unavailable
            self.assertIn("state 文件缺失", out["files"][F.SIDS[0]]["reasons"][0])


if __name__ == "__main__":
    unittest.main()
