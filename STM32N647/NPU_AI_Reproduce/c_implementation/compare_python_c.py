import ctypes, json, pathlib, sys
import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "NPU_AI_Reproduce" / "python_generator"))
from ito_reference import generate

dll = ctypes.CDLL(str(ROOT / "NPU_AI_Reproduce" / "c_implementation" / "generator_host.dll"))
dll.generate_host.argtypes = [ctypes.POINTER(ctypes.c_float), ctypes.c_uint,
    ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
dll.generate_host.restype = ctypes.c_int
n = 5000
buf = (ctypes.c_float * (12*n))()
rc = dll.generate_host(buf, 0, 75, 120, 1234, None)
if rc != 1: raise SystemExit(f"C generator failed: {rc}")
c = np.ctypeslib.as_array(buf).reshape(12,n).copy()
p = generate(0, 75, 120, 1234, 10.0)[0]
d = np.abs(c-p)
result = {"samples": int(c.size), "max_abs_mV": float(d.max()),
          "mean_abs_mV": float(d.mean()), "rmse_mV": float(np.sqrt(np.mean((c-p)**2)))}
print(json.dumps(result, ensure_ascii=False, indent=2))
(pathlib.Path(__file__).parent / "python_c_consistency.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
