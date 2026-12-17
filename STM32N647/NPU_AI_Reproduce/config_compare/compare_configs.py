from pathlib import Path
import hashlib, json, re

ROOT=Path(__file__).resolve().parents[2]
old=ROOT/'NPU'/'SoftwarePackage'/'Projects'/'99_Applications'/'998_ECG250_BoardPP'
new=ROOT/'NPU_AI'/'SoftwarePackage'/'Projects'/'99_Applications'/'998_ECG250_BoardPP'
rels=[
 '992_AI_Image_Classification.ioc',
 'STM32CubeIDE/Appli/.project', 'STM32CubeIDE/Appli/.cproject',
 'STM32CubeIDE/Appli/STM32N647X0HXQ_ROMxspi2_RAMxspi1.ld',
 'FSBL/MX25UM25645G_W958D8NBYA5I/MX25UM25645G_W958D8NBYA5I.ioc',
 'FSBL/MX25UM25645G_W958D8NBYA5I/STM32CubeIDE/FSBL/STM32N647X0HXQ_AXISRAM2_fsbl.ld',
]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
rows=[]
for rel in rels:
    a,b=old/rel,new/rel
    rows.append({'file':rel,'old_exists':a.exists(),'new_exists':b.exists(),
                 'identical':a.exists() and b.exists() and sha(a)==sha(b),
                 'old_sha256':sha(a) if a.exists() else None,'new_sha256':sha(b) if b.exists() else None})

ioc=(new/'992_AI_Image_Classification.ioc').read_text(encoding='utf-8',errors='ignore').splitlines()
keys=('Mcu.Name','Mcu.Package','RCC.','USART','XSPI','NPU','ICACHE','DCACHE','PWR.')
selected=[x for x in ioc if any(k in x for k in keys)]
report={'files':rows,'selected_current_ioc_lines':selected,
        'source_additions':['ecg_generator.c','ai_ito_decoder.c','ecg_lcd_ui.c'],
        'flash_layout':{'generator_weights':'0x70010000..0x7002ADFF','application':'0x70100400..below 0x70180000','classifier_weights':'from 0x70180000'}}
(Path(__file__).parent/'config_comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(report,ensure_ascii=False,indent=2))
