#include "ecg250_protocol.h"
#include "ecg_preprocess.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

static uint32_t crc_step(uint32_t crc,const uint8_t *p,uint32_t n) {
    for(uint32_t j=0;j<n;j++) {
        crc^=p[j];
        for(unsigned k=0;k<8;k++)crc=(crc>>1)^(0xedb88320u&(0u-(crc&1u)));
    }
    return crc;
}
uint32_t ecg250_crc32(const void *p,uint32_t n){return crc_step(0xffffffffu,p,n)^0xffffffffu;}
static uint32_t get32(const uint8_t *p){uint32_t v;memcpy(&v,p,4);return v;}
static void put32(uint8_t *p,uint32_t v){memcpy(p,&v,4);}
static void state(ecg250_protocol *p,uint8_t s){p->state=s;if(p->stage)*p->stage=s;}
static void reply(ecg250_protocol *p,uint8_t kind,uint16_t seq,const void *data,uint32_t n) {
    uint8_t h[16]={'E','2','B','P',1,0,0,0};
    h[5]=kind;memcpy(h+6,&seq,2);put32(h+8,n);
    uint32_t crc=crc_step(0xffffffffu,h,12);crc=crc_step(crc,data,n)^0xffffffffu;put32(h+12,crc);
    p->send(h,16,p->user);if(n)p->send(data,n,p->user);
}
static void ack(ecg250_protocol *p,uint8_t cmd,uint16_t seq) {
    uint8_t b[9];b[0]=cmd;put32(b+1,p->received);put32(b+5,p->state);reply(p,ECG250_ACK,seq,b,9);
}
/* UI work happens before the reply/ACK. The host waits for this reply and
 * cannot start the next block while LTDC is drawing. Never render per byte. */
