from pathlib import Path
import subprocess,os,json,time,re,sys
P=Path(__file__).resolve().parents[1];S=Path(r'D:/STM32AI/User/STM32Cube/Repository/Packs/STMicroelectronics/X-CUBE-AI/10.2.1')
for seed in [42,43,44]:
 e=P/f'Evidence/generation_relu_seed{seed}';e.mkdir(exist_ok=True);tmp=e/'temp';tmp.mkdir(exist_ok=True)
 if (e/'result.json').exists() and json.loads((e/'result.json').read_text())['returncode']==0:continue
 cmd=[str(S/'Utilities/windows/stedgeai.exe'),'generate','--model',str(P/f'Model/seed{seed}/phase_relu.onnx'),'--name',f'ecg250_s{seed}','--target','stm32n6','--st-neural-art','n647_internal@'+str(P/f'Profiles/seed{seed}.json'),'--input-data-type','int8','--output-data-type','int8','--inputs-ch-position','chfirst','--output',str(P/f'Model/seed{seed}/Generated_relu'),'--workspace',str(e/'workspace'),'--verbosity','2']
 (e/'command.json').write_text(json.dumps(cmd,indent=2));env=os.environ.copy();env.update(TEMP=str(tmp),TMP=str(tmp));start=time.monotonic();print('Generate seed',seed,flush=True)
 with (e/'generation.log').open('w',encoding='utf-8') as f:r=subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,env=env,cwd=P)
 result={'returncode':r.returncode,'seconds':time.monotonic()-start,'physical_board_validated':False}
 if r.returncode==0:
  text=(P/f'Model/seed{seed}/Generated_relu/ecg250_s{seed}_generate_report.txt').read_text();result['software_operations']=re.findall(r'^epoch\s+\d+\s+-SW-\s+\(\s*(.*?)\s*\)',text,re.M);result['hardware_epochs']=len(re.findall(r'^epoch\s+\d+\s+HW\s*$',text,re.M))
 (e/'result.json').write_text(json.dumps(result,indent=2));print(result,flush=True)
 if r.returncode:sys.exit(r.returncode)
