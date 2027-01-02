"""labels.py 三处守卫回归（2027-01-02 元尺加）：

1. 路径不再写死 /data/share/baichuan-meta-lab：把仓库副本拷到 /tmp 彩排时，
   旧版会把标签写到生产 data/labels/（踩过一次；已按字节恢复原 sha）。
2. 已有标签文件内容不同 → [refuse]，不改旧文件、不追加 SHA256SUMS（bar 被上游
   修订时只响亮报错，等人工审计）。
3. 已有标签内容相同（忽略 generated_at_utc）→ 幂等、不重写、sha 不变。
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

LAB = Path(__file__).resolve().parents[1]


def _write(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False))


class LabelsCliGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.src = self.root / "src"
        self.snaps = self.root / "snaps"
        self.out = self.root / "out"
        _write(self.src / "cache" / "bars" / "sh000300.json",
               {"symbol": "sh000300", "bars": {
                   "2027-01-04": {"ts": "2027-01-04", "close": 100.0},
                   "2027-01-05": {"ts": "2027-01-05", "close": 101.0}}})
        _write(self.src / "cache" / "bars" / "sh600000.json",
               {"symbol": "sh600000", "bars": {
                   "2027-01-04": {"ts": "2027-01-04", "close": 10.0},
                   "2027-01-05": {"ts": "2027-01-05", "close": 11.0}}})
        _write(self.snaps / "2027-01-04" / "meta.json",
               {"asof": "2027-01-04", "universe": ["sh600000"]})

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, *extra):
        return subprocess.run(
            [sys.executable, str(LAB / "code" / "labels.py"),
             "--asof", "2027-01-04", "--h", "1", "--src", str(self.src),
             "--out", str(self.out), "--snapshots", str(self.snaps), *extra],
            cwd=LAB, text=True, capture_output=True)

    def test_default_dirs_are_relative_to_repo_not_hardcoded(self):
        sys.path.insert(0, str(LAB))
        import code.labels as L
        self.assertEqual(os.path.abspath(L.LAB_DIR), str(LAB / "data" / "labels"))
        self.assertEqual(os.path.abspath(L.SNAP_DIR), str(LAB / "data" / "snapshots"))
        src = (LAB / "code" / "labels.py").read_text()
        self.assertNotIn('LAB_DIR = "/data/share', src)

    def test_custom_out_and_snapshots_are_honoured(self):
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = self.out / "2027-01-04_h1.json"
        self.assertTrue(out.is_file())
        got = json.loads(out.read_text())
        self.assertEqual(got["target_date"], "2027-01-05")
        self.assertAlmostEqual(got["labels"]["sh600000"]["ret"], 0.1)
        self.assertAlmostEqual(got["bench_ret"], 0.01)
        sums = (self.out / "SHA256SUMS").read_text().splitlines()
        self.assertEqual(len(sums), 1)
        self.assertEqual(sums[0].split("  ")[0],
                         hashlib.sha256(out.read_bytes()).hexdigest())

    def test_rerun_is_idempotent_and_keeps_sha(self):
        self._run()
        f = self.out / "2027-01-04_h1.json"
        before = f.read_bytes()
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(f.read_bytes(), before)
        self.assertEqual(len((self.out / "SHA256SUMS").read_text().splitlines()), 1)

    def test_changed_content_refuses_to_overwrite(self):
        self._run()
        f = self.out / "2027-01-04_h1.json"
        changed = json.loads(f.read_text())
        changed["bench_ret"] = 0.009999  # 模拟上游 bar 被修订
        f.write_text(json.dumps(changed, ensure_ascii=False, sort_keys=True))
        before = f.read_bytes()
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[refuse]", p.stderr)
        self.assertEqual(f.read_bytes(), before, "旧文件不得被覆盖")
        self.assertEqual(len((self.out / "SHA256SUMS").read_text().splitlines()), 1)

    def test_anchor_absent_writes_normally(self):
        """旧快照没有 bars_anchor.json → 不比对、照常写（不因缺锚点拦住已有流程）。"""
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("anchor=absent", p.stdout)
        self.assertTrue((self.out / "2027-01-04_h1.json").is_file())

    def _anchor(self, close_stock=10.0, close_bench=100.0):
        _write(self.snaps / "2027-01-04" / "bars_anchor.json", {
            "asof": "2027-01-04", "bench": "sh000300",
            "closes": {"sh600000": close_stock, "sh000300": close_bench}})

    def test_anchor_match_writes_and_reports_checked_ok(self):
        self._anchor()
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("anchor=checked_ok", p.stdout)
        self.assertNotIn("[refuse]", p.stderr)

    def test_anchor_mismatch_refuses_to_write(self):
        """上游在快照后改了 asof 日 close（标签分母）→ 拒绝落盘。"""
        self._anchor(close_stock=10.5)  # 锚点记 10.5，live bars 是 10.0 → 不一致
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[refuse]", p.stderr)
        self.assertIn("bars_anchor", p.stderr)
        self.assertFalse((self.out / "2027-01-04_h1.json").exists())
        self.assertFalse((self.out / "SHA256SUMS").exists())

    def test_anchor_ignores_null_and_missing_symbols(self):
        """锚点里 None（当日缺 bar）不参与比对；锚点里多出的 symbol 缺文件算差异。"""
        _write(self.snaps / "2027-01-04" / "bars_anchor.json", {
            "asof": "2027-01-04", "bench": "sh000300",
            "closes": {"sh600000": 10.0, "sh000300": 100.0, "sz999999": None}})
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("anchor=checked_ok", p.stdout)

    def test_pending_writes_nothing(self):
        _write(self.src / "cache" / "bars" / "sh000300.json",
               {"symbol": "sh000300", "bars": {"2027-01-04": {"ts": "2027-01-04", "close": 100.0}}})
        _write(self.src / "cache" / "bars" / "sh600000.json",
               {"symbol": "sh600000", "bars": {"2027-01-04": {"ts": "2027-01-04", "close": 10.0}}})
        p = self._run()
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("[pending]", p.stdout)
        self.assertFalse((self.out / "2027-01-04_h1.json").exists())


if __name__ == "__main__":
    unittest.main()
