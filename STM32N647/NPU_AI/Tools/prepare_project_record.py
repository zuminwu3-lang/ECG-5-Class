from pathlib import Path
import json,shutil,hashlib,copy,sys,importlib.util
import numpy as np,onnx
from scipy.signal import firwin,resample_poly
R=Path(r'D:/MyProject/college/ecg1');P=R/'N647_ECG250_BoardPreprocess';B=R/'N647_ECG100_BoardPreprocess'
sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,d):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
if (P/'manifest.json').exists():raise SystemExit('Prepared project already exists; inspect first')
P.mkdir(exist_ok=True)
for name in ['Tools','Tests','PC','Samples','Model','Profiles','Evidence','Release']:(P/name).mkdir(exist_ok=True)
protected={str(f.relative_to(R)).replace('\\','/'):sha(f) for base in [B,R/'N647_ECG100_Vendor',R/'ECG250Hz_N647_CPU_INT8'] for f in [base/'manifest.json']}
protected.update({str(f.relative_to(R)).replace('\\','/'):sha(f) for f in (R/'N647_ECG100_Vendor/Release/build_20261029_012348_DSBONLY').glob('*.hex')})
save(P/'Evidence/protected_sources.json',protected)
old=P/'SoftwarePackage/Projects/99_Applications/997_ECG100_BoardPP';A=old.with_name('998_ECG250_BoardPP')
if not A.exists():
 shutil.copytree(B/'SoftwarePackage',P/'SoftwarePackage',ignore=shutil.ignore_patterns('Release','Debug','.settings','*.o','*.d','*.elf','*.map','*.hex','*.bin','*.raw'))
 old.rename(A)
for f in [A/'STM32CubeIDE/Appli/.project',A/'STM32CubeIDE/Appli/.cproject']:
 s=f.read_text(encoding='utf-8').replace('997_ECG100_BoardPP','998_ECG250_BoardPP');f.write_text(s,encoding='utf-8')
for f in (B/'PC').glob('*.py'):shutil.copy2(f,P/'PC'/f.name)
shutil.copy2(B/'Tests/host_bridge.c',P/'Tests/host_bridge.c')
shutil.copy2(R/'ECG250Hz_N647_CPU_INT8/Model/calibration_manifest.json',P/'Model/calibration_manifest.json')
for f in ['ihex_utils.py','elf_utils.py']:shutil.copy2(R/'N647_NPU_Baseline/Tools'/f,P/'Tools'/f)
shutil.copy2(Path(__file__),P/'Tools/prepare_project_record.py')
# Long-kernel rewrite is a graph-only transformation of frozen INT8 QDQ tensors.
spec=importlib.util.spec_from_file_location('phase_helper',Path(r'C:/Users/鱼/AppData/Local/Temp/phase250.py'));mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
shutil.copy2(Path(r'C:/Users/鱼/AppData/Local/Temp/phase250.py'),P/'Tools/phase_transform.py')
m=json.loads((R/'ECG250Hz_N647_CPU_INT8/manifest.json').read_text(encoding='utf-8'))
members=[]
for seed,address in zip([42,43,44],[0x70180000,0x70650000,0x70b20000]):
 folder=P/f'Model/seed{seed}';folder.mkdir(exist_ok=True);source=R/f'ECG250Hz_N647_CPU_INT8/Model/seed{seed}_int8.onnx';shutil.copy2(source,folder/'full_int8.onnx')
 model=onnx.load(str(source));nodes=list(model.graph.node);rm=next(n for n in nodes if n.op_type=='ReduceMean');last=next(n for n in nodes if n.output[0]==rm.input[0]);assert last.op_type=='DequantizeLinear'
 init={x.name:onnx.numpy_helper.to_array(x) for x in model.graph.initializer}
 gemm=next(n for n in nodes if n.op_type=='Gemm');producers={o:n for n in nodes for o in n.output};wdq=producers[gemm.input[1]]
 weight=(init[wdq.input[0]].astype(np.float32)-init[wdq.input[2]][:,None])*init[wdq.input[1]][:,None]
 # Preserve full-network QDQ mean and logits in the CPU tail.
 mq=next(n for n in nodes if n.op_type=='QuantizeLinear' and n.input[0]==rm.output[0]);oq=next(n for n in nodes if n.op_type=='QuantizeLinear' and n.input[0]==gemm.output[0])
 bias=init.get(gemm.input[2]);
 if bias is None:
  bdq=producers[gemm.input[2]];bias=(init[bdq.input[0]].astype(np.float32)-init[bdq.input[2]])*init[bdq.input[1]]
 np.savez(folder/'tail.npz',weight=weight,bias=bias,output_scale=init[last.input[1]],output_zero=init[last.input[2]],mean_scale=init[mq.input[1]],mean_zero=init[mq.input[2]],logit_scale=init[oq.input[1]],logit_zero=init[oq.input[2]])
 full=copy.deepcopy(model);del full.graph.node[:];full.graph.node.extend(nodes[:nodes.index(rm)]);del full.graph.output[:];full.graph.output.append(onnx.helper.make_tensor_value_info(last.output[0],onnx.TensorProto.FLOAT,[1,128,1,2500]));del full.graph.value_info[:]
 used={a for n in full.graph.node for a in n.input};keep=[x for x in full.graph.initializer if x.name in used];del full.graph.initializer[:];full.graph.initializer.extend(keep);onnx.checker.check_model(full);onnx.save(full,str(folder/'features_full.onnx'))
 full.graph.input[0].type.tensor_type.shape.dim[3].dim_value=768;full.graph.output[0].type.tensor_type.shape.dim[3].dim_value=768;onnx.save(full,str(folder/'features_tile.onnx'))
 count=mod.transform(folder/'features_tile.onnx',folder/'phase.onnx')
 pool=json.loads((B/'Profiles/internal.mpool').read_text())
 for x in pool['memory']['mempools']:
  if x['name']=='octoFlash':x['offset']={'value':hex(address),'magnitude':'BYTES'};x['size']={'value':str(0x4d0000),'magnitude':'BYTES'}
 save(P/f'Profiles/seed{seed}.mpool',pool)
 profile=json.loads((B/'Profiles/internal.json').read_text());profile['Profiles']['n647_internal']['memory_pool']=str(P/f'Profiles/seed{seed}.mpool');save(P/f'Profiles/seed{seed}.json',profile)
 members.append(dict(seed=seed,address=address,source_sha256=sha(source),phase_sha256=sha(folder/'phase.onnx'),phase_long_convolutions=count))
 print('Prepared frozen INT8 phase model',seed,count,flush=True)
