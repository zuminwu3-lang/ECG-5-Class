from pathlib import Path
import subprocess,os,json,time
P=Path(__file__).resolve().parents[1];app=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/STM32CubeIDE/Appli';workspace=P/'Evidence'/f'workspace_{time.time_ns()}';temp=P/'Evidence/Temp';temp.mkdir(parents=True,exist_ok=True)
cmd=[r'C:/ST/STM32CubeIDE_2.2.0/STM32CubeIDE/stm32cubeidec.exe','--launcher.suppressErrors','-nosplash','-application','org.eclipse.cdt.managedbuilder.core.headlessbuild','-data',str(workspace),'-import',str(app),'-cleanBuild','998_ECG250_BoardPP_Appli/Release','-no-indexer']
env=os.environ.copy();env.update(TEMP=str(temp),TMP=str(temp),TMPDIR=str(temp));start=time.monotonic()
with (P/'Evidence/cubeide_build.log').open('w',encoding='utf-8') as log:r=subprocess.run(cmd,env=env,stdout=log,stderr=subprocess.STDOUT,cwd=app)
text=(P/'Evidence/cubeide_build.log').read_text(encoding='utf-8',errors='replace');passed=r.returncode==0 and 'Build Finished. 0 errors' in text and (app/'Release/998_ECG250_BoardPP_Appli.elf').exists()
result={'passed':passed,'returncode':r.returncode,'seconds':time.monotonic()-start,'command':cmd,'physical_board_validated':False};(P/'Evidence/build_result.json').write_text(json.dumps(result,indent=2));print(result);print(text[-4000:]);raise SystemExit(0 if passed else 1)
