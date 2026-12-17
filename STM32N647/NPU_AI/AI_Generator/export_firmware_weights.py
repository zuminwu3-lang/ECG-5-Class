"""Export the trained decoder weights for the N647 memory-mapped OctoFlash."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct
import sys
import zlib

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "AI_Generator" / "Output"
sys.path.insert(0, str(ROOT / "Tools"))
from ihex_utils import write_hex

ADDRESS = 0x70010000
ORDER = [
    "decoder.network.0.weight", "decoder.network.0.bias",
    "decoder.network.2.weight", "decoder.network.2.bias",
    "decoder.network.4.weight", "decoder.network.4.bias",
]


def main():
    checkpoint = torch.load(OUT / "ai_ito_cvae.pt", map_location="cpu", weights_only=False)
    state = checkpoint["model"]
    pieces = []
    layout = []
    offset = 0
    for key in ORDER:
        array = state[key].detach().cpu().numpy().astype("<f4", copy=False)
        payload = array.tobytes(order="C")
        pieces.append(payload)
        layout.append(dict(name=key, offset=offset, bytes=len(payload), shape=list(array.shape)))
        offset += len(payload)
    raw = b"".join(pieces)
    if len(raw) != 110080:
        raise RuntimeError(f"unexpected decoder weight size: {len(raw)}")
    raw_path = OUT / "ai_ito_generator_weights.raw"
    hex_path = OUT / "04_AI_Ito_generator_weights.hex"
    raw_path.write_bytes(raw)
    write_hex(hex_path, [(ADDRESS, raw)])
    report = dict(
        address=hex(ADDRESS), bytes=len(raw), end_exclusive=hex(ADDRESS + len(raw)),
        sha256=hashlib.sha256(raw).hexdigest(), crc32=hex(zlib.crc32(raw) & 0xFFFFFFFF),
        float_format="IEEE754 little-endian float32", layout=layout,
    )
    (OUT / "firmware_weight_layout.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