cache=R/'outputs/highrate_study_20261010/cache';rawmeta=json.loads((cache/'raw_validation.json').read_text());save(P/'Evidence/raw_validation_metadata.json',rawmeta)
samples=np.load(R/'ECG250Hz_N647_CPU_INT8/Samples/fold9_replay_128.npz');print('RAW META KEYS',list(rawmeta) if isinstance(rawmeta,dict) else type(rawmeta),flush=True)
raw500=np.load(cache/'raw_validation_500hz.npy',mmap_mode='r');ids=rawmeta['ecg_ids'];indices=[ids.index(int(v)) for v in samples['ecg_id']];raw=np.asarray(raw500[indices],np.float32)
raw250=resample_poly(raw,1,2,axis=-1,window=('kaiser',8.6),padtype='line').astype(np.float32);assert np.max(abs(raw250-samples['raw_mv']))<2e-6
normalized=(raw250-np.asarray(m['training_mean'],np.float32)[None,:,None])/np.asarray(m['training_std'],np.float32)[None,:,None]
q=np.clip(np.rint(normalized/np.float32(m['quantization']['input_scale'])),-128,127).astype(np.int8)
save(P/'Evidence/raw_sample_contract.json',dict(raw500_source='outputs/highrate_study_20261010/cache/raw_validation_500hz.npy',raw500_sha256=sha(cache/'raw_validation_500hz.npy'),old_reconstructed_raw250_max_error=float(abs(raw250-samples['raw_mv']).max()),quantized_values_different_from_prior_sample=int(np.count_nonzero(q!=samples['quantized'])),reason='Earlier replay raw250 was reconstructed from normalized floats; new source uses original cached500 mV with original resample_poly contract'))
np.savez_compressed(P/'Samples/fold9_raw_128.npz',**{k:samples[k] for k in samples.files if k not in ['raw_mv','reference_probabilities','ecg','quantized']},raw_mv=raw,raw250_mv=raw250,ecg=normalized,quantized=q,reference_probabilities=np.zeros((128,5),np.float32))
h=firwin(41,0.5,window=('kaiser',8.6)).astype(np.float32);h=np.concatenate([np.zeros(2,np.float32),h])
contract=dict(source_hz=500,target_hz=250,source_shape=[12,5000],target_shape=[12,2500],raw_units='mV',resampling='scipy resample_poly up=1 down=2 kaiser8.6 padtype=line',coefficients=h.tolist(),n_pre_remove=11,mean=m['training_mean'],std=m['training_std'],normalization_arithmetic='float32 subtract/divide',quantization=m['quantization'],additional_filters='none')
save(P/'Model/preprocessing.json',contract)
m.update(project='250Hz frozen three-member INT8; M55 500-to-250 preprocessing and Neural-ART convolution inference',backend='Neural-ART NPU + M55 resampling/normalization and original QDQ classifier tail',preprocessing_location='board',members=members,wire_input_bytes=240000,raw_sampling_rate_hz=500,preprocessing_sha256=sha(P/'Model/preprocessing.json'),model_sha256=hashlib.sha256(''.join(x['source_sha256'] for x in members).encode()).hexdigest(),status={'physical_board_validated':False,'firmware_linked':False},protocol='E2BP/1',inference_windows=[[0,0,500],[386,114,500],[886,114,500],[1386,114,500],[1732,268,500]],baudrate=115200)
for k in ['wire_identity_expected','activation_placement','release','source_sample_sha256']:m.pop(k,None)
save(P/'manifest.json',m)
print('Created',P,flush=True)
