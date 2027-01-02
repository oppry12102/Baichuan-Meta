"""t1_append_noise_audit 的回归（元探 5c41，2027-01-02）。

钉住四件事（都不碰真源，全部用合成树）：
  1) **T+1 追加**：日频文件在 asof 日 22:15 缺 asof 当日行、次日刷新补上 → 现行 scope（date<=asof）
     的 prefix 必变，提议 scope（date<asof）的 prefix 不变。
  2) **封顶挤出**：已到顶的 symbol 每次刷新挤出最老一行 → 两种 scope 的 prefix 都变，
     但 per-symbol 尾窗（k = 读深 + 10）不变 —— 这正是「多报但不漏报」与「读者读集」的分界。
  3) **分类复刻** drift_check 的路由：无尾窗组行数减少 → deep_changed(no_tail)；
     WINDOW_EVICTS_BENIGN 组行数减少且尾窗不变 → prefix_sliding_only；尾窗变 → tail_changed。
  4) **只读**：audit 全程不在 src 下写任何文件。
"""
import json
import os
import sys
import tempfile
import unittest

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, LAB)
from code import t1_append_noise_audit as T  # noqa: E402


def w(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


class FundScopeTest(unittest.TestCase):
    """fflow 形态：{generated, ff:{sym:[[date, a, b], ...]}}，KEEP_FF=320 封顶。"""

    ASOF = "2026-12-31"

    def _parts(self, n_rows=5, sym="sh600000"):
        rows = [["2026-12-%02d" % (20 + i), 1.0 + i, 2.0 + i] for i in range(n_rows)]
        return {f"ff.{sym}": rows}

    def test_t1_append_changes_le_scope_only(self):
        base = self._parts()                      # 止于 2026-12-24
        spec = dict(T.FUND_SPECS["fflow.json"], cap=None)
        nxt, n_app, n_ev, _ = T.fund_refresh(base, self.ASOF, spec, day=1)
        self.assertEqual(n_app, 1)
        self.assertEqual(n_ev, 0)
        a_le = T.fund_fingerprint(base, self.ASOF, strict=False)
        b_le = T.fund_fingerprint(nxt, self.ASOF, strict=False)
        a_lt = T.fund_fingerprint(base, self.ASOF, strict=True)
        b_lt = T.fund_fingerprint(nxt, self.ASOF, strict=True)
        self.assertNotEqual(a_le["sha256"], b_le["sha256"], "date<=asof 必须看见 asof 当日行")
        self.assertEqual(a_lt["sha256"], b_lt["sha256"], "date<asof 不该看见 asof 当日行")
        self.assertEqual(b_le["last_date"], self.ASOF)
        self.assertEqual(a_lt["last_date"], "2026-12-24")

    def test_cap_eviction_changes_prefix_but_not_tail(self):
        """已到顶的 symbol 每次刷新挤出最老一行 → prefix 必变（两种 scope），但尾窗不变。

        按真实比例造数：fflow KEEP_FF=320、mainflow 读深 60 → per-symbol 尾窗 k=70。
        第 1 次刷新（day=1）同时带 T+1 追加：现行 scope（date<=asof）下追加的那行 date==asof
        **落在尾窗里** → 尾窗也变（e2e 里 hk 报 tail_changed 的是同一机制）；提议 scope（date<asof）下尾窗不变。
        第 2 次刷新（day=2）只有挤出：两种 scope 下尾窗都不该变。
        """
        cap, tail_k = 320, 70
        rows = [["2026-%02d-%02d" % (1 + i // 28, 1 + i % 28), 1.0 + i, 2.0 + i] for i in range(cap)]
        base = {"ff.sh600000": rows}               # 已到顶（320 行）
        spec = dict(T.FUND_SPECS["fflow.json"], cap=cap)

        d1, n_app, n_ev, n_ev_vis = T.fund_refresh(base, self.ASOF, spec, day=1)
        self.assertEqual((n_app, n_ev, n_ev_vis), (1, 1, 1))
        a_le = T.fund_fingerprint(base, self.ASOF, strict=False)
        b_le = T.fund_fingerprint(d1, self.ASOF, strict=False)
        a_lt = T.fund_fingerprint(base, self.ASOF, strict=True)
        b_lt = T.fund_fingerprint(d1, self.ASOF, strict=True)
        self.assertNotEqual(a_le["sha256"], b_le["sha256"])
        self.assertNotEqual(a_lt["sha256"], b_lt["sha256"],
                            "挤出的最老行在 date<asof 的可见集里 → prefix 必变")
        ta_le = T.fund_fingerprint(base, self.ASOF, strict=False, tail_k=tail_k)
        tb_le = T.fund_fingerprint(d1, self.ASOF, strict=False, tail_k=tail_k)
        self.assertNotEqual(ta_le["tail"]["sha256"], tb_le["tail"]["sha256"],
                            "date<=asof：T+1 追加的 date==asof 行落在尾窗里 → 尾窗变")
        ta_lt = T.fund_fingerprint(base, self.ASOF, strict=True, tail_k=tail_k)
        tb_lt = T.fund_fingerprint(d1, self.ASOF, strict=True, tail_k=tail_k)
        self.assertEqual(ta_lt["tail"]["sha256"], tb_lt["tail"]["sha256"],
                         "date<asof：追加与挤出的行都在尾窗外 → 尾窗不变")

        d2, n_app2, n_ev2, n_ev_vis2 = T.fund_refresh(d1, self.ASOF, spec, day=2)
        self.assertEqual((n_app2, n_ev2, n_ev_vis2), (1, 1, 1))
        for strict in (False, True):
            a = T.fund_fingerprint(d1, self.ASOF, strict=strict)
            b = T.fund_fingerprint(d2, self.ASOF, strict=strict)
            self.assertNotEqual(a["sha256"], b["sha256"], "稳态只挤出 → prefix 仍变（strict=%s）" % strict)
            ta = T.fund_fingerprint(d1, self.ASOF, strict=strict, tail_k=tail_k)
            tb = T.fund_fingerprint(d2, self.ASOF, strict=strict, tail_k=tail_k)
            self.assertEqual(ta["tail"]["sha256"], tb["tail"]["sha256"],
                             "稳态挤出的行在读集之外（深度 320 >> k=70）→ 尾窗不该变（strict=%s）" % strict)

    def test_day2_append_is_outside_both_scopes(self):
        base = self._parts()
        spec = dict(T.FUND_SPECS["fflow.json"], cap=None)
        d1, _, _, _ = T.fund_refresh(base, self.ASOF, spec, day=1)
        d2, n_app, n_ev, _ = T.fund_refresh(d1, self.ASOF, spec, day=2)
        self.assertEqual((n_app, n_ev), (1, 0))
        for strict in (False, True):
            a = T.fund_fingerprint(d1, self.ASOF, strict=strict)
            b = T.fund_fingerprint(d2, self.ASOF, strict=strict)
            self.assertEqual(a["sha256"], b["sha256"],
                             "asof 之后追加的行两种 scope 都看不见（strict=%s）" % strict)

    def test_fingerprint_ignores_row_order(self):
        p1 = {"ff.sh600000": [["2026-12-29", 1.0, 2.0], ["2026-12-30", 1.5, 2.5]]}
        p2 = {"ff.sh600000": [["2026-12-30", 1.5, 2.5], ["2026-12-29", 1.0, 2.0]]}
        self.assertEqual(T.fund_fingerprint(p1, self.ASOF, strict=False)["sha256"],
                         T.fund_fingerprint(p2, self.ASOF, strict=False)["sha256"])


class HkScopeTest(unittest.TestCase):
    ASOF = "2026-12-31"

    def _obj(self, n=6, code="00168"):
        ds = ["2026-12-%02d" % (20 + i) for i in range(n)]
        return {code: {"dates": ds, "closes": [10.0 + i for i in range(n)]}}

    def test_t1_append_hits_per_code_tail_under_le_only(self):
        base = self._obj()
        nxt, n_app, n_ev, _ = T.hk_refresh(base, self.ASOF, T.HK_SPEC, day=1)
        self.assertEqual((n_app, n_ev), (1, 0))
        a_le = T.hk_fingerprint(base, self.ASOF, strict=False)
        b_le = T.hk_fingerprint(nxt, self.ASOF, strict=False)
        a_lt = T.hk_fingerprint(base, self.ASOF, strict=True)
        b_lt = T.hk_fingerprint(nxt, self.ASOF, strict=True)
        self.assertNotEqual(a_le["tail"]["sha256"], b_le["tail"]["sha256"])
        self.assertEqual(a_lt["tail"]["sha256"], b_lt["tail"]["sha256"])
        self.assertEqual(T.classify(T.HK_GROUP, a_le, b_le), "tail_changed")
        self.assertEqual(T.classify(T.HK_GROUP, a_lt, b_lt), "none")

    def test_cap_eviction_outside_tail(self):
        """按真实比例：KEEP=250、读深 max 36 → per-code 尾窗 k=40，挤出发生在深度 250（尾窗外）。"""
        cap, tail_k = 250, 40
        ds = ["2026-%02d-%02d" % (1 + i // 28, 1 + i % 28) for i in range(cap)]
        base = {"00168": {"dates": ds, "closes": [10.0 + i for i in range(cap)]}}
        spec = dict(T.HK_SPEC, cap=cap)
        nxt, n_app, n_ev, n_ev_vis = T.hk_refresh(base, self.ASOF, spec, day=2)
        self.assertEqual((n_app, n_ev, n_ev_vis), (1, 1, 1))
        a = T.hk_fingerprint(base, self.ASOF, strict=True, tail_k=tail_k)
        b = T.hk_fingerprint(nxt, self.ASOF, strict=True, tail_k=tail_k)
        self.assertNotEqual(a["sha256"], b["sha256"])
        self.assertEqual(a["tail"]["sha256"], b["tail"]["sha256"])
        self.assertEqual(T.classify(T.HK_GROUP, a, b), "deep_changed")


class ClassifyTest(unittest.TestCase):
    """复刻 drift_check.compare_signal_inputs 的分类路由。"""

    def _p(self, sha, n_rows, tail=None):
        d = {"sha256": sha, "n_rows": n_rows}
        if tail is not None:
            d["tail"] = {"sha256": tail, "n_rows": n_rows}
        return d

    def test_no_tail_group_row_drop_is_deep_no_tail(self):
        self.assertEqual(T.classify("cache/fund", self._p("a", 10), self._p("b", 9)),
                         "deep_changed(no_tail)")

    def test_benign_window_sliding(self):
        self.assertEqual(T.classify("cache/val", self._p("a", 10, "t"), self._p("b", 9, "t")),
                         "prefix_sliding_only")

    def test_non_benign_row_drop_is_deep_changed(self):
        self.assertEqual(T.classify(T.HK_GROUP, self._p("a", 10, "t"), self._p("b", 9, "t")),
                         "deep_changed")

    def test_tail_changed_wins(self):
        self.assertEqual(T.classify("cache/val", self._p("a", 10, "t1"), self._p("b", 10, "t2")),
                         "tail_changed")

    def test_unchanged(self):
        self.assertEqual(T.classify("cache/fund", self._p("a", 10), self._p("a", 10)), "none")


class ReadOnlyTest(unittest.TestCase):
    def test_build_writes_nothing_into_src(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        src = os.path.join(td.name, "stock-live")
        w(os.path.join(src, "cache/fund/fflow.json"),
          {"generated": "x", "ff": {"sh600000": [["2026-12-30", 1.0, 2.0]]}})
        w(os.path.join(src, "cache/fund/rzrq.json"),
          {"sh600000": [["2026-12-30", 1.0, 2.0, 3.0, 4.0, 5.0]]})
        w(os.path.join(src, "cache/fund/orghold.json"),
          {"generated": "x", "oh": {"sh600000": [["2026-09-30", 1.0, 2.0, 3.0, 4.0]]}})
        w(os.path.join(src, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
          {"00168": {"dates": ["2026-12-30"], "closes": [10.0]}})

        def snap():
            out = []
            for root, _d, files in os.walk(src):
                for fn in files:
                    p = os.path.join(root, fn)
                    with open(p, "rb") as f:
                        out.append((p, f.read()))
            return sorted(out)

        before = snap()
        res = T.build("2026-12-31", src=src)
        self.assertEqual(before, snap(), "audit 不得在 src 下写任何文件")
        self.assertEqual(res["n_groups"], 4)
        # 合成树里三个文件都缺 asof 当日行 → 现行 scope 下都必须预测为会变
        def first_day(g):
            if "branches" in g:                    # hk：取分支 A（asof 当日 bar 缺）的第 1 次刷新
                return g["branches"]["A 刷新<16:30（asof 当日 bar 缺）"]["scopes"]["date<=asof（现行）"]["after"][0]
            return g["scopes"]["date<=asof（现行）"]["after"][0]

        cur = {g["file"]: first_day(g)["drift_check"] for g in res["groups"]}
        self.assertEqual(cur["fflow.json"], "deep_changed(no_tail)")
        self.assertEqual(cur["rzrq.json"], "deep_changed(no_tail)")
        self.assertEqual(cur["hk_qfq_recent.json"], "tail_changed")


class HkBranchTest(unittest.TestCase):
    """hk 的两个分支：刷新在 16:30 前（asof 当日 bar 缺）vs 后（已在）——两类都会每天告警，只是类别不同。"""

    ASOF = "2026-12-31"

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.src = os.path.join(self.td.name, "stock-live")
        self.cap = 250
        ds = ["2026-%02d-%02d" % (1 + i // 28, 1 + i % 28) for i in range(self.cap)]
        ds[-1] = self.ASOF
        w(os.path.join(self.src, "signals/e62e__ah_premium_chg/local_state/hk_qfq_recent.json"),
          {"00168": {"dates": ds, "closes": [10.0 + i for i in range(self.cap)]}})

    def test_branch_a_tail_changed(self):
        """分支 A：22:15 缺 asof 当日 bar → 次日补上落进 per-code 尾窗 → tail_changed。"""
        g = T.audit_hk(self.ASOF, src=self.src)
        a = g["branches"]["A 刷新<16:30（asof 当日 bar 缺）"]["scopes"]["date<=asof（现行）"]["after"][0]
        self.assertEqual(a["drift_check"], "tail_changed")
        self.assertTrue(a["per_sym_tail"]["changed"])

    def test_branch_b_deep_changed_from_cap(self):
        """分支 B：22:15 已有 asof 当日 bar → 次日只加 asof 之后的 bar；稳态只剩封顶挤出 → deep_changed。"""
        g = T.audit_hk(self.ASOF, src=self.src)
        b = g["branches"]["B 刷新>=16:30（asof 当日 bar 已在）"]["scopes"]["date<=asof（现行）"]["after"]
        self.assertEqual(b[0]["drift_check"], "none", "第 1 次刷新只加 asof 之后的 bar，两种 scope 都看不见")
        self.assertEqual(b[1]["drift_check"], "deep_changed", "稳态：98/122 code 已到顶，挤出最老一根")
        self.assertFalse(b[1]["per_sym_tail"]["changed"], "挤出发生在深度 250，远在读深 36 之外")

    def test_both_branches_alarm(self):
        """两个分支都必须在现行 scope 下产生告警（分支 A 第 1 次就报，分支 B 稳态报）。"""
        g = T.audit_hk(self.ASOF, src=self.src)
        hits = []
        for b in g["branches"].values():
            hits.append([x["drift_check"] for x in b["scopes"]["date<=asof（现行）"]["after"]])
        self.assertTrue(any(h != "none" for h in hits[0]))
        self.assertTrue(any(h != "none" for h in hits[1]))


if __name__ == "__main__":
    unittest.main()
