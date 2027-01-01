"""upstream_drift_audit 的回归：只读、判漂移正确、绝不写盘。"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
from code.upstream_drift_audit import audit_labels, bar_events, build_report  # noqa: E402


def _write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


class LabelDriftTests(unittest.TestCase):
    def _fixture(self, root: Path, *, landed_close_1231: float, now_close_1231: float):
        """landed_close_1231 = 写标签那一刻的基准收盘；now_close_1231 = 今天 bars 里的收盘。

        两者分开，才能构造「上游事后改了 bar」的情形。
        """
        _write(root / "cache" / "bars" / "sh000300.json", {"bars": {
            "2026-12-30": {"close": 100.0},
            "2026-12-31": {"close": now_close_1231},
        }})
        _write(root / "cache" / "bars" / "sh600000.json", {"bars": {
            "2026-12-30": {"close": 10.0},
            "2026-12-31": {"close": 11.0},
        }})
        lab_dir = root / "labels"
        bench_ret = landed_close_1231 / 100.0 - 1.0
        ret = 11.0 / 10.0 - 1.0  # 与审计器重算用同一运算，避免夹具自身浮点噪声
        _write(lab_dir / "2026-12-30_h1.json", {
            "asof": "2026-12-30", "h": 1, "mature": True, "target_date": "2026-12-31",
            "bench_ret": bench_ret,
            "labels": {"sh600000": {"ret": ret, "ex": ret - bench_ret}},
        })
        return lab_dir

    def test_identical_when_bars_unchanged(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = self._fixture(root, landed_close_1231=101.0, now_close_1231=101.0)
            rows = audit_labels(root, lab_dir)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["status"], "identical")
            self.assertEqual(rows[0]["n_ret_changed"], 0)

    def test_detects_upstream_bar_revision(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 标签按 101.0 落盘；之后上游把 12-31 基准收盘改成 102.0。
            lab_dir = self._fixture(root, landed_close_1231=101.0, now_close_1231=102.0)
            rows = audit_labels(root, lab_dir)
            self.assertEqual(rows[0]["status"], "drift")
            self.assertGreater(rows[0]["bench_ret_abs_delta"], 0)
            self.assertGreater(rows[0]["bench_ret_rel_delta"], 0)

    def test_audit_never_writes_to_labels(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = self._fixture(root, landed_close_1231=101.0, now_close_1231=102.0)
            before = {p.name: p.read_bytes() for p in lab_dir.iterdir()}
            audit_labels(root, lab_dir)
            after = {p.name: p.read_bytes() for p in lab_dir.iterdir()}
            self.assertEqual(before, after)

    def test_skips_immature_label(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab_dir = self._fixture(root, landed_close_1231=101.0, now_close_1231=101.0)
            _write(lab_dir / "2026-12-31_h1.json", {
                "asof": "2026-12-31", "h": 1, "mature": False, "target_date": None})
            rows = {r["file"]: r for r in audit_labels(root, lab_dir)}
            self.assertEqual(rows["2026-12-31_h1.json"]["status"],
                             "skipped_not_mature_or_calendar_missing")


class BarEventTests(unittest.TestCase):
    def test_counts_close_changes_after_cutoff(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ev = root / "state" / "bar_source_events.jsonl"
            ev.parent.mkdir(parents=True)
            ev.write_text("\n".join(json.dumps(r) for r in [
                {"at": "2026-12-31T18:00:00+08:00", "day": "2026-12-31", "kind": "fill",
                 "close": 1.0, "previous_close": 1.0},
                {"at": "2027-01-01T18:00:00+08:00", "day": "2026-12-31", "kind": "source_upgrade",
                 "close": 1.9, "previous_close": 1.8},
            ]), encoding="utf-8")
            res = bar_events(root, after_day="2026-12-31")
            self.assertEqual(res["n_events"], 2)
            self.assertEqual(res["n_events_after"], 1)
            self.assertEqual(res["n_close_changed_after"], 1)
            self.assertEqual(res["close_changed_days"], ["2026-12-31"])

    def test_missing_event_log_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertFalse(bar_events(Path(td), after_day="2026-12-31")["available"])


class ReadOnlyCliTests(unittest.TestCase):
    def test_cli_reports_snapshot_lacks_bars(self):
        """快照不含 bars → 标签端没有不可变锚点；这是报告里的关键事实，回归钉住。"""
        proc = subprocess.run([sys.executable, str(LAB / "code" / "upstream_drift_audit.py"), "--json"],
                              cwd=LAB, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        for row in report["snapshots"]:
            if row.get("present"):
                self.assertFalse(row["snapshot_contains_bars"])
                self.assertTrue(row["self_verify_ok"])

    def test_cli_writes_nothing(self):
        lab = LAB / "data" / "labels"
        before = {p.name: p.stat().st_mtime_ns for p in lab.iterdir()} if lab.is_dir() else {}
        proc = subprocess.run([sys.executable, str(LAB / "code" / "upstream_drift_audit.py")],
                              cwd=LAB, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        after = {p.name: p.stat().st_mtime_ns for p in lab.iterdir()} if lab.is_dir() else {}
        self.assertEqual(before, after)

    def test_build_report_defaults_do_not_touch_production(self):
        report = build_report()
        self.assertIn("snapshots", report)
        self.assertIn("labels", report)
        self.assertIn("bar_events", report)


if __name__ == "__main__":
    unittest.main()
