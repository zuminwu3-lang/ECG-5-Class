#include "ecg_generator.h"
#include "ecg_generator_presets.h"

#include <math.h>
#include <string.h>

#define ECG_PI 3.14159265358979323846f
#define ECG_DT 0.002f
#define ECG_SQRT_DT 0.04472135955f

static uint32_t next_u32(ecg_generator *g) {
    uint32_t x = g->rng_state;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    g->rng_state = x;
    return x;
}

static float uniform01(ecg_generator *g) {
    return (float)((next_u32(g) >> 8) & 0xFFFFFFu) * (1.0f / 16777216.0f);
}

/* Irwin-Hall approximation: deterministic, small and adequate for process noise. */
static float normal01(ecg_generator *g) {
    float value = -6.0f;
    unsigned i;
    for (i = 0; i < 12u; ++i) value += uniform01(g);
    return value;
}

static float wrap_angle(float angle) {
    while (angle > ECG_PI) angle -= 2.0f * ECG_PI;
    while (angle < -ECG_PI) angle += 2.0f * ECG_PI;
    return angle;
}

static int16_t microvolts(float millivolts) {
    float value = millivolts * 1000.0f;
    if (value > 5000.0f) value = 5000.0f;
    if (value < -5000.0f) value = -5000.0f;
    return (int16_t)(value >= 0.0f ? value + 0.5f : value - 0.5f);
}

int ecg_generator_init(ecg_generator *g, uint8_t mask, unsigned bpm,
                       unsigned noise_permille, uint32_t seed) {
    /* Exactly one preset is allowed; no disease-mask superposition. */
    if (!g || mask == 0u || mask > 16u || (mask & (mask - 1u)) != 0u
            || bpm < 30u || bpm > 220u || noise_permille > 1000u) return 0;
    unsigned category=0;
    while((1u<<category)!=mask)++category;
    const float *v=ecg_preset_parameters[category];
    memset(g, 0, sizeof(*g));
    memcpy(g->amplitude,v,6*sizeof(float));
    memcpy(g->width,v+6,6*sizeof(float));
    memcpy(g->phase,v+12,6*sizeof(float));
    memcpy(g->chest,v+18,6*sizeof(float));
    g->x = -1.0f; g->gain = 1.0f;
    g->omega = 2.0f * ECG_PI * (float)bpm / 60.0f;
    g->noise = (float)noise_permille * 0.001f;
    g->rng_state = seed ? seed : 0x6D2B79F5u;
    g->label_mask = mask;
    return 1;
}

int ecg_generator_apply_profile(ecg_generator *g, const float v[8]) {
    static const float lower[8] = {0.85f,0.70f,0.50f,-0.40f,0.80f,0.85f,-0.10f,0.80f};
    static const float upper[8] = {1.15f,1.30f,1.50f,0.40f,1.20f,1.15f,0.10f,1.20f};
    unsigned i;
    if (!g || !v) return 0;
    for (i=0u; i<8u; ++i)
        if (!isfinite(v[i]) || v[i]<lower[i] || v[i]>upper[i]) return 0;
    g->amplitude[0] *= v[0];
    for (i=1u; i<4u; ++i) {
        g->amplitude[i] *= v[1];
        g->width[i] *= v[4];
    }
    g->amplitude[4] *= v[2]; g->amplitude[5] += v[3];
    g->width[4] *= v[5]; g->phase[4] += v[6];
    for (i=0u; i<6u; ++i) g->chest[i] *= v[7];
    return 1;
}

int ecg_generator_set_ai_template(ecg_generator *g, const float template_12x32[12u * 32u],
                                  float mix) {
    if (!g || !template_12x32 || !isfinite(mix) || mix < 0.0f || mix > 1.0f) return 0;
    g->ai_template = template_12x32;
    g->ai_mix = mix;
    return 1;
}

