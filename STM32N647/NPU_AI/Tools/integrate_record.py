from pathlib import Path
import json,hashlib,shutil,numpy as np
R=Path(r'D:/MyProject/college/ecg1');P=R/'N647_ECG250_BoardPreprocess';B=R/'N647_ECG100_BoardPreprocess';A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP';C=A/'Appli/Core';m=json.loads((P/'manifest.json').read_text());cfg=json.loads((P/'Model/preprocessing.json').read_text())
def write(p,s):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(s,encoding='utf-8')
def fl(x):
 s=format(float(np.float32(x)),'.9g');return s+('f' if '.' in s or 'e' in s else '.0f')
def arr(x):return '{'+','.join(fl(a) for a in x)+'}'
# Keep known-working board setup and all 52 extra DSB instructions unchanged.
for name in ['Src/ecg100_protocol.c','Inc/ecg100_protocol.h']:
 s=(B/'SoftwarePackage/Projects/99_Applications/997_ECG100_BoardPP/Appli/Core'/name).read_text().replace('ecg100','ecg250').replace('ECG100','ECG250').replace("'E','1','B','P'","'E','2','B','P'")
 s=s.replace('48000u','240000u').replace('12000u','30000u')
 s=s.replace('probabilities[i]=logits[i]>=0 ? 1.0f/(1.0f+expf(-logits[i])) : expf(logits[i])/(1.0f+expf(logits[i]));','if(logits[i]<0.0f || logits[i]>1.0f){error(p,seq,"probability_range");return;}\n        probabilities[i]=logits[i];')
 write(C/name.replace('ecg100','ecg250'),s)
write(C/'Inc/ecg_preprocess.h','#ifndef ECG_PREPROCESS_H\n#define ECG_PREPROCESS_H\n#include <stdint.h>\nint ecg_preprocess_to_int8(const float*,int8_t*);\n#endif\n')
head='#ifndef ECG250_PREPROCESS_CONFIG_H\n#define ECG250_PREPROCESS_CONFIG_H\n'
head+='static const float fir[43]='+arr(cfg['coefficients'])+';\nstatic const float train_mean[12]='+arr(m['training_mean'])+';\nstatic const float train_std[12]='+arr(m['training_std'])+';\n#define INPUT_SCALE '+fl(m['quantization']['input_scale'])+'\n#endif\n'
write(C/'Inc/ecg_preprocess_config.h',head)
write(C/'Src/ecg_preprocess.c','''/* Original 500->250 Hz resample_poly(1,2), Kaiser8.6, line extrapolation.
 * float32 multiply/add order matches scipy upfirdn; FMA contraction disabled. */
#include "ecg_preprocess.h"
#include "ecg_preprocess_config.h"
#include <math.h>
int ecg_preprocess_to_int8(const float *raw,int8_t *out){
 for(int i=0;i<60000;i++)if(!isfinite(raw[i]))return 0;
 for(int c=0;c<12;c++){
  const float *x=raw+c*5000;float slope=(x[4999]-x[0])/4999.0f;
  for(int j=0;j<2500;j++){
   int t=2*(j+11);float sum=0.0f;
   for(int k=42;k>=0;k--){int i=t-k;float v=i<0?x[0]+slope*(float)i:i>=5000?x[4999]+slope*(float)(i-4999):x[i];sum+=v*fir[k];}
   float z=(sum-train_mean[c])/train_std[c];float q=nearbyintf(z/INPUT_SCALE);
   if(!isfinite(q))return 0;
   if(q>127.0f)q=127.0f;if(q< -128.0f)q=-128.0f;out[c*2500+j]=(int8_t)q;
  }
 }return 1;
}
''')
# Provisional identity is refined after generation with actual code/weight hashes.
identity=dict(firmware_id='N647_IT3_250_NPU_BOARDPP_V1',platform='STM32N647',backend='Neural-ART NPU + M55 QDQ tail',sampling_rate_hz=250,raw_sampling_rate_hz=500,samples_per_lead=2500,leads=12,raw_dtype='float32_mV_chfirst_500Hz',preprocessing='board',model_sha256=m['model_sha256'],preprocessing_sha256=m['preprocessing_sha256'])
def identity_header():
 fmt=json.dumps(identity,separators=(',',':'))[:-1]+',"model_status":%ld,"cpu_hz":%lu}'
 return '#ifndef ECG250_IDENTITY_H\n#define ECG250_IDENTITY_H\nstatic const float ECG250_THRESHOLDS[5]='+arr(m['thresholds'])+';\n#define ECG250_IDENTITY_FORMAT '+json.dumps(fmt)+'\n#endif\n'
