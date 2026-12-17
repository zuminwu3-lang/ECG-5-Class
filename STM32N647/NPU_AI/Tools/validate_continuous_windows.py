"""Check later continuous windows against the frozen converted classifier."""
from __future__ import annotations

import ctypes as C
import json
from pathlib import Path
import sys

import numpy as np
import onnxruntime as ort

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "Tools"))
sys.path.insert(0, str(ROOT / "AI_Generator"))

from evaluate_hybrid import decoder_template  # noqa: E402
from tune_presets import Evaluator  # noqa: E402


def main() -> None:
    labels = ["NORM", "MI", "STTC", "CD", "HYP"]
    decoder = ort.InferenceSession(
        str(ROOT / "AI_Generator/Output/ai_ito_beat_decoder.onnx"),
        providers=["CPUExecutionProvider"],
    )
    evaluator = Evaluator()
    function = evaluator.gen.generate_host_ai_window
    function.argtypes = [C.POINTER(C.c_float), C.c_uint, C.c_uint, C.c_uint,
                         C.c_uint, C.POINTER(C.c_float), C.c_float, C.c_uint]
    rows = []
    for category, label in enumerate(labels):
        template = np.ascontiguousarray(decoder_template(decoder, category, 1234), np.float32)
        for skipped in (0, 5000, 25000):
            raw = np.empty((12, 5000), np.float32)
            assert function(raw.ctypes.data_as(C.POINTER(C.c_float)), category, 75, 120,
                            1234, template.ctypes.data_as(C.POINTER(C.c_float)),
                            C.c_float(0.10), skipped) == 1
            quantized = np.empty((12, 2500), np.int8)
            assert evaluator.pre.ecg_preprocess_to_int8(
                raw.ctypes.data_as(C.POINTER(C.c_float)),
                quantized.ctypes.data_as(C.POINTER(C.c_int8))) == 1
            probability = evaluator.model.predict(quantized)
            prediction = int(np.argmax(probability))
            rows.append(dict(category=label, window_start_s=skipped / 500.0,
                             prediction=labels[prediction], match=prediction == category,
                             probabilities=probability.tolist(),
                             target_margin=float(probability[category] -
                                                 np.max(np.delete(probability, category)))))
    report = dict(metric="continuous-window agreement; not clinical accuracy",
                  settings=dict(bpm=75, noise=120, seed=1234, mix=0.10),
                  windows_s=[0, 10, 50], count=len(rows),
                  matches=sum(row["match"] for row in rows), rows=rows)
    path = ROOT / "Evidence/continuous_window_validation.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"matches": report["matches"], "count": report["count"],
                      "worst_margin": min(row["target_margin"] for row in rows)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
