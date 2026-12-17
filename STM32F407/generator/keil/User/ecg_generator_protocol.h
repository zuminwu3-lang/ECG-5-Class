#ifndef ECG_GENERATOR_PROTOCOL_H
#define ECG_GENERATOR_PROTOCOL_H

#include "ecg_generator.h"
#include <stddef.h>
#include <stdint.h>

#define ECG_STREAM_FRAME_SIZE 39u

typedef void (*ecg_generator_send_line_fn)(const char *line, void *context);
typedef void (*ecg_generator_send_bytes_fn)(const uint8_t *data, size_t length, void *context);
typedef int (*ecg_generator_validate_fn)(ecg_generator *generator, uint32_t sequence,
                                         uint8_t target_mask, void *context);

typedef struct {
    ecg_generator generator;
    ecg_generator_send_line_fn send_line;
    ecg_generator_send_bytes_fn send_bytes;
    ecg_generator_validate_fn validate;
    void *context;
    uint32_t sequence, total_samples, sent_samples, next_sample_ms;
    uint8_t active, label_mask;
} ecg_generator_protocol;

void ecg_generator_protocol_init(ecg_generator_protocol *protocol,
                                 ecg_generator_send_line_fn send_line,
                                 ecg_generator_send_bytes_fn send_bytes,
                                 ecg_generator_validate_fn validate,
                                 void *context);
/* Handles $G, $S and $V, returning one. Unknown commands are left for the AI parser. */
int ecg_generator_protocol_line(ecg_generator_protocol *protocol, char *line, uint32_t now_ms);
void ecg_generator_protocol_poll(ecg_generator_protocol *protocol, uint32_t now_ms);

#endif
