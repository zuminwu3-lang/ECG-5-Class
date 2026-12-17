#include "ecg_lcd_ui.h"
#include "ecg250_protocol.h"
#include "app_lcd.h"
#include "app_config.h"
#include "stm32_lcd_ex.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

#define W 720u
static const char *names[5]={"NORM","MI","STTC","CD","HYP"};
static const char *leads[12]={"I","II","III","aVR","aVL","aVF","V1","V2","V3","V4","V5","V6"};
static const char *phases[]={"就绪","上传","预处理","分类","完成","生成","回读","错误","校验完成"};

/* Fixed 16x16 SimHei glyphs: no SD-card font or source-code locale required. */
typedef struct { uint32_t code; uint16_t row[16]; } cn_glyph;
static const cn_glyph cn_glyphs[] = {
 {0xE5BF83u,{0x0100u,0x0180u,0x0080u,0x0080u,0x0600u,0x3608u,0x260Cu,0x2606u,0x6602u,0x6600u,0x4600u,0x0608u,0x0618u,0x03F0u,0,0}},
 {0xE794B5u,{0x0100u,0x0100u,0x0100u,0x3FF8u,0x2108u,0x2108u,0x3FF8u,0x2108u,0x2108u,0x3FF8u,0x3FF8u,0x2100u,0x0102u,0x01FEu,0,0}},
 {0xE6B3A2u,{0x0020u,0x3020u,0x1BFEu,0x0224u,0x4224u,0x7220u,0x13FCu,0x0288u,0x1A88u,0x12D8u,0x3450u,0x6420u,0x4CD8u,0x0B8Eu,0x0200u,0}},
 {0xE5BDA2u,{0,0x7F8Cu,0x1218u,0x1230u,0x1260u,0x1206u,0x7F8Cu,0x1218u,0x1230u,0x1242u,0x1204u,0x2218u,0x2230u,0x6260u,0,0}},
 {0xE58F91u,{0x0100u,0x1930u,0x1118u,0x1100u,0x3FFEu,0x0200u,0x0200u,0x07F8u,0x0E18u,0x0B10u,0x11A0u,0x60C0u,0x01E0u,0x1E1Eu,0x0800u,0}},
 {0xE7949Fu,{0,0x0180u,0x1980u,0x1180u,0x3180u,0x3FFCu,0x6180u,0x4180u,0x0180u,0x1FF8u,0x0180u,0x0180u,0x0180u,0x0180u,0x7FFEu,0}},
 {0xE4B88Eu,{0x0800u,0x0800u,0x1FFEu,0x1800u,0x1000u,0x1000u,0x1FFCu,0x0004u,0x0004u,0x000Cu,0x7FECu,0x000Cu,0x0008u,0x0078u,0,0}},
 {0xE58886u,{0x0440u,0x0460u,0x0C20u,0x0830u,0x1818u,0x300Eu,0x6FFEu,0x0210u,0x0210u,0x0210u,0x0610u,0x0410u,0x1830u,0x3060u,0x2000u,0}},
 {0xE7B1BBu,{0x0088u,0x0898u,0x04B0u,0x7FFEu,0x0380u,0x06B0u,0x0C9Cu,0x3084u,0x0080u,0x7FFEu,0x01C0u,0x0340u,0x0630u,0x380Eu,0x2000u,0}},
 {0xE79BAEu,{0x1FF8u,0x1008u,0x1008u,0x1FF8u,0x1FF8u,0x1008u,0x1008u,0x1FF8u,0x1008u,0x1008u,0x1008u,0x1FF8u,0x1008u,0,0,0}},
 {0xE6A087u,{0x1000u,0x11FCu,0x1000u,0x7C00u,0x7C00u,0x13FEu,0x3820u,0x3420u,0x37ACu,0x51A4u,0x5126u,0x1322u,0x1220u,0x10E0u,0,0}},
 {0xE5AFBCu,{0x1FF8u,0x1008u,0x1008u,0x1FF8u,0x1004u,0x1006u,0x1FFCu,0x0030u,0x0030u,0x7FFEu,0x0030u,0x0830u,0x0C30u,0x00F0u,0,0}},
 {0xE88194u,{0x0088u,0x7EC8u,0x2458u,0x25FEu,0x3C20u,0x2420u,0x2420u,0x3DFEu,0x2420u,0x2430u,0x2E70u,0x7448u,0x04CCu,0x0586u,0x0402u,0}},
 {0xE78E87u,{0x0100u,0x0180u,0x3FFEu,0x2304u,0x326Cu,0x1780u,0x0100u,0x1A6Cu,0x67F4u,0x0180u,0x7FFEu,0x0180u,0x0180u,0x0180u,0x0180u,0}},
 {0xE5B985u,{0x1000u,0x11FEu,0x1000u,0x7CFCu,0x5484u,0x5484u,0x54FCu,0x55FEu,0x5532u,0x5532u,0x5DFEu,0x5532u,0x11FEu,0x1102u,0,0}},
 {0xE580BCu,{0x0860u,0x0860u,0x1BFEu,0x1040u,0x33F8u,0x7308u,0x53F8u,0x5308u,0x13F8u,0x1308u,0x13F8u,0x1308u,0x1308u,0x17FEu,0,0}},
 {0xE7AD89u,{0x1020u,0x3F7Eu,0x64C8u,0x458Cu,0x1FF8u,0x0180u,0x0180u,0xFFFEu,0x0030u,0x0030u,0x3FFCu,0x0830u,0x0430u,0x0070u,0,0}},
 {0xE5BE85u,{0x0860u,0x1860u,0x13FCu,0x2060u,0x4C60u,0x0BFEu,0x1008u,0x3008u,0x77FEu,0x5008u,0x1188u,0x1088u,0x1018u,0x1038u,0x1000u,0}},
 {0xE5B0B1u,{0x1820u,0x0C28u,0x7FA4u,0x0026u,0x0020u,0x3FFEu,0x2320u,0x2338u,0x3F38u,0x2A38u,0x2B78u,0x6958u,0x48DAu,0x199Eu,0x1000u,0}},
 {0xE7BBAAu,{0x1040u,0x1044u,0x31F4u,0x2648u,0x6458u,0x7BFFu,0x0820u,0x11FCu,0x2184u,0x7F84u,0x03FCu,0x0584u,0x7DFCu,0x41FCu,0x0180u,0}},
 {0xE4B88Au,{0,0x0100u,0x0100u,0x0100u,0x0100u,0x0100u,0x01FCu,0x0100u,0x0100u,0x0100u,0x0100u,0x0100u,0x0100u,0x7FFEu,0x7FFEu,0}},
 {0xE4BCA0u,{0x0840u,0x0840u,0x1BFCu,0x10C0u,0x3080u,0x37FEu,0x5080u,0x5180u,0x11FCu,0x1008u,0x1018u,0x10D0u,0x1070u,0x101Cu,0,0}},
 {0xE9A284u,{0x7DFEu,0x0420u,0x2820u,0x10FCu,0x0084u,0x7EB4u,0x12B4u,0x12A4u,0x10A4u,0x10A4u,0x1060u,0x104Cu,0x3186u,0x0100u,0,0}},
 {0xE5A484u,{0x0820u,0x0820u,0x1820u,0x1F20u,0x1128u,0x312Cu,0x3126u,0x5B22u,0x0A20u,0x0E20u,0x0620u,0x0F20u,0x19C0u,0x607Eu,0x4000u,0}},
 {0xE79086u,{0x01FEu,0x7D26u,0x1126u,0x11FEu,0x1126u,0x7D26u,0x11FEu,0x1020u,0x1020u,0x13FEu,0x1C20u,0x6020u,0x03FEu,0,0,0}},
 {0xE5AE8Cu,{0x0300u,0x0180u,0x7FFEu,0x6006u,0x6006u,0x0FF0u,0,0x7FFEu,0x0640u,0x0440u,0x0440u,0x0C40u,0x1846u,0x707Cu,0,0}},
 {0xE68890u,{0x0058u,0x004Cu,0x0040u,0x3FFEu,0x3040u,0x3040u,0x3F4Cu,0x2248u,0x2278u,0x2230u,0x2220u,0x2672u,0x6EDAu,0x430Eu,0,0}},
 {0xE59B9Eu,{0,0x3FFCu,0x2004u,0x2004u,0x27E4u,0x2424u,0x2424u,0x2424u,0x27E4u,0x27E4u,0x2004u,0x2004u,0x3FFCu,0x2004u,0,0}},
 {0xE8AFBBu,{0x2020u,0x3020u,0x13FEu,0x0020u,0x03FEu,0x7104u,0x11B4u,0x1220u,0x13A0u,0x1020u,0x1BFEu,0x1860u,0x10D8u,0x0386u,0x0200u,0}},
 {0xE99499u,{0x10C8u,0x10C8u,0x31FEu,0x3CC8u,0x40C8u,0x3FFEu,0x1000u,0x1000u,0x7DFCu,0x1184u,0x11FCu,0x1584u,0x1984u,0x11FCu,0x0180u,0}},
 {0xE8AFAFu,{0x2000u,0x33FCu,0x1A0Cu,0x020Cu,0x03FCu,0x7000u,0x13FEu,0x1040u,0x1040u,0x17FEu,0x10E0u,0x18B0u,0x3118u,0x0E0Eu,0x0400u,0}},
 {0xE6A0A1u,{0x1020u,0x1030u,0x13FEu,0x7C00u,0x1088u,0x10CCu,0x3106u,0x3D08u,0x7488u,0x50D8u,0x5070u,0x1020u,0x10D8u,0x178Eu,0x0202u,0}},
 {0xE9AA8Cu,{0x0060u,0x7C60u,0x0CD0u,0x6C98u,0x690Cu,0x6BFEu,0x6800u,0x6860u,0x7D2Cu,0x04A8u,0x34A8u,0x6488u,0x0410u,0x1DFEu,0x1000u,0}},
 {0xE7BB93u,{0x1020u,0x1020u,0x3020u,0x25FEu,0x6420u,0x7820u,0x19FEu,0x1000u,0x20FCu,0x7C84u,0x0084u,0x0084u,0x7CFCu,0x0084u,0,0}},
 {0xE69E9Cu,{0x1FF8u,0x1188u,0x1188u,0x1FF8u,0x1188u,0x1188u,0x1FF8u,0x0180u,0x7FFEu,0x03E0u,0x05B0u,0x1998u,0x718Eu,0x0180u,0,0}},
 {0xE4BB85u,{0x0C00u,0x0BFCu,0x1BFCu,0x1108u,0x3108u,0x3108u,0x5198u,0x1090u,0x10F0u,0x1060u,0x1060u,0x1198u,0x130Cu,0x1606u,0x1000u,0}},
 {0xE794A8u,{0x1FFCu,0x118Cu,0x118Cu,0x1FFCu,0x118Cu,0x118Cu,0x118Cu,0x1FFCu,0x318Cu,0x318Cu,0x218Cu,0x218Cu,0x6198u,0,0,0}},
 {0xE4BA8Eu,{0x3FF8u,0x0180u,0x0180u,0x0180u,0x0180u,0x7FFEu,0x0180u,0x0180u,0x0180u,0x0180u,0x0180u,0x0180u,0x0700u,0,0,0}},
 {0xE5AE9Eu,{0x0100u,0x0180u,0x3FFCu,0x2004u,0x2044u,0x0640u,0x1040u,0x1840u,0x0040u,0x7FFEu,0x0080u,0x0120u,0x0638u,0x7C0Eu,0x2000u,0}}
};

