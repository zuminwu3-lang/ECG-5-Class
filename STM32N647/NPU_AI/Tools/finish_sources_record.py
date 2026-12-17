from pathlib import Path
import json,hashlib,zlib,shutil,xml.etree.ElementTree as ET,numpy as np
R=Path(r'D:/MyProject/college/ecg1');P=R/'N647_ECG250_BoardPreprocess';A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP';C=A/'Appli/Core';m=json.loads((P/'manifest.json').read_text());sha=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,s):p.write_text(s,encoding='utf-8')
def fl(x):
 s=format(float(np.float32(x)),'.9g');return s+('f' if '.' in s or 'e' in s else '.0f')
resources=[]
for row in m['members']:
 seed=row['seed'];f=P/f'Model/seed{seed}/Generated_relu';info=json.loads((f/f'ecg250_s{seed}_c_info.json').read_text());result=json.loads((P/f'Evidence/generation_relu_seed{seed}/result.json').read_text());assert result['returncode']==0
 import re
 text=(f/f'ecg250_s{seed}_generate_report.txt').read_text();result['software_operations']=re.findall(r'^epoch\s+\d+\s+-SW-\s+\(\s*(.*?)\s*\)',text,re.M);result['hardware_epochs']=len(re.findall(r'^epoch\s+\d+\s+HW\s*$',text,re.M));assert not set(result['software_operations'])&{'Conv','Gemm','MatMul'},result['software_operations']
 for name in [f'ecg250_s{seed}.c',f'ecg250_s{seed}.h']:shutil.copy2(f/name,A/'Model'/name)
 w=f/f'ecg250_s{seed}_atonbuf.xSPI2.raw';assert w.stat().st_size<0x4d0000
 row.update(optimized_path=str((f/'phase_relu_OE_3_3_0.onnx').relative_to(P)).replace('\\','/'),optimized_sha256=sha(f/'phase_relu_OE_3_3_0.onnx'),code_sha256=sha(f/f'ecg250_s{seed}.c'),weights_path=str(w.relative_to(P)).replace('\\','/'),weights_sha256=sha(w),weights_bytes=w.stat().st_size,weights_crc32=zlib.crc32(w.read_bytes()))
 resources.append({'seed':seed,**result,'memory_footprint':info['memory_footprint'],'memory_pools':info['memory_pools']})