write(C/'Inc/ecg250_identity.h',identity_header());m['wire_identity_expected']=identity
write(P/'Tests/host_bridge.c',(B/'Tests/host_bridge.c').read_text().replace('ecg100','ecg250').replace('ECG100','ECG250').replace('raw[12000]','raw[60000]').replace('q[12000]','q[30000]'))
proj=A/'STM32CubeIDE/Appli/.project';s=proj.read_text().replace('ecg100_protocol.c','ecg250_protocol.c');write(proj,s)
# Companion link: raw500 float32 upload, full 30000-byte quantized input readback.
s=(B/'PC/ecg100_link.py').read_text().replace('E1BP','E2BP').replace('48000','240000').replace('12000','30000').replace('reshape(12,1000)','reshape(12,2500)').replace('raw.shape!=(12,1000)','raw.shape!=(12,5000)').replace('q.shape!=(12,1000)','q.shape!=(12,2500)').replace('[12,1000]','raw[12,5000] / q[12,2500]').replace('100 Hz seed44','250 Hz 三模型')
start=s.index('    check=[',s.index('def load_package'));end=s.index('\ndef canonical_int8',start)
s=s[:start]+'''    for member in m['members']:
        for key,hashkey in [('model_path','phase_sha256'),('optimized_path','optimized_sha256')]:
            path=P/member[key]
            if hashlib.sha256(path.read_bytes()).hexdigest()!=member[hashkey]:raise ValueError('模型文件指纹不匹配')
    path=P/'Samples/fold9_raw_128.npz'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=m['source_sample_sha256']:raise ValueError('样本指纹不匹配')
    with np.load(path,allow_pickle=False) as f:s={k:f[k].copy() for k in f.files}
    return m,s
''' +s[end:]
write(P/'PC/ecg250_link.py',s)
s=(B/'PC/ecg100_viewer.py').read_text().replace('ecg100','ecg250').replace('100 Hz seed44','250 Hz 三模型').replace('100 Hz','250 Hz').replace('100Hz','250Hz').replace('seed44 INT8','三种子 INT8').replace('48000','240000').replace('滤波、标准化和量化','500→250 Hz重采样、标准化和量化').replace('np.arange(1000)/100','np.arange(5000)/500')
s=s.replace('原CPU模型参考','原FP32集成参考').replace("'original_cpu_probabilities'","'fp32_probabilities'").replace("'cpu_probabilities'","'fp32_probabilities'")
write(P/'PC/ecg250_viewer.py',s)
s=(B/'PC/ecg100_simulator.py').read_text().replace('ecg100','ecg250').replace('12000','30000')
start=s.index('        import onnxruntime');end=s.index('        self.TX=',start)
s=s[:start]+'''        from model_reference import Reference
        self.reference=Reference(manifest)
'''+s[end:]
start=s.index('                start=time.monotonic();');end=s.index('                ms[0]=',start)
s=s[:start]+'''                start=time.monotonic();a=np.ctypeslib.as_array(q,shape=(30000,)).copy().reshape(12,2500)
                probabilities=self.reference.predict(a)
                for i,v in enumerate(probabilities):out[i]=float(v)
'''+s[end:]
write(P/'PC/ecg250_simulator.py',s)
write(P/'打开250Hz板端预处理串口.cmd','@echo off\ncd /d "%~dp0"\n"..\\.venv\\Scripts\\python.exe" -X utf8 "PC\\ecg250_viewer.py" %*\nif errorlevel 1 pause\n')
write(P/'manifest.json',json.dumps(m,ensure_ascii=False,indent=2)+'\n')
print('Board preprocessing, E2BP and companion files prepared')
