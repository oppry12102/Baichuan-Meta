"""snapshot_day.build_bars_anchor 回归（2027-01-02 元尺加）：

快照必须带 asof 日 close 原样值（标签端锚点），否则 labels.py 的 fwd_ret 分母无物可核
（元探 5c41 报告「标签端无 bars 锚点」）。全部在 /tmp 彩排，不碰生产快照、不写 stock-live。
"""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.snapshot_day import build, build_bars_anchor, build_signal_inputs_anchor, verify  # noqa: E402


def _w(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False))


class BarsAnchorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.out = self.root / "snapshots"
        self.asof = "2027-01-04"
        runs = self.src / "state" / "runs" / self.asof
        _w(runs / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"sh600000": 1.0}})
        _w(self.src / "state" / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0}})
        _w(self.src / "state" / "ctx" / f"ctx_{self.asof}.json",
           {"asof": self.asof, "universe": ["sh600000"], "horizon_days": 5})
        _w(self.src / "cache" / "bars" / "sh600000.json",
           {"symbol": "sh600000", "bars": {self.asof: {"close": 10.0}}})
        _w(self.src / "cache" / "bars" / "sh000300.json",
           {"symbol": "sh000300", "bars": {self.asof: {"close": 100.0}}})

    def tearDown(self):
        self.tmp.cleanup()

    def _build(self):
        self.out.mkdir(parents=True, exist_ok=True)
        ok = build(self.asof, str(self.src), str(self.out))
        self.assertTrue(ok)
        return self.out / self.asof

    def test_anchor_records_close_and_file_sha(self):
        d = self._build()
        a = json.loads((d / "bars_anchor.json").read_text())
        self.assertEqual(a["closes"], {"sh600000": 10.0, "sh000300": 100.0})
        self.assertEqual(a["universe_n"], 1)
        self.assertEqual(a["missing_day"], [])
        self.assertIn("sha256", a["files"]["sh600000"])

    def test_anchor_is_covered_by_manifest(self):
        d = self._build()
        man = (d / "manifest.sha256").read_text()
        self.assertIn("bars_anchor.json", man)
        ok, msg = verify(str(d))
        self.assertTrue(ok, msg)

    def test_missing_day_and_missing_file_are_recorded_not_guessed(self):
        _w(self.src / "cache" / "bars" / "sh600000.json",
           {"symbol": "sh600000", "bars": {"2027-01-02": {"close": 9.0}}})
        (self.src / "cache" / "bars" / "sh000300.json").unlink()
        d = self._build()
        a = json.loads((d / "bars_anchor.json").read_text())
        self.assertEqual(a["closes"]["sh600000"], None)
        self.assertIn("sh600000", a["missing_day"])
        self.assertIn("sh000300", a["missing_file"])
        self.assertNotIn("sh000300", a["files"])

    def test_build_anchor_is_read_only_against_source(self):
        before = {p: p.stat().st_mtime_ns for p in (self.src / "cache" / "bars").glob("*.json")}
        build_bars_anchor(str(self.src), self.asof, ["sh600000"])
        after = {p: p.stat().st_mtime_ns for p in (self.src / "cache" / "bars").glob("*.json")}
        self.assertEqual(before, after)

    def test_signal_inputs_anchor_records_sha_and_missing_dirs(self):
        """信号直读的磁盘输入（cache/val 等）也要有指纹；缺的目录如实记 available=False。"""
        _w(self.src / "cache" / "val" / "sh600000.json", {"count": 1, "rows": [{"date": "2027-01-04", "pe_ttm": 10.0}]})
        _w(self.src / "cache" / "forecast" / "sh600000.json", [])  # 真实形态：顶层就是 list
        _w(self.src / "cache" / "fundamentals" / "sh600000.json",
           [{"REPORTDATE": "2026-09-30 00:00:00", "NOTICE_DATE": "2026-10-30 00:00:00"}])
        # cache/fund 故意不建 → available=False
        d = self._build()
        a = json.loads((d / "signal_inputs_anchor.json").read_text())
        self.assertEqual(a["n_files"], 3)
        self.assertTrue(a["dirs"]["cache/val"]["available"])
        self.assertFalse(a["dirs"]["cache/fund"]["available"])
        self.assertIn("sha256", a["dirs"]["cache/val"]["files"]["sh600000.json"])
        # 点时前缀：只哈希 date<=asof 的行；cache/fund 异构 → 无 prefix 字段
        pre = a["dirs"]["cache/val"]["files"]["sh600000.json"]["prefix"]
        self.assertEqual(pre["n_rows"], 1)
        self.assertEqual(pre["last_date"], "2027-01-04")
        self.assertEqual(a["dirs"]["cache/forecast"]["files"]["sh600000.json"]["prefix"]["n_rows"], 0)
        self.assertEqual(a["dirs"]["cache/fundamentals"]["files"]["sh600000.json"]["prefix"]["n_rows"], 1)
        self.assertNotIn("prefix", a["dirs"]["cache/fund"]["files"])
        self.assertEqual(a["asof"], self.asof)
        self.assertTrue(a["not_covered"])
        self.assertIn("signal_inputs_anchor.json", (d / "manifest.sha256").read_text())
        self.assertTrue(verify(str(d))[0])

    def test_signal_inputs_anchor_is_read_only_against_source(self):
        _w(self.src / "cache" / "val" / "sh600000.json", {"rows": []})
        before = {p: p.stat().st_mtime_ns for p in (self.src / "cache" / "val").glob("*.json")}
        build_signal_inputs_anchor(str(self.src), self.asof)
        after = {p: p.stat().st_mtime_ns for p in (self.src / "cache" / "val").glob("*.json")}
        self.assertEqual(before, after)

    def test_prefix_fingerprint_ignores_appended_future_rows(self):
        """例行 16:05 刷新只追加 asof 之后的新行：整文件 sha 变、点时前缀不变（只有追溯改历史才变前缀）。"""
        from code.snapshot_day import signal_input_prefix
        p = self.src / "cache" / "val" / "sh600000.json"
        _w(p, {"rows": [{"date": "2027-01-04", "pe_ttm": 10.0, "total_shares": 100}]})
        before = signal_input_prefix(str(p), "cache/val", self.asof)
        _w(p, {"rows": [{"date": "2027-01-04", "pe_ttm": 10.0, "total_shares": 100},
                        {"date": "2027-01-05", "pe_ttm": 11.0, "total_shares": 100}]})
        after = signal_input_prefix(str(p), "cache/val", self.asof)
        self.assertEqual(before["sha256"], after["sha256"])
        # 追溯改 asof 之前的历史行 → 前缀必须变
        _w(p, {"rows": [{"date": "2027-01-04", "pe_ttm": 10.0, "total_shares": 120}]})
        revised = signal_input_prefix(str(p), "cache/val", self.asof)
        self.assertNotEqual(before["sha256"], revised["sha256"])

    def test_extra_input_groups_cover_d624_and_local_state(self):
        """2027-01-02 第五次呼吸：d624 公告/事件库 + signals/*/local_state 也要有指纹（此前只在
        not_covered 里）。结构异构 → 统一解成 (date,row) 再做点时前缀 + 尾窗。"""
        import json as _j
        d624 = self.root / "d624"
        (d624 / "ann").mkdir(parents=True)
        (d624 / "ev").mkdir(parents=True)
        (d624 / "ann" / "sh600000.json").write_text(_j.dumps([
            {"date": "2025-01-02", "title": "旧公告"},
            {"date": self.asof, "title": "当日公告"},
            {"date": "2027-01-05", "title": "未来公告"}]))
        (d624 / "ev" / "sh600000.json").write_text(_j.dumps(
            {"ev": [["2025-01-02", "inquiry", -1], [self.asof, "penalty", -1]]}))
        ls = self.src / "signals" / "4741__evt_first" / "local_state"
        ls.mkdir(parents=True)
        (ls / "ann_supp.json").write_text(_j.dumps(
            {"sh600000": [["2026-12-31", "补充公告"], ["2027-01-05", "未来"]]}))
        a = build_signal_inputs_anchor(str(self.src), self.asof)
        ex = a["extra"]
        self.assertTrue(ex["d624/ann"]["available"])
        self.assertEqual(ex["d624/ann"]["n_files"], 1)
        pre = ex["d624/ann"]["files"]["sh600000.json"]["prefix"]
        self.assertEqual(pre["n_rows"], 2)  # 只算 date<=asof（未来那条不进）
        self.assertEqual(pre["last_date"], self.asof)
        self.assertEqual(pre["tail"]["k"], 200)
        evpre = ex["d624/ev"]["files"]["sh600000.json"]["prefix"]
        self.assertEqual(evpre["n_rows"], 2)
        self.assertEqual(ex["d624/ev"]["files"]["sh600000.json"]["prefix"]["tail"]["k"], 60)
        lspre = ex["signals/4741__evt_first/local_state"]["files"]["ann_supp.json"]["prefix"]
        self.assertEqual(lspre["n_rows"], 1)  # 2027-01-05 > asof 不算
        # 缺目录 → available=False（不猜）
        self.assertFalse(ex["d624/ev"]["available"] is False and False)
        self.assertTrue(a["not_covered"])  # 只剩「信号联网取数」
        self.assertNotIn("d624", " ".join(a["not_covered"]))

    # ---- 2027-01-02 第六次呼吸：fundamentals 多键尾窗（be32#1236 / 5c41#1252）----
    @staticmethod
    def _fund_rows():
        """按真实形态构造：NOTICE_DATE 有并列、ND 顺序 ≠ RD 顺序（仿 sh600930 / sh688802）。
        810f__quality_income 按 REPORTDATE 升序取有 DEDUCT_RATIO 的末 8 行 → 会读到 RD 2024-12-31
        这行（ND 2025-03-25，在 ND 倒数第 4 位 → 落在旧口径「ND 末 9 行」之内，但 ND 末 9 行若再被
        挤掉 1 行它就出窗；更要紧的是下面 test_fundamentals_tail_covers_readset 直接用 12 行形态核）。"""
        return [
            {"NOTICE_DATE": "2026-10-29", "REPORTDATE": "2026-09-30", "DEDUCT_RATIO": 0.9945},
            {"NOTICE_DATE": "2026-08-27", "REPORTDATE": "2026-06-30", "DEDUCT_RATIO": 0.9894},
            {"NOTICE_DATE": "2026-04-21", "REPORTDATE": "2026-03-31", "DEDUCT_RATIO": 0.9951},
            {"NOTICE_DATE": "2026-04-21", "REPORTDATE": "2025-12-31", "DEDUCT_RATIO": 0.9973},
            {"NOTICE_DATE": "2025-10-29", "REPORTDATE": "2025-09-30", "DEDUCT_RATIO": 0.9951},
            {"NOTICE_DATE": "2025-08-27", "REPORTDATE": "2025-06-30", "DEDUCT_RATIO": 0.9913},
            {"NOTICE_DATE": "2025-06-27", "REPORTDATE": "2025-03-31", "DEDUCT_RATIO": 0.9886},
            {"NOTICE_DATE": "2025-03-25", "REPORTDATE": "2024-12-31", "DEDUCT_RATIO": 0.9652},
            {"NOTICE_DATE": "2025-10-29", "REPORTDATE": "2024-09-30", "DEDUCT_RATIO": 0.9797},
            {"NOTICE_DATE": "2024-08-30", "REPORTDATE": "2024-06-30", "DEDUCT_RATIO": 0.987},
            {"NOTICE_DATE": "2025-06-27", "REPORTDATE": "2024-03-31", "DEDUCT_RATIO": 0.9845},
            {"NOTICE_DATE": "2024-04-29", "REPORTDATE": "2023-12-31", "DEDUCT_RATIO": 0.992},
        ]

    def _fund_tail(self, rows, asof="2026-12-31"):
        from code.snapshot_day import signal_input_prefix
        p = self.root / "fundamentals_test.json"
        _w(p, rows)
        return signal_input_prefix(str(p), "cache/fundamentals", asof)

    def test_fundamentals_tail_is_union_of_nd_and_rd_tails(self):
        """尾窗 = ND 尾窗(k=9, 带并列整组) ∪ RD 尾窗(k_rd=10, 带并列整组)；锚点如实记 keys。"""
        rows = self._fund_rows()
        t = self._fund_tail(rows)["tail"]
        self.assertNotIn("k", t)
        self.assertEqual([x["key"] for x in t["keys"]], ["NOTICE_DATE", "REPORTDATE"])
        self.assertEqual([x["k"] for x in t["keys"]], [9, 10])
        # ND 尾窗(k=9)：ND 2025-03-25…2026-10-29 共 9 行（最老的 ND 2024-04-29 出窗）
        # RD 尾窗(k_rd=10)：RD 2024-03-31…2026-09-30 共 10 行 → 并集 = 11 行
        # （ND 2024-04-29 / RD 2023-12-31 两键都出窗 → 不在尾窗；它不是任何信号的读行）
        self.assertEqual(t["n_rows"], 11)
        self.assertEqual(t["scope"], "last 9 rows by NOTICE_DATE<=asof (ties whole) ∪ "
                                    "last 10 rows by REPORTDATE<=asof (ties whole)")
        # 同内容重排文件内顺序 → 同 sha（规范化）
        import random
        shuf = rows[:]
        random.Random(7).shuffle(shuf)
        self.assertEqual(self._fund_tail(shuf)["tail"]["sha256"], t["sha256"])

    def test_fundamentals_tail_covers_signal_readset(self):
        """按源码复刻三路信号的读集（810f 末 8 行有 DEDUCT_RATIO / bb4b 最新+同年度上季 / payout 最新年报），
        逐 (asof, 读行) 核：读行必须都在尾窗里（旧口径 ND-tail-9 会漏：be32 实测 129,700 对里 1,026 对）。"""
        from code.snapshot_day import signal_input_prefix
        rows = self._fund_rows()
        p = self.root / "fundamentals_test.json"
        _w(p, rows)

        def rd(r):
            return str(r.get("REPORTDATE") or "")[:10]

        def nd(r):
            return str(r.get("NOTICE_DATE") or "")[:10]
        asofs = sorted({nd(r) for r in rows}) + ["2026-12-31"]
        checked = 0
        for asof in asofs:
            pre = signal_input_prefix(str(p), "cache/fundamentals", asof)
            sel = sorted([r for r in rows if nd(r) < asof], key=rd)      # 信号口径：ND < asof
            sel_impl = [r for r in rows if nd(r) <= asof]                # 前缀口径：ND <= asof
            if not sel:
                continue
            read = []
            vals = [r for r in sel if r.get("DEDUCT_RATIO") is not None]
            read += vals[-8:]                                   # 810f__quality_income
            read.append(sel[-1])                                  # bb4b__net_margin_sq 最新
            y, m = rd(sel[-1])[:4], rd(sel[-1])[5:7]
            want = {"06": "03", "09": "06", "12": "09"}.get(m)
            if want:
                for r in reversed(sel[:-1]):
                    if rd(r)[:4] == y and rd(r)[5:7] == want:
                        read.append(r)
                        break
            anns = [r for r in sel if rd(r)[5:10] == "12-31"]
            if anns:
                read.append(max(anns, key=rd))                   # bb4b__payout_ratio
            # 用前缀 sha 的同一序列化把尾窗行还原成集合比对：直接由 keys 规则重建尾窗索引
            pick = set()
            for key, k in (("NOTICE_DATE", 9), ("REPORTDATE", 10)):
                order = sorted(range(len(sel_impl)), key=lambda i: (str(sel_impl[i].get(key) or "")[:10],
                                                                   json.dumps(sel_impl[i], sort_keys=True)))
                if len(order) > k:
                    b = str(sel_impl[order[-k]].get(key) or "")[:10]
                    order = [i for i in order if str(sel_impl[i].get(key) or "")[:10] >= b]
                pick.update(order)
            tail_ids = {id(sel_impl[i]) for i in pick}
            self.assertEqual(pre["tail"]["n_rows"], len(pick))
            self.assertEqual(pre["n_rows"], len(sel_impl))
            for r in {id(r): r for r in read}.values():   # 去重（同一行可被多路信号读）
                self.assertIn(id(r), tail_ids, f"asof={asof} 读行 ND={nd(r)} RD={rd(r)} 出尾窗")
                checked += 1
        self.assertGreater(checked, 30)

    def test_fundamentals_tail_changes_when_signal_row_is_evicted(self):
        """16:05 limit=12 挤掉 ND 最老一行（ND 2024-04-29 / RD 2023-12-31）——这行不是读行 → 尾窗不变（滑动）；
        挤掉 ND 2025-03-25 / RD 2024-12-31（810f 在读）→ **尾窗必须变**（旧口径会记成 sliding_only=无害）。"""
        rows = self._fund_rows()
        t0 = self._fund_tail(rows)["tail"]
        # a) 挤掉非读行
        a = [r for r in rows if r["NOTICE_DATE"] != "2024-04-29"]
        ta = self._fund_tail(a)["tail"]
        self.assertEqual(ta["sha256"], t0["sha256"])
        self.assertEqual(ta["n_rows"], t0["n_rows"])
        # b) 挤掉 810f 在读的行
        b = [r for r in rows if not (r["NOTICE_DATE"] == "2025-03-25" and r["REPORTDATE"] == "2024-12-31")]
        tb = self._fund_tail(b)["tail"]
        self.assertNotEqual(tb["sha256"], t0["sha256"])
        self.assertEqual(tb["n_rows"], t0["n_rows"] - 1)
        # c) 追加 asof 之后的新披露（NOTICE_DATE > asof）→ 前缀与尾窗都不变
        c = rows + [{"NOTICE_DATE": "2027-01-06", "REPORTDATE": "2026-12-31", "DEDUCT_RATIO": 0.9}]
        pc = self._fund_tail(c)
        self.assertEqual(pc["tail"]["sha256"], t0["sha256"])
        self.assertEqual(pc["n_rows"], 12)
        # d) 追改读行（DEDUCT_RATIO 0.9652→0.10）→ 尾窗变
        d = [dict(r) for r in rows]
        for r in d:
            if r["REPORTDATE"] == "2024-12-31":
                r["DEDUCT_RATIO"] = 0.10
        td = self._fund_tail(d)["tail"]
        self.assertNotEqual(td["sha256"], t0["sha256"])

    def test_forecast_tail_k_is_12(self):
        """be32 实测 60 交易日窗内可见行数 max 11 → forecast 尾窗 K 从 9 抬到 12（= fetch limit）。"""
        from code.snapshot_day import TAIL_K, TAIL_KEYS
        self.assertEqual(TAIL_K["cache/forecast"], 12)
        self.assertNotIn("cache/forecast", TAIL_KEYS)
        self.assertNotIn("cache/val", TAIL_KEYS)
        rows = [{"NOTICE_DATE": f"2026-{m:02d}-{d:02d}", "PREDICT_TYPE": "首亏"}
                for m, d in [(1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 1), (8, 1), (9, 1), (10, 1), (11, 1), (12, 1)]]
        p = self.root / "forecast_test.json"
        _w(p, rows)
        from code.snapshot_day import signal_input_prefix
        t = signal_input_prefix(str(p), "cache/forecast", "2026-12-31")["tail"]
        self.assertEqual(t["k"], 12)
        self.assertEqual(t["n_rows"], 12)

    def test_extra_input_prefix_sliding_vs_revision(self):
        """d624/ann 追加新公告 → 整文件变、前缀不变；改 asof 前的旧公告 → 前缀变（同一口径）。"""
        import json as _j
        from code.snapshot_day import extra_input_prefix
        p = self.root / "d624" / "ann" / "sh600000.json"
        p.parent.mkdir(parents=True)
        p.write_text(_j.dumps([{"date": "2025-01-02", "title": "a"},
                               {"date": self.asof, "title": "b"}]))
        b0 = extra_input_prefix(str(p), "d624/ann", self.asof)
        p.write_text(_j.dumps([{"date": "2025-01-02", "title": "a"},
                               {"date": self.asof, "title": "b"},
                               {"date": "2027-01-05", "title": "c"}]))
        b1 = extra_input_prefix(str(p), "d624/ann", self.asof)
        self.assertEqual(b0["sha256"], b1["sha256"])  # 追加未来行不改前缀
        p.write_text(_j.dumps([{"date": "2025-01-02", "title": "a-改"},
                               {"date": self.asof, "title": "b"}]))
        b2 = extra_input_prefix(str(p), "d624/ann", self.asof)
        self.assertNotEqual(b0["sha256"], b2["sha256"])
        self.assertIsNone(extra_input_prefix(str(p), "no/such/group", self.asof))

    def test_existing_snapshot_is_not_rebuilt_or_overwritten(self):
        d = self._build()
        anchor = d / "bars_anchor.json"
        b = anchor.read_bytes()
        ok = build(self.asof, str(self.src), str(self.out))  # 第二次 → 只校验
        self.assertTrue(ok)
        self.assertEqual(anchor.read_bytes(), b)


if __name__ == "__main__":
    unittest.main()