identity=m['wire_identity_expected'];identity['npu_code_sha256']=hashlib.sha256(''.join(v['code_sha256'] for v in m['members']).encode()).hexdigest();identity['npu_weights_sha256']=hashlib.sha256(''.join(v['weights_sha256'] for v in m['members']).encode()).hexdigest()
fmt=json.dumps(identity,separators=(',',':'))[:-1]+',"model_status":%ld,"cpu_hz":%lu}'
h='#ifndef ECG250_IDENTITY_H\n#define ECG250_IDENTITY_H\nstatic const float ECG250_THRESHOLDS[5]={'+','.join(fl(v) for v in m['thresholds'])+'};\n'
h+='static const uint32_t WEIGHT_ADDRESS[3]={'+','.join(hex(v['address'])+'u' for v in m['members'])+'};\n'
h+='static const uint32_t WEIGHT_BYTES[3]={'+','.join(str(v['weights_bytes'])+'u' for v in m['members'])+'};\n'
h+='static const uint32_t WEIGHT_CRC[3]={'+','.join(hex(v['weights_crc32'])+'u' for v in m['members'])+'};\n'
h+='static const int32_t OUTPUT_ZERO[3]={'+','.join(str(int(np.load(P/f'Model/seed{s}/tail.npz')['output_zero'])) for s in [42,43,44])+'};\n'
h+='#define ECG250_IDENTITY_FORMAT '+json.dumps(fmt)+'\n#endif\n';write(C/'Inc/ecg250_identity.h','#include <stdint.h>\n'+h)
# Different network execution instances reuse the same internal NPU SRAM sequentially.
write(C/'Src/app.c','''#include "app.h"
#include "main.h"
#include "ecg250_s42.h"
#include "ecg250_s43.h"
#include "ecg250_s44.h"
#include "ll_aton_runtime.h"
#include "ecg250_protocol.h"
#include "ecg250_identity.h"
#include "ecg250_tail.h"
#include <stdio.h>
#include <string.h>
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s42)
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s43)
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s44)
extern UART_HandleTypeDef huart1;
static float uploaded[60000];static int8_t prepared[30000];
static ecg250_protocol protocol;static char identity[1400];static uint32_t stage;static int model_status;
static const LL_Buffer_InfoTypeDef *inputs[3],*outputs[3];
static NN_Instance_TypeDef *instances[3]={&NN_Instance_ecg250_s42,&NN_Instance_ecg250_s43,&NN_Instance_ecg250_s44};
static int32_t feature_sum[128];
static const int starts[5]={0,386,886,1386,1732},offsets[5]={0,114,114,114,268};
static void send_bytes(const uint8_t *b,uint32_t n,void *u){(void)u;HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,(model_status||protocol.state==ECG250_CHECKING||protocol.state==ECG250_INFERENCING)?GPIO_PIN_RESET:GPIO_PIN_SET);HAL_UART_Transmit(&huart1,(uint8_t*)b,(uint16_t)n,2000);}
static uint32_t now_ms(void *u){(void)u;return HAL_GetTick();}
static int infer(const int8_t *q,float probabilities[5],uint32_t *ms,void *u){
 (void)u;if(model_status)return model_status;uint32_t start=HAL_GetTick();
 HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,GPIO_PIN_RESET);memset(probabilities,0,20);
 for(int member=0;member<3;member++){
  memset(feature_sum,0,sizeof(feature_sum));
  for(int tile=0;tile<5;tile++){
   int8_t *dst=(int8_t*)LL_Buffer_addr_start(&inputs[member][0]);
   for(int c=0;c<12;c++)memcpy(dst+c*768,q+c*2500+starts[tile],768);
   SCB_CleanDCache_by_Addr(dst,9216);__DSB();
   for(int c=0;c<12;c++)if(memcmp(dst+c*768,q+c*2500+starts[tile],768))return -12;
   LL_ATON_RT_Main(instances[member]);
   int8_t *features=(int8_t*)LL_Buffer_addr_start(&outputs[member][0]);SCB_InvalidateDCache_by_Addr(features,98304);__DSB();
   for(int c=0;c<128;c++)for(int j=0;j<500;j++)feature_sum[c]+=(int32_t)features[c*768+offsets[tile]+j]-OUTPUT_ZERO[member];
  }
  float p[5];ecg250_tail(member,feature_sum,p);for(int j=0;j<5;j++)probabilities[j]+=p[j]/3.0f;
 }
 *ms=HAL_GetTick()-start;HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,GPIO_PIN_SET);return 0;
}
void app_run(void){
 /* Only this independent application's UART rate changes; V7 board startup is retained. */
 huart1.Init.BaudRate=921600;if(HAL_UART_Init(&huart1)!=HAL_OK)Error_Handler();
 printf("\\r\\nN647_IT3_250_NPU_BOARDPP_V1 VENDOR_INIT_OK\\r\\n");
 __DSB();__DSB();__DSB();__DSB();
 inputs[0]=LL_ATON_Input_Buffers_Info_ecg250_s42();outputs[0]=LL_ATON_Output_Buffers_Info_ecg250_s42();
 inputs[1]=LL_ATON_Input_Buffers_Info_ecg250_s43();outputs[1]=LL_ATON_Output_Buffers_Info_ecg250_s43();
 inputs[2]=LL_ATON_Input_Buffers_Info_ecg250_s44();outputs[2]=LL_ATON_Output_Buffers_Info_ecg250_s44();
 for(int i=0;i<3;i++)if(inputs[i][0].type!=DataType_INT8||outputs[i][0].type!=DataType_INT8||LL_Buffer_len(inputs[i])!=9216||LL_Buffer_len(outputs[i])!=98304)model_status=-10;
 __DSB();__DSB();__DSB();__DSB();
 HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,GPIO_PIN_RESET);
 for(int i=0;i<3;i++)if(ecg250_crc32((void*)WEIGHT_ADDRESS[i],WEIGHT_BYTES[i])!=WEIGHT_CRC[i])model_status=-11;
 __DSB();__DSB();__DSB();__DSB();
 snprintf(identity,sizeof(identity),ECG250_IDENTITY_FORMAT,(long)model_status,(unsigned long)SystemCoreClock);
 protocol=(ecg250_protocol){.input=uploaded,.quantized=prepared,.identity=identity,.thresholds=ECG250_THRESHOLDS,.send=send_bytes,.tick=now_ms,.infer=infer,.stage=&stage};
 printf("READY MODEL_STATUS=%d CPU_HZ=%lu\\r\\n",model_status,(unsigned long)SystemCoreClock);
 HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,model_status?GPIO_PIN_RESET:GPIO_PIN_SET);
 __DSB();__DSB();__DSB();__DSB();
 uint32_t beat=HAL_GetTick(),last_rx=beat;
 for(;;){uint8_t byte;if(HAL_UART_Receive(&huart1,&byte,1,1)==HAL_OK){last_rx=HAL_GetTick();ecg250_feed(&protocol,&byte,1);}
  uint32_t now=HAL_GetTick();if(now-beat>=500u){HAL_GPIO_TogglePin(GPIOE,GPIO_PIN_10);beat=now;}
  if(now-last_rx>5000u){ecg250_timeout(&protocol);last_rx=now;}
 }
}
''')
# Static feature scratch avoids adding 512 bytes to the embedded tail call stack.
f=C/'Src/ecg250_tail.c';write(f,f.read_text().replace(' float features[128];',' static float features[128];'))
proj=A/'STM32CubeIDE/Appli/.project';tree=ET.parse(proj);links=tree.getroot().find('linkedResources')
for node in list(links):
 if node.findtext('name') in ['Model/network.c','Application/User/Core/ecg250_tail.c',*[f'Model/ecg250_s{s}.c' for s in [42,43,44]]]:links.remove(node)
