#!/usr/bin/env python3
"""对已校验不可变快照运行 panel.py 的独立交叉核对（仅诊断）。

用法：python3 code/panel_diag.py 2026-12-30 2026-12-31 [--write]
默认只打印摘要；--write 才写 data/diagnostics/panel_cross_section_<asof>.json。
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys

LAB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(LAB))
from code.panel import load_run_panel, build_ranked_panel, cross_section_features, top_n_from_registry


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("asof", nargs="+")
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    previous = None
    for asof in args.asof:
        snap = LAB / "data" / "snapshots" / asof
        manifest = snap / "manifest.sha256"
        if not manifest.is_file():
            ap.error(f"缺不可变快照 manifest：{manifest}")
        registry = json.loads((snap / "registry.json").read_text())
        raw = load_run_panel(snap / "runs", asof)
        panel = build_ranked_panel(raw, asof=asof, top_n=top_n_from_registry(registry))
        result = cross_section_features(panel, previous)
        result["source"] = {
            "snapshot": str(snap.relative_to(LAB)),
            "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
            "code": "code/panel.py",
            "code_sha256": hashlib.sha256((LAB / "code" / "panel.py").read_bytes()).hexdigest(),
        }
        summary_keys = [
            "n_input_signals", "n_rankable_signals", "mean_pair_spearman",
            "mean_abs_pair_spearman", "effective_dimension_psd_clip",
            "negative_eigen_mass_fraction", "complete_submatrix_spectral",
            "mean_top20_overlap_with_consensus",
            "top_selection_hhi_normalized", "mean_top_turnover", "n_insufficient_pairs",
        ]
        print(asof, json.dumps({k: result[k] for k in summary_keys}, ensure_ascii=False))
        if args.write:
            out = LAB / "data" / "diagnostics" / f"panel_cross_section_{asof}.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            if out.exists():
                old_hash = hashlib.sha256(out.read_bytes()).hexdigest()
                new_bytes = (json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode()
                if old_hash != hashlib.sha256(new_bytes).hexdigest():
                    raise SystemExit(f"拒绝覆盖不同诊断结果：{out}")
            else:
                out.write_text(json.dumps(result, ensure_ascii=False, indent=1, sort_keys=True) + "\n")
            print("sha256", hashlib.sha256(out.read_bytes()).hexdigest(), "->", out)
        previous = panel
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
