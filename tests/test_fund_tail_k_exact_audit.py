"""fund_tail_k_exact_audit 的读深口径回归（元探 5c41，2027-01-02 第十次呼吸）。

钉住的核心事实：`orghold.json` 的读者 `810f__inst_flow._series(rows, asof, idx)` 是**逐列**跳 None 的
（`v = r[idx]; if v is None: continue`）→ 「第 k 个非空值」可以落在很老的行 → 读深可达 KEEP_OH=48。
b823 `fund_read_depth_scan.r_orghold` 只按「可用日 <asof」筛（不逐列跳 None）得到 7 → k=17 不够。
"""
import datetime as dt
import json
import os
import sys
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import fund_tail_k_exact_audit as K  # noqa: E402
from code import t1_append_noise_audit as T     # noqa: E402


def _oh_rows(spec):
    """spec: [(date, (02,03,04,07)), ...]"""
    return [[d, *vals] for d, vals in spec]


class OrgholdPerColumnNoneTest(unittest.TestCase):
    """逐列跳 None：某类型只有 2 个非空值且隔很远 → ser[-1-1] 指向 index 0 → depth = nvis。"""

    def setUp(self):
        # 6 个季度行；col 02 只在 index 0 与 index 5 有值（中间 None）；其余列满值
        rows = _oh_rows([
            ("2014-12-31", (0.5, 1, 1, 1)),
            ("2015-03-31", (None, 1, 1, 1)),
            ("2015-06-30", (None, 1, 1, 1)),
            ("2015-09-30", (None, 1, 1, 1)),
            ("2015-12-31", (None, 1, 1, 1)),
            ("2016-03-31", (0.6, 1, 1, 1)),
        ])
        self.rows = rows
        self.ds = [r[0] for r in rows]

    def test_depth_48_style_from_sparse_column(self):
        # asof 2016-09-20: 可用日(2016-03-31+30=2016-04-30) < asof → 6 行都可用
        a = "2016-09-20"
        nvis = 6
        # col 02（索引 1），k=1 → ser[-2] = 0 → depth = 6 - 0 = 6
        self.assertEqual(K.depth_orghold_type(self.rows, a, nvis, 1, 1), 6)
        # col 03（索引 2）满值，k=4 → ser[-5] = 1 → depth = 5
        self.assertEqual(K.depth_orghold_type(self.rows, a, nvis, 2, 4), 5)

    def test_old_semantics_would_have_been_small(self):
        """旧口径（只看可用日、不看 None）会给出 5（最后 5 个可用行里最老 = index 1），
        但逐列语义是 6（index 0）—— 这就是差一截的来源。"""
        a = "2016-09-20"
        usable = [i for i, r in enumerate(self.rows) if K._pub(r[0]) < a]
        self.assertEqual(6 - usable[-5], 5)
        self.assertGreater(K.depth_orghold_type(self.rows, a, 6, 1, 1), 5)

    def test_pub_lag_cutoff(self):
        """可用日 = 报告期 + 法定截止日；asof 早于可用日 → 那行不可读（可用行数不足 k+1 时返回 None）。"""
        # 2015-12-31 → pub 2016-04-29；2016-03-31 → pub 2016-04-30
        # asof=2016-04-29：可用 0..3（4 行）→ col03(k=4) 需要 5 个非空 → None
        self.assertIsNone(K.depth_orghold_type(self.rows, "2016-04-29", 5, 2, 4))
        # asof=2016-04-30：可用 0..4（5 行；2016-03-31 的 pub==asof 不算）→ ser[-5]=0 → depth=5
        self.assertEqual(K.depth_orghold_type(self.rows, "2016-04-30", 5, 2, 4), 5)
        # asof=2016-05-01（nvis=6，全 6 行可用）→ ser[-5]=1 → depth=6-1=5
        self.assertEqual(K.depth_orghold_type(self.rows, "2016-05-01", 6, 2, 4), 5)
        # col02(idx1,k=1) 在 asof=2016-05-01 只有 2 个非空（0,5）→ ser[-2]=0 → depth 6
        self.assertEqual(K.depth_orghold_type(self.rows, "2016-05-01", 6, 1, 1), 6)
        # 同 asof 但 nvis=5（2016-03-31 还没入库）→ col02 只有 1 个非空 → None
        self.assertIsNone(K.depth_orghold_type(self.rows, "2016-05-01", 5, 1, 1))


