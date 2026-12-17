from pathlib import Path
import hashlib, json, shutil, zlib
from ihex_utils import ihex_segments, write_hex

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = ROOT / "NPU_AI" / "Release" / "AI_ITO_CONTINUOUS_V4_20261216_161623"
OUT = HERE / "complete_hex"
OUT.mkdir(exist_ok=True)
files = {
 "01_FSBL_AI_MX25.hex": BASE / "01_FSBL_AI_MX25.hex",
 "02_N647_ECG_AI_ITO_CONTINUOUS_application.hex": HERE / "build_outputs" / "appli.hex",
 "03_ECG250_NPU_weights.hex": BASE / "03_ECG250_NPU_weights.hex",
 "04_AI_Ito_generator_weights.hex": HERE / "04_AI_Ito_generator_weights.hex",
}
for name, src in files.items(): shutil.copy2(src, OUT/name)
ranges=[]
for name in files:
    for address,data in ihex_segments(OUT/name): ranges.append((address,address+len(data),name))
ranges.sort()
overlaps=[]
for a,b in zip(ranges,ranges[1:]):
    if a[1] > b[0]: overlaps.append((a,b))
if overlaps: raise RuntimeError(f"overlapping address ranges: {overlaps}")
all_segments=[]
for name in files: all_segments += ihex_segments(OUT/name)
write_hex(OUT/"00_N647_ECG_AI_ITO_CONTINUOUS_ALL.hex", all_segments)
layout=json.loads((HERE/"firmware_weight_layout.json").read_text())
raw=(HERE/"ai_ito_generator_weights.raw").read_bytes()
assert layout["crc32"] == hex(zlib.crc32(raw)&0xffffffff) == "0xa9333d41"
report={
 "weights_crc_verified": True,
 "overlap_count": len(overlaps),
 "ranges":[{"start":hex(a),"end_exclusive":hex(b),"file":n} for a,b,n in ranges],
 "sha256":{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.iterdir() if p.is_file()},
}
(OUT/"package_audit.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print(json.dumps(report,ensure_ascii=False,indent=2))
