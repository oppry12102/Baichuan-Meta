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


class SignalCodeShaTests(unittest.TestCase):
    """抓「仍是 present 但 signal.py 换了」——drift_check.compare_registry 的盲区。"""

    def _fixture(self, root: Path, *, snap_sha: str, live_sha: str, live_scores=None):
        _write(root / "snap" / "2026-12-31" / "registry.json",
               {"s1": {"sha256": snap_sha, "present": True, "meta": {"thesis": "abc"}}})
        _write(root / "live" / "state" / "registry.json",
               {"s1": {"sha256": live_sha, "present": True, "meta": {"thesis": "abc def"}}})
        _write(root / "snap" / "2026-12-31" / "runs" / "s1.json",
               {"sid": "s1", "ok": True, "scores": {"sh600000": 1.0}})
        _write(root / "live" / "state" / "runs" / "2026-12-31" / "s1.json",
               {"sid": "s1", "ok": True, "scores": live_scores or {"sh600000": 1.0}})

    def test_detects_code_change_without_present_flip(self):
        from code.upstream_drift_audit import audit_signal_code_sha
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._fixture(root, snap_sha="a" * 64, live_sha="b" * 64)
            res = audit_signal_code_sha("2026-12-31", root / "live", root / "snap")
            self.assertTrue(res["available"])
            self.assertEqual(res["n_changed"], 1)
            row = res["changed"][0]
            self.assertEqual(row["present"], [True, True])   # present 没翻 → drift_check 会漏
            self.assertEqual(row["n_scores_changed_on_asof"], 0)
            self.assertEqual(row["thesis_appended"], " def")

    def test_flags_when_scores_actually_changed(self):
        from code.upstream_drift_audit import audit_signal_code_sha
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._fixture(root, snap_sha="a" * 64, live_sha="b" * 64,
                          live_scores={"sh600000": 2.0})
            res = audit_signal_code_sha("2026-12-31", root / "live", root / "snap")
            self.assertEqual(res["changed"][0]["n_scores_changed_on_asof"], 1)

    def test_no_change_is_clean(self):
        from code.upstream_drift_audit import audit_signal_code_sha
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._fixture(root, snap_sha="a" * 64, live_sha="a" * 64)
            res = audit_signal_code_sha("2026-12-31", root / "live", root / "snap")
            self.assertEqual(res["n_changed"], 0)


class BarEventTests(unittest.TestCase):
    """bar 事件口径委托给 drift_check.compare_bar_events（a94c mail#783）——这里只钉「确实委托」。"""

    def test_delegates_to_drift_check_single_source_of_truth(self):
        import code.drift_check as dc
        import code.upstream_drift_audit as uda
        self.assertIs(uda.compare_bar_events, dc.compare_bar_events)

    def test_missing_asof_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            res = bar_events(Path(td), Path(td), asof=None)
            self.assertFalse(res["available"])

    def test_missing_snapshot_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            res = bar_events(Path(td), Path(td), asof="2026-12-31")
            self.assertFalse(res["available"])


class SnapshotAnchorFieldTests(unittest.TestCase):
    """2027-01-02 元尺加了 bars_anchor.json → 快照完整性的字段语义要跟着更新。"""

    def _snap(self, root: Path, with_anchor: bool):
        d = root / "snaps" / "2027-01-04"
        _write(d / "meta.json", {"asof": "2027-01-04"})
        if with_anchor:
            _write(d / "bars_anchor.json", {"asof": "2027-01-04", "n_symbols": 2,
                                            "closes": {"sh600000": 10.0},
                                            "missing_day": [], "missing_file": []})
        # manifest: 最小可用清单（verify 会逐字节核）
        import hashlib
        lines = []
        for fn in sorted(os.listdir(d)):
            if fn == "manifest.sha256":
                continue
            lines.append(f"{hashlib.sha256((d / fn).read_bytes()).hexdigest()}  {fn}")
        (d / "manifest.sha256").write_text("\n".join(lines) + "\n")
        return d

    def test_anchor_present_is_reported_and_does_not_claim_bars(self):
        import code.upstream_drift_audit as uda
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, with_anchor=True)
            row = uda.audit_snapshot_integrity("2027-01-04", )
            # 直接调函数要指向临时快照根：改模块常量后恢复
            old = uda.SNAPSHOTS
            try:
                uda.SNAPSHOTS = root / "snaps"
                row = uda.audit_snapshot_integrity("2027-01-04")
            finally:
                uda.SNAPSHOTS = old
            self.assertTrue(row["self_verify_ok"], row["self_verify_msg"])
            self.assertFalse(row["snapshot_contains_bars"])
            self.assertTrue(row["snapshot_has_bars_anchor"])
            self.assertEqual(row["bars_anchor_n_symbols"], 2)
            self.assertEqual(row["bars_anchor_missing_day"], 0)

    def test_anchor_absent_is_reported_as_none_not_falsey_zero(self):
        import code.upstream_drift_audit as uda
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._snap(root, with_anchor=False)
            old = uda.SNAPSHOTS
            try:
                uda.SNAPSHOTS = root / "snaps"
                row = uda.audit_snapshot_integrity("2027-01-04")
            finally:
                uda.SNAPSHOTS = old
            self.assertFalse(row["snapshot_has_bars_anchor"])
            self.assertIsNone(row["bars_anchor_n_symbols"])


