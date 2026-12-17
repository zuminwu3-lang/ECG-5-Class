from pathlib import Path
import json

import numpy as np
import onnxruntime as ort

P = Path(__file__).resolve().parents[1]
O = P / "AI_Generator" / "Output"


def load_weights():
    raw = np.fromfile(O / "ai_ito_generator_weights.raw", dtype="<f4")
    assert raw.size == 27520
    offset = 0
    def take(shape):
        nonlocal offset
        count = int(np.prod(shape)); value = raw[offset:offset + count].reshape(shape)
        offset += count; return value
    values = (take((32, 13)), take((32,)), take((64, 32)), take((64,)),
              take((384, 64)), take((384,)))
    assert offset == raw.size
    return values


def infer(x, weights):
    w1, b1, w2, b2, w3, b3 = weights
    h1 = np.maximum(x @ w1.T + b1, 0)
    h2 = np.maximum(h1 @ w2.T + b2, 0)
    return (h2 @ w3.T + b3).reshape(-1, 12, 32)


def test_raw_weights_equal_onnx():
    session = ort.InferenceSession(str(O / "ai_ito_beat_decoder.onnx"),
                                   providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(77)
    x = rng.normal(size=(9, 13)).astype(np.float32)
    expected = np.concatenate([
        session.run(None, {"condition_latent": row[None]})[0] for row in x
    ], axis=0)
    actual = infer(x, load_weights())
    assert np.max(np.abs(expected - actual)) < 2e-6


def test_weight_manifest():
    report = json.loads((O / "firmware_weight_layout.json").read_text())
    assert report["address"] == "0x70010000"
    assert report["bytes"] == 110080
    assert report["crc32"] == "0xa9333d41"
