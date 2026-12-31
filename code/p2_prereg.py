"""P2 冻结件的唯一路径/核验入口（非 diagnostic 的正式写盘与首读共用）。

DRAFT 正文不在 prereg/SHA256SUMS 里，因此未冻结时 p2_day（非 diagnostic）与 p2_readout
都必须响亮失败，不能写/读 kind=forward 的正式样本。冻结落地后正文须改名/写入
`prereg/20270104-p2-ceiling-decomposition.md` 并把 sha 追加进 `prereg/SHA256SUMS`。
"""
from __future__ import annotations

import hashlib
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
FROZEN_PREREG = LAB / "prereg" / "20270104-p2-ceiling-decomposition.md"
DRAFT_PREREG = LAB / "prereg" / "2026-12-31-p2-ceiling-decomposition-DRAFT.md"
SUMS = LAB / "prereg" / "SHA256SUMS"
PROTOCOL = LAB / "code" / "p2_protocol.py"


def verify_frozen_prereg(prereg: Path = FROZEN_PREREG, sums: Path = SUMS) -> str:
    """正文必须已列入 prereg/SHA256SUMS 且字节 sha 一致；否则 SystemExit（不写/不首读）。"""
    prereg, sums = Path(prereg), Path(sums)
    if not prereg.is_file():
        raise SystemExit(f"P2 冻结正文不存在（未冻结不得启动/首读正式样本）：{prereg}")
    if not sums.is_file():
        raise SystemExit(f"prereg/SHA256SUMS 缺失：{sums}")
    actual = hashlib.sha256(prereg.read_bytes()).hexdigest()
    listed = None
    for line in sums.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == prereg.name:
            listed = parts[0]
            break
    if listed is None:
        raise SystemExit(f"正文尚未冻结：{prereg.name} 未列入 {sums.name}")
    if listed != actual:
        raise SystemExit("P2 预注册正文 sha 与 SHA256SUMS 不一致（P0 审计，不写/不首读）")
    return actual


def protocol_sha(path: Path = PROTOCOL) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(LAB))
    except ValueError:
        return str(path)
