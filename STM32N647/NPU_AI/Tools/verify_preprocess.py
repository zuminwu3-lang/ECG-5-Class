from pathlib import Path
import subprocess,ctypes as C,json,numpy as np,time
P=Path(r'D:/MyProject/college/ecg1/N647_ECG250_BoardPreprocess');A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core';dll=P/'Tests/preprocess.dll'
cmd=['D:/MyProject/MinGW64/bin/gcc.exe','-shared','-std=c11','-O2','-ffp-contract=off','-fno-fast-math','-Wall','-Wextra','-Werror','-Wno-misleading-indentation','-I'+str(A/'Inc'),str(A/'Src/ecg_preprocess.c'),'-o',str(dll),'-lm']
r=subprocess.run(cmd,capture_output=True,text=True);assert r.returncode==0,r.stderr
lib=C.CDLL(str(dll));lib.ecg_preprocess_to_int8.argtypes=[C.POINTER(C.c_float),C.POINTER(C.c_int8)];s=np.load(P/'Samples/fold9_raw_128.npz');rows=[];start=time.monotonic()
for i,raw in enumerate(s['raw_mv']):
 raw=np.ascontiguousarray(raw);q=np.empty((12,2500),np.int8);assert lib.ecg_preprocess_to_int8(raw.ctypes.data_as(C.POINTER(C.c_float)),q.ctypes.data_as(C.POINTER(C.c_int8)))==1
 n=int(np.count_nonzero(q!=s['quantized'][i]));rows.append({'ecg_id':int(s['ecg_id'][i]),'different_int8_values':n})
 if i<3:print(rows[-1],flush=True)
report=dict(records=len(rows),values_compared=128*30000,total_different_int8_values=sum(x['different_int8_values'] for x in rows),records_detail=rows,seconds=time.monotonic()-start,physical_board_validated=False,compiler_command=cmd)
(P/'Evidence/preprocessing_validation.json').write_text(json.dumps(report,indent=2));print({k:v for k,v in report.items() if k not in ['records_detail','compiler_command']},flush=True)
assert report['total_different_int8_values']==0
