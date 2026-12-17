"""Audit the built image and package matching frozen FSBL/model weights."""
from pathlib import Path
import datetime
import hashlib
import json
import shutil
import sys

P=Path(__file__).resolve().parents[1]
ROOT=P.parent
SOURCE=ROOT/'others/N647_ECG250_BoardPreprocess'
A='SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP'
sys.path.insert(0,str(P/'Tools'))
from elf_utils import read_elf
from ihex_utils import ihex_segments
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
result=json.loads((P/'Evidence/build_result.json').read_text())
assert result['passed']
build=P/A/'STM32CubeIDE/Appli/Release'
elf=build/'998_ECG250_BoardPP_Appli.elf'
source_files=list((P/A/'Appli/Core').rglob('*.c'))+list((P/A/'Appli/Core').rglob('*.h'))
assert elf.stat().st_mtime>=max(p.stat().st_mtime for p in source_files),'Rebuild after source changes'
protected=['main.c','system_stm32n6xx_s.c','stm32n6xx_hal_msp.c','stm32n6xx_it.c','ecg_preprocess.c','ecg250_tail.c','app_lcd.c']
for name in protected:
    assert sha(P/A/'Appli/Core/Src'/name)==sha(SOURCE/A/'Appli/Core/Src'/name),name
for name in ('ecg250_s42.c','ecg250_s43.c','ecg250_s44.c'):
    assert sha(P/A/'Model'/name)==sha(SOURCE/A/'Model'/name),name
symbols,get=read_elf(elf)
assert symbols['_ebss'][0]<symbols['_sstack'][0]
assert symbols['_sstack'][0]==0x341fc000
assert symbols['app_lcd_fg_buffer'][0]>=0x91000000
assert symbols['app_lcd_fg_buffer'][0]+symbols['app_lcd_fg_buffer'][1]<=0x92000000
app=P/A/'Binary/appli.hex'
segments=ihex_segments(app)
assert min(a for a,b in segments)==0x70100400
end=max(a+len(b) for a,b in segments)
assert end<0x70180000,'Application overlaps first model weights'
payload=b''.join(b for a,b in segments)
assert b'E2BP_LCD_SDE_V4' in payload and b'none_baseline_locked_in_sde' in payload
assert b'original_v1' in payload
for phrase in ('心电波形发生与分类','目标','导联','心率','幅值','等待波形','分类结果','波形仅用于实验'):
    assert phrase.encode('utf-8') in payload,phrase
lcd_protected=['Drivers/BSP/LCD/bsp_lcd.c','Drivers/BSP/LCD/bsp_lcd.h','Appli/Core/Inc/app_config.h']
for name in lcd_protected:
    assert sha(P/A/name)==sha(SOURCE/A/name),name
validation=json.loads((P/'Evidence/preset_validation_installed.json').read_text())
optimization=P/'Evidence/preset_optimization.json'
assert validation['installed_c_parameters'] and validation['count']==45 and validation['matches']==45
assert validation['optimization_sha256']==sha(optimization)
assert validation['generator_presets_sha256']==sha(P/A/'Appli/Core/Inc/ecg_generator_presets.h')
assert validation['generator_contract']=='baseline fixed at zero inside Ito SDE; no post-generation filtering or centering'
assert validation['generator_source_sha256']==sha(P/A/'Appli/Core/Src/ecg_generator.c')
out=P/'Release'/('LCD_SDE_V4_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S'))
out.mkdir(exist_ok=False)
original=SOURCE/'Release/build_20261029_195914'
old_audit=json.loads((original/'audit.json').read_text())
for name in ('01_FSBL_AI_MX25.hex','03_ECG250_NPU_weights.hex','MX25UM25645G_ATK-CNN647B_ExtMemLoader.stldr'):
    assert sha(original/name)==old_audit['files'][name]
    shutil.copy2(original/name,out/name)
shutil.copy2(app,out/'02_N647_ECG_LCD_SDE_V4_application.hex')
for ext in ('elf','bin','map'):
    shutil.copy2(build/f'998_ECG250_BoardPP_Appli.{ext}',out/f'N647_ECG_LCD_SDE.{ext}')
for name in ('preset_optimization.json','preset_validation_baseline.json','preset_validation_installed.json'):
    shutil.copy2(P/'Evidence'/name,out/name)
ranges=[]
for path in sorted(out.glob('*.hex')):
    for a,b in ihex_segments(path):ranges.append((a,a+len(b),path.name))
ranges.sort()
assert all(left[1]<=right[0] for left,right in zip(ranges,ranges[1:]))
audit=dict(extension='E2BP_LCD_SDE_V4',decision='argmax',generator_profile=4,
    generator_preprocessing='none; baseline B(t) locked at zero inside Ito SDE',
    baseline_diffusion=False,respiratory_baseline_forcing=False,post_generation_filter=False,
    classifier_weights_changed=False,lcd_language='zh-CN-fixed-bitmap',lcd_layout='original_v1',
    lcd_protected_sources=lcd_protected,build_passed=True,physical_board_validated=False,
    offline_preset_agreement=dict(matches=validation['matches'],count=validation['count'],not_clinical_accuracy=True),
    generator_presets_sha256=sha(P/A/'Appli/Core/Inc/ecg_generator_presets.h'),
    baseline=str(original),protected_board_and_classifier_sources=protected,
    app_end_exclusive=hex(end),gap_before_weights_bytes=0x70180000-end,
    cpu_bss_end=hex(symbols['_ebss'][0]),cpu_stack_start=hex(symbols['_sstack'][0]),
    lcd_framebuffer_start=hex(symbols['app_lcd_fg_buffer'][0]),
    timing_note='inference_ms includes LCD rendering and progress reporting between NPU tasks',
    flash_ranges=[dict(start=hex(a),end_exclusive=hex(b),file=n) for a,b,n in ranges],
    sha256={p.name:sha(p) for p in out.iterdir() if p.is_file()})
(out/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
shutil.copy2(P/'使用说明.md',out/'使用说明.md')
(P/'Release/latest_lcd.json').write_text(json.dumps(dict(path=str(out.relative_to(P)),physical_board_validated=False),indent=2),encoding='utf-8')
print(json.dumps(dict(release=str(out),app_end=hex(end),gap_before_weights=0x70180000-end,physical_board_validated=False),ensure_ascii=False))
