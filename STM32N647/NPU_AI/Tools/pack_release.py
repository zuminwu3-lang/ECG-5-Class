from pathlib import Path
import json,sys,subprocess,struct,datetime,hashlib,shutil,re
P=Path(__file__).resolve().parents[1];R=P.parent;sys.path.insert(0,str(P/'Tools'));from ihex_utils import write_hex,ihex_segments;from elf_utils import read_elf
A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP';build=A/'STM32CubeIDE/Appli/Release';name='998_ECG250_BoardPP_Appli';elf=build/(name+'.elf');sy,get=read_elf(elf);m=json.loads((P/'manifest.json').read_text());sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert json.loads((P/'Evidence/build_result.json').read_text())['passed'];assert json.loads((P/'Evidence/host_validation.json').read_text())['passed']
base=P/'Release/build_20261029_195914';out=P/'Release'/('build_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'));out.mkdir(exist_ok=False)
gnu=Path(r'D:/stm32/stm32IDE/STM32CubeIDE_2.2.0/STM32CubeIDE/plugins/com.st.stm32cube.ide.mcu.externaltools.gnu-tools-for-stm32.14.3.rel1.win32_1.0.100.202602081740/tools/bin')
subprocess.run([str(gnu/'arm-none-eabi-objcopy.exe'),'-O','ihex',str(elf),str(out/'02_ECG250_BOARDPP_application.hex')],check=True)
app_segments=ihex_segments(out/'02_ECG250_BOARDPP_application.hex');assert min(a for a,b in app_segments)==0x70100400;assert max(a+len(b) for a,b in app_segments)<=0x70180000
stack,reset=struct.unpack('<II',get(0x70100400,8));assert stack==0x34200000 and reset&1 and 0x70100400<=reset<0x70180000
assert sy['uploaded'][1]==240000 and sy['prepared'][1]==30000
assert sy['_ebss'][0]<sy['_sstack'][0]<=0x34200000
assert sy['NPU0_IRQHandler'][1]>2 and sy['ecg_preprocess_to_int8'][1]>2 and sy['ecg250_tail'][1]>2 and sy['LL_ATON_RT_Main'][1]>2
for seed in [42,43,44]:assert sy[f'LL_ATON_Input_Buffers_Info_ecg250_s{seed}'][1]>2
weights=[(v['address'],(P/v['weights_path']).read_bytes()) for v in m['members']];assert max(a+len(b) for a,b in weights)<0x71000000
write_hex(out/'03_ECG250_NPU_weights.hex',weights);assert ihex_segments(out/'03_ECG250_NPU_weights.hex')==weights
for name in ['01_FSBL_AI_MX25.hex','MX25UM25645G_ATK-CNN647B_ExtMemLoader.stldr']:shutil.copy2(base/name,out/name)
assert sha(out/'01_FSBL_AI_MX25.hex')=='d3f77684ec78f8db776f1d84e5d9d1ec13a8951f2aa3c19e00b666eafa105392'
for extension in ['elf','bin','map']:shutil.copy2(build/('998_ECG250_BoardPP_Appli.'+extension),out/('998_ECG250_BoardPP_Appli.'+extension))
dis=subprocess.run([str(gnu/'arm-none-eabi-objdump.exe'),'-d',str(elf)],capture_output=True,text=True,check=True).stdout;(P/'Evidence/disassembly.txt').write_text(dis,encoding='utf-8')
pre=dis.split('<ecg_preprocess_to_int8>:')[1].split('\n\n')[0];assert not re.search(r'\b(vfma|vfms|vfnma|vfnms)\b',pre)
sources=['Appli/Core/Src/main.c','Appli/Core/Src/system_stm32n6xx_s.c','Appli/Core/Src/stm32n6xx_hal_msp.c','Appli/Core/Src/stm32n6xx_it.c']
baseline=R/'N647_ECG100_BoardPreprocess/SoftwarePackage/Projects/99_Applications/997_ECG100_BoardPP';unchanged={rel:sha(A/rel)==sha(baseline/rel) for rel in sources};assert all(unchanged.values())
for rel,expected in json.loads((P/'Evidence/current_artifact_guard.json').read_text()).items():assert sha(R/rel)==expected
audit=dict(build_passed=True,host_validation_passed=True,physical_board_validated=False,release=str(out.relative_to(P)).replace('\\','/'),application_segments=[dict(start=hex(a),end_exclusive=hex(a+len(b)),bytes=len(b)) for a,b in app_segments],weights=[dict(start=hex(a),end_exclusive=hex(a+len(b)),bytes=len(b)) for a,b in weights],all_flash_below_16MiB=True,stack=hex(stack),reset=hex(reset),cpu_bss_end=hex(sy['_ebss'][0]),cpu_stack_start=hex(sy['_sstack'][0]),raw_buffer_bytes=sy['uploaded'][1],quantized_buffer_bytes=sy['prepared'][1],NPU_workspace_bytes=[v['memory_footprint']['activations'] for v in m['npu_resources']],NPU_IRQ_strong=True,no_FMA_in_preprocessing=True,known_working_board_sources_unchanged=unchanged,protected_sources_unchanged=True,baudrate=921600,files={f.name:sha(f) for f in out.iterdir() if f.is_file()})
(out/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2));(P/'Evidence/package_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2));(P/'Release/latest.json').write_text(json.dumps(dict(release=audit['release']),indent=2));m['release']=audit['release'];m['status'].update(firmware_linked=True,host_checks_passed=True,physical_board_validated=False);(P/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2));print(json.dumps(audit,ensure_ascii=False,indent=2))
