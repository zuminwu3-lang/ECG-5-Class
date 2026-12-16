"""Evaluate the learned beat decoder + Ito timing against the frozen classifier.

This is an engineering closed-loop agreement test, not clinical validation.  The
classifier and its C preprocessing are not retrained or adjusted here.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT.parent / "NPU_AI"
sys.path.insert(0, str(SOURCE_ROOT / "Tools"))
from tune_presets import Evaluator

LABELS = ["NORM", "MI", "STTC", "CD", "HYP"]
SETTINGS_SEARCH = [
    dict(bpm=bpm, noise=noise, seed=seed)
    for bpm in (60, 72, 90)
    for noise, seed in ((40, 101), (180, 919))
]
SETTINGS_HELD_OUT = [
    dict(bpm=bpm, noise=noise, seed=seed)
    for bpm in (65, 75, 85)
    for noise, seed in ((0, 7), (120, 42), (240, 2026))
]


def firmware_latent(seed):
    state = int(seed) if seed else 0x6D2B79F5
    values = []
    for _ in range(8):
        value = -6.0
        for _ in range(12):
            state ^= (state << 13) & 0xFFFFFFFF
            state ^= state >> 17
            state ^= (state << 5) & 0xFFFFFFFF
            state &= 0xFFFFFFFF
            value += ((state >> 8) & 0xFFFFFF) / 16777216.0
        values.append(np.clip(value * 0.65, -1.5, 1.5))
    return np.asarray(values, np.float32)


def decoder_template(session, category, seed):
    condition = np.zeros(5, np.float32)
    condition[category] = 1.0
    # Bound the latent code to the well-sampled training region.
    latent = firmware_latent(seed)
    value = np.concatenate((condition, latent))[None]
    # The decoder stores a normalized template.  ecg_generator.c applies the
    # single SCALE_MV=3 conversion after phase interpolation.  Multiplying here
    # as well would scale the learned component twice and would not match the
    # deployed firmware path.
    return session.run(None, {"condition_latent": value})[0][0]


def phase_warp(template, bpm, samples=5000, phase_offset=0.0):
    bins = template.shape[1]
    phase = ((np.arange(samples, dtype=np.float32) / 500.0) * bpm / 60.0
             + phase_offset) % 1.0
    position = phase * bins
    left = np.floor(position).astype(np.int32)
    fraction = position - left
    right = (left + 1) % bins
    return (template[:, left] * (1.0 - fraction)[None]
            + template[:, right] * fraction[None]).astype(np.float32)


def evaluate_record(evaluator, session, category, mix, settings):
    template = decoder_template(session, category, settings["seed"])
    raw = np.empty((12, 5000), np.float32)
    import ctypes as C
    if not hasattr(evaluator.gen, "generate_host_ai"):
        raise RuntimeError("rebuild Tests/generator_host.dll with Tools/build_host_tests.py")
    evaluator.gen.generate_host_ai.argtypes = [C.POINTER(C.c_float), C.c_uint, C.c_uint,
                                               C.c_uint, C.c_uint, C.POINTER(C.c_float), C.c_float]
    assert evaluator.gen.generate_host_ai(
        raw.ctypes.data_as(C.POINTER(C.c_float)), category, settings["bpm"],
        settings["noise"], settings["seed"],
        np.ascontiguousarray(template, dtype=np.float32).ctypes.data_as(C.POINTER(C.c_float)),
        C.c_float(mix)) == 1
    q = np.empty((12, 2500), np.int8)
    assert evaluator.pre.ecg_preprocess_to_int8(
        raw.ctypes.data_as(C.POINTER(C.c_float)),
        q.ctypes.data_as(C.POINTER(C.c_int8))) == 1
    p = evaluator.model.predict(q)
    return p, raw, None


def score_rows(rows):
    matches = sum(row["match"] for row in rows)
    margins = [row["target_margin"] for row in rows]
    return matches, float(np.mean(margins)), float(np.min(margins))


def run_group(evaluator, session, mix, settings_group):
    rows = []
    for category, label in enumerate(LABELS):
        for settings in settings_group:
            p, raw, _ = evaluate_record(evaluator, session, category, mix, settings)
            rows.append(dict(
                category=label, mix=mix, **settings,
                prediction=LABELS[int(np.argmax(p))],
                probabilities=p.tolist(),
                match=int(np.argmax(p)) == category,
                target_margin=float(p[category] - np.max(np.delete(p, category))),
                max_abs_mv=float(np.max(np.abs(raw))),
                clipped_fraction=float(np.mean(np.abs(raw) >= 5.0)),
            ))
    return rows


def main():
    output = ROOT / "training" / "retrained"
    session = ort.InferenceSession(
        str(output / "ai_ito_beat_decoder.onnx"),
        providers=["CPUExecutionProvider"],
    )
    evaluator = Evaluator()
    # A preliminary 0.0..0.4 sweep established 0.10 as the only candidate
    # with perfect search-set agreement.  Re-evaluate that locked choice here
    # before the separate held-out pass.
    candidates = np.asarray([0.10])
    search = []
    for mix in candidates:
        rows = run_group(evaluator, session, float(mix), SETTINGS_SEARCH)
        matches, mean_margin, worst_margin = score_rows(rows)
        search.append(dict(mix=float(mix), matches=matches, count=len(rows),
                           mean_margin=mean_margin, worst_margin=worst_margin))
        print(f"mix={mix:.1f} matches={matches}/{len(rows)} "
              f"mean_margin={mean_margin:.3f}", flush=True)
    # Agreement first, then average margin, then prefer stronger AI participation.
    best = max(search, key=lambda item: (item["matches"], item["mean_margin"], item["mix"]))
    held_out_rows = run_group(evaluator, session, best["mix"], SETTINGS_HELD_OUT)
    held_matches, held_mean, held_worst = score_rows(held_out_rows)
    report = dict(
        method="conditional VAE morphology + Ito phase/timing; direct output without filter",
        metric="agreement with frozen five-class classifier; not diagnostic accuracy",
        physical_board_validated=False,
        clinical_claim=False,
        amplitude_scale_contract=(
            "decoder output remains normalized; ecg_generator.c applies one 3.0 mV scale"
        ),
        selection_settings=SETTINGS_SEARCH,
        held_out_settings=SETTINGS_HELD_OUT,
        search=search,
        selected_mix=best["mix"],
        held_out=dict(matches=held_matches, count=len(held_out_rows),
                      mean_margin=held_mean, worst_margin=held_worst,
                      rows=held_out_rows),
    )
    path = ROOT / "fusion" / "hybrid_validation_corrected.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"selected_mix": best["mix"], "held_out_matches": held_matches,
                      "held_out_count": len(held_out_rows),
                      "held_out_mean_margin": held_mean}, indent=2))


if __name__ == "__main__":
    main()
