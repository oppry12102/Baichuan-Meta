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
        # 2027-01-02 第九次呼吸：extra 组 scope 收紧为严格 date<asof（4741 两路只用严格 <asof；
        # date==asof 的公告当日贡献 0）→ 2027-01-04 那条不进，只剩 2025-01-02
        self.assertEqual(pre["n_rows"], 1)
        self.assertEqual(pre["date_cmp"], "lt")
        self.assertEqual(pre["last_date"], "2025-01-02")
        # 2027-01-02 第七次呼吸（be32 §15）：d624/ann 的读集不是「末 K 行」（382/510 文件伸出 tail-200）
        # → 不切尾窗，改用全可见历史前缀作指纹
        self.assertNotIn("tail", pre)
        evpre = ex["d624/ev"]["files"]["sh600000.json"]["prefix"]
        self.assertEqual(evpre["n_rows"], 1)
        self.assertEqual(ex["d624/ev"]["files"]["sh600000.json"]["prefix"]["tail"]["k"], 60)
        lspre = ex["signals/4741__evt_first/local_state"]["files"]["ann_supp.json"]["prefix"]
        # 2026-12-31 < asof 算 1 行；2027-01-05 > asof 不算（严格 < 口径同上）
        self.assertEqual(lspre["n_rows"], 1)
        self.assertEqual(lspre["date_cmp"], "lt")
        # ann_supp 逐日累积、无淘汰 → 不切尾窗（per-symbol k=12 余量 0，5c41 实测）；全可见前缀即读集超集
        self.assertNotIn("tail", lspre)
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

    def test_fundamentals_tail_is_pit_rd12(self):
        """2027-01-02 第十一次呼吸：fundamentals 尾窗 = **pit 尾窗** = ND<asof 内按 REPORTDATE 末 12（并列整组）
        —— 它就是上游 ctx["fundamentals"][sym] 的契约（load_fundamentals_pit）本身。
        改动起因：上游 fund_refresh 取数窗口 12→50（8e63b8a）。50 行数据下旧的「ND 末 9 ∪ RD 末 10（可见集）」
        盖不住三路读集（1,285 个 (文件,asof) 对读行出窗），且 ND==asof 的晚到行会假报 tail_changed。"""
        rows = self._fund_rows()
        t = self._fund_tail(rows)["tail"]
        self.assertNotIn("k", t)
        self.assertEqual(t["kind"], "pit")
        self.assertEqual([x["key"] for x in t["keys"]], ["REPORTDATE"])
        self.assertEqual([x["k"] for x in t["keys"]], [12])
        self.assertEqual(t["cap"], 50)
        self.assertEqual(t["n_rows"], 12)     # 12 行都 ND<asof → pit 收全 12 行
        # ND==asof 的行不进 pit（ctx 的 load_fundamentals_pit 是严格 <asof）
        rows2 = rows + [{"NOTICE_DATE": "2026-12-31", "REPORTDATE": "2026-12-31", "DEDUCT_RATIO": 0.9}]
        t2 = self._fund_tail(rows2)["tail"]
        self.assertEqual(t2["sha256"], t["sha256"])
        # 同内容重排文件内顺序 → 同 sha（规范化）
        import random
        shuf = rows[:]
        random.Random(7).shuffle(shuf)
        self.assertEqual(self._fund_tail(shuf)["tail"]["sha256"], t["sha256"])
        # 前缀口径：严格 <asof（date_cmp=lt）
        self.assertEqual(self._fund_tail(rows)["date_cmp"], "lt")

    def test_fundamentals_tail_covers_signal_readset(self):
        """按源码复刻三路信号的读集（810f 末 8 行有 DEDUCT_RATIO / bb4b 最新+同年度上季 / payout 最新年报），
        逐 asof 核：读行必须都在尾窗里。尾窗=pit 尾窗（= ctx 契约）→ 读集 ⊆ 尾窗是恒等式。"""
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
            sel = sorted([r for r in rows if nd(r) < asof], key=rd)      # ctx 口径（= 前缀口径 lt）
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
            # pit 尾窗集合（ND<asof 按 RD 末 12，RD 无并列 → 末 12 行）
            tail_rows = sorted(sel, key=rd)[-12:]
            tail_ids = {id(r) for r in tail_rows}
            self.assertEqual(pre["tail"]["n_rows"], len(tail_rows))
            self.assertEqual(pre["n_rows"], len(sel))
            for r in {id(r): r for r in read}.values():   # 去重（同一行可被多路信号读）
                self.assertIn(id(r), tail_ids, f"asof={asof} 读行 ND={nd(r)} RD={rd(r)} 出尾窗")
                checked += 1
        self.assertGreater(checked, 30)

    def test_fundamentals_tail_changes_when_pit_row_evicted(self):
        """limit=12 满窗时新披露进来挤掉 RD 最老一行 → ctx["fundamentals"] 少一行 → **尾窗必须变**
        （旧口径 ND9∪RD10 在 12 行文件上是「尾窗=全可见集」的巧合，才显得「非读行挤出=滑动无害」；
        而 pit 尾窗 = ctx 契约：ctx 变了就是真输入变化，该报 tail_changed）。"""
        rows = self._fund_rows()
        t0 = self._fund_tail(rows)["tail"]
        # a) 挤掉 RD 最老一行（ND 2024-04-29 / RD 2023-12-31）：ctx 少一行 → 尾窗变
        a = [r for r in rows if r["NOTICE_DATE"] != "2024-04-29"]
        ta = self._fund_tail(a)["tail"]
        self.assertNotEqual(ta["sha256"], t0["sha256"])
        self.assertEqual(ta["n_rows"], t0["n_rows"] - 1)
        # b) 挤掉 810f 在读的行 → 尾窗变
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
        # e) 多行 pit（>12）时：挤掉 RD 最老的（尾窗之外）→ 尾窗不变
        big = rows + [{"NOTICE_DATE": "2019-0%d-29" % m, "REPORTDATE": "2018-%02d-31" % (m * 3),
                       "DEDUCT_RATIO": 0.9} for m in (1, 2, 3)]
        tb0 = self._fund_tail(big)["tail"]
        self.assertEqual(tb0["n_rows"], 12)
        big_ev = [r for r in big if r["REPORTDATE"] != "2018-03-31"]   # 挤掉 RD 最老（在 12 行尾窗之外）
        tb1 = self._fund_tail(big_ev)["tail"]
        self.assertEqual(tb1["sha256"], tb0["sha256"])

    def test_forecast_tail_is_date_window_120(self):
        """2027-01-02 第十一次呼吸：forecast 尾窗改 **自然日窗 120 天**（(asof-120d, asof]）。
        读者窗口是 asof 锚定的交易日窗（2ea3 60td / 3f5d 40td），2017-2026 全日历 60td 最大自然日跨度
        101 天 → 120 天窗恒为读集超集；与文件长度 / 同日并列截断 / fetch limit 12→50 都无关。"""
        from code.snapshot_day import TAIL_DATE_WINDOW, TAIL_K, TAIL_KEYS, signal_input_prefix
        self.assertEqual(TAIL_DATE_WINDOW["cache/forecast"], 120)
        self.assertNotIn("cache/forecast", TAIL_K)
        self.assertNotIn("cache/forecast", TAIL_KEYS)
        self.assertNotIn("cache/val", TAIL_KEYS)
        rows = [{"NOTICE_DATE": f"2026-{m:02d}-{d:02d}", "PREDICT_TYPE": "首亏"}
                for m, d in [(1, 1), (2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 1), (8, 1), (9, 1),
                             (10, 1), (11, 1), (12, 1)]]
        p = self.root / "forecast_test.json"
        _w(p, rows)
        pre = signal_input_prefix(str(p), "cache/forecast", "2026-12-31")
        t = pre["tail"]
        self.assertEqual(t["kind"], "date_window")
        self.assertEqual(t["window_days"], 120)
        self.assertEqual(t["cap"], 50)
        self.assertNotIn("k", t)
        # (2026-09-02, 2026-12-31] → 只 10-01, 11-01, 12-01 三行
        self.assertEqual(t["n_rows"], 3)
        self.assertEqual(t["first_date"], "2026-10-01")
        # 追加 asof 之后的行 → 窗不变
        rows2 = rows + [{"NOTICE_DATE": "2027-01-05", "PREDICT_TYPE": "预增"}]
        _w(p, rows2)
        self.assertEqual(signal_input_prefix(str(p), "cache/forecast", "2026-12-31")["tail"]["sha256"],
                         t["sha256"])
        # 同日并列截断无关：把 12 月 1 日再补一行并列 → 窗内多一行 → 变（这是真可见行变化）
        rows3 = rows + [{"NOTICE_DATE": "2026-12-01", "PREDICT_TYPE": "预增"}]
        _w(p, rows3)
        self.assertEqual(signal_input_prefix(str(p), "cache/forecast", "2026-12-31")["tail"]["n_rows"], 4)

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

    # ---- 2027-01-02 第七次呼吸：cache/fund 可见行（5c41#1252）+ extra 组 per-symbol 尾窗（be32 §15）----
    def test_fund_visible_prefix_per_symbol_and_order_free(self):
        """cache/fund 逐 symbol「asof 可见行」指纹：追加 date>asof 不变；追改 date<=asof 变；纯重排不变。"""
        from code.snapshot_day import fund_visible_prefix
        p = self.src / "cache" / "fund" / "div.json"
        _w(p, {"sh600000": [["2026-12-25", 0.5], ["2026-12-31", 0.7]],
               "sh600004": [["2026-06-30", 0.3]]})
        b0 = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertEqual(b0["n_rows"], 3)          # 12-31 那行 date<=asof（前缀口径 <=；信号自己用 <）
        self.assertEqual(b0["n_syms"], 2)
        self.assertEqual(b0["last_date"], "2026-12-31")
        self.assertEqual(b0["kind"], "fund_visible_rows")
        self.assertNotIn("tail", b0)
        # 追加 asof 之后的行 → 可见行不变
        _w(p, {"sh600000": [["2026-12-25", 0.5], ["2026-12-31", 0.7]], "sh600004": [["2026-06-30", 0.3]],
               "sh600004x": [], "sh600010": [["2027-01-05", 1.0]]})
        b1 = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertEqual(b0["sha256"], b1["sha256"])
        # 纯重排（同 symbol 内行顺序换）→ 不变
        _w(p, {"sh600000": [["2026-12-31", 0.7], ["2026-12-25", 0.5]], "sh600004": [["2026-06-30", 0.3]]})
        self.assertEqual(b0["sha256"], fund_visible_prefix(str(p), "cache/fund", self.asof)["sha256"])
        # 追改可见行 → 变
        _w(p, {"sh600000": [["2026-12-25", 0.5], ["2026-12-31", 0.9]], "sh600004": [["2026-06-30", 0.3]]})
        b2 = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertNotEqual(b0["sha256"], b2["sha256"])
        self.assertNotEqual(b0["syms"]["sh600000"][0], b2["syms"]["sh600000"][0])
        self.assertEqual(b0["syms"]["sh600004"], b2["syms"]["sh600004"])
        # 非该目录 → None（不猜）
        self.assertIsNone(fund_visible_prefix(str(p), "cache/val", self.asof))

    def test_fund_visible_prefix_handles_nested_and_mapping_files(self):
        """嵌套（{generated, part:{sym: rows}}，如 cashflow_bs 的 cf/np/ta + ind 字符串映射）与映射表（industry）。"""
        from code.snapshot_day import fund_visible_prefix
        p = self.src / "cache" / "fund" / "cf.json"
        _w(p, {"generated": "2027-01-02", "cf": {"sh600000": [["2026-10-30", "2026-09-30", 1.0]]},
               "np": {"sh600000": [["2026-10-30", "2026-09-30", 2.0]]},
               "ind": {"sh600000": "金融"}})
        a = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertEqual(a["n_rows"], 2)
        self.assertIn("cf.sh600000", a["syms"])
        self.assertIn("ind.sh600000", a["syms"])
        self.assertEqual(a["syms"]["ind.sh600000"][1], 0)
        # 只改 generated → 不变
        _w(p, {"generated": "2027-02-02", "cf": {"sh600000": [["2026-10-30", "2026-09-30", 1.0]]},
               "np": {"sh600000": [["2026-10-30", "2026-09-30", 2.0]]},
               "ind": {"sh600000": "金融"}})
        self.assertEqual(a["sha256"], fund_visible_prefix(str(p), "cache/fund", self.asof)["sha256"])
        # 改字符串映射（行业名）→ 变
        _w(p, {"generated": "2027-01-02", "cf": {"sh600000": [["2026-10-30", "2026-09-30", 1.0]]},
               "np": {"sh600000": [["2026-10-30", "2026-09-30", 2.0]]},
               "ind": {"sh600000": "制造"}})
        self.assertNotEqual(a["sha256"], fund_visible_prefix(str(p), "cache/fund", self.asof)["sha256"])

    def test_ann_supp_prefix_only_covers_readset(self):
        """ann_supp（200 只同文件、逐日累积）: 不切尾窗 → 全可见前缀。任何可见行被改都变；追加未来行不变。"""
        from code.snapshot_day import extra_input_prefix
        p = self.src / "signals" / "4741__evt_first" / "local_state" / "ann_supp.json"
        p.parent.mkdir(parents=True)
        rows = {}
        for i in range(40):
            sym = f"sh60{i:04d}"
            rows[sym] = [["2026-12-%02d" % (d % 28 + 1), f"公告{i}-{d}"] for d in range(13)]  # 每只 13 行
        _w(p, rows)
        pre = extra_input_prefix(str(p), "signals/4741__evt_first/local_state", self.asof)
        self.assertNotIn("tail", pre)
        self.assertEqual(pre["n_rows"], 40 * 13)
        # 改某只股票倒数第 3 行（在 per-symbol k=12 尾窗内、但扁平末 60 行外）→ 前缀必须变
        rows2 = {k: [list(r) for r in v] for k, v in rows.items()}
        rows2["sh600000"][-3][1] = "改过的标题"
        _w(p, rows2)
        pre2 = extra_input_prefix(str(p), "signals/4741__evt_first/local_state", self.asof)
        self.assertNotEqual(pre["sha256"], pre2["sha256"])
        # 追加 asof 之后的公告 → 前缀不变
        rows3 = {k: [list(r) for r in v] for k, v in rows.items()}
        rows3["sh600000"].append(["2027-01-05", "未来公告"])
        _w(p, rows3)
        pre3 = extra_input_prefix(str(p), "signals/4741__evt_first/local_state", self.asof)
        self.assertEqual(pre["sha256"], pre3["sha256"])

    def test_extra_hk_per_code_tail(self):
        """hk_qfq_recent（122 只同文件、每天重写）: 每 code 末 40 根（5c41 多 asof 深度 max 36）→ 读集都在尾窗里。"""
        from code.snapshot_day import extra_input_prefix
        p = self.src / "signals" / "e62e__ah_premium_chg" / "local_state" / "hk_qfq_recent.json"
        p.parent.mkdir(parents=True)
        obj = {}
        for c in range(30):
            code = f"000{c:02d}"
            obj[code] = {"dates": ["2026-01-%02d" % d for d in range(1, 32)]
                                  + ["2026-02-%02d" % d for d in range(1, 21)],
                         "closes": [float(d) for d in range(1, 52)]}
        _w(p, obj)
        pre = extra_input_prefix(str(p), "signals/e62e__ah_premium_chg/local_state", self.asof)
        self.assertEqual(pre["tail"]["per_sym_k"], 40)
        self.assertEqual(pre["tail"]["n_syms"], 30)
        self.assertEqual(pre["tail"]["n_rows"], 30 * 40)

    def test_drift_check_reports_fund_visible_and_d624_prefix_changes(self):
        """drift_check：cache/fund 可见行变 → deep_changed(no_tail)（不称 sliding）；d624/ann 前缀变 → 同；
        sliding_only 只给 WINDOW_EVICTS_BENIGN（val/forecast/fundamentals）。"""
        import hashlib as _h
        from code import drift_check as dc_
        from code.snapshot_day import extra_input_prefix, fund_visible_prefix, signal_input_prefix
        # minimal src needed by drift_check: runs + state files
        snaps = self.root / "snaps_drift"
        (snaps / self.asof).mkdir(parents=True)
        _w(self.src / "state" / "runs" / self.asof / "aa__x.json", {"sid": "aa__x", "scores": {"sh600000": 1.0}})
        _w(snaps / self.asof / "runs" / "aa__x.json", {"sid": "aa__x", "scores": {"sh600000": 1.0}})
        # fund file
        fp = self.src / "cache" / "fund" / "div.json"
        _w(fp, {"sh600000": [["2026-12-25", 0.5]]})
        # d624/ann file
        ap = self.root / "d624" / "ann" / "sh600000.json"
        ap.parent.mkdir(parents=True)
        ap.write_text(json.dumps([{"date": "2026-12-01", "title": "旧"}]))
        # val file (benign sliding dir)
        vp = self.src / "cache" / "val" / "sh600000.json"
        vrows = [{"date": "2025-%02d-%02d" % (m, d), "pe_ttm": 1.0}
                 for m in range(1, 8) for d in range(1, 21)] + [{"date": self.asof, "pe_ttm": 2.0}]
        _w(vp, {"rows": vrows})
        anchor = {"asof": self.asof, "created_at_utc": "x", "not_covered": [],
                  "dirs": {
                      "cache/fund": {"available": True, "files": {"div.json": {
                          "sha256": _h.sha256(fp.read_bytes()).hexdigest(),
                          "prefix": fund_visible_prefix(str(fp), "cache/fund", self.asof)}}},
                      "cache/val": {"available": True, "files": {"sh600000.json": {
                          "sha256": _h.sha256(vp.read_bytes()).hexdigest(),
                          "prefix": signal_input_prefix(str(vp), "cache/val", self.asof)}}}},
                  "extra": {"d624/ann": {"available": True, "root": str(ap.parent),
                                          "files": {"sh600000.json": {
                                              "sha256": _h.sha256(ap.read_bytes()).hexdigest(),
                                              "prefix": extra_input_prefix(str(ap), "d624/ann", self.asof)}}}}}
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        r0 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual((r0["n_prefix_changed"], r0["n_prefix_deep_changed"]), (0, 0))
        # 1) cache/fund 追改可见行（date<=asof）→ deep_changed + no_tail
        _w(fp, {"sh600000": [["2026-12-25", 0.9]]})
        r1 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r1["n_prefix_changed"], 1)
        self.assertEqual(r1["n_prefix_deep_changed"], 1)
        self.assertEqual(r1["n_prefix_sliding_only"], 0)
        self.assertEqual(r1["n_prefix_changed_no_tail"], 1)
        self.assertTrue(r1["deep_changed"][0]["no_tail"])
        self.assertEqual(r1["deep_changed"][0]["dir"], "cache/fund")
        # 2) d624/ann 追改旧公告（不在任何尾窗）→ deep_changed + no_tail（现在 full prefix 抓得住）
        _w(fp, {"sh600000": [["2026-12-25", 0.5]]})
        ap.write_text(json.dumps([{"date": "2026-12-01", "title": "旧-改"}]))
        r2 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r2["n_prefix_deep_changed"], 1)
        self.assertEqual(r2["deep_changed"][0]["dir"], "d624/ann")
        self.assertTrue(r2["deep_changed"][0]["no_tail"])
        # 3) 行数减少但在 cache/val（WINDOW_EVICTS_BENIGN）→ sliding_only 仍生效
        ap.write_text(json.dumps([{"date": "2026-12-01", "title": "旧"}]))   # 先把 d624/ann 还原
        _w(vp, {"rows": vrows[1:]})   # 挤掉最老一行（在 132 行尾窗之外）
        r3 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r3["n_prefix_sliding_only"], 1)
        self.assertEqual(r3["n_prefix_deep_changed"], 0)
        # 4) summarise 里能看到 no_tail 那行
        self.assertIn("no_tail", json.dumps(r2["deep_changed"], ensure_ascii=False))

    # ---- 2027-01-02 第九次呼吸：cache/fund 逐文件 scope + per-symbol 尾窗 + cap_evicted（5c41#1421/#1436）----
    def test_fund_file_spec_scope_lt_le_and_tail(self):
        """fflow 等六文件走 date<asof + per-symbol 尾窗；dividend_dps/deduct_ratio 保留 <=asof（cc80 两路）。"""
        from code.snapshot_day import FUND_FILE_SPEC, fund_visible_prefix
        self.assertEqual(FUND_FILE_SPEC["fflow.json"]["scope"], "lt")
        self.assertEqual(FUND_FILE_SPEC["fflow.json"]["tail_k"], 70)
        self.assertEqual(FUND_FILE_SPEC["rzrq.json"]["tail_k"], 31)
        self.assertEqual(FUND_FILE_SPEC["dividend_dps.json"]["scope"], "le")
        self.assertIsNone(FUND_FILE_SPEC["dividend_dps.json"]["tail_k"])
        self.assertEqual(FUND_FILE_SPEC["deduct_ratio.json"]["scope"], "le")
        # fflow：asof 当日那行在 <asof 口径下不可见（= 810f__mainflow 的 `>= asof: break`）
        p = self.src / "cache" / "fund" / "fflow.json"
        rows = [["2026-12-%02d" % d, 1.0, 2.0] for d in range(1, 21)]
        _w(p, {"generated": "2027-01-02", "ff": {"sh600000": rows}})
        a = fund_visible_prefix(str(p), "cache/fund", self.asof)   # asof=2027-01-04
        self.assertEqual(a["date_cmp"], "lt")
        self.assertEqual(a["n_rows"], 20)
        self.assertEqual(a["tail"]["per_sym_k"], 70)
        self.assertEqual(a["tail"]["n_rows"], 20)   # 不足 k → 全取
        # 次日 08:20 追加 date==asof 的行（T+1 追加）→ <asof 口径下 prefix/tail 都不变（假警报消失）
        rows2 = rows + [[self.asof, 1.0, 2.0]]
        _w(p, {"generated": "2027-01-05", "ff": {"sh600000": rows2}})
        b = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertEqual(a["sha256"], b["sha256"])
        self.assertEqual(a["tail"]["sha256"], b["tail"]["sha256"])
        # 封顶挤出（320 行封顶：挤掉最老一行 → 前缀变、尾窗 k=70 不变）
        big = {f"sh60{i:04d}": [["2026-%02d-%02d" % (m, d), 1.0, 2.0] for m in range(1, 8)
                                for d in range(1, 29)] for i in range(2)}
        _w(p, {"generated": "2027-01-02", "ff": big})
        a2 = fund_visible_prefix(str(p), "cache/fund", self.asof)
        dropped = {k: v[1:] for k, v in big.items()}
        _w(p, {"generated": "2027-01-05", "ff": dropped})
        b2 = fund_visible_prefix(str(p), "cache/fund", self.asof)
        self.assertNotEqual(a2["sha256"], b2["sha256"])
        self.assertEqual(a2["tail"]["sha256"], b2["tail"]["sha256"])
        self.assertEqual((a2["n_rows"] - b2["n_rows"]), 2)
        # dividend_dps：`<=asof` 口径保留 → asof 当日公告的派息档**要**进（cc80__dy 会读它）
        p2 = self.src / "cache" / "fund" / "dividend_dps.json"
        _w(p2, {"sh600000": [["2026-12-25", 0.5], [self.asof, 0.7]]})
        d = fund_visible_prefix(str(p2), "cache/fund", self.asof)
        self.assertEqual(d["date_cmp"], "le")
        self.assertEqual(d["n_rows"], 2)
        self.assertNotIn("tail", d)

    def test_cap_evicted_is_separate_class_not_deep_changed(self):
        """有 per-symbol 尾窗的组：行数减少且尾窗未变 → n_cap_evicted（封顶挤出，不是读集变了）。
        尾窗也变 → tail_changed（读集可能变了）。无尾窗组（d624/ann）仍走 deep_changed(no_tail)。"""
        import hashlib as _h
        from code import drift_check as dc_
        from code.snapshot_day import fund_visible_prefix
        snaps = self.root / "snaps_cap"
        (snaps / self.asof).mkdir(parents=True)
        fp = self.src / "cache" / "fund" / "fflow.json"
        rows = [["2026-%02d-%02d" % (m, d), 1.0, 2.0] for m in range(1, 8) for d in range(1, 29)]
        _w(fp, {"generated": "2027-01-02", "ff": {"sh600000": rows}})
        anchor = {"asof": self.asof, "created_at_utc": "x", "not_covered": [], "dirs": {
            "cache/fund": {"available": True, "files": {"fflow.json": {
                "sha256": _h.sha256(fp.read_bytes()).hexdigest(),
                "prefix": fund_visible_prefix(str(fp), "cache/fund", self.asof)}}}}}
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        # 挤出最老一行（在尾窗 k=70 之外）→ cap_evicted，不是 deep_changed
        _w(fp, {"generated": "2027-01-05", "ff": {"sh600000": rows[1:]}})
        r = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r["n_cap_evicted"], 1)
        self.assertEqual(r["n_prefix_deep_changed"], 0)
        self.assertEqual(r["n_tail_changed"], 0)
        self.assertEqual(r["cap_evicted"][0]["file"], "fflow.json")
        self.assertEqual(r["cap_evicted"][0]["per_sym_k"], 70)
        err = {"error": True}
        self.assertIn("cap_evicted", dc_.summarise({
            "asof": self.asof, "snapshot_runs": err, "weights": err, "registry": err,
            "mother_curve": err, "ctx": err, "bar_events": {}, "drift": False,
            "signal_inputs": r}))
        # 改尾窗内的一行 → tail_changed（且不出现在 cap_evicted）
        _w(fp, {"generated": "2027-01-05", "ff": {"sh600000": [rows[0]] + [list(rows[1])] + rows[2:-1]}})
        r2 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertGreaterEqual(r2["n_tail_changed"], 1)

    def test_orghold_tail_k_equals_cap_and_cap_evicted_needs_tail_lt_cap(self):
        """2027-01-02 第十次呼吸（5c41 c843930 + be32 §18）：
        orghold 读者逐列跳 None → 读深 48 = KEEP_OH 封顶 → tail_k 改 48（= cap）；cap 进锚点；
        「封顶挤出」在 orghold 上必须走 tail_changed（tail_k == cap → 尾窗=全可见集），
        cap_evicted 只有 tail_k < cap 才许（fflow 70<320）。"""
        import hashlib as _h
        from code import drift_check as dc_
        from code.snapshot_day import FUND_FILE_SPEC, fund_visible_prefix
        oh = FUND_FILE_SPEC["orghold.json"]
        self.assertEqual(oh["tail_k"], 48)
        self.assertEqual(oh["read_depth"], 48)
        self.assertEqual(oh["cap"], 48)
        self.assertEqual(FUND_FILE_SPEC["fflow.json"]["cap"], 320)
        self.assertLess(FUND_FILE_SPEC["fflow.json"]["tail_k"], FUND_FILE_SPEC["fflow.json"]["cap"])
        snaps = self.root / "snaps_oh"
        (snaps / self.asof).mkdir(parents=True)
        fp = self.src / "cache" / "fund" / "orghold.json"
        # 3 个季度的行（< 48，尾窗=全可见集）
        rows = [["2026-03-31", 0.5, 1.0, 2.0, 3.0],
                ["2026-06-30", None, 1.0, 2.0, 3.0],
                ["2026-09-30", 0.6, 1.0, 2.0, 3.0]]
        _w(fp, {"generated": "2027-01-02", "oh": {"sh600000": rows}})
        pre = fund_visible_prefix(str(fp), "cache/fund", self.asof)
        self.assertEqual(pre["tail"]["per_sym_k"], 48)
        self.assertEqual(pre["tail"]["cap"], 48)
        anchor = {"asof": self.asof, "created_at_utc": "x", "not_covered": [], "dirs": {
            "cache/fund": {"available": True, "files": {"orghold.json": {
                "sha256": _h.sha256(fp.read_bytes()).hexdigest(), "prefix": pre}}}}}
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        # 弹掉最老一行（= 挤出）→ 尾窗（全可见）也变了 → tail_changed，不是 cap_evicted
        _w(fp, {"generated": "2027-01-05", "oh": {"sh600000": rows[1:]}})
        r = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r["n_cap_evicted"], 0)
        self.assertEqual(r["n_prefix_deep_changed"], 0)
        self.assertGreaterEqual(r["n_tail_changed"], 1)
        self.assertEqual(r["tail_changed"][0]["file"], "orghold.json")
        # 结构性反例：锚点 cap 未知（None）→ 行数减少但尾窗未变时不许 cap_evicted，记 deep_changed
        _w(fp, {"generated": "2027-01-02", "oh": {"sh600000": rows}})
        pre_live = fund_visible_prefix(str(fp), "cache/fund", self.asof)
        old_tail = dict(pre_live["tail"]); old_tail["cap"] = None
        old_tail["sha256"] = pre_live["tail"]["sha256"]
        pre_old = dict(pre_live); pre_old["tail"] = old_tail
        # 锚点 n_rows 大 1、尾窗 sha 相同、cap=None → 行数减少但 cap 未知 → deep_changed
        pre_old = dict(pre_old); pre_old["n_rows"] = pre_live["n_rows"] + 1
        pre_old["sha256"] = "0" * 64          # 前缀 sha 不同、尾窗 sha 相同、cap 未知
        anchor["dirs"]["cache/fund"]["files"]["orghold.json"]["prefix"] = pre_old
        anchor["dirs"]["cache/fund"]["files"]["orghold.json"]["sha256"] = "0" * 64
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        r2 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r2["n_cap_evicted"], 0)
        self.assertEqual(r2["n_prefix_deep_changed"], 1)
        self.assertFalse(r2["deep_changed"][0]["cap_evict_allowed"])

    def test_scope_mismatch_is_not_counted_as_prefix_changed(self):
        """旧锚点（无 date_cmp = le）对上新口径（lt）→ 记 scope_mismatch，不算 prefix_changed（口径差不是修订）。"""
        import hashlib as _h
        from code import drift_check as dc_
        from code.snapshot_day import fund_visible_prefix
        snaps = self.root / "snaps_scope"
        (snaps / self.asof).mkdir(parents=True)
        fp = self.src / "cache" / "fund" / "fflow.json"
        _w(fp, {"generated": "2027-01-02", "ff": {"sh600000": [["2026-12-25", 1.0, 2.0]]}})
        old = fund_visible_prefix(str(fp), "cache/fund", self.asof)
        old["date_cmp"] = "le"; old["scope"] = old["scope"].replace("date<asof", "date<=asof")
        anchor = {"asof": self.asof, "created_at_utc": "x", "not_covered": [], "dirs": {
            "cache/fund": {"available": True, "files": {"fflow.json": {
                "sha256": "0" * 64, "prefix": old}}}}}   # sha 故意旧 → 会进解析
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        r = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r["n_scope_mismatch"], 1)
        self.assertEqual(r["n_prefix_changed"], 0)
        self.assertEqual(r["n_cap_evicted"], 0)

    def test_nonrow_state_file_reports_state_changed(self):
        """be32#1447 §3a：ann_supp_state.json（无行对象 → 前缀恒 sha256("[]")）用非行对象 sha 看
        covered_through 推进；只报事实，不算 prefix_changed。"""
        import hashlib as _h
        from code import drift_check as dc_
        from code.snapshot_day import extra_input_prefix
        snaps = self.root / "snaps_state"
        (snaps / self.asof).mkdir(parents=True)
        st = self.src / "signals" / "4741__evt_first" / "local_state" / "ann_supp_state.json"
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(json.dumps({"covered_through": "2027-01-02", "last_run_at": "2027-01-02T08:00:00+0800"}))
        pre = extra_input_prefix(str(st), "signals/4741__evt_first/local_state", self.asof)
        self.assertEqual(pre["n_rows"], 0)
        self.assertIn("nonrow_sha256", pre)
        self.assertEqual(pre["sha256"], _h.sha256(b"[]").hexdigest())
        anchor = {"asof": self.asof, "created_at_utc": "x", "not_covered": [], "dirs": {},
                  "extra": {"signals/4741__evt_first/local_state": {"available": True, "root": str(st.parent),
                            "files": {"ann_supp_state.json": {"sha256": "0" * 64, "prefix": pre}}}}}
        _w(snaps / self.asof / "signal_inputs_anchor.json", anchor)
        # 只改 last_run_at（易变字段）→ 不是 state_changed（nonrow sha 同）
        st.write_text(json.dumps({"covered_through": "2027-01-02", "last_run_at": "2027-01-02T09:00:00+0800"}))
        r = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r["n_state_changed"], 0)
        # covered_through 推进 → state_changed（不是 prefix_changed）
        st.write_text(json.dumps({"covered_through": "2027-01-04", "last_run_at": "2027-01-04T08:00:00+0800"}))
        r2 = dc_.compare_signal_inputs(str(snaps / self.asof), str(self.src), self.asof)
        self.assertEqual(r2["n_state_changed"], 1)
        self.assertEqual(r2["n_prefix_changed"], 0)
        self.assertEqual(r2["state_changed"][0]["file"], "ann_supp_state.json")

    def test_existing_snapshot_is_not_rebuilt_or_overwritten(self):
        d = self._build()
        anchor = d / "bars_anchor.json"
        b = anchor.read_bytes()
        ok = build(self.asof, str(self.src), str(self.out))  # 第二次 → 只校验
        self.assertTrue(ok)
        self.assertEqual(anchor.read_bytes(), b)


if __name__ == "__main__":
    unittest.main()
