"""orghold_evict_sensitivity 的分类口径回归（元工 be32，2027-01-02 §18）。

钉住：读者 `810f__inst_flow._series` 逐列跳 None → 读行可以是 index 0；工具按「单次挤出 index 0
对读行的影响」分 READS_INDEX0 / EVICT1 / DEEP>17 / SAFE，且与真实 signal.py 反事实一致
（反事实部分要源树，只在 STOCK_LIVE_HOME 可读时跑，否则 skip）。
"""
import json
import os
import shutil
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import orghold_evict_sensitivity as E  # noqa: E402

SRC = os.environ.get("STOCK_LIVE_HOME", "/data/share/stock-live")
HAVE_SRC = os.path.isfile(os.path.join(SRC, "cache", "fund", "orghold.json"))


def _rows(spec):
    """spec: [(REPORT_DATE, (02,03,04,07)), ...] → orghold 行（5 列）。"""
    return [[d, *v] for d, v in spec]


def _qdates(n, end="2026-09-30"):
    """从 end 往前 n 个季度末（升序）。"""
    y, m = int(end[:4]), int(end[5:7])
    out = []
    for _ in range(n):
        out.append("%04d-%02d-%s" % (y, m, {3: "31", 6: "30", 9: "30", 12: "31"}[m]))
        m -= 3
        if m == 0:
            m = 12
            y -= 1
    return sorted(out)


class ReadRowsTest(unittest.TestCase):
    def test_per_column_skip_none_reaches_index0(self):
        # 6 行；col 02 只在 index 0 与 index 5 有值 → ser[-2] = index 0
        ds = _qdates(6)
        rows = _rows([(ds[i], (0.5 if i in (0, 5) else None, 1, 1, 1)) for i in range(6)])
        # asof 让全部可用：最后一个季度 2026-09-30 + 31 天 = 2026-10-31 < asof
        rr, nvis = E.read_rows(rows, "2026-12-31")
        self.assertEqual(nvis, 6)
        self.assertEqual(rr["02"], (5, 0))
        self.assertEqual(rr["03"], (5, 1))   # 满值 k=4 → ser[-5]=index 1

    def test_pub_lag_excludes_recent_quarter(self):
        ds = _qdates(6)
        rows = _rows([(d, (1, 1, 1, 1)) for d in ds])
        # asof=2026-10-01：2026-09-30 行 pub=2026-10-31 ≥ asof → 不进 ser；但 nvis 按 date<asof 数（=6，
        # 与快照可见行口径一致，是深度基准）；2026-06-30 行 pub=2026-08-31 < asof → 最新可读 = index 4
        rr, nvis = E.read_rows(rows, "2026-10-01")
        self.assertEqual(nvis, 6)
        self.assertEqual(rr["07"], (4, 3))   # k=1：最新可读 index 4，上一季 index 3
        self.assertEqual(rr["03"], (4, 0))   # k=4：ser=[0..4] → ser[-5]=0

    def test_insufficient_components_dropped(self):
        ds = _qdates(6)
        # col 03 只有 3 个非空 → k=4 不够 → 不在 rr
        rows = _rows([(ds[i], (1, (1 if i < 3 else None), 1, 1)) for i in range(6)])
        rr, _ = E.read_rows(rows, "2026-12-31")
        self.assertNotIn("03", rr)
        self.assertIn("02", rr)


class ClassifyTest(unittest.TestCase):
    def _oh(self, n, col02_at):
        ds = _qdates(n)
        return {d: [(1 if (i in col02_at) else None), 1, 1, 1] for i, d in enumerate(ds)}

    def test_reads_index0(self):
        ds = _qdates(20)
        # col 02 只在 index 0 与 19 有值 → ser[-2] = 0
        rows = _rows([(ds[i], ((0.5 if i in (0, 19) else None), 1, 1, 1)) for i in range(20)])
        c = E.classify({"x": rows}, "2026-12-31")
        self.assertEqual(c["x"]["class"], "READS_INDEX0")
        self.assertEqual(c["x"]["reads_index0"], ["02"])

    def test_evict1(self):
        ds = _qdates(20)
        # col 02 在 index 1 与 18、19 有值 → ser = [1,18,19] → ser[-2]=18（在窗内）；
        # 要让读行==index 1：col 02 只在 1 与 19 有值 → ser[-2]=1
        rows = _rows([(ds[i], ((0.5 if i in (1, 19) else None), 1, 1, 1)) for i in range(20)])
        c = E.classify({"x": rows}, "2026-12-31")
        self.assertEqual(c["x"]["class"], "EVICT1")

    def test_safe_when_all_reads_in_tail(self):
        ds = _qdates(20)
        rows = _rows([(ds[i], (1, 1, 1, 1)) for i in range(20)])
        c = E.classify({"x": rows}, "2026-12-31")
        # col 03 k=4 → ser[-5] = 15；nvis=20 → 20-15=5 ≤ 17 → SAFE
        self.assertEqual(c["x"]["class"], "SAFE")

    def test_deep_when_back_read_beyond_tail(self):
        ds = _qdates(30)
        # col 03 只在 index 0,1,2,3,4 与 29 有值 → ser[-5] = 0 → READS_INDEX0；
        # 改成 index 5..9 + 29 → ser[-5]=5, nvis=30 → 深度 25 >17 → DEEP>17
        rows = _rows([(ds[i], (1, (1 if (5 <= i <= 9 or i == 29) else None), 1, 1)) for i in range(30)])
        c = E.classify({"x": rows}, "2026-12-31")
        self.assertEqual(c["x"]["class"], "DEEP>17")


class FutureQuarterTest(unittest.TestCase):
    def test_next_quarter(self):
        self.assertEqual(E._future_quarter([["2026-09-30", 1, 1, 1, 1]]), "2026-12-31")
        self.assertEqual(E._future_quarter([["2026-12-31", 1, 1, 1, 1]]), "2027-03-31")


@unittest.skipUnless(HAVE_SRC, "需要 stock-live 源树")
class LiveCounterfactualTest(unittest.TestCase):
    """真实 signal.py 反事实：READS_INDEX0 的股票单独弹出 index 0 → 810f__ind_instflow 全体改分。"""

    def test_single_eviction_changes_scores(self):
        ctx_p = os.path.join(SRC, "state", "ctx", "ctx_2026-12-31.json")
        if not os.path.isfile(ctx_p):
            self.skipTest("缺 ctx_2026-12-31.json")
        with open(ctx_p, encoding="utf-8") as f:
            ctx = json.load(f)
        with open(os.path.join(SRC, "cache", "fund", "orghold.json"), encoding="utf-8") as f:
            oh = json.load(f)["oh"]
        cls = E.classify(oh, "2026-12-31")
        cands = [s for s in ctx["universe"] if cls.get(s, {}).get("class") == "READS_INDEX0"]
        self.assertTrue(cands, "asof=12-31 应至少有 1 只 universe 股票读 index 0")
        cf = E.factor_counterfactual(ctx, oh, cands[:2], SRC)
        for r, d in cf.items():
            for s, n in d.items():
                self.assertGreater(n, 0, "%s: 弹 %s 应改分" % (r, s))


if __name__ == "__main__":
    unittest.main()
