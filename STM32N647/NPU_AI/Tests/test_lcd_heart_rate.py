"""Host regression for the LCD heart-rate estimator."""
import ctypes as C
from pathlib import Path
import unittest

import numpy as np


ROOT = Path(__file__).resolve().parents[1]


def estimate_qrs_bpm(signal):
    """Mirror the multi-lead derivative-energy estimator used by the LCD."""
    energy = np.sum(np.diff(signal, axis=1) ** 2, axis=0)
    smooth = np.convolve(energy, np.ones(12, dtype=np.float32), mode="same")
    threshold = smooth.mean() + 0.12 * (smooth.max() - smooth.mean())
    peaks = []
    index = 1
    while index + 1 < smooth.size:
        if smooth[index] >= threshold:
            end = min(index + 100, smooth.size)
            peak = index + int(np.argmax(smooth[index:end]))
            if not peaks or peak - peaks[-1] >= 136:
                peaks.append(peak)
            elif smooth[peak] > smooth[peaks[-1]]:
                peaks[-1] = peak
            index = peak + 100
        else:
            index += 1
    intervals = np.diff(peaks)
    intervals = intervals[(intervals >= 136) & (intervals <= 1000)]
    return 0 if not intervals.size else int(round(30000.0 / np.median(intervals)))


class LcdHeartRateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dll = C.CDLL(str(ROOT / "Tests" / "generator_host.dll"))
        cls.dll.generate_host.argtypes = [
            C.POINTER(C.c_float), C.c_uint, C.c_uint, C.c_uint, C.c_uint,
            C.POINTER(C.c_float),
        ]

    def generate(self, category, bpm, noise=120, seed=1234):
        output = np.empty((12, 5000), dtype=np.float32)
        ok = self.dll.generate_host(
            output.ctypes.data_as(C.POINTER(C.c_float)),
            category, bpm, noise, seed, None,
        )
        self.assertEqual(ok, 1)
        return output

    def test_requested_rates_are_measured_from_generated_waveform(self):
        for bpm in (30, 50, 75, 100, 150, 220):
            for category in range(5):
                with self.subTest(bpm=bpm, category=category):
                    measured = estimate_qrs_bpm(self.generate(category, bpm))
                    self.assertLessEqual(abs(measured - bpm), 2)

    def test_75_bpm_is_stable_across_noise_controls(self):
        for noise in (0, 120, 300):
            for category in range(5):
                with self.subTest(noise=noise, category=category):
                    measured = estimate_qrs_bpm(self.generate(category, 75, noise))
                    self.assertLessEqual(abs(measured - 75), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
