#ifndef ECG100_PROTOCOL_H
#define ECG100_PROTOCOL_H
#include <stdint.h>
#define ECG100_INPUT_BYTES 48000u
#define ECG100_Q_BYTES 12000u
#define ECG100_BLOCK 1024u
#define ECG100_MAX_PAYLOAD 1028u
enum { ECG100_HELLO=1, ECG100_BEGIN=2, ECG100_DATA=3, ECG100_RUN=4,
       ECG100_ABORT=5, ECG100_INPUT_CHECK=6, ECG100_READ_Q=7 };
enum { ECG100_ACK=0x80, ECG100_IDENTITY=0x81, ECG100_RESULT=0x84,
       ECG100_PREP_RESULT=0x85, ECG100_Q_DATA=0x86, ECG100_STATUS=0x87,
       ECG100_ERROR=0xff };
enum { ECG100_IDLE, ECG100_RECEIVING, ECG100_CHECKING, ECG100_INFERENCING, ECG100_COMPLETE };
typedef void (*ecg100_send_fn)(const uint8_t *,uint32_t,void *);
typedef uint32_t (*ecg100_tick_fn)(void *);
typedef int (*ecg100_infer_fn)(const int8_t *,float[5],uint32_t *,void *);
typedef struct {
    float *input;
    int8_t *quantized;
    const char *identity;
    const float *thresholds;
    ecg100_send_fn send;
    ecg100_tick_fn tick;
    ecg100_infer_fn infer;
    void *user;
    volatile uint32_t *stage;
    uint32_t sample_id,received,expected_input_crc,expected_q_crc;
    uint16_t last_seq;
    uint8_t state,q_valid;
    uint32_t used,needed;
    uint8_t frame[16+ECG100_MAX_PAYLOAD];
    uint8_t reply_scratch[4+ECG100_BLOCK];
} ecg100_protocol;
uint32_t ecg100_crc32(const void *,uint32_t);
void ecg100_feed(ecg100_protocol *,const uint8_t *,uint32_t);
void ecg100_timeout(ecg100_protocol *);
#endif