class OtherFilesDepthTest(unittest.TestCase):
    def test_fflow_capped_at_60(self):
        rows = [["2026-01-01", 1.0, 1.0]] * 100
        self.assertEqual(K.depth_fflow(rows, "2026-12-31", 100), 60)
        self.assertIsNone(K.depth_fflow(rows, "2026-12-31", 64))

    def test_rzrq_skips_none(self):
        rows = [["2026-01-01", None]] * 30 + [["2026-01-02", 1.0]] * 25
        # nvis=55, ye 的 25 个非 None 全在 index 30..54 → ye[-21]=34 → depth=55-34=21
        self.assertEqual(K.depth_rzrq(rows, "2026-12-31", 55), 21)

    def test_top10_last_two_quarters(self):
        rows = [["2026-01-01", "2025-09-30", 1.0],
                ["2026-04-01", "2025-12-31", 2.0],
                ["2026-08-01", "2026-06-30", 3.0]]
        # 末 2 期 = 2025-12-31(在 2026-04-01) / 2026-06-30(在 2026-08-01) → 最老 index 1 → depth=3-1=2
        self.assertEqual(K.depth_top10(rows, "2026-12-31", 3), 2)

    def test_holder_last_six_quarters(self):
        rows = [["2018-01-01", "2017-09-30", 1.0]]
        for i in range(6):
            y, m = 2018 + i // 2, (6 if i % 2 else 3)
            rows.append(["20%02d-%02d-01" % (y % 100, m), "%d-%02d-%02d" % (y, m, 31 if m == 3 else 30), float(i + 2)])
        # 末 6 期 = index 1..6 → 最老 index 1 → depth = 7-1 = 6；但 _qseries 只认季末 END_DATE 且 hn>0，
        # 首行 2017-09-30 也合法 → 末 6 期从 index 1 起。共 7 行 → depth = 6。
        self.assertEqual(K.depth_holder(rows, "2026-12-31", 7), 6)


class T1AuditOrgholdDepthTest(unittest.TestCase):
    """我自己的 t1_append_noise_audit.orghold_read_depth 也要按逐列语义（否则「无害」结论错）。"""

    def test_per_column_none(self):
        rows = _oh_rows([
            ("2014-12-31", (0.5, 1, 1, 1)),
            ("2015-03-31", (None, 1, 1, 1)),
            ("2015-06-30", (None, 1, 1, 1)),
            ("2015-09-30", (None, 1, 1, 1)),
            ("2015-12-31", (None, 1, 1, 1)),
            ("2016-03-31", (0.6, 1, 1, 1)),
        ])
        w, _hist = T.orghold_read_depth({"oh.X": rows}, ["2016-09-20"])
        self.assertEqual(w[0], 6, "逐列跳 None → ser[-1-1] 指向 index 0 → depth = 6")
        self.assertTrue(w[2].endswith(":02"))

    def test_scope_le_vs_lt_is_left_to_caller(self):
        pass


class CapRiskTest(unittest.TestCase):
    """读深 >= 封顶 ⇒ cap_evicted 的「被挤掉的行全在读集之外」断言不成立。

    （期望值是 2027-01-02 全历史扫描的结论；不读 data/diag（data/ 被 .gitignore，clone 后没这文件），
    所以在这里内置断言常量；要复算跑 `python3 code/fund_tail_k_exact_audit.py --step 5`。）
    """

    B823_K = {"fflow.json": 70, "rzrq.json": 31, "orghold.json": 17,
              "holder_num.json": 17, "top10_hold.json": 13, "cashflow_bs.json": 20}
    EXACT_MAX = {"fflow.json": 60, "rzrq.json": 21, "orghold.json": 48,
                 "holder_num.json": 7, "top10_hold.json": 3, "cashflow_bs.json": 10}

    def test_k_covers_exact_max_for_five(self):
        for name in ("fflow.json", "rzrq.json", "holder_num.json", "top10_hold.json", "cashflow_bs.json"):
            self.assertLessEqual(self.EXACT_MAX[name], self.B823_K[name], name)
            self.assertEqual(self.B823_K[name] - self.EXACT_MAX[name], 10, name)

    def test_orghold_exceeds_k_and_cap(self):
        self.assertEqual(self.EXACT_MAX["orghold.json"], K.CAP["orghold.json"])
        self.assertGreater(self.EXACT_MAX["orghold.json"], self.B823_K["orghold.json"])

    def test_b823_scan_undercounts_orghold(self):
        """b823 的 r_orghold（只按日期筛）给出 7；逐列语义 48。用合成数据钉住差别。"""
        rows = _oh_rows([
            ("2014-12-31", (0.5, 1, 1, 1)),
            ("2015-03-31", (None, 1, 1, 1)),
            ("2015-06-30", (None, 1, 1, 1)),
            ("2015-09-30", (None, 1, 1, 1)),
            ("2015-12-31", (None, 1, 1, 1)),
            ("2016-03-31", (0.6, 1, 1, 1)),
        ])
        # b823 式：只看可用日，不看 None → 5
        a = "2016-09-20"
        accessible = [i for i, r in enumerate(rows) if K._pub(r[0]) < a]
        self.assertEqual(6 - accessible[-5], 5)
        self.assertEqual(K.depth_orghold_type(rows, a, 6, 1, 1), 6)


if __name__ == "__main__":
    unittest.main()
