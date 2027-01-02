# -*- coding: utf-8 -*-
"""orghold_wave_decompose（be32 §19）的测试：一波封顶挤出的改分归因 DIRECT / SPILL / NEXT_WAVE。"""
import json
import os
import sys
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if LAB not in sys.path:
    sys.path.insert(0, LAB)
from code import orghold_wave_decompose as w  # noqa: E402
from code.orghold_evict_sensitivity import read_rows  # noqa: E402

ASOF = "2026-12-31"
QE = ["03-31", "06-30", "09-30", "12-31"]
_LAG = {"03-31": 30, "06-30": 62, "09-30": 31, "12-31": 120}


def _pub(d):
    import datetime as dt
    return (dt.date.fromisoformat(d) + dt.timedelta(days=_LAG[d[5:10]])).isoformat()


def qdates(n, end_year=2026):
    """n 个季度末，升序；最末是 end_year-09-30（pub=end_year-10-31 < asof），全部可被读者看到。"""
    out = []
    y, q = end_year, 2          # 从 2026-09-30 往前
    for _ in range(n):
        out.append("%d-%s" % (y, QE[q]))
        q -= 1
        if q < 0:
            q = 3
            y -= 1
    out.sort()
    assert all(_pub(d) < ASOF for d in out), out[-3:]
    return out


def rows_all(dates, v02, v03=None, v04=None, v07=None):
    return [[d, v02, v03, v04, v07] for d in dates]


class TestWaveDecompose(unittest.TestCase):
    def test_direct_when_kback_row_is_index0(self):
        """02 列只有 2 个非空（index 0,1）且 k=1 → 弹 index0 后 ser[-1-k] 变 → DIRECT['02']。"""
        ds = qdates(48)
        rows = rows_all(ds, None)
        rows[0][1] = 1.0
        rows[1][1] = 2.0
        dec = w.decompose({"sh600000": rows}, ASOF)
        self.assertEqual(dec["sh600000"]["class"], "DIRECT")
        self.assertEqual(dec["sh600000"]["types"], ["02"])

    def test_none_when_not_at_cap(self):
        """不足 48 行 → 追加幻影行后不截断 → 读行不动 → NONE。"""
        ds = qdates(30)
        rows = rows_all(ds, 1.0, 2.0, 3.0, 4.0)
        dec = w.decompose({"sh600000": rows}, ASOF)
        self.assertEqual(dec["sh600000"]["class"], "NONE")

    def test_direct_only_when_kback_row_itself_is_popped(self):
        """对照：48 行全非空且**值全相等** → 弹 index0 不改任何读行对（kback 仍指同一 (date,value)）→ NONE。
        说明 DIRECT 的判据是「读行的 (date,value) 对变了」，不是「行数变了」。"""
        ds = qdates(48)
        rows = rows_all(ds, 1.0, 2.0, 3.0, 4.0)
        dec = w.decompose({"sh600000": rows}, ASOF)
        self.assertEqual(dec["sh600000"]["class"], "NONE")

    def test_direct_needs_kback_at_index0(self):
        """48 行全非空、值逐季不同 → 读行按**日期**取（ser[-1-k] 落在 2026-06-30 那行，不是 index0）
        → 弹 index0 不改任何读行对 → NONE。DIRECT 的充要条件是「某列的 kback 行就是 index0」。"""
        ds = qdates(48)
        rows = [[d, 1.0 + i, 2.0 + i, 3.0 + i, 4.0 + i] for i, d in enumerate(ds)]
        dec = w.decompose({"sh600000": rows}, ASOF)
        self.assertEqual(dec["sh600000"]["class"], "NONE")

    def test_direct_when_kback_is_index0_even_if_dense(self):
        """03 列 k=4：非空只在 index 0..4 → ser[-5]=index0 → 弹出后变 → DIRECT['03']。"""
        ds = qdates(48)
        rows = rows_all(ds, None)
        for i in range(5):
            rows[i][2] = 1.0 + i          # 03 列 = idx 2
        dec = w.decompose({"sh600000": rows}, ASOF)
        self.assertEqual(dec["sh600000"]["class"], "DIRECT")
        self.assertEqual(dec["sh600000"]["types"], ["03"])

    def test_apply_wave_pops_oldest(self):
        ds = qdates(48)
        rows = rows_all(ds, 1.0)
        out = w.apply_wave({"sh600000": rows}, n=1)
        self.assertEqual(len(out["sh600000"]), 48)
        self.assertEqual(out["sh600000"][0][0], ds[1])          # 最老那行被弹
        self.assertEqual(out["sh600000"][-1], w.PHANTOM)        # 末尾是幻影行

    def test_next_wave_flags_index1_reader(self):
        """02 列非空在 index 1,2 → 读 (2,1) → 本次不动、下次挤出动 → NEXT_WAVE['02']。"""
        ds = qdates(48)
        rows = rows_all(ds, None)
        rows[1][1] = 1.0
        rows[2][1] = 2.0
        nxt = w.next_wave({"sh600000": rows}, ASOF)
        self.assertEqual(nxt, {"sh600000": ["02"]})
        # index 0 也非空 → 现在就读 (2,1)? 不：k=1 → (2,1)；index0 非空 → 读 (2,1) 仍成立 → 仍是 NEXT_WAVE
        # 若读行含 index 0 → 不算 NEXT_WAVE（已是本波 DIRECT）
        rows[0][1] = 0.5
        # 现在 ser=[0,1,2] → 读 (2,1) → 不含 0 → 仍 NEXT_WAVE
        self.assertEqual(w.next_wave({"sh600000": rows}, ASOF), {"sh600000": ["02"]})

    def test_phantom_row_is_invisible_to_reader(self):
        """幻影行 date=2099 → pub>=asof → 读者不读；它只占位挤出。"""
        ds = qdates(48)
        rows = rows_all(ds, 1.0, 2.0, 3.0, 4.0)
        rr_base, _ = read_rows(rows, ASOF)
        rr_w, _ = w.read_rows(w.apply_wave({"sh600000": rows})["sh600000"], ASOF)
        self.assertEqual(set(rr_base), set(rr_w))
        for t in rr_base:
            a = (rows[rr_base[t][0]][0], rows[rr_base[t][1]][0])
            b = (w.apply_wave({"sh600000": rows})["sh600000"][rr_w[t][0]][0],
                 w.apply_wave({"sh600000": rows})["sh600000"][rr_w[t][1]][0])
            # 弹掉 index0 后 kback 指到的日期是「更新的一个季度」（值变）——不是幻影
            self.assertNotEqual(b[1], "2099-12-31")

    def test_factor_counterfactual_on_synthetic(self):
        """真实 signal.py 在合成数据上：到顶 2 只 + 不满 20 只 → factor 返回 {} → 不改分（工具不崩）。"""
        oh = {}
        ds = qdates(48)
        for i in range(3):
            oh["sh60000%d" % i] = rows_all(ds, 1.0 + i, 2.0, 3.0, 4.0)
        res = w.factor_all({"base": oh, "wave": w.apply_wave(oh)}, ASOF, ["sh600000", "sh600001", "sh600002"])
        # 合成 universe 只有 3 只 → len(comp)<20 → factor 返回 {} → 两边都无分 → Δ 为空
        self.assertEqual(res, {"810f__inst_flow": {}, "810f__ind_instflow": {}})
        self.assertIsInstance(res, dict)


if __name__ == "__main__":
    unittest.main()
