"""limit50_tail_scope_audit 的纯函数回归（元尺 b823，2027-01-02 第十一次呼吸）。"""
import os
import sys
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code import limit50_tail_scope_audit as A  # noqa: E402


class Limit50TailScopeTests(unittest.TestCase):
    def test_window_span_is_calendar_days(self):
        cal = ["2026-01-%02d" % d for d in range(1, 11)]     # 假设 10 个连续自然日
        self.assertEqual(A.window_span(cal, 3), 3)

    def test_pit_tail_excludes_notice_eq_asof_and_keeps_last_12_by_rd(self):
        rows = [{"NOTICE_DATE": "2026-%02d-01" % m, "REPORTDATE": "2025-%02d-31" % m} for m in range(1, 13)]
        rows.append({"NOTICE_DATE": "2026-12-31", "REPORTDATE": "2026-12-31"})   # ND==asof → 不进 pit
        tail, pit = A.pit_tail(rows, "2026-12-31")
        self.assertEqual(len(pit), 12)
        self.assertEqual(len(tail), 12)
        self.assertNotIn(A._key(rows[-1]), tail)

    def test_old_visible_tail_source_side_uses_notice_le_asof(self):
        """旧口径（可见集 ND<=asof 上 ND 末 9 ∪ RD 末 10）——用于对照「扩张后盖不住读集」。"""
        rows = [{"NOTICE_DATE": "2026-%02d-01" % m, "REPORTDATE": "2025-%02d-31" % m} for m in range(1, 13)]
        rows.append({"NOTICE_DATE": "2026-12-31", "REPORTDATE": "2026-12-31"})
        old = A.old_visible_tail(rows, "2026-12-31")
        self.assertIn(A._key(rows[-1]), old)      # 旧口径含 ND==asof 的行（ctx 读不到 → 假警报来源）

    def test_read_set_is_subset_of_pit_tail_when_no_ties(self):
        rows = [{"NOTICE_DATE": "2026-%02d-01" % m, "REPORTDATE": "2025-%02d-31" % m,
                 "DEDUCT_RATIO": 0.9} for m in range(1, 13)]
        tail, pit = A.pit_tail(rows, "2026-12-31")
        rs = A.read_set(sorted(pit, key=lambda r: A._rd(r))[-12:])
        self.assertTrue(rs <= tail)


if __name__ == "__main__":
    unittest.main()
