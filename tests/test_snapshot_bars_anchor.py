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

    def test_existing_snapshot_is_not_rebuilt_or_overwritten(self):
        d = self._build()
        anchor = d / "bars_anchor.json"
        b = anchor.read_bytes()
        ok = build(self.asof, str(self.src), str(self.out))  # 第二次 → 只校验
        self.assertTrue(ok)
        self.assertEqual(anchor.read_bytes(), b)


if __name__ == "__main__":
    unittest.main()
