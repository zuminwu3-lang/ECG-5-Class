"""Package the continuous AI morphology + Ito phase firmware as four HEX files."""
from pathlib import Path
import datetime
import hashlib
import json
import shutil
import sys

P = Path(__file__).resolve().parents[1]
A = Path("SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP")
sys.path.insert(0, str(P / "Tools"))
from elf_utils import read_elf
from ihex_utils import ihex_segments, write_hex

sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
build_result = json.loads((P / "Evidence/build_result.json").read_text())
assert build_result["passed"], "CubeIDE release build has not passed"
build = P / A / "STM32CubeIDE/Appli/Release"
elf = build / "998_ECG250_BoardPP_Appli.elf"
source_files = list((P / A / "Appli/Core").rglob("*.c")) + list((P / A / "Appli/Core").rglob("*.h"))
assert elf.stat().st_mtime >= max(path.stat().st_mtime for path in source_files), "rebuild after source changes"

symbols, _ = read_elf(elf)
assert "ai_ito_decoder_run" in symbols
assert symbols["_ebss"][0] < symbols["_sstack"][0]
app = P / A / "Binary/appli.hex"
app_segments = ihex_segments(app)
assert min(address for address, data in app_segments) == 0x70100400
app_end = max(address + len(data) for address, data in app_segments)
assert app_end < 0x70180000, "application overlaps frozen classifier weights"
payload = b"".join(data for address, data in app_segments)
for token in (b"E2BP_LCD_AI_ITO_V4", b"conditional_vae_morphology_plus_ito_phase",
              b"none_baseline_locked_in_sde"):
    assert token in payload, token

validation = json.loads((P / "AI_Generator/Output/hybrid_validation.json").read_text())
assert validation["selected_mix"] == 0.1
assert validation["held_out"]["matches"] == validation["held_out"]["count"] == 45
continuous_validation = json.loads((P / "Evidence/continuous_window_validation.json").read_text())
assert continuous_validation["matches"] == continuous_validation["count"] == 15
layout = json.loads((P / "AI_Generator/Output/firmware_weight_layout.json").read_text())
assert layout["address"] == "0x70010000" and layout["bytes"] == 110080
assert layout["crc32"] == "0xa9333d41"

base = P / "Release/LCD_SDE_V4_20261210_081413"
if not base.exists():
    base = P / "Release/AI_ITO_CONTINUOUS_V4_20261210_185342"
assert base.exists(), "validated FSBL/classifier release is missing"
out = P / "Release" / ("AI_ITO_CONTINUOUS_V4_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
out.mkdir(exist_ok=False)
for name in ("01_FSBL_AI_MX25.hex", "03_ECG250_NPU_weights.hex",
             "MX25UM25645G_ATK-CNN647B_ExtMemLoader.stldr"):
    shutil.copy2(base / name, out / name)
shutil.copy2(app, out / "02_N647_ECG_AI_ITO_CONTINUOUS_application.hex")
shutil.copy2(P / "AI_Generator/Output/04_AI_Ito_generator_weights.hex",
             out / "04_AI_Ito_generator_weights.hex")
for extension in ("elf", "bin", "map"):
    shutil.copy2(build / f"998_ECG250_BoardPP_Appli.{extension}",
                 out / f"N647_ECG_AI_ITO_CONTINUOUS.{extension}")
for name in ("training_report.json", "hybrid_validation.json", "firmware_weight_layout.json"):
    shutil.copy2(P / "AI_Generator/Output" / name, out / name)
shutil.copy2(P / "Evidence/continuous_window_validation.json",
             out / "continuous_window_validation.json")

ranges = []
for path in sorted(out.glob("*.hex")):
    for address, data in ihex_segments(path):
        ranges.append((address, address + len(data), path.name))
ranges.sort()
assert all(left[1] <= right[0] for left, right in zip(ranges, ranges[1:])), "HEX ranges overlap"
combined_segments = []
for name in ("01_FSBL_AI_MX25.hex", "02_N647_ECG_AI_ITO_CONTINUOUS_application.hex",
             "03_ECG250_NPU_weights.hex", "04_AI_Ito_generator_weights.hex"):
    combined_segments.extend(ihex_segments(out / name))
write_hex(out / "00_N647_ECG_AI_ITO_CONTINUOUS_ALL.hex", combined_segments)

audit = dict(
    extension="E2BP_LCD_AI_ITO_V4", generator_profile=8,
    generator_backend="conditional VAE morphology + Ito SDE phase/timing",
    generator_ai_mix=0.10, post_generation_filter=False,
    baseline="B(t)=0 inside generator equation", classifier_weights_changed=False,
    continuous_generation=True, stream_rate_hz=500,
    rolling_window_seconds=10, display_history_seconds=300, preview_chunk_max_samples=500,
    generator_weights_address="0x70010000", generator_weights_bytes=layout["bytes"],
    generator_weights_sha256=layout["sha256"], generator_weights_crc32=layout["crc32"],
    stedgeai_analysis_passed=True,
    stedgeai_note="float decoder accepted; generated graph uses M55 software epochs, not NPU HW epochs",
    cubeide_build_passed=True, cubeide_errors=0, cubeide_warnings=0,
    physical_board_validated=False,
    offline_closed_loop_agreement=dict(matches=45, count=45, not_clinical_accuracy=True),
    continuous_window_agreement=dict(matches=15, count=15, windows_s=[0, 10, 50],
                                     not_clinical_accuracy=True),
    training_limitations="128-record development subset; no clinical generative claim",
    application_end_exclusive=hex(app_end), gap_before_classifier_weights=0x70180000 - app_end,
    flash_ranges=[dict(start=hex(a), end_exclusive=hex(b), file=name) for a, b, name in ranges],
    sha256={path.name: sha(path) for path in out.iterdir() if path.is_file()},
)
(out / "audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
shutil.copy2(P / "使用说明.md", out / "使用说明.md")
(P / "Release/latest_ai_ito.json").write_text(
    json.dumps(dict(path=str(out.relative_to(P)), physical_board_validated=False), indent=2), encoding="utf-8")
print(json.dumps(dict(release=str(out), app_end=hex(app_end),
                      gap_before_classifier_weights=0x70180000-app_end,
                      held_out_agreement="45/45", physical_board_validated=False), ensure_ascii=False))
