"""Contract tests for direct generation with the baseline locked in the SDE."""
import ctypes as C
from pathlib import Path
import unittest

import numpy as np


P = Path(__file__).resolve().parents[1]
SOURCE = P / "SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/ecg_generator.c"


class StandardGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dll = C.CDLL(str(P / "Tests" / "generator_host.dll"))
        args = [C.POINTER(C.c_float), C.c_uint, C.c_uint, C.c_uint, C.c_uint,
                C.POINTER(C.c_float)]
        cls.dll.generate_host.argtypes = args
        cls.dll.generate_host_raw.argtypes = args

    def generate(self, function, category=0, bpm=75, noise=120, seed=1234):
        output = np.empty((12, 5000), dtype=np.float32)
        result = function(output.ctypes.data_as(C.POINTER(C.c_float)), category, bpm,
                          noise, seed, None)
        self.assertEqual(result, 1)
        return output

    def test_public_output_is_the_direct_sde_output(self):
        for category in range(5):
            direct = self.generate(self.dll.generate_host_raw, category=category)
            public = self.generate(self.dll.generate_host, category=category)
            self.assertTrue(np.array_equal(direct, public))

    def test_direct_output_is_finite_bounded_and_reproducible(self):
        for category in range(5):
            first = self.generate(self.dll.generate_host, category=category)
            second = self.generate(self.dll.generate_host, category=category)
            self.assertTrue(np.array_equal(first, second))
            self.assertTrue(np.isfinite(first).all())
            self.assertLessEqual(float(np.max(np.abs(first))), 5.0)

    def test_source_locks_baseline_without_a_post_filter(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("g->baseline = 0.0f;", source)
        self.assertIn("g->z += dz * ECG_DT", source)
        self.assertNotIn("ecg_generator_standardize", source)
        self.assertNotIn("baseline_sos", source)
        self.assertNotIn("respiration =", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
