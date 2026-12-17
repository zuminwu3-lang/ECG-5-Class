"""ONNX CPU references only; generated NPU execution requires board validation."""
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
