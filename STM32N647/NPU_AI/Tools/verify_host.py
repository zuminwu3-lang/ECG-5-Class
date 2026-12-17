from pathlib import Path
import json,sys,subprocess,ctypes as C,time,hashlib,numpy as np
P=Path(__file__).resolve().parents[1];R=P.parent;A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core';sys.path.insert(0,str(P/'PC'))
from model_reference import Reference,session,tail,WINDOWS
from ecg250_link import Link,canonical_int8,load_package,encode,BEGIN,DATA,RUN,INPUT_CHECK,READ_Q,ACK,RESULT,PREP_RESULT,Q_DATA
cmd=['D:/MyProject/MinGW64/bin/gcc.exe','-shared','-std=c11','-O2','-ffp-contract=off','-fno-fast-math','-Wall','-Wextra','-Werror','-Wno-misleading-indentation','-I'+str(A/'Inc'),str(A/'Src/ecg250_protocol.c'),str(A/'Src/ecg_preprocess.c'),str(A/'Src/ecg250_tail.c'),str(P/'Tests/host_bridge.c'),'-o',str(P/'Tests/ecg250_host.dll'),'-lm']
r=subprocess.run(cmd,capture_output=True,text=True);assert r.returncode==0,r.stderr
(P/'Evidence/host_compile_command.json').write_text(json.dumps(cmd,indent=2))
lib=C.CDLL(str(P/'Tests/ecg250_host.dll'));lib.ecg250_tail.argtypes=[C.c_int,C.POINTER(C.c_int32),C.POINTER(C.c_float)]
m,s=load_package();ref=Reference(m);original=Reference(m,optimized=False);pred=[];native=[];equiv=[];tailmax=0;phase_max=0;started=time.monotonic()
for member,seed in enumerate([42,43,44]):
 ses=session(P/f'Model/seed{seed}/features_full.onnx');tile=session(P/m['members'][member]['model_path']);maximum=0
 for index in [0,2,21,127]:
  q=s['quantized'][index];x=q.astype(np.float32)*np.float32(m['quantization']['input_scale']);z=ses.run(None,{'ecg':x[None,:,None,:]})[0].reshape(128,2500)
  for start,offset,n in WINDOWS:
   t=tile.run(None,{'ecg':x[None,:,None,start:start+768].copy()})[0].reshape(128,768);maximum=max(maximum,float(abs(t[:,offset:offset+n]-z[:,start+offset:start+offset+n]).max()))
 equiv.append({'seed':seed,'full_vs_phase_window_feature_max_error':maximum,'records':4,'limitation':'Algebraically equivalent regrouping; float QDQ convolution summation order can change quantization rounding'});print('Phase/window feature error',seed,maximum,flush=True)
for i,q in enumerate(s['quantized']):
 out=np.zeros(5,np.float32);pc=np.zeros(5,np.float32)
 for member,head in enumerate(ref.heads):
  sums=ref.features(member,q);v=tail(head,sums);c=np.zeros(5,np.float32);lib.ecg250_tail(member,sums.ctypes.data_as(C.POINTER(C.c_int32)),c.ctypes.data_as(C.POINTER(C.c_float)));tailmax=max(tailmax,float(abs(v-c).max()));out+=v/np.float32(3);pc+=c/np.float32(3)
 pred.append(out);native.append(pc)
 if (i+1)%16==0:print('Optimized three-model ONNX + actual C tail',i+1,'/128',flush=True)
pred=np.asarray(pred);native=np.asarray(native);data={k:v for k,v in s.items()};data['reference_probabilities']=pred;np.savez_compressed(P/'Samples/fold9_raw_128.npz',**data);m['source_sample_sha256']=hashlib.sha256((P/'Samples/fold9_raw_128.npz').read_bytes()).hexdigest();(P/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2))
assert tailmax<2e-6,tailmax
from ecg250_simulator import SimTransport
t=SimTransport(m);link=Link(t,m);link.handshake();records=[];maximum=0
# Precomputed optimized ONNX references substitute only the NPU; actual C parser/preprocessor still execute.
class Cached:
 def __init__(self):self.values={q.tobytes():v for q,v in zip(s['quantized'],native)}
 def predict(self,q):return self.values[q.tobytes()]
t.reference=Cached()
for i in range(128):
 q=s['quantized'][i];a=link.predict(s['raw_mv'][i],q,int(s['ecg_id'][i]),preprocess_only=True);b=link.predict(s['raw_mv'][i],q,int(s['ecg_id'][i]));assert a['quantized_values_identical'] and b['quantized_values_identical'];error=float(abs(np.asarray(b['probabilities'])-pred[i]).max());assert error<2e-6;maximum=max(maximum,error);records.append({'ecg_id':int(s['ecg_id'][i]),'int8_differences':0,'probability_error_from_optimized_ONNX':error})
 if (i+1)%32==0:print('Actual C preprocessing/protocol full readbacks',i+1,'/128',flush=True)
