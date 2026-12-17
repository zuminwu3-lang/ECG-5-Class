#ifndef ECG250_PROTOCOL_H
#define ECG250_PROTOCOL_H
#include <stdint.h>
#define ECG250_INPUT_BYTES 240000u
#define ECG250_Q_BYTES 30000u
#define ECG250_BLOCK 1024u
#define ECG250_MAX_PAYLOAD 1028u
enum { ECG250_HELLO=1, ECG250_BEGIN=2, ECG250_DATA=3, ECG250_RUN=4,
       ECG250_ABORT=5, ECG250_INPUT_CHECK=6, ECG250_READ_Q=7,
       ECG250_GENERATE=8, ECG250_READ_RAW=9, ECG250_DISPLAY=10,
       ECG250_STREAM_START=11, ECG250_STREAM_STOP=12,
       ECG250_STREAM_READ=13, ECG250_STREAM_SNAPSHOT=14 };
enum { ECG250_ACK=0x80, ECG250_IDENTITY=0x81, ECG250_RESULT=0x84,
       ECG250_PREP_RESULT=0x85, ECG250_Q_DATA=0x86, ECG250_STATUS=0x87,
       ECG250_GENERATED=0x88, ECG250_RAW_DATA=0x89,
       ECG250_STREAM_DATA=0x8a, ECG250_ERROR=0xff };
enum { ECG250_IDLE, ECG250_RECEIVING, ECG250_CHECKING, ECG250_INFERENCING,
       ECG250_COMPLETE, ECG250_GENERATING, ECG250_READING, ECG250_FAILED,
       ECG250_PREPARED, ECG250_GENERATED_READY };
typedef void (*ecg250_send_fn)(const uint8_t *,uint32_t,void *);
typedef uint32_t (*ecg250_tick_fn)(void *);
typedef int (*ecg250_infer_fn)(const int8_t *,float[5],uint32_t *,void *);
typedef int (*ecg250_generate_fn)(float *,uint32_t,uint32_t,uint32_t,uint32_t,void *);
typedef int (*ecg250_stream_start_fn)(uint32_t,uint32_t,uint32_t,uint32_t,void *);
typedef void (*ecg250_stream_stop_fn)(void *);
typedef int (*ecg250_stream_read_fn)(uint32_t,uint8_t *,uint32_t *,uint32_t *,void *);
typedef int (*ecg250_stream_snapshot_fn)(float *,void *);
typedef void (*ecg250_progress_fn)(uint8_t,uint32_t,uint32_t,void *);
typedef void (*ecg250_display_fn)(uint32_t,void *);
typedef struct {
    float *input;
    int8_t *quantized;
    const char *identity;
    const float *thresholds;
    ecg250_send_fn send;
    ecg250_tick_fn tick;
    ecg250_infer_fn infer;
    ecg250_generate_fn generate;
    ecg250_stream_start_fn stream_start;
    ecg250_stream_stop_fn stream_stop;
    ecg250_stream_read_fn stream_read;
    ecg250_stream_snapshot_fn stream_snapshot;
    ecg250_progress_fn progress;
    ecg250_display_fn display;
    void *user;
    volatile uint32_t *stage;
    uint32_t sample_id,received,expected_input_crc,expected_q_crc;
    uint16_t last_seq;
    uint8_t state,q_valid,raw_valid;
    uint32_t used,needed;
    uint8_t frame[16+ECG250_MAX_PAYLOAD];
    uint8_t reply_scratch[4+ECG250_BLOCK];
} ecg250_protocol;
uint32_t ecg250_crc32(const void *,uint32_t);
void ecg250_feed(ecg250_protocol *,const uint8_t *,uint32_t);
void ecg250_timeout(ecg250_protocol *);
void ecg250_report_progress(ecg250_protocol *,uint8_t,uint32_t,uint32_t);
#endif