void ecg_generator_step(ecg_generator *g, int16_t leads[ECG_GENERATOR_LEADS]) {
    float n_phase = normal01(g), n_z = normal01(g);
    float n_base = normal01(g), n_gain = normal01(g);
    float old_x = g->x, old_y = g->y;
    float radius = sqrtf(old_x * old_x + old_y * old_y);
    float alpha = 1.0f - (radius > 1.0e-6f ? radius : 1.0e-6f);
    float phase_sigma = 0.018f * g->noise;
    float theta, dz, base, slope, lead_i, lead_ii;
    unsigned i;
    g->x += (alpha * old_x - g->omega * old_y) * ECG_DT
        - old_y * phase_sigma * ECG_SQRT_DT * n_phase;
    g->y += (alpha * old_y + g->omega * old_x) * ECG_DT
        + old_x * phase_sigma * ECG_SQRT_DT * n_phase;
    theta = atan2f(g->y, g->x);
    dz = -g->z;
    for (i = 0; i < 6u; ++i) {
        float delta = wrap_angle(theta - g->phase[i]);
        float ratio = delta / g->width[i];
        dz -= g->amplitude[i] * delta * expf(-0.5f * ratio * ratio);
    }
    /*
     * The baseline is part of the generator contract, not a later filter.
     * Keep B(t)=0 and disable both its diffusion and respiratory forcing so
     * every emitted sample is generated around the locked isoelectric line.
     * Consume n_base to retain the established random stream for other terms.
     */
    (void)n_base;
    g->baseline = 0.0f;
    g->gain += 0.5f * (1.0f - g->gain) * ECG_DT
        + 0.012f * g->noise * ECG_SQRT_DT * n_gain;
    g->z += dz * ECG_DT
        + 0.012f * g->noise * ECG_SQRT_DT * n_z;
    base = g->z * g->gain * 20.0f;
    slope = (g->z - g->previous) * (float)ECG_GENERATOR_RATE_HZ;
    g->previous = g->z;
    if (g->label_mask == 4u) {
        lead_i = 0.951896f * base + 0.083468f * slope;
        lead_ii = 1.145388f * base - 0.045460f * slope;
    } else {
        lead_i = 0.78f * base + 0.06f * slope;
        lead_ii = 1.00f * base - 0.04f * slope;
    }
    leads[0] = microvolts(lead_i);
    leads[1] = microvolts(lead_ii);
    leads[2] = microvolts(lead_ii - lead_i);
    leads[3] = microvolts(-0.5f * (lead_i + lead_ii));
    leads[4] = microvolts(lead_i - 0.5f * lead_ii);
    leads[5] = microvolts(lead_ii - 0.5f * lead_i);
    if (g->label_mask == 4u) {
        static const float calibrated_slope[6] = {
            0.020000f, 0.001866f, 0.028150f, 0.007564f, 0.009364f, 0.064827f
        };
        for (i = 0; i < 6u; ++i)
            leads[6u + i] = microvolts(g->chest[i] * base + calibrated_slope[i] * slope);
    } else {
        for (i = 0; i < 6u; ++i)
            leads[6u + i] = microvolts(g->chest[i] * base + ((float)i - 2.5f) * 0.025f * slope);
    }
    if (g->ai_template && g->ai_mix > 0.0f) {
        /*
         * Ito phase supplies the continuously evolving clock; the learned
         * decoder supplies 12-lead morphology.  Linear circular interpolation
         * preserves continuity and the decoder output is emitted directly,
         * without a post-generation baseline filter.
         */
        float cycle = (theta + ECG_PI) * (1.0f / (2.0f * ECG_PI));
        float position = cycle * 32.0f;
        unsigned left = (unsigned)position;
        float fraction;
        if (left >= 32u) left = 0u;
        fraction = position - floorf(position);
        for (i = 0; i < ECG_GENERATOR_LEADS; ++i) {
            unsigned right = (left + 1u) & 31u;
            float learned = (g->ai_template[i * 32u + left] * (1.0f - fraction)
                             + g->ai_template[i * 32u + right] * fraction) * 3.0f * g->gain;
            float legacy = (float)leads[i] * 0.001f;
            leads[i] = microvolts((1.0f - g->ai_mix) * legacy + g->ai_mix * learned);
        }
    }
    ++g->sample_index;
}
