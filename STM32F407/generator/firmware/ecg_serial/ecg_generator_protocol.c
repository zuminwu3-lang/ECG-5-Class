#include "ecg_generator_protocol.h"

#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint16_t crc16_ccitt(const uint8_t *data, size_t length) {
    uint16_t crc = 0xFFFFu;
    size_t i; unsigned bit;
    for (i = 0; i < length; ++i) {
        crc ^= (uint16_t)data[i] << 8;
        for (bit = 0; bit < 8u; ++bit)
            crc = (uint16_t)((crc << 1) ^ ((crc & 0x8000u) ? 0x1021u : 0u));
    }
    return crc;
}

static void put_u32(uint8_t *out, uint32_t value) {
    out[0] = (uint8_t)value; out[1] = (uint8_t)(value >> 8);
    out[2] = (uint8_t)(value >> 16); out[3] = (uint8_t)(value >> 24);
}

static char *next_token(char **cursor) {
    char *begin = *cursor, *end;
    if (!begin) return NULL;
    end = strchr(begin, ',');
    if (end) { *end = 0; *cursor = end + 1; } else *cursor = NULL;
    return begin;
}

static int parse_u32(char **cursor, uint32_t *value) {
    char *part = next_token(cursor), *end;
    unsigned long parsed;
    if (!part || !*part || *part == '-' || *part == '+') return 0;
    errno = 0; parsed = strtoul(part, &end, 10);
    if (*end || errno || parsed > 0xFFFFFFFFul) return 0;
    *value = (uint32_t)parsed; return 1;
}

static int parse_mask(char **cursor, uint32_t *value) {
    char *part = next_token(cursor), *end, *name, *separator;
    unsigned long parsed;
    uint32_t mask = 0u;
    if (!part || !*part) return 0;
    /* Reject combinations, including duplicate names such as MI+MI. */
    if (strchr(part, '+') || *part == '-') return 0;
    errno = 0; parsed = strtoul(part, &end, 10);
    if (!*end && !errno && parsed <= 0xFFFFFFFFul) {
        *value = (uint32_t)parsed;
        return 1;
    }
    name = part;
    while (name && *name) {
        separator = strchr(name, '+');
        if (separator) *separator = 0;
        if (!strcmp(name, "NORM")) mask |= 1u;
        else if (!strcmp(name, "MI")) mask |= 2u;
        else if (!strcmp(name, "STTC")) mask |= 4u;
        else if (!strcmp(name, "CD")) mask |= 8u;
        else if (!strcmp(name, "HYP")) mask |= 16u;
        else return 0;
        name = separator ? separator + 1 : NULL;
    }
    *value = mask;
    return mask != 0u;
}

static int parse_profile(char **cursor, float values[8]) {
    unsigned i;
    for (i=0u; i<8u; ++i) {
        char *part=next_token(cursor), *end;
        if (!part || !*part) return 0;
        errno=0; values[i]=strtof(part, &end);
        if (*end || errno || !isfinite(values[i])) return 0;
    }
    return *cursor == NULL;
}

static void error_reply(ecg_generator_protocol *p, uint32_t sequence, const char *code) {
    char reply[128];
    snprintf(reply, sizeof(reply), "{\"type\":\"error\",\"seq\":%lu,\"code\":\"%s\"}\r\n",
             (unsigned long)sequence, code);
    p->send_line(reply, p->context);
}

void ecg_generator_protocol_init(ecg_generator_protocol *p,
                                 ecg_generator_send_line_fn send_line,
                                 ecg_generator_send_bytes_fn send_bytes,
                                 ecg_generator_validate_fn validate,
                                 void *context) {
    memset(p, 0, sizeof(*p));
    p->send_line = send_line; p->send_bytes = send_bytes;
    p->validate = validate; p->context = context;
}

