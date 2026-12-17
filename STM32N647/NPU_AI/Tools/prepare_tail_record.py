from pathlib import Path
import json,numpy as np,shutil
R=Path(r'D:/MyProject/college/ecg1');P=R/'N647_ECG250_BoardPreprocess';A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core'
def write(p,s):p.write_text(s,encoding='utf-8')
def fl(x):
 s=format(float(np.float32(x)),'.9g');return s+('f' if '.' in s or 'e' in s else '.0f')
def array(x):return '{'+','.join(array(v) if np.ndim(v)>0 else fl(v) for v in x)+'}'
heads=[np.load(P/f'Model/seed{s}/tail.npz') for s in [42,43,44]]
h='#ifndef ECG250_TAIL_DATA_H\n#define ECG250_TAIL_DATA_H\n'
for key in heads[0].files:
 x=np.asarray([z[key] for z in heads],np.float32);h+='static const float tail_'+key+''.join('['+str(n)+']' for n in x.shape)+'='+array(x)+';\n'
write(A/'Inc/ecg250_tail_data.h',h+'#endif\n')
write(A/'Inc/ecg250_tail.h','#include <stdint.h>\nvoid ecg250_tail(int member,const int32_t sum[128],float probabilities[5]);\n')
write(A/'Src/ecg250_tail.c','''/* Original frozen QDQ average/classifier/logit boundary on M55. */
#include "ecg250_tail.h"
#include "ecg250_tail_data.h"
#include <math.h>
static float qdq(float x,float scale,float zero){float q=nearbyintf(x/scale)+zero;if(q>127.0f)q=127.0f;if(q< -128.0f)q=-128.0f;return (q-zero)*scale;}
void ecg250_tail(int member,const int32_t sum[128],float probabilities[5]){
 float features[128];
 for(int c=0;c<128;c++)features[c]=qdq(((float)sum[c])* (tail_output_scale[member]/2500.0f),tail_mean_scale[member],tail_mean_zero[member]);
 for(int o=0;o<5;o++){
  float z=0;for(int c=0;c<128;c++)z+=features[c]*tail_weight[member][o][c];z+=tail_bias[member][o];
  z=qdq(z,tail_logit_scale[member],tail_logit_zero[member]);
  probabilities[o]=z>=0?1.0f/(1.0f+expf(-z)):expf(z)/(1.0f+expf(z));
 }
}
''')
write(P/'PC/model_reference.py','''"""ONNX CPU references only; generated NPU execution requires board validation."""
from pathlib import Path
import json,time,numpy as np,onnxruntime as ort
P=Path(__file__).resolve().parents[1]
WINDOWS=[(0,0,500),(386,114,500),(886,114,500),(1386,114,500),(1732,268,500)]
def session(p):
 o=ort.SessionOptions();o.intra_op_num_threads=2;o.inter_op_num_threads=1
 return ort.InferenceSession(str(p),o,providers=['CPUExecutionProvider'])
def tail(head,sums):
 features=sums.astype(np.float32)*(np.float32(head['output_scale'])/np.float32(2500))
 features=(np.clip(np.rint(features/np.float32(head['mean_scale']))+head['mean_zero'],-128,127)-head['mean_zero'])*np.float32(head['mean_scale'])
 z=np.zeros(5,np.float32)
 for c in range(128):z+=features[c]*head['weight'][:,c]
 z+=head['bias'];z=(np.clip(np.rint(z/np.float32(head['logit_scale']))+head['logit_zero'],-128,127)-head['logit_zero'])*np.float32(head['logit_scale'])
 return (1/(1+np.exp(-np.clip(z.astype(np.float64),-80,80)))).astype(np.float32)
class Reference:
 def __init__(self,manifest,optimized=True):
  self.m=manifest;self.sessions=[session(P/x['optimized_path' if optimized else 'model_path']) for x in manifest['members']]
  self.heads=[np.load(P/f'Model/seed{s}/tail.npz') for s in [42,43,44]]
 def features(self,i,q):
  ses=self.sessions[i];head=self.heads[i];sums=np.zeros(128,np.int32)
  for start,offset,n in WINDOWS:
   a=q[None,:,None,start:start+768].copy()
   if ses.get_inputs()[0].type=='tensor(float)':a=(a.astype(np.float32)-np.float32(self.m['quantization']['input_zero_point']))*np.float32(self.m['quantization']['input_scale'])
   z=ses.run(None,{ses.get_inputs()[0].name:a})[0].reshape(128,768)
   if z.dtype!=np.int8:z=np.clip(np.rint(z/np.float32(head['output_scale']))+head['output_zero'],-128,127).astype(np.int8)
   sums+=(z[:,offset:offset+n].astype(np.int32)-int(head['output_zero'])).sum(1,dtype=np.int32)
  return sums
 def predict(self,q):
  out=np.zeros(5,np.float32)
  for i,head in enumerate(self.heads):out+=tail(head,self.features(i,q))/np.float32(3)
  return out
''')
s=(P/'PC/ecg250_viewer.py').read_text().replace('cpu_original_probabilities','fp32_probabilities').replace('STM32N647 M55 preprocessing + Neural-ART NPU with retained V7 BSP','STM32N647 M55 resample/normalize + Neural-ART convolution + M55 QDQ tail')
write(P/'PC/ecg250_viewer.py',s)
print('Original QDQ CPU tail and tiled ONNX reference prepared')