void ecg250_report_progress(ecg250_protocol *p,uint8_t phase,uint32_t done,uint32_t total) {
    if(p->progress)p->progress(phase,done,total,p->user);
    if(phase==ECG250_GENERATING || phase==ECG250_INFERENCING) {
        uint8_t b[9];b[0]=phase;put32(b+1,done);put32(b+5,total);
        reply(p,ECG250_STATUS,p->last_seq,b,9);
    }
}
static void error(ecg250_protocol *p,uint16_t seq,const char *message) {
    uint8_t failed_state=p->state;
    state(p,ECG250_IDLE);p->q_valid=0;p->raw_valid=0;
    /* A preview/read command error is a transport error, not a failed NPU
       classification.  Preserve the continuous-generation LCD in that case. */
    if(failed_state==ECG250_RECEIVING || failed_state==ECG250_CHECKING ||
       failed_state==ECG250_INFERENCING)
        ecg250_report_progress(p,ECG250_FAILED,0,1);
    reply(p,ECG250_ERROR,seq,message,(uint32_t)strlen(message));
}
static void execute(ecg250_protocol *p) {
    uint8_t *f=p->frame,*d=f+16,cmd=f[5];uint16_t seq;memcpy(&seq,f+6,2);
    uint32_t n=get32(f+8),crc=crc_step(0xffffffffu,f,12);crc=crc_step(crc,d,n)^0xffffffffu;
    if(get32(f+12)!=crc){error(p,seq,"frame_crc");return;}
    p->last_seq=seq;
    if(cmd==ECG250_HELLO) {
        if(n){error(p,seq,"hello_payload");return;}
        state(p,ECG250_IDLE);p->q_valid=0;p->raw_valid=0;
        reply(p,ECG250_IDENTITY,seq,p->identity,(uint32_t)strlen(p->identity));return;
    }
    if(cmd==ECG250_ABORT) {p->received=0;p->q_valid=0;p->raw_valid=0;state(p,ECG250_IDLE);ecg250_report_progress(p,ECG250_IDLE,0,1);ack(p,cmd,seq);return;}
    if(cmd==ECG250_DISPLAY) {
        if(n!=4 || get32(d)>=12 || !p->display){error(p,seq,"display_lead");return;}
        p->display(get32(d),p->user);ack(p,cmd,seq);return;
    }
    if(cmd==ECG250_STREAM_START) {
        if(n!=20 || !p->stream_start || get32(d+4)>4 || get32(d+8)<30 || get32(d+8)>220 || get32(d+12)>1000){error(p,seq,"stream_parameters");return;}
        p->sample_id=get32(d);p->received=0;p->q_valid=0;p->raw_valid=0;
        if(!p->stream_start(get32(d+4),get32(d+8),get32(d+12),get32(d+16),p->user)){error(p,seq,"stream_start_failed");return;}
        state(p,ECG250_IDLE);ack(p,cmd,seq);return;
    }
    if(cmd==ECG250_STREAM_STOP) {
        if(n || !p->stream_stop){error(p,seq,"stream_stop");return;}
        p->stream_stop(p->user);state(p,ECG250_IDLE);ack(p,cmd,seq);return;
    }
    if(cmd==ECG250_STREAM_READ) {
        uint8_t *b=p->reply_scratch;uint32_t first=0,count=0;
        if(n!=4 || get32(d)>=12 || !p->stream_read){error(p,seq,"stream_read");return;}
        if(!p->stream_read(get32(d),b+8,&first,&count,p->user) || !count || count>500){error(p,seq,"stream_not_ready");return;}
        put32(b,first);put32(b+4,count);reply(p,ECG250_STREAM_DATA,seq,b,8u+count*2u);return;
    }
    if(cmd==ECG250_STREAM_SNAPSHOT) {
        if(n || !p->stream_snapshot || !p->stream_snapshot(p->input,p->user)){error(p,seq,"stream_window_not_ready");return;}
        p->received=ECG250_INPUT_BYTES;p->expected_q_crc=0;
        p->expected_input_crc=ecg250_crc32(p->input,ECG250_INPUT_BYTES);p->raw_valid=1;p->q_valid=0;
        state(p,ECG250_GENERATED_READY);
        uint8_t b[12];put32(b,p->sample_id);put32(b+4,p->expected_input_crc);put32(b+8,ECG250_INPUT_BYTES);
        reply(p,ECG250_GENERATED,seq,b,12);return;
    }
    if(cmd==ECG250_GENERATE) {
        if(n!=20 || !p->generate || get32(d+4)>4 || get32(d+8)<30 || get32(d+8)>220 || get32(d+12)>1000){error(p,seq,"generator_parameters");return;}
        p->sample_id=get32(d);p->received=0;p->q_valid=0;p->raw_valid=0;
        state(p,ECG250_GENERATING);ack(p,cmd,seq);
        if(!p->generate(p->input,get32(d+4),get32(d+8),get32(d+12),get32(d+16),p->user)){error(p,seq,"generator_failed");return;}
        p->received=ECG250_INPUT_BYTES;p->expected_q_crc=0;
        p->expected_input_crc=ecg250_crc32(p->input,ECG250_INPUT_BYTES);p->raw_valid=1;
        state(p,ECG250_GENERATED_READY);
        ecg250_report_progress(p,ECG250_GENERATING,5000,5000);
        uint8_t b[12];put32(b,p->sample_id);put32(b+4,p->expected_input_crc);put32(b+8,ECG250_INPUT_BYTES);
        reply(p,ECG250_GENERATED,seq,b,12);return;
    }
    if(cmd==ECG250_READ_RAW) {
        if(n!=8 || !p->raw_valid){error(p,seq,"raw_not_ready");return;}
        uint32_t off=get32(d),count=get32(d+4);uint8_t *b=p->reply_scratch;
        if(!count || count>ECG250_BLOCK || off>ECG250_INPUT_BYTES || count>ECG250_INPUT_BYTES-off){error(p,seq,"raw_range");return;}
        put32(b,off);memcpy(b+4,(uint8_t*)p->input+off,count);
        ecg250_report_progress(p,ECG250_READING,off+count,ECG250_INPUT_BYTES);
        reply(p,ECG250_RAW_DATA,seq,b,count+4);return;
    }
    if(cmd==ECG250_BEGIN) {
        if(n!=16 || get32(d+4)!=ECG250_INPUT_BYTES){error(p,seq,"sample_bytes");return;}
        p->sample_id=get32(d);p->expected_input_crc=get32(d+8);p->expected_q_crc=get32(d+12);
        p->received=0;p->q_valid=0;p->raw_valid=0;state(p,ECG250_RECEIVING);
        ecg250_report_progress(p,ECG250_RECEIVING,0,ECG250_INPUT_BYTES);ack(p,cmd,seq);return;
    }
    if(cmd==ECG250_READ_Q) {
        if(n!=8 || !p->q_valid){error(p,seq,"quantized_not_ready");return;}
        uint32_t off=get32(d),count=get32(d+4);uint8_t *b=p->reply_scratch;
        if(!count || count>ECG250_BLOCK || off>ECG250_Q_BYTES || count>ECG250_Q_BYTES-off){error(p,seq,"quantized_range");return;}
        put32(b,off);memcpy(b+4,p->quantized+off,count);
        ecg250_report_progress(p,ECG250_READING,off+count,ECG250_Q_BYTES);
        reply(p,ECG250_Q_DATA,seq,b,count+4);return;
    }
    if(p->state!=ECG250_RECEIVING && p->state!=ECG250_GENERATED_READY){error(p,seq,"no_transfer");return;}
    if(cmd==ECG250_DATA) {
        if(p->state!=ECG250_RECEIVING){error(p,seq,"generated_record_read_only");return;}
        if(n<=4 || get32(d)!=p->received || n-4>ECG250_INPUT_BYTES-p->received){error(p,seq,"offset_or_length");return;}
        memcpy((uint8_t*)p->input+p->received,d+4,n-4);p->received+=n-4;
        ecg250_report_progress(p,ECG250_RECEIVING,p->received,ECG250_INPUT_BYTES);ack(p,cmd,seq);return;
    }
    if(cmd!=ECG250_RUN && cmd!=ECG250_INPUT_CHECK){error(p,seq,"command");return;}
    if(n || p->received!=ECG250_INPUT_BYTES){error(p,seq,"incomplete");return;}
    uint32_t raw_crc=ecg250_crc32(p->input,ECG250_INPUT_BYTES);
    if(raw_crc!=p->expected_input_crc){error(p,seq,"record_crc");return;}
    p->raw_valid=1;
    ecg250_report_progress(p,ECG250_CHECKING,0,1);
    state(p,ECG250_CHECKING);ack(p,cmd,seq);
    /* Full raw record is retained until readback/inference completes.
     * Frozen C preprocessing runs in the main-loop context, never in an ISR. */
    uint8_t stage_byte=ECG250_CHECKING;reply(p,ECG250_STATUS,seq,&stage_byte,1);
    uint32_t start=p->tick(p->user);
    if(!ecg_preprocess_to_int8(p->input,p->quantized)){error(p,seq,"preprocessing_failed");return;}
    uint32_t prep_ms=p->tick(p->user)-start;
    uint32_t q_crc=ecg250_crc32(p->quantized,ECG250_Q_BYTES);
    p->q_valid=1;
    if(cmd==ECG250_INPUT_CHECK) {
        uint8_t b[16];put32(b,p->sample_id);put32(b+4,prep_ms);put32(b+8,q_crc);put32(b+12,raw_crc);
        state(p,ECG250_COMPLETE);ecg250_report_progress(p,ECG250_PREPARED,1,1);reply(p,ECG250_PREP_RESULT,seq,b,16);return;
    }
    if(p->expected_q_crc && p->expected_q_crc!=q_crc){error(p,seq,"preprocessed_crc_mismatch");return;}
    state(p,ECG250_INFERENCING);stage_byte=ECG250_INFERENCING;reply(p,ECG250_STATUS,seq,&stage_byte,1);
    float logits[5],probabilities[5];uint32_t elapsed=0,mask=0;
    int inference_status=p->infer(p->quantized,logits,&elapsed,p->user);
    if(inference_status){char m[64];snprintf(m,sizeof(m),"npu_inference_%ld",(long)inference_status);error(p,seq,m);return;}
    for(unsigned i=0;i<5;i++) {
        if(!isfinite(logits[i])){error(p,seq,"nonfinite_output");return;}
        if(logits[i]<0.0f || logits[i]>1.0f){error(p,seq,"probability_range");return;}
        probabilities[i]=logits[i];
    }
    /* Five mutually exclusive outputs; ties select the first class. */
    unsigned best=0;
    for(unsigned i=1;i<5;i++)if(probabilities[i]>probabilities[best])best=i;
    mask=1u<<best;
    uint8_t b[44];put32(b,p->sample_id);put32(b+4,prep_ms);put32(b+8,elapsed);put32(b+12,q_crc);
    memcpy(b+16,probabilities,20);put32(b+36,mask);put32(b+40,raw_crc);
    state(p,ECG250_COMPLETE);ecg250_report_progress(p,ECG250_COMPLETE,1,1);reply(p,ECG250_RESULT,seq,b,44);
}
void ecg250_feed(ecg250_protocol *p,const uint8_t *data,uint32_t n) {
    static const uint8_t magic[4]={'E','2','B','P'};
    for(uint32_t i=0;i<n;i++) {
        uint8_t b=data[i];
        if(p->used<4) {
            if(b==magic[p->used])p->frame[p->used++]=b;
            else {p->used=(b==magic[0]);p->frame[0]=b;}
            continue;
        }
        p->frame[p->used++]=b;
        if(p->used==16) {
            uint32_t size=get32(p->frame+8);
            if(p->frame[4]!=1 || size>ECG250_MAX_PAYLOAD){p->used=0;p->needed=0;error(p,0,"header");continue;}
            p->needed=16+size;
        }
        if(p->needed && p->used==p->needed){execute(p);p->used=0;p->needed=0;}
    }
}
void ecg250_timeout(ecg250_protocol *p) {
    if(p->used || p->state==ECG250_RECEIVING){p->used=0;p->needed=0;error(p,p->last_seq,"receive_timeout");}
}
