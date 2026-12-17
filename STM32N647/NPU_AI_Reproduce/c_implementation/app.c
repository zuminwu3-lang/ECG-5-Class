#include "app.h"
#include "main.h"
#include "ecg250_s42.h"
#include "ecg250_s43.h"
#include "ecg250_s44.h"
#include "ll_aton_runtime.h"
#include "ecg250_protocol.h"
#include "ecg250_identity.h"
#include "ecg250_tail.h"
#include "ecg_generator.h"
#include "ai_ito_decoder.h"
#include "ecg_lcd_ui.h"
#include <stdio.h>
#include <string.h>
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s42)
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s43)
LL_ATON_DECLARE_NAMED_NN_INSTANCE_AND_INTERFACE(ecg250_s44)
extern UART_HandleTypeDef huart1;
static float uploaded[60000];static int8_t prepared[30000];
static ecg250_protocol protocol;static char identity[1800];static uint32_t stage;static int model_status;static int generator_status;
static float ai_beat_template[AI_ITO_DECODER_OUTPUTS];
static float stream_ring[12u*5000u];
static ecg_generator stream_generator;
static uint32_t stream_write,stream_count,stream_total,stream_next_ms;
static int stream_active;
static const LL_Buffer_InfoTypeDef *inputs[3],*outputs[3];
static NN_Instance_TypeDef *instances[3]={&NN_Instance_ecg250_s42,&NN_Instance_ecg250_s43,&NN_Instance_ecg250_s44};
static int32_t feature_sum[128];
static const int starts[5]={0,386,886,1386,1732},offsets[5]={0,114,114,114,268};
static void stream_stop(void *u) {(void)u;stream_active=0;}
static int stream_start(uint32_t label,uint32_t bpm,uint32_t noise,uint32_t seed,void *u) {
 (void)u;int16_t sample[12];
 if(generator_status || label>4u)return 0;
 if(!ai_ito_decoder_run(label,seed,ai_beat_template))return 0;
 if(!ecg_generator_init(&stream_generator,(uint8_t)(1u<<label),bpm,noise,seed))return 0;
 if(!ecg_generator_set_ai_template(&stream_generator,ai_beat_template,0.10f))return 0;
 /* Settle once.  The state is then retained for the complete stream. */
 for(unsigned i=0;i<1000u;i++)ecg_generator_step(&stream_generator,sample);
 memset(stream_ring,0,sizeof(stream_ring));stream_write=0;stream_count=0;stream_total=0;
 stream_next_ms=HAL_GetTick()+2u;stream_active=1;ecg_lcd_source((int)label,bpm);
 ecg_lcd_stream_ready(stream_ring,0u,0u);return 1;
}
static void stream_tick(void) {
 if(!stream_active)return;
 uint32_t now=HAL_GetTick(),steps=0;int refresh=0;int16_t sample[12];
 /* Yield frequently so a delayed LCD refresh or NPU run cannot starve UART.
    The next loop continues catch-up from stream_next_ms without resetting time. */
 while((int32_t)(now-stream_next_ms)>=0 && steps<8u) {
  ecg_generator_step(&stream_generator,sample);
  for(unsigned lead=0;lead<12u;lead++)stream_ring[lead*5000u+stream_write]=(float)sample[lead]*0.001f;
  stream_write=(stream_write+1u)%5000u;if(stream_count<5000u)stream_count++;
  stream_total++;stream_next_ms+=2u;steps++;if((stream_total%500u)==0u)refresh=1;
 }
 if(refresh)ecg_lcd_stream_ready(stream_ring,stream_count<5000u?0u:stream_write,stream_count);
}
static int stream_read(uint32_t lead,uint8_t *out,uint32_t *first,uint32_t *count,void *u) {
 (void)u;if(!stream_active || lead>=12u || !stream_count)return 0;
 uint32_t available=stream_count<500u?stream_count:500u;
 uint32_t pos=(stream_write+5000u-available)%5000u;
 *first=stream_total-available;*count=available;
 for(uint32_t i=0;i<available;i++) {
  float value=stream_ring[lead*5000u+((pos+i)%5000u)]*1000.0f;
  if(value>32767.0f)value=32767.0f;
  if(value<-32768.0f)value=-32768.0f;
  int16_t q=(int16_t)(value>=0.0f?value+0.5f:value-0.5f);memcpy(out+2u*i,&q,2u);
 }
 return 1;
}
static int stream_snapshot(float *raw,void *u) {
 (void)u;if(!stream_active || stream_count<5000u)return 0;
 for(unsigned lead=0;lead<12u;lead++)for(unsigned i=0;i<5000u;i++)
  raw[lead*5000u+i]=stream_ring[lead*5000u+((stream_write+i)%5000u)];
 ecg_lcd_wave_ready();return 1;
}
static int generate(float *raw,uint32_t label,uint32_t bpm,uint32_t noise,uint32_t seed,void *u) {
 (void)u;ecg_generator g;int16_t sample[12];
 stream_active=0;
 if(generator_status)return 0;
 if(!ai_ito_decoder_run(label,seed,ai_beat_template))return 0;
 if(!ecg_generator_init(&g,(uint8_t)(1u<<label),bpm,noise,seed))return 0;
 if(!ecg_generator_set_ai_template(&g,ai_beat_template,0.10f))return 0;
 ecg_lcd_source((int)label,bpm);
 ecg250_report_progress(&protocol,ECG250_GENERATING,0,5000);
 /* Discard the initial SDE settling interval before producing the 10 s record. */
 for(unsigned i=0;i<1000;i++)ecg_generator_step(&g,sample);
 for(unsigned i=0;i<5000;i++) {
  ecg_generator_step(&g,sample);
  for(unsigned lead=0;lead<12;lead++)raw[lead*5000+i]=(float)sample[lead]*0.001f;
  if((i+1)%500==0 && i+1<5000)ecg250_report_progress(&protocol,ECG250_GENERATING,i+1,5000);
 }
 ecg_lcd_wave_ready();return 1;
}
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
   ecg250_report_progress(&protocol,ECG250_INFERENCING,(uint32_t)(member*5+tile+1),15);
  }
  float p[5];ecg250_tail(member,feature_sum,p);for(int j=0;j<5;j++)probabilities[j]+=p[j]/3.0f;
 }
 *ms=HAL_GetTick()-start;ecg_lcd_result(probabilities,ECG250_THRESHOLDS);HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,GPIO_PIN_SET);return 0;
}
void app_run(void){
 /* Only this independent application's UART rate changes; V7 board startup is retained. */
 huart1.Init.BaudRate=921600;if(HAL_UART_Init(&huart1)!=HAL_OK)Error_Handler();
 printf("\r\nN647_IT3_250_NPU_BOARDPP_V1 VENDOR_INIT_OK\r\n");
 __DSB();__DSB();__DSB();__DSB();
 inputs[0]=LL_ATON_Input_Buffers_Info_ecg250_s42();outputs[0]=LL_ATON_Output_Buffers_Info_ecg250_s42();
 inputs[1]=LL_ATON_Input_Buffers_Info_ecg250_s43();outputs[1]=LL_ATON_Output_Buffers_Info_ecg250_s43();
 inputs[2]=LL_ATON_Input_Buffers_Info_ecg250_s44();outputs[2]=LL_ATON_Output_Buffers_Info_ecg250_s44();
 /* Draw the base screen before external model CRC checks.  A missing/corrupt
  * weight image must never look like an LCD wiring failure. */
 ecg_lcd_init(uploaded);
 for(int i=0;i<3;i++)if(inputs[i][0].type!=DataType_INT8||outputs[i][0].type!=DataType_INT8||LL_Buffer_len(inputs[i])!=9216||LL_Buffer_len(outputs[i])!=98304)model_status=-10;
 __DSB();__DSB();__DSB();__DSB();
 HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,GPIO_PIN_RESET);
 for(int i=0;i<3;i++)if(ecg250_crc32((void*)WEIGHT_ADDRESS[i],WEIGHT_BYTES[i])!=WEIGHT_CRC[i])model_status=-11;
 if(ecg250_crc32((void*)AI_ITO_DECODER_ADDRESS,AI_ITO_DECODER_BYTES)!=AI_ITO_DECODER_CRC32)generator_status=-21;
 __DSB();__DSB();__DSB();__DSB();
 snprintf(identity,sizeof(identity),ECG250_IDENTITY_FORMAT,(long)model_status,(unsigned long)SystemCoreClock);
 /* Extend identity without changing the frozen model/preprocess identity. */
 identity[strlen(identity)-1]=0;
 {char extension[700];snprintf(extension,sizeof(extension),",\"lcd_extension\":\"E2BP_LCD_AI_ITO_V4\",\"decision\":\"argmax\",\"generator_rate_hz\":500,\"generator_profile\":8,\"generator_backend\":\"conditional_vae_morphology_plus_ito_phase\",\"generator_ai_mix\":0.10,\"generator_weights_address\":\"0x70010000\",\"generator_weights_bytes\":110080,\"generator_status\":%ld,\"generator_preprocessing\":\"none_baseline_locked_in_sde\",\"post_generation_filter\":false,\"continuous_generation\":true,\"stream_window_seconds\":10,\"display_history_seconds\":300,\"lcd_layout\":\"original_v1\"}",(long)generator_status);strcat(identity,extension);}
 protocol=(ecg250_protocol){.input=uploaded,.quantized=prepared,.identity=identity,.thresholds=ECG250_THRESHOLDS,.send=send_bytes,.tick=now_ms,.infer=infer,.stage=&stage,.generate=generate,.stream_start=stream_start,.stream_stop=stream_stop,.stream_read=stream_read,.stream_snapshot=stream_snapshot,.progress=ecg_lcd_progress,.display=ecg_lcd_lead};
 if(model_status)ecg_lcd_progress(ECG250_FAILED,0,1,0);
 printf("READY MODEL_STATUS=%d GENERATOR_STATUS=%d CPU_HZ=%lu\r\n",model_status,generator_status,(unsigned long)SystemCoreClock);
 HAL_GPIO_WritePin(GPIOG,GPIO_PIN_10,model_status?GPIO_PIN_RESET:GPIO_PIN_SET);
 __DSB();__DSB();__DSB();__DSB();
 uint32_t beat=HAL_GetTick(),last_rx=beat;
 for(;;){uint8_t byte;if(HAL_UART_Receive(&huart1,&byte,1,1)==HAL_OK){last_rx=HAL_GetTick();ecg250_feed(&protocol,&byte,1);}
  stream_tick();
  uint32_t now=HAL_GetTick();if(now-beat>=500u){HAL_GPIO_TogglePin(GPIOE,GPIO_PIN_10);beat=now;}
  if(now-last_rx>5000u){ecg250_timeout(&protocol);last_rx=now;}
 }
}