rejected=[]
def reject(name,fn,expect):
 try:fn()
 except (RuntimeError,ValueError,TimeoutError) as e:assert expect in str(e),(name,str(e));rejected.append(name);return
 raise AssertionError(name+' was accepted')
import struct,zlib
bad=bytearray(encode(BEGIN,500,struct.pack('<IIII',1,240000,0,0)));bad[-1]^=1;t.write(bad);reject('frame CRC',lambda:link.receive(500,(ACK,)),'frame_crc')
reject('old input length',lambda:link.request(BEGIN,struct.pack('<IIII',1,48000,0,0)),'sample_bytes')
link.request(BEGIN,struct.pack('<IIII',1,240000,0,0));reject('out of order',lambda:link.request(DATA,struct.pack('<I',4)+b'1234'),'offset_or_length');link.request(BEGIN,struct.pack('<IIII',1,240000,0,0));reject('incomplete',lambda:link.request(RUN),'incomplete')
raw=s['raw_mv'][0].copy();q=s['quantized'][0];payload=raw.tobytes();crc=zlib.crc32(payload);qcrc=zlib.crc32(q.tobytes())
def upload(payload,rawcrc,quantcrc):
 link.request(BEGIN,struct.pack('<IIII',1,240000,rawcrc,quantcrc))
 for off in range(0,len(payload),1024):link.request(DATA,struct.pack('<I',off)+payload[off:off+1024])
def result(command=RUN):
 seq,_=link.request(command);return link.receive(seq,(RESULT if command==RUN else PREP_RESULT,))
upload(payload,crc^1,qcrc);reject('raw CRC',result,'record_crc');upload(payload,crc,qcrc^1);reject('quantized CRC blocks inference',result,'preprocessed_crc_mismatch')
for value,name in [(np.nan,'NaN'),(np.inf,'Inf')]:
 bad=raw.copy();bad[0,0]=value;bb=bad.tobytes();upload(bb,zlib.crc32(bb),qcrc);reject('device rejects '+name,lambda:result(INPUT_CHECK),'preprocessing_failed')
upload(payload,crc,qcrc);result(INPUT_CHECK);reject('read bounds',lambda:link.request(READ_Q,struct.pack('<II',30000,1),Q_DATA),'quantized_range')
link.request(BEGIN,struct.pack('<IIII',1,240000,crc,qcrc));t.lib.host_timeout();reject('receive timeout',lambda:link.receive(link.seq,(ACK,)),'receive_timeout')
wrong=q.copy();wrong[0,0]^=1;a=link.predict(raw,wrong,1,preprocess_only=True);assert a['quantized_different_values']==1 and not a['quantized_crc_matches'];rejected.append('reference mismatch full readback')
for rel,expected in json.loads((P/'Evidence/current_artifact_guard.json').read_text()).items():assert hashlib.sha256((R/rel).read_bytes()).hexdigest()==expected,rel
from sklearn.metrics import precision_recall_fscore_support,roc_auc_score
def metrics(p):
 pr,rc,f1,support=precision_recall_fscore_support(s['targets'],p>=np.asarray(m['thresholds']),average=None,zero_division=0);return {'macro_precision':float(pr.mean()),'macro_recall':float(rc.mean()),'macro_f1':float(f1.mean()),'macro_auroc':float(roc_auc_score(s['targets'],p,average='macro')),'per_class':{label:dict(precision=float(pr[k]),recall=float(rc[k]),f1=float(f1[k]),support=int(support[k])) for k,label in enumerate(m['labels'])}}
report=dict(passed=True,records=128,actual_C_preprocessing_executed_on_PC=True,actual_C_protocol_executed_on_PC=True,actual_C_QDQ_tail_executed_on_PC=True,NPU_substituted_by='optimized ONNX reference on PC',full_input_readbacks=256,int8_values_compared=7680000,different_int8_values=0,max_probability_error=maximum,tail_C_vs_python_max_error=tailmax,phase_window_equivalence=equiv,rejected_cases=rejected,optimized_NPU_vs_FP32=dict(mean_error=float(abs(pred-s['fp32_probabilities']).mean()),max_error=float(abs(pred-s['fp32_probabilities']).max()),label_changes=int(np.count_nonzero((pred>=np.asarray(m['thresholds']))!=(s['fp32_probabilities']>=np.asarray(m['thresholds']))))),engineering_subset_metrics={'optimized_NPU':metrics(pred),'original_FP32':metrics(s['fp32_probabilities'])},population='128 fold9 engineering subset, not full fold9',physical_board_validated=False,M55_executed=False,NPU_executed=False,seconds=time.monotonic()-started,protected_sources_unchanged=True,records_detail=records)
(P/'Evidence/host_validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print({k:v for k,v in report.items() if k not in ['engineering_subset_metrics','records_detail']},flush=True)
