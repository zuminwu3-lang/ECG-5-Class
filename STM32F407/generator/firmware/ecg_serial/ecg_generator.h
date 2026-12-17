#ifndef ECG_GENERATOR_H
#define ECG_GENERATOR_H

#include <stdint.h>

#define ECG_GENERATOR_LEADS 12u
#define ECG_GENERATOR_RATE_HZ 100u

typedef struct {
    float x, y, z, baseline, gain, previous;
    float omega, noise;
    float amplitude[6], width[6], phase[6], chest[6];
    uint32_t rng_state;
    uint32_t sample_index;
    uint8_t label_mask;
} ecg_generator;

/* Returns zero when the requested controls violate the firmware contract. */
int ecg_generator_init(ecg_generator *generator, uint8_t label_mask,
                       unsigned heart_rate_bpm, unsigned noise_permille,
                       uint32_t seed);
/* Output is signed microvolts in the canonical PTB-XL lead order. */
void ecg_generator_step(ecg_generator *generator, int16_t leads[ECG_GENERATOR_LEADS]);
/* Apply 8 bounded modifiers once, immediately after init. */
int ecg_generator_apply_profile(ecg_generator *generator, const float values[8]);

#endif
