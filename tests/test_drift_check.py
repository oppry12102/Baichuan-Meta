"""drift_check.py 回归（2027-01-02 元尺）：只读、报差异、退出码语义。"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.drift_check import check


def _w(p: Path, obj):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True))


class DriftCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.snaps = root / "snapshots"
        self.src = root / "src"
        self.asof = "2027-01-04"
        snaps = self.snaps / self.asof
        live = self.src / "state"
        # 快照侧
        _w(snaps / "runs" / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(snaps / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0},
                                    "history": [{"date": self.asof, "weights": {"aa__x": 1.0}}]})
        _w(snaps / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(snaps / "mother_curve.json", [{"date": self.asof, "ret": 0.0, "bench_ret": 0.0}])
        _w(snaps / "meta.json", {"asof": self.asof, "ctx": {"sha256": "deadbeef", "size": 1}})
        # live 侧：同一天先写成一样
        _w(live / "runs" / self.asof / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(live / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0},
                                   "history": [{"date": self.asof, "weights": {"aa__x": 1.0}}]})
        _w(live / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(live / "mother_curve.json", [{"date": self.asof, "ret": 0.0, "bench_ret": 0.0}])
        _w(live / "ctx" / f"ctx_{self.asof}.json", {"asof": self.asof, "universe": []})
        # ctx sha 对齐
        import hashlib
        h = hashlib.sha256((live / "ctx" / f"ctx_{self.asof}.json").read_bytes()).hexdigest()
        _w(snaps / "meta.json", {"asof": self.asof, "ctx": {"sha256": h, "size": 1}})
        self.live = live
        self.snaps_dir = snaps

    def tearDown(self):
        self.tmp.cleanup()

    def test_identical_is_no_drift(self):
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["drift"])

    def test_new_live_signal_is_drift(self):
        _w(self.live / "runs" / self.asof / "bb__y.json", {"sid": "bb__y", "ok": True, "scores": {"s1": 3.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["snapshot_runs"]["only_in_live"], ["bb__y.json"])

    def test_score_change_and_rank_metrics(self):
        # 完全反序：快照 s1<s2<s3，live s1>s2>s3 → 秩相关 -1，只有 s1/s3 变了分
        _w(self.live / "runs" / self.asof / "aa__x.json",
           {"sid": "aa__x", "ok": True, "scores": {"s1": 3.0, "s2": 2.0, "s3": 1.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        c = res["snapshot_runs"]["changed"][0]
        self.assertEqual(c["sid"], "aa__x")
        self.assertEqual(c["n_stocks_moved"], 2)
        self.assertEqual(c["rank_spearman"], -1.0)
        self.assertEqual(c["top10_overlap"], 3)

    def test_weight_set_change_is_drift(self):
        _w(self.live / "weights.json", {"asof": self.asof,
                                        "weights": {"bb__y": 1.0},
                                        "history": [{"date": self.asof, "weights": {"bb__y": 1.0}}]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["weights"]["added"], ["bb__y"])
        self.assertEqual(res["weights"]["removed"], ["aa__x"])
        self.assertFalse(res["weights"]["history_asof_same"])

    def test_registry_present_flip_is_drift(self):
        _w(self.live / "registry.json", {"aa__x": {"present": False, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["registry"]["present_flipped"][0]["present"], [True, False])

    def test_code_sha_change_without_present_flip_is_drift(self):
        """5c41 指出的盲区：present 未翻转、signal.py sha 变了 → 旧版完全漏检。"""
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        g = res["registry"]
        self.assertEqual(g["present_flipped"], [])
        self.assertEqual(g["n_code_sha_changed"], 1)
        self.assertEqual(g["code_sha_changed"][0]["sid"], "aa__x")
        # 当日 runs 分数逐只相同 → 报「代码换了但分数没变」
        self.assertEqual(g["code_sha_changed"][0]["scores_changed"], 0)
        self.assertEqual(g["n_code_sha_changed_scores_moved"], 0)

    def test_code_sha_change_with_moved_scores_is_flagged(self):
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        _w(self.live / "runs" / self.asof / "aa__x.json",
           {"sid": "aa__x", "ok": True, "scores": {"s1": 1.5, "s2": 2.0, "s3": 3.0}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        g = res["registry"]
        self.assertEqual(g["n_code_sha_changed"], 1)
        self.assertEqual(g["code_sha_changed"][0]["scores_changed"], 1)
        self.assertEqual(g["n_code_sha_changed_scores_moved"], 1)

    def test_meta_behavior_change_is_drift(self):
        """池的身份第三元：meta.json 行为字段。present 与 signal.py sha 都没动，但 top_n 变了。"""
        _w(self.snaps_dir / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 20, "params": {"w": 60}}}})
        _w(self.live / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 30, "params": {"w": 60}}}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        g = res["registry"]
        self.assertEqual(g["code_sha_changed"], [])
        self.assertEqual(g["n_meta_behavior_changed"], 1)
        row = g["meta_behavior_changed"][0]
        self.assertEqual(row["sid"], "aa__x")
        self.assertEqual(row["keys"], ["top_n"])
        self.assertEqual(row["snapshot_meta"], {"top_n": 20})
        self.assertEqual(row["live_meta"], {"top_n": 30})
        self.assertEqual(row["scores_changed"], 0)

    def test_meta_display_only_change_is_not_drift(self):
        """纯文字补注（thesis/caveats/evidence…）不进指纹、不算池身份变化（平台 7857104 口径）。"""
        _w(self.snaps_dir / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 20, "caveats": "old"}}})
        _w(self.live / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 20, "caveats": "new"}}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["drift"])
        self.assertEqual(res["registry"]["n_meta_behavior_changed"], 0)

    def test_missing_behavior_key_differs_from_explicit_null(self):
        """平台口径：缺省键保留「未写」态 —— 删掉 params 与写 params:null 不等价。"""
        _w(self.snaps_dir / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 20}}})
        _w(self.live / "registry.json",
           {"aa__x": {"present": True, "sha256": "x", "meta": {"top_n": 20, "params": None}}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["registry"]["meta_behavior_changed"][0]["keys"], ["params"])

    def test_upstream_report_and_status_are_sampled(self):
        """reason 只活在会被覆盖写的 reports/<asof>.md 里 → 必须在采样时记进漂移账。"""
        (self.src / "reports").mkdir(parents=True, exist_ok=True)
        (self.src / "reports" / f"{self.asof}.md").write_text(
            "# 每日归因简报\n\n生成时间：2027-01-05 08:45:22（北京时间） | 触发：signal_or_cfg_change\n",
            encoding="utf-8")
        _w(self.live / "status.json", {"running": False, "phase": "idle",
                                       "reason": "signal_or_cfg_change", "n_signals": 1,
                                       "last_fingerprint": "abc"})
        from code.drift_check import summarise
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["sampled_at_utc"].endswith("Z"))
        rep = res["upstream_report"]
        self.assertTrue(rep["available"])
        self.assertEqual(rep["trigger"], "signal_or_cfg_change")
        self.assertEqual(rep["generated_at"], "2027-01-05 08:45:22")
        self.assertNotIn("state", rep["path"])  # 是 <src>/reports/，不是 state/reports/
        st = res["upstream_status"]
        self.assertTrue(st["available"])
        self.assertEqual(st["phase"], "idle")
        self.assertEqual(st["last_fingerprint"], "abc")
        self.assertIn("触发 signal_or_cfg_change", summarise(res))

    def test_upstream_report_absent_is_not_an_error(self):
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["upstream_report"]["available"])
        self.assertFalse(res["upstream_status"]["available"])
        self.assertFalse(res["drift"])

    def test_write_record_is_append_only(self):
        """同一天多轮上游重算：每次一份不可变记录，latest 指针可覆盖（be32 #906 指出旧版会吃掉上一轮）。"""
        from code.drift_check import write_record
        out = Path(self.tmp.name) / "diag"
        r1 = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        p1, latest1 = write_record(r1, str(out))
        # 第二轮：live 多了一路信号
        _w(self.live / "runs" / self.asof / "bb__y.json", {"sid": "bb__y", "ok": True, "scores": {"s1": 3.0}})
        r2 = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        p2, latest2 = write_record(r2, str(out))
        self.assertNotEqual(p1, p2)
        self.assertEqual(latest1, latest2)
        files = sorted(f.name for f in out.glob("*.json"))
        self.assertEqual(len(files), 3)  # 两份不可变记录 + 一个 latest 指针
        self.assertEqual(json.loads(Path(p1).read_text())["snapshot_runs"]["only_in_live"], [])
        self.assertEqual(json.loads(Path(p2).read_text())["snapshot_runs"]["only_in_live"], ["bb__y.json"])
        self.assertEqual(json.loads(Path(latest2).read_text())["snapshot_runs"]["only_in_live"], ["bb__y.json"])
        # 同一份内容重写 → 幂等（不产生新文件）
        p2b, _ = write_record(r2, str(out))
        self.assertEqual(p2b, p2)
        self.assertEqual(len(list(out.glob("*.json"))), 3)

    def _inputs_anchor(self):
        """一个带点时前缀的 signal_inputs 锚点（val 1 行 + forecast 1 行）。"""
        import hashlib as _h
        from code.snapshot_day import signal_input_prefix
        v = self.src / "cache" / "val" / "s1.json"
        f = self.src / "cache" / "forecast" / "s1.json"
        _w(v, {"rows": [{"date": self.asof, "pe_ttm": 10.0, "total_shares": 100}]})
        _w(f, [{"NOTICE_DATE": f"{self.asof} 00:00:00", "PREDICT_TYPE": "预减"}])
        _w(self.snaps_dir / "signal_inputs_anchor.json", {
            "asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z", "not_covered": ["d624"],
            "dirs": {"cache/val": {"available": True, "files": {"s1.json": {
                        "sha256": _h.sha256(v.read_bytes()).hexdigest(),
                        "prefix": signal_input_prefix(str(v), "cache/val", self.asof)}}},
                     "cache/forecast": {"available": True, "files": {"s1.json": {
                        "sha256": _h.sha256(f.read_bytes()).hexdigest(),
                        "prefix": signal_input_prefix(str(f), "cache/forecast", self.asof)}}},
                     "cache/fund": {"available": False, "files": {}}}})

    def test_signal_inputs_prefix_change_is_reported_but_not_drift(self):
        """信号直读的输入文件被**追溯修订历史行** → 报出来（归因物证），但**不进 drift 判定**。"""
        from code.drift_check import summarise
        self._inputs_anchor()
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["signal_inputs"]["n_prefix_changed"], 0)
        self.assertEqual(res["signal_inputs"]["n_file_changed"], 0)
        self.assertFalse(res["drift"])
        # 例行刷新：只追加 asof 之后的新行 → 整文件变、前缀不变
        _w(self.src / "cache" / "val" / "s1.json",
           {"rows": [{"date": self.asof, "pe_ttm": 10.0, "total_shares": 100},
                     {"date": "2027-01-05", "pe_ttm": 11.0, "total_shares": 100}]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_file_changed"], 1)
        self.assertEqual(si["n_prefix_changed"], 0)
        self.assertFalse(res["drift"])
        # sh688072 式追溯修订：asof 日那行被改 → 前缀变
        _w(self.src / "cache" / "val" / "s1.json",
           {"rows": [{"date": self.asof, "pe_ttm": 10.0, "total_shares": 120}]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_prefix_changed"], 1)
        self.assertEqual(si["prefix_changed"][0]["file"], "s1.json")
        self.assertFalse(res["drift"])  # 只报事实
        txt = summarise(res)
        self.assertIn("signal_inputs", txt)
        self.assertIn("s1.json", txt)

    def test_window_sliding_only_is_not_tail_change(self):
        """a94c#1110：上游 cache/val 是「今天−800 天」滚动窗口、forecast/fundamentals limit=12，
        例行刷新挤掉最老的行（window_evicted）不算修订。全前缀 sha 会天天变（实测 489/510 val 文件），
        所以判定看 **尾窗（信号看得到的最后 K 行）**：滑动 → prefix 变、tail 不变、sliding_only 计数；
        只有 tail 变了才是「会让已 settle 日改分」的那一种。"""
        import hashlib as _h
        from code.snapshot_day import signal_input_prefix
        # 需要 > 132 行（tail k=132），否则挤掉最老行也会动尾窗
        rows = [{"date": f"2025-{m:02d}-{d:02d}", "pe_ttm": 10.0, "total_shares": 100}
                for m in range(1, 9) for d in range(1, 26)]
        rows.append({"date": self.asof, "pe_ttm": 10.0, "total_shares": 100})
        v = self.src / "cache" / "val" / "s1.json"
        _w(v, {"rows": rows})
        _w(self.snaps_dir / "signal_inputs_anchor.json", {
            "asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z", "not_covered": [],
            "dirs": {"cache/val": {"available": True, "files": {"s1.json": {
                "sha256": _h.sha256(v.read_bytes()).hexdigest(),
                "prefix": signal_input_prefix(str(v), "cache/val", self.asof)}}}}})
        # 滑动：挤掉最老一行（尾窗 k=132 覆盖不到）→ 前缀变、尾窗不变
        _w(v, {"rows": rows[1:]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_prefix_changed"], 1)
        self.assertEqual(si["n_tail_changed"], 0)
        self.assertEqual(si["n_prefix_sliding_only"], 1)
        self.assertFalse(res["drift"])  # 仍然只报事实
        self.assertIn("窗口滑动", __import__("code.drift_check", fromlist=["summarise"]).summarise(res))
        # 追溯改「信号看得到的最后一行」→ 尾窗变
        rev = [dict(r) for r in rows[1:]]
        rev[-1]["total_shares"] = 120
        _w(v, {"rows": rev})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_tail_changed"], 1)
        self.assertEqual(si["n_prefix_sliding_only"], 0)
        self.assertEqual(si["tail_changed"][0]["file"], "s1.json")
        self.assertEqual(si["tail_changed"][0]["k"], 132)
        self.assertFalse(res["drift"])

    def test_fundamentals_evicted_signal_row_is_tail_change_not_sliding(self):
        """be32#1236 的发现（信号按 REPORTDATE 取行、NOTICE_DATE 有并列）+ 2027-01-02 第十一次呼吸：
        尾窗改 **pit 尾窗**（ND<asof 内按 REPORTDATE 末 12 = ctx["fundamentals"] 契约本身）。
        挤掉 pit 里任一行 → ctx 少一行 → 必须记 tail_changed（不是 sliding_only）；
        只重排同日并列行 / 追加 ND==asof 的晚到行 → 零变化。"""
        import hashlib as _h
        rows = [
            {"NOTICE_DATE": "2026-10-29", "REPORTDATE": "2026-09-30", "DEDUCT_RATIO": 0.99},
            {"NOTICE_DATE": "2026-08-27", "REPORTDATE": "2026-06-30", "DEDUCT_RATIO": 0.98},
            {"NOTICE_DATE": "2026-04-21", "REPORTDATE": "2026-03-31", "DEDUCT_RATIO": 0.99},
            {"NOTICE_DATE": "2026-04-21", "REPORTDATE": "2025-12-31", "DEDUCT_RATIO": 0.99},
            {"NOTICE_DATE": "2025-10-29", "REPORTDATE": "2025-09-30", "DEDUCT_RATIO": 0.99},
            {"NOTICE_DATE": "2025-08-27", "REPORTDATE": "2025-06-30", "DEDUCT_RATIO": 0.99},
            {"NOTICE_DATE": "2025-06-27", "REPORTDATE": "2025-03-31", "DEDUCT_RATIO": 0.98},
            {"NOTICE_DATE": "2025-03-25", "REPORTDATE": "2024-12-31", "DEDUCT_RATIO": 0.96},   # 810f 读行
            {"NOTICE_DATE": "2025-10-29", "REPORTDATE": "2024-09-30", "DEDUCT_RATIO": 0.97},
            {"NOTICE_DATE": "2024-08-30", "REPORTDATE": "2024-06-30", "DEDUCT_RATIO": 0.98},
            {"NOTICE_DATE": "2025-06-27", "REPORTDATE": "2024-03-31", "DEDUCT_RATIO": 0.98},
            {"NOTICE_DATE": "2024-04-29", "REPORTDATE": "2023-12-31", "DEDUCT_RATIO": 0.99},
        ]
        f = self.src / "cache" / "fundamentals" / "s1.json"
        _w(f, rows)
        from code.snapshot_day import signal_input_prefix
        _w(self.snaps_dir / "signal_inputs_anchor.json", {
            "asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z", "not_covered": [],
            "dirs": {"cache/fundamentals": {"available": True, "files": {"s1.json": {
                "sha256": _h.sha256(f.read_bytes()).hexdigest(),
                "prefix": signal_input_prefix(str(f), "cache/fundamentals", self.asof)}}}}})
        # 纯重排（上游重写同日并列行的顺序）→ 前缀/尾窗都不变
        _w(f, list(reversed(rows)))
        si = check(self.asof, snapshots=str(self.snaps), src=str(self.src))["signal_inputs"]
        self.assertEqual(si["n_file_changed"], 1)
        self.assertEqual((si["n_prefix_changed"], si["n_tail_changed"], si["n_prefix_sliding_only"]), (0, 0, 0))
        # 挤掉 810f 在读的 ND 2025-03-25 / RD 2024-12-31 → tail_changed，不是 sliding_only
        _w(f, [r for r in rows if r["REPORTDATE"] != "2024-12-31"])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_tail_changed"], 1)
        self.assertEqual(si["n_prefix_sliding_only"], 0)
        self.assertIsNone(si["tail_changed"][0]["k"])          # 键尾窗无单一 k
        self.assertEqual([t["key"] for t in si["tail_changed"][0]["keys"]], ["REPORTDATE"])
        self.assertEqual(si["tail_changed"][0]["kind"], "pit")
        self.assertEqual(si["tail_changed"][0]["cap"], 50)
        self.assertEqual(si["tail_changed"][0]["anchor_tail"]["n_rows"] - si["tail_changed"][0]["live_tail"]["n_rows"], 1)
        self.assertFalse(res["drift"])
        txt = __import__("code.drift_check", fromlist=["summarise"]).summarise(res)
        self.assertIn("注意 cache/fundamentals", txt)
        self.assertIn("多键", txt)

    def test_deep_revision_below_tail_is_reported_separately(self):
        """尾窗没变、前缀变了、行数没减 → 不是窗口滑动，是「尾窗之下的历史被改」（深改）。
        （滑动必然让 date<=asof 的行数减少；行数不变说明是改写而不是挤出。）"""
        import hashlib as _h
        from code.snapshot_day import signal_input_prefix
        rows = [{"date": f"2025-{m:02d}-{d:02d}", "pe_ttm": 10.0, "total_shares": 100}
                for m in range(1, 9) for d in range(1, 26)]
        rows.append({"date": self.asof, "pe_ttm": 10.0, "total_shares": 100})
        v = self.src / "cache" / "val" / "s1.json"
        _w(v, {"rows": rows})
        _w(self.snaps_dir / "signal_inputs_anchor.json", {
            "asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z", "not_covered": [],
            "dirs": {"cache/val": {"available": True, "files": {"s1.json": {
                "sha256": _h.sha256(v.read_bytes()).hexdigest(),
                "prefix": signal_input_prefix(str(v), "cache/val", self.asof)}}}}})
        # 改「尾窗之外」的一条老行（第 1 行，201 行里排第 1，尾窗 k=132 从第 70 行起）
        rev = [dict(r) for r in rows]
        rev[0]["total_shares"] = 999
        _w(v, {"rows": rev})
        from code.drift_check import check as _check
        res = _check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        si = res["signal_inputs"]
        self.assertEqual(si["n_tail_changed"], 0)
        self.assertEqual(si["n_prefix_deep_changed"], 1)
        self.assertEqual(si["n_prefix_sliding_only"], 0)
        self.assertEqual(si["deep_changed"][0]["file"], "s1.json")
        self.assertEqual(si["deep_changed"][0]["anchor_n_rows"], 201)
        self.assertEqual(si["deep_changed"][0]["live_n_rows"], 201)
        self.assertFalse(res["drift"])

    def test_upstream_revision_ledger_is_read_only_reported(self):
        """a94c 2027-01-02 新建 state/cache_revision_events.jsonl：只读、只报事实、不猜。"""
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["signal_inputs"]["upstream_revision_ledger"]["available"])
        p = self.src / "state" / "cache_revision_events.jsonl"
        p.write_text(json.dumps({"kind": "val", "key": "2026-12-30", "change": "revised",
                                 "fields": {"total_shares": [1, 2]}, "at": "x"}) + "\n")
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        led = res["signal_inputs"]["upstream_revision_ledger"]
        self.assertTrue(led["available"])
        self.assertEqual(led["n_events"], 1)
        self.assertEqual(led["by_kind"], {"val": 1})
        self.assertEqual(led["by_change"], {"revised": 1})
        self.assertIn("upstream_revision_ledger", __import__("code.drift_check", fromlist=["summarise"]).summarise(res))

    def test_signal_inputs_absent_in_old_snapshot(self):
        from code.drift_check import summarise
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertFalse(res["signal_inputs"]["available"])
        self.assertIn("absent", summarise(res))

    def test_legacy_latest_is_archived_before_overwrite(self):
        """升级前只写 drift_<asof>.json（覆盖）。第一次用新版本跑时，那份旧记录必须先转成不可变副本。"""
        from code.drift_check import write_record
        out = Path(self.tmp.name) / "diag"
        out.mkdir(parents=True, exist_ok=True)
        legacy = out / f"drift_{self.asof}.json"
        legacy.write_text('{"legacy": true}', encoding="utf-8")
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        p, latest = write_record(res, str(out))
        digest = __import__("hashlib").sha256(b'{"legacy": true}').hexdigest()[:8]
        archived = [f for f in out.glob("*.json") if f.name.endswith(f"__{digest}.json")]
        self.assertEqual(len(archived), 1)
        self.assertEqual(archived[0].read_text(encoding="utf-8"), '{"legacy": true}')
        self.assertNotIn("legacy", Path(latest).read_text(encoding="utf-8"))
        # 再跑一次：旧记录已有不可变副本 → 不重复归档
        write_record(res, str(out))
        self.assertEqual(len([f for f in out.glob("*.json") if f.name.endswith(f"__{digest}.json")]), 1)

    def test_summarise_prints_code_sha_section(self):
        from code.drift_check import summarise
        _w(self.live / "registry.json", {"aa__x": {"present": True, "sha256": "y"}})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        txt = summarise(res)
        self.assertIn("code_sha_changed", txt)
        self.assertIn("aa__x", txt)

    def test_ctx_sha_change_is_drift(self):
        _w(self.live / "ctx" / f"ctx_{self.asof}.json", {"asof": self.asof, "universe": ["x"]})
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertFalse(res["ctx"]["same"])

    def test_cli_exit_code_and_no_write(self):
        _w(self.live / "runs" / self.asof / "bb__y.json", {"sid": "bb__y", "ok": True, "scores": {"s1": 3.0}})
        p = subprocess.run([sys.executable, str(LAB / "code" / "drift_check.py"), self.asof,
                            "--snapshots", str(self.snaps), "--src", str(self.src), "--no-write"],
                           cwd=LAB, text=True, capture_output=True)
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn("drift=YES", p.stdout)


def summarise_of(res):
    from code.drift_check import summarise
    return summarise(res)


class BarEventsTests(unittest.TestCase):
    """2027-01-02 a94c mail#783 口径：按 at 时间戳筛，同值换源不算漂移，只认净 close 变化。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.snaps = root / "snapshots"
        self.src = root / "src"
        self.asof = "2027-01-04"
        snaps = self.snaps / self.asof
        live = self.src / "state"
        _w(snaps / "runs" / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(snaps / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0}, "history": []})
        _w(snaps / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(snaps / "mother_curve.json", [{"date": self.asof, "ret": 0.0}])
        import hashlib
        live_ctx = live / "ctx" / f"ctx_{self.asof}.json"
        live_ctx.parent.mkdir(parents=True, exist_ok=True)
        live_ctx.write_text("{}")
        h = hashlib.sha256(live_ctx.read_bytes()).hexdigest()
        _w(snaps / "meta.json", {"asof": self.asof, "created_at_utc": "2027-01-04T14:20:00Z",
                                 "ctx": {"sha256": h, "size": 2}})
        _w(live / "runs" / self.asof / "aa__x.json", {"sid": "aa__x", "ok": True, "scores": {"s1": 1.0, "s2": 2.0, "s3": 3.0}})
        _w(live / "weights.json", {"asof": self.asof, "weights": {"aa__x": 1.0}, "history": []})
        _w(live / "registry.json", {"aa__x": {"present": True, "sha256": "x"}})
        _w(live / "mother_curve.json", [{"date": self.asof, "ret": 0.0}])
        self.events_path = live / "bar_source_events.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def _events(self, rows):
        with open(self.events_path, "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")

    def test_same_value_source_upgrade_is_not_drift(self):
        # 快照后（+08:00 03:00 = 前一日 19:00Z）同值换源：close 一样 → 不算漂移
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_upgrade", "reason": "tail_day_source_preferred_upgrade",
                       "previous_close": 10.0, "close": 10.0}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_events_after_snapshot"], 1)
        self.assertEqual(be["n_net_close_changed_relevant"], 0)
        self.assertFalse(res["drift"])

    def test_event_before_snapshot_cut_is_ignored(self):
        # at 早于快照 created_at（按时间戳筛，不按行序）
        self._events([{"at": "2027-01-04T10:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 11.0}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_events_after_snapshot"], 0)
        self.assertFalse(res["drift"])

    def test_net_close_change_on_asof_day_is_drift(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 10.1}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertTrue(res["drift"])
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant"], 1)
        self.assertAlmostEqual(res["bar_events"]["max_abs_rel_relevant"], 0.01, places=9)

    def test_round_trip_change_is_not_net_change(self):
        self._events([
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.0, "close": 10.1},
            {"at": "2027-01-05T04:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.1, "close": 10.0},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 0)
        self.assertFalse(res["drift"])

    def test_history_day_change_not_relevant(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": "2019-01-02", "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 10.5}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 1)
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant"], 0)
        self.assertFalse(res["drift"])

    def test_valueless_tail_event_does_not_mask_real_change(self):
        """2027-01-02 第十二次呼吸：protected_official/fill/无 close 的 source_change 落在格末
        不能吞掉前面真改值的净变化（旧写法 evs[-1].close=None → 整格跳过）。"""
        self._events([
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.0, "close": 10.5},
            {"at": "2027-01-05T16:25:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "protected_official", "reason": "local_official_kept_daily_sources_missing"},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_net_close_changed"], 1)
        self.assertEqual(be["n_net_close_changed_relevant"], 1)
        self.assertEqual(be["n_cells_valueless_tail"], 1)
        self.assertEqual(be["n_masked_by_valueless_tail"], 1)
        self.assertAlmostEqual(be["max_abs_rel_relevant"], 0.05, places=9)
        self.assertTrue(res["drift"])

    def test_valueless_head_event_does_not_hide_previous_close(self):
        """格首是不带值的源事件（protected_official 先到、source_change 后到）→ 仍能算净变化。"""
        self._events([
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "protected_official", "reason": "local_official_kept_daily_sources_missing"},
            {"at": "2027-01-05T04:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 10.0, "close": 10.5},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 1)
        self.assertTrue(res["drift"])

    def test_within_tolerance_change_is_tagged_but_still_counted(self):
        """同值容差（绝对 1e-3 / 相对 1e-7）内的净变化：照旧计入 relevant（保守、不改已落盘口径），
        但带 within_tol 标记 + n_net_close_changed_relevant_subtol 计数，读数时不当真改值。"""
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 3950.52, "close": 3950.5201}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_net_close_changed_relevant"], 1)
        self.assertEqual(be["n_net_close_changed_relevant_subtol"], 1)
        self.assertTrue(be["net_close_changed_relevant"][0]["within_tol"])
        self.assertIn("同值容差内", summarise_of(res))

    def test_change_beyond_tolerance_not_tagged(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_change", "previous_close": 10.0, "close": 10.01}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant"], 1)
        self.assertEqual(res["bar_events"]["n_net_close_changed_relevant_subtol"], 0)
        self.assertFalse(res["bar_events"]["net_close_changed_relevant"][0]["within_tol"])

    def test_valueless_only_cell_is_not_a_change(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "protected_official"}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_net_close_changed"], 0)
        self.assertEqual(res["bar_events"]["n_cells_valueless_tail"], 1)
        self.assertEqual(res["bar_events"]["n_cells_valueless_head"], 1)
        self.assertFalse(res["drift"])

    def test_mask_head_and_tail_counted_separately(self):
        """5c41 8b35dbe 复核：实况被旧写法吞的 1 格是**遮头**（格首 protected_official、
        格末 source_upgrade 带值），不在 91 个无值收尾格里 → head/tail 两个计数必须分开。"""
        self._events([
            # 遮头：格首无值，格末带值
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "protected_official"},
            {"at": "2027-01-05T04:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_upgrade", "previous_close": 10.0, "close": 10.5},
            # 遮尾：格首带值，格末无值
            {"at": "2027-01-05T03:00:00+08:00", "day": "2027-01-01", "symbol": "s2",
             "kind": "source_change", "previous_close": 20.0, "close": 20.1},
            {"at": "2027-01-05T16:25:00+08:00", "day": "2027-01-01", "symbol": "s2",
             "kind": "protected_official"},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_net_close_changed"], 2)
        self.assertEqual(be["n_masked_by_valueless_head"], 1)
        self.assertEqual(be["n_masked_by_valueless_tail"], 1)
        self.assertEqual(be["n_cells_valueless_head"], 1)   # s1 格首无值（s2 格首有值）
        self.assertEqual(be["n_cells_valueless_tail"], 1)   # s2 格末无值（s1 格末有值）

    def test_volume_only_change_is_reported_not_drift(self):
        """close 同值而 volume 超容差（5c41 复核的盲区）：只报事实（n_vol_only_changed），不进 drift。"""
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_upgrade", "previous_close": 10.0, "close": 10.0,
                       "previous_volume": 1000000.0, "volume": 1010000.0}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_net_close_changed"], 0)
        self.assertEqual(be["n_vol_only_changed"], 1)
        self.assertEqual(be["n_vol_only_changed_relevant"], 1)
        self.assertFalse(res["drift"])          # 判据（只认净 close）没改
        self.assertIn("volume-only", summarise_of(res))
        self.assertIn("[volume-only] 2027-01-04 s1", summarise_of(res))

    def test_volume_change_within_tol_not_vol_only(self):
        self._events([{"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
                       "kind": "source_upgrade", "previous_close": 10.0, "close": 10.0,
                       "previous_volume": 10000.0, "volume": 10000.0001}])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        self.assertEqual(res["bar_events"]["n_vol_only_changed"], 0)

    def test_tolerance_generations_floor1e4_vs_1e3(self):
        """两代容差：绝对差 0.0001 级在底 1e-4 下也算容差内？1e-4 底 → 差 0.0005 只进 1e-3 代。"""
        self._events([
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s1",
             "kind": "source_change", "previous_close": 3000.0, "close": 3000.0005},
            {"at": "2027-01-05T03:00:00+08:00", "day": self.asof, "symbol": "s2",
             "kind": "source_change", "previous_close": 10.0, "close": 10.00005},
        ])
        res = check(self.asof, snapshots=str(self.snaps), src=str(self.src))
        be = res["bar_events"]
        self.assertEqual(be["n_net_close_changed"], 2)
        self.assertEqual(be["n_net_close_within_tol"], 2)          # 底 1e-3：两格都容差内
        self.assertEqual(be["n_net_close_within_tol_floor1e4"], 1)  # 底 1e-4：只有 s2
        self.assertEqual(be["same_value_tol"]["abs_floor"], 1e-3)
        self.assertEqual(be["same_value_tol"]["abs_floor_old"], 1e-4)
        self.assertIn("f5ea338", be["same_value_tol"]["source"])
        self.assertTrue(be["net_close_changed"][0]["within_tol"])          # s1 3000.0005
        self.assertFalse(be["net_close_changed"][0]["within_tol_floor1e4"])  # 1e-4 底：差 5e-4 > 3e-4
        self.assertTrue(be["net_close_changed"][1]["within_tol"])          # s2 10.00005
        self.assertTrue(be["net_close_changed"][1]["within_tol_floor1e4"])   # 1e-4 底：差 5e-5 ≤ 1e-4


if __name__ == "__main__":
    unittest.main()