int ecg_generator_protocol_line(ecg_generator_protocol *p, char *line, uint32_t now_ms) {
    char reply[384], *cursor = line, *command = next_token(&cursor);
    uint32_t sequence = 0, mask, bpm, duration, seed, noise = 120;
    float profile[8] = {1.f,1.f,1.f,0.f,1.f,1.f,0.f,1.f};
    int custom_profile = 0;
    if (!command || (strcmp(command, "$G") && strcmp(command, "$S")
            && strcmp(command, "$V"))) return 0;
    if (!parse_u32(&cursor, &sequence)) { error_reply(p, sequence, "format"); return 1; }
    if (!strcmp(command, "$S")) {
        if (cursor) { error_reply(p, sequence, "format"); return 1; }
        p->active = 0;
        snprintf(reply, sizeof(reply), "{\"type\":\"stopped\",\"seq\":%lu,\"samples\":%lu}\r\n",
                 (unsigned long)sequence, (unsigned long)p->sent_samples);
        p->send_line(reply, p->context); return 1;
    }
    if (!parse_mask(&cursor, &mask) || !parse_u32(&cursor, &bpm)) {
        error_reply(p, sequence, "format"); return 1;
    }
    /* Validate before the uint8_t cast, also for the $V self-test command. */
    if (mask != 1u && mask != 2u && mask != 4u && mask != 8u && mask != 16u) {
        error_reply(p, sequence, "single_class_required"); return 1;
    }
    if (!strcmp(command, "$V")) {
        if (!parse_u32(&cursor, &seed)) { error_reply(p, sequence, "format"); return 1; }
        if (cursor && (!parse_u32(&cursor, &noise) || cursor)) {
            error_reply(p, sequence, "format"); return 1;
        }
        if (!p->validate) { error_reply(p, sequence, "ai_not_ready"); return 1; }
        if (!ecg_generator_init(&p->generator, (uint8_t)mask, (unsigned)bpm,
                                (unsigned)noise, seed)) {
            error_reply(p, sequence, "generator_parameters"); return 1;
        }
        p->active = 0;
        snprintf(reply, sizeof(reply),
                 "{\"type\":\"selftest_started\",\"seq\":%lu,\"samples\":1000}\r\n",
                 (unsigned long)sequence);
        p->send_line(reply, p->context);
        if (!p->validate(&p->generator, sequence, (uint8_t)mask, p->context))
            error_reply(p, sequence, "selftest");
        return 1;
    }
    if (!parse_u32(&cursor, &duration) || !parse_u32(&cursor, &seed)) {
        error_reply(p, sequence, "format"); return 1;
    }
    if (cursor && !parse_u32(&cursor, &noise)) {
        error_reply(p, sequence, "format"); return 1;
    }
    if (cursor) {
        if (!parse_profile(&cursor, profile)) {
            error_reply(p, sequence, "profile_format"); return 1;
        }
        custom_profile = 1;
    }
    if (duration < 1u || duration > 60u) { error_reply(p, sequence, "duration"); return 1; }
    if (mask < 1u || mask > 31u) { error_reply(p, sequence, "generator_parameters"); return 1; }
    if (!ecg_generator_init(&p->generator, (uint8_t)mask, (unsigned)bpm,
                            (unsigned)noise, seed)) {
        error_reply(p, sequence, "generator_parameters"); return 1;
    }
    p->sequence = sequence; p->label_mask = (uint8_t)mask;
    if (custom_profile && !ecg_generator_apply_profile(&p->generator, profile)) {
        error_reply(p, sequence, "profile_bounds"); return 1;
    }
    p->total_samples = duration * ECG_GENERATOR_RATE_HZ;
    p->sent_samples = 0; p->next_sample_ms = now_ms; p->active = 1;
    snprintf(reply, sizeof(reply),
             "{\"type\":\"generation_started\",\"seq\":%lu,\"samples\":%lu,"
             "\"rate_hz\":100,\"frame_bytes\":39,\"units\":\"uV\","
             "\"profile_values\":[%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g,%.9g]}\r\n",
             (unsigned long)sequence, (unsigned long)p->total_samples,
             profile[0],profile[1],profile[2],profile[3],profile[4],profile[5],profile[6],profile[7]);
    p->send_line(reply, p->context); return 1;
}

void ecg_generator_protocol_poll(ecg_generator_protocol *p, uint32_t now_ms) {
    unsigned budget = 2u;
    while (p->active && budget-- && (int32_t)(now_ms - p->next_sample_ms) >= 0) {
        uint8_t frame[ECG_STREAM_FRAME_SIZE];
        int16_t leads[ECG_GENERATOR_LEADS];
        uint16_t crc; unsigned i;
        ecg_generator_step(&p->generator, leads);
        frame[0] = 0xAAu; frame[1] = 0x55u; frame[2] = 1u; frame[3] = 1u;
        put_u32(frame + 4, p->sequence); put_u32(frame + 8, p->sent_samples);
        frame[12] = p->label_mask;
        for (i = 0; i < ECG_GENERATOR_LEADS; ++i) {
            frame[13 + 2u * i] = (uint8_t)leads[i];
            frame[14 + 2u * i] = (uint8_t)((uint16_t)leads[i] >> 8);
        }
        crc = crc16_ccitt(frame, ECG_STREAM_FRAME_SIZE - 2u);
        frame[37] = (uint8_t)crc; frame[38] = (uint8_t)(crc >> 8);
        p->send_bytes(frame, sizeof(frame), p->context);
        ++p->sent_samples; p->next_sample_ms += 10u;
        if (p->sent_samples >= p->total_samples) {
            char reply[128]; p->active = 0;
            snprintf(reply, sizeof(reply),
                     "{\"type\":\"generation_done\",\"seq\":%lu,\"samples\":%lu}\r\n",
                     (unsigned long)p->sequence, (unsigned long)p->sent_samples);
            p->send_line(reply, p->context);
        }
    }
}