static void draw_cn_char(uint32_t x,uint32_t y,uint32_t code,uint32_t color) {
    for(unsigned g=0;g<sizeof(cn_glyphs)/sizeof(cn_glyphs[0]);++g)if(cn_glyphs[g].code==code) {
        for(unsigned row=0;row<16u;++row)for(unsigned col=0;col<16u;++col)
            if(cn_glyphs[g].row[row]&(0x8000u>>col))UTIL_LCD_DrawHLine(x+col,y+row,1u,color);
        return;
    }
}

static void draw_cn(uint32_t x,uint32_t y,const char *text,uint32_t color) {
    const uint8_t *p=(const uint8_t*)text;
    while(*p) {
        if((*p&0xF0u)==0xE0u && p[1] && p[2]) {
            uint32_t code=((uint32_t)p[0]<<16)|((uint32_t)p[1]<<8)|p[2];
            draw_cn_char(x,y,code,color);p+=3;x+=18;
        } else {p++;x+=10;}
    }
}
static const float *raw_data,*default_raw_data;
static unsigned selected_lead=1,bpm_value;
static int category=-1,has_wave,has_result;
static int generated_source;
static int ring_mode;
static uint32_t ring_oldest,valid_samples=5000u;
static uint8_t phase;
static uint32_t done_value,total_value=1;
static unsigned percent;
static uint16_t low_y[W],high_y[W];
static float limit_mv=1.0f;
static char prediction[48]="--";