for seed in [42,43,44]:
 node=ET.SubElement(links,'link');ET.SubElement(node,'name').text=f'Model/ecg250_s{seed}.c';ET.SubElement(node,'type').text='1';ET.SubElement(node,'locationURI').text=f'PARENT-2-PROJECT_LOC/Model/ecg250_s{seed}.c'
node=ET.SubElement(links,'link');ET.SubElement(node,'name').text='Application/User/Core/ecg250_tail.c';ET.SubElement(node,'type').text='1';ET.SubElement(node,'locationURI').text='PARENT-2-PROJECT_LOC/Appli/Core/Src/ecg250_tail.c'
tree.write(proj,encoding='utf-8',xml_declaration=True)
# Keep all three weights strictly below the 16MiB address boundary.
ld=A/'STM32CubeIDE/Appli/STM32N647X0HXQ_ROMxspi2_RAMxspi1.ld';write(ld,ld.read_text().replace('LENGTH = 1023K','LENGTH = 0x7DC00'))
for file in ['ecg250_link.py','ecg250_viewer.py']:
 f=P/'PC'/file;write(f,f.read_text().replace('115200','921600'))
m.update(baudrate=921600,npu_resources=resources,source_sample_sha256=sha(P/'Samples/fold9_raw_128.npz'))
write(P/'manifest.json',json.dumps(m,ensure_ascii=False,indent=2))
for source,name in [('n647250_generate.py','generate_npu.py'),('n647250_verify_preprocess.py','verify_preprocess.py'),('n647250_reference_tail.py','prepare_tail_record.py'),('n647250_boardpp_integrate.py','integrate_record.py'),('n647250_finish_sources.py','finish_sources_record.py')]:shutil.copy2(Path(r'C:/Users/鱼/AppData/Local/Temp')/source,P/'Tools'/name)
print('Three-model NPU application and target project ready')