class ReadOnlyCliTests(unittest.TestCase):
    def test_cli_reports_snapshot_lacks_bars(self):
        """快照不拷原始 bars（体积/时效）；2027-01-02 起用 bars_anchor.json 作标签端锚点。

        旧快照（12-30/12-31）没有锚点文件 → snapshot_has_bars_anchor=False；两者都要报出来，
        不能把「没有原始 bars」继续当成「没有锚点」（语义 2027-01-02 已更新）。
        """
        proc = subprocess.run([sys.executable, str(LAB / "code" / "upstream_drift_audit.py"), "--json"],
                              cwd=LAB, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        report = json.loads(proc.stdout)
        self.assertIsInstance(report["bar_events"], dict)
        for row in report["snapshots"]:
            if row.get("present"):
                self.assertFalse(row["snapshot_contains_bars"])
                self.assertIn("snapshot_has_bars_anchor", row)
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

    def test_default_labels_scope_covers_p1_and_p2(self):
        """2027-01-02 元尺 #896：P2 标签在 data/p2/labels，旧默认只审 data/labels → 漏 P2。

        缺省必须两处都审；不存在的目录（如尚未生成的 data/p2）只是 absent，不报错。
        每行带 labels_dir，按目录逐个跑时才分得清是 P1 还是 P2 的标签。
        """
        import tempfile
        from code import upstream_drift_audit as uda
        old1, old2 = uda.LABELS, uda.P2_LABELS
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # P1 侧夹具（与 LabelDriftTests 同构）：12-30 h1 标签，bars 未变 → identical
            _write(root / "cache" / "bars" / "sh000300.json", {"bars": {
                "2026-12-30": {"close": 100.0}, "2026-12-31": {"close": 101.0}}})
            _write(root / "cache" / "bars" / "sh600000.json", {"bars": {
                "2026-12-30": {"close": 10.0}, "2026-12-31": {"close": 11.0}}})
            _write(root / "labels" / "2026-12-30_h1.json", {
                "asof": "2026-12-30", "h": 1, "mature": True, "target_date": "2026-12-31",
                "bench_ret": 101.0 / 100.0 - 1.0,
                "labels": {"sh600000": {"ret": 11.0 / 10.0 - 1.0}},
            })
            p2 = root / "p2" / "labels"
            _write(p2 / "2026-12-30_h5.json", {
                "asof": "2026-12-30", "h": 5, "mature": True, "target_date": "2026-12-31",
                "bench_ret": 0.01, "labels": {"sh600000": {"ret": 0.1}},
            })
            uda.LABELS = root / "labels"
            uda.P2_LABELS = root / "no_such_p2"
            try:
                rep = build_report(src=root, snapshots=root / "snaps")
                files = sorted(r["file"] for r in rep["labels"])
                self.assertEqual(files, ["2026-12-30_h1.json"])
                self.assertEqual(rep["labels"][0]["labels_dir"], str(root / "labels"))
                self.assertEqual(rep["labels_dirs_absent"], [str(root / "no_such_p2")])
                self.assertEqual(rep["labels_dirs_audited"], [str(root / "labels")])
                # 显式传 P2 目录（列表形式）→ 审到 P2 的 h5 标签
                uda.P2_LABELS = p2
                rep2 = build_report(src=root, snapshots=root / "snaps")
                self.assertEqual(sorted(r["file"] for r in rep2["labels"]),
                                 ["2026-12-30_h1.json", "2026-12-30_h5.json"])
                dirs = {r["file"]: r["labels_dir"] for r in rep2["labels"]}
                self.assertEqual(dirs["2026-12-30_h5.json"], str(p2))
            finally:
                uda.LABELS, uda.P2_LABELS = old1, old2


if __name__ == "__main__":
    unittest.main()