static unsigned y_value(float v) {
    float y=220.0f-v*105.0f/limit_mv;
    if(y<110.0f)y=110.0f;
    if(y>330.0f)y=330.0f;
    return (unsigned)y;
}
static float wave_sample(const float *data,uint32_t index) {
    return data[ring_mode?((ring_oldest+index)%5000u):index];
}
static unsigned measure_bpm(void) {
    const float *data;
    float mean=0.0f,max_dev=0.0f,threshold;
    uint16_t rr[40];unsigned rr_count=0,last_peak=0,have_peak=0;
    uint32_t count=valid_samples>5000u?5000u:valid_samples;
    if(!raw_data || count<500u)return 0u;
    data=raw_data+5000u*selected_lead;
    for(uint32_t i=0;i<count;i++) {
        float v=wave_sample(data,i);if(isfinite(v))mean+=v;
    }
    mean/=(float)count;
    for(uint32_t i=0;i<count;i++) {
        float v=fabsf(wave_sample(data,i)-mean);
        if(isfinite(v) && v>max_dev)max_dev=v;
    }
    if(max_dev<0.05f)return 0u;
    threshold=max_dev*0.55f;
    for(uint32_t i=1u;i+1u<count;) {
        float a=fabsf(wave_sample(data,i)-mean);
        if(a>=threshold) {
            uint32_t end=i+100u<count?i+100u:count,peak=i;float peak_a=a;
            for(uint32_t j=i+1u;j<end;j++) {
                float candidate=fabsf(wave_sample(data,j)-mean);
                if(candidate>peak_a){peak_a=candidate;peak=j;}
            }
            if(have_peak) {
                uint32_t interval=peak-last_peak;
                if(interval>=136u && interval<=1000u && rr_count<40u)rr[rr_count++]=(uint16_t)interval;
            }
            last_peak=peak;have_peak=1u;i=peak+100u;
        } else i++;
    }
    if(!rr_count)return 0u;
    for(unsigned i=1u;i<rr_count;i++) {
        uint16_t value=rr[i];unsigned j=i;
        while(j && rr[j-1u]>value){rr[j]=rr[j-1u];j--;}
        rr[j]=value;
    }
    {
        uint32_t median=rr[rr_count/2u];
        if((rr_count&1u)==0u)median=((uint32_t)rr[rr_count/2u-1u]+rr[rr_count/2u])/2u;
        return median?(30000u+median/2u)/median:0u;
    }
}
static void cache_wave(void) {
    const float *data=raw_data+5000u*selected_lead;
    float max_abs=0.2f;
    for(unsigned i=0;i<5000;i++) {
        float value=wave_sample(data,i);
        if(isfinite(value) && fabsf(value)>max_abs)max_abs=fabsf(value);
    }
    limit_mv=max_abs*1.1f;
    for(unsigned x=0;x<W;x++) {
        unsigned first=x*5000u/W,last=(x+1)*5000u/W;
        float lo=wave_sample(data,first),hi=lo;
        if(!isfinite(lo))lo=hi=0;
        for(unsigned j=first+1;j<last;j++) {
            float value=wave_sample(data,j);
            if(isfinite(value)){if(value<lo)lo=value;if(value>hi)hi=value;}
        }
        low_y[x]=(uint16_t)y_value(lo);high_y[x]=(uint16_t)y_value(hi);
    }
    /* A generated stream has an explicit oscillator rate.  Display that
       commanded value; estimate BPM only for samples whose rate is unknown. */
    if(!generated_source)bpm_value=measure_bpm();
}
static void render(void) {
    app_lcd_draw_area_update();
    UTIL_LCD_FillRect(0,0,800,480,UTIL_LCD_COLOR_BLACK);
    UTIL_LCD_SetTextColor(UTIL_LCD_COLOR_CYAN);
    draw_cn(20,14,"心电波形发生与分类",UTIL_LCD_COLOR_CYAN);
    UTIL_LCDEx_PrintfAt(220,12,LEFT_MODE,"N647 / SDE + NPU");
    for(unsigned i=0;i<5;i++) {
        UTIL_LCD_SetTextColor(category==(int)i?UTIL_LCD_COLOR_GREEN:UTIL_LCD_COLOR_WHITE);
        UTIL_LCDEx_PrintfAt(24+i*150,42,LEFT_MODE,"%s%s",category==(int)i?">":" ",names[i]);
    }
    UTIL_LCD_SetTextColor(UTIL_LCD_COLOR_WHITE);
    draw_cn(24,76,"目标",UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(62,74,LEFT_MODE,"%s",category<0?"PTB-XL":names[category]);
    draw_cn(168,76,"导联",UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(208,74,LEFT_MODE,"%s",leads[selected_lead]);
    draw_cn(292,76,"心率",UTIL_LCD_COLOR_WHITE);
    if(bpm_value)UTIL_LCDEx_PrintfAt(332,74,LEFT_MODE,"%u bpm",bpm_value);
    else UTIL_LCDEx_PrintfAt(332,74,LEFT_MODE,"-- bpm");
    draw_cn(452,76,"幅值",UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(492,74,LEFT_MODE,"+/-%.2f mV",(double)limit_mv);
    for(unsigned x=40;x<=760;x+=72)UTIL_LCD_DrawLine(x,110,x,330,0xff253030u);
    for(unsigned y=110;y<=330;y+=55)UTIL_LCD_DrawLine(40,y,760,y,0xff253030u);
    if(has_wave) {
        for(unsigned x=0;x<W;x++) {
            UTIL_LCD_DrawLine(40+x,high_y[x],40+x,low_y[x],UTIL_LCD_COLOR_GREEN);
            if(x)UTIL_LCD_DrawLine(39+x,(high_y[x-1]+low_y[x-1])/2,40+x,(high_y[x]+low_y[x])/2,UTIL_LCD_COLOR_GREEN);
        }
    } else draw_cn(332,205,"等待波形",UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(40,336,LEFT_MODE,"0 s                         10 s");
    draw_cn(24,366,phases[phase],UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(136,364,LEFT_MODE,"%lu/%lu (%u%%)",(unsigned long)done_value,(unsigned long)total_value,percent);
    UTIL_LCD_DrawRect(24,395,752,20,UTIL_LCD_COLOR_WHITE);
    if(percent)UTIL_LCD_FillRect(26,397,748*percent/100,16,phase==ECG250_FAILED?UTIL_LCD_COLOR_RED:UTIL_LCD_COLOR_CYAN);
    draw_cn(24,429,"分类结果",UTIL_LCD_COLOR_WHITE);
    UTIL_LCDEx_PrintfAt(102,427,LEFT_MODE,": %s",has_result?prediction:"--");
    app_lcd_draw_area_commit();
}
void ecg_lcd_init(const float *raw) {default_raw_data=raw;raw_data=raw;app_lcd_init();render();}
void ecg_lcd_source(int value,unsigned bpm) {
    category=value;generated_source=value>=0;bpm_value=generated_source?bpm:0u;
    has_wave=0;has_result=0;valid_samples=0u;
    if(value>=0) {phase=ECG250_GENERATING;percent=0;done_value=0;total_value=0;}
}
void ecg_lcd_wave_ready(void) {raw_data=default_raw_data;ring_mode=0;valid_samples=5000u;has_wave=1;cache_wave();}
void ecg_lcd_stream_ready(const float *ring,uint32_t oldest,uint32_t count) {
    raw_data=ring;ring_mode=1;ring_oldest=oldest%5000u;valid_samples=count>5000u?5000u:count;
    has_wave=valid_samples>0u;if(has_wave)cache_wave();else bpm_value=0u;render();
}
void ecg_lcd_lead(uint32_t lead,void *user) {(void)user;selected_lead=lead;if(has_wave)cache_wave();render();}
void ecg_lcd_result(const float p[5],const float thresholds[5]) {
    (void)thresholds;unsigned best=0;
    for(unsigned i=1;i<5;i++)if(p[i]>p[best])best=i;
    has_result=1;
    /* Keep the original Prediction text format; only the decision is top-1. */
    strcpy(prediction,names[best]);
}
void ecg_lcd_progress(uint8_t next,uint32_t done,uint32_t total,void *user) {
    (void)user;
    if(next>ECG250_PREPARED)return;
    unsigned pc=total?(unsigned)(100u*done/total):0;
    if(pc>100)pc=100;
    if(next==ECG250_RECEIVING && done==0)ecg_lcd_source(-1,0);
    if(next==ECG250_CHECKING)ecg_lcd_wave_ready();
    if(next==ECG250_READING && done==total && total==ECG250_Q_BYTES)next=has_result?ECG250_COMPLETE:ECG250_PREPARED;
    if(next==phase && pc<100 && pc/10==percent/10)return;
    phase=next;percent=pc;done_value=done;total_value=total;render();
}
