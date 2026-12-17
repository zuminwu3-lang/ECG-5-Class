#include "ai_ito_decoder.h"

#include <math.h>
#include <stddef.h>

/* Exact float32 layout exported by AI_Generator/export_firmware_weights.py. */
static const float *const w1 = (const float *)(AI_ITO_DECODER_ADDRESS + 0u);
static const float *const b1 = (const float *)(AI_ITO_DECODER_ADDRESS + 1664u);
static const float *const w2 = (const float *)(AI_ITO_DECODER_ADDRESS + 1792u);
static const float *const b2 = (const float *)(AI_ITO_DECODER_ADDRESS + 9984u);
static const float *const w3 = (const float *)(AI_ITO_DECODER_ADDRESS + 10240u);
static const float *const b3 = (const float *)(AI_ITO_DECODER_ADDRESS + 108544u);

static uint32_t next_u32(uint32_t *state) {
    uint32_t x = *state;
    x ^= x << 13; x ^= x >> 17; x ^= x << 5;
    *state = x;
    return x;
}

static float uniform01(uint32_t *state) {
    return (float)((next_u32(state) >> 8) & 0xFFFFFFu) * (1.0f / 16777216.0f);
}

static float bounded_latent(uint32_t *state) {
    float value = -6.0f;
    unsigned i;
    for (i = 0; i < 12u; ++i) value += uniform01(state);
    value *= 0.65f;
    if (value > 1.5f) value = 1.5f;
    if (value < -1.5f) value = -1.5f;
    return value;
}

int ai_ito_decoder_run(unsigned category, uint32_t seed, float output[AI_ITO_DECODER_OUTPUTS]) {
    float input[13] = {0.0f};
    float hidden1[32], hidden2[64];
    uint32_t state = seed ? seed : 0x6D2B79F5u;
    unsigned i, j;
    if (!output || category >= 5u) return 0;
    input[category] = 1.0f;
    for (i = 0; i < 8u; ++i) input[5u + i] = bounded_latent(&state);
    for (i = 0; i < 32u; ++i) {
        float sum = b1[i];
        for (j = 0; j < 13u; ++j) sum += w1[i * 13u + j] * input[j];
        hidden1[i] = sum > 0.0f ? sum : 0.0f;
    }
    for (i = 0; i < 64u; ++i) {
        float sum = b2[i];
        for (j = 0; j < 32u; ++j) sum += w2[i * 32u + j] * hidden1[j];
        hidden2[i] = sum > 0.0f ? sum : 0.0f;
    }
    for (i = 0; i < AI_ITO_DECODER_OUTPUTS; ++i) {
        float sum = b3[i];
        for (j = 0; j < 64u; ++j) sum += w3[i * 64u + j] * hidden2[j];
        output[i] = sum;
    }
    return 1;
}
