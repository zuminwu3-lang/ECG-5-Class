/* Native test bridge: executes the SAME C generator as the firmware. */
#include "ecg_generator.h"
#include <string.h>
__declspec(dllexport) int generate_host_raw(float *out, unsigned category, unsigned bpm,
                                           unsigned noise, unsigned seed, const float *v) {
    ecg_generator g; int16_t sample[12];
    if(category>4 || !ecg_generator_init(&g,(uint8_t)(1u<<category),bpm,noise,seed))return 0;
    if(v) {
        /* Full bounded parameter candidates are only supplied by the offline tuner. */
        memcpy(g.amplitude,v,6*sizeof(float));
        memcpy(g.width,v+6,6*sizeof(float));
        memcpy(g.phase,v+12,6*sizeof(float));
        memcpy(g.chest,v+18,6*sizeof(float));
    }
#ifndef LEGACY_GENERATOR
    for(unsigned i=0;i<1000;i++)ecg_generator_step(&g,sample);
#endif
    for(unsigned i=0;i<5000;i++) {
        ecg_generator_step(&g,sample);
        for(unsigned j=0;j<12;j++)out[j*5000+i]=(float)sample[j]*0.001f;
    }
    return 1;
}

__declspec(dllexport) int generate_host(float *out, unsigned category, unsigned bpm,
                                      unsigned noise, unsigned seed, const float *v) {
    return generate_host_raw(out,category,bpm,noise,seed,v);
}

#ifndef LEGACY_GENERATOR
__declspec(dllexport) int generate_host_ai(float *out, unsigned category, unsigned bpm,
                                           unsigned noise, unsigned seed,
                                           const float *template_12x32, float mix) {
    ecg_generator g; int16_t sample[12];
    if(category>4 || !template_12x32
       || !ecg_generator_init(&g,(uint8_t)(1u<<category),bpm,noise,seed)
       || !ecg_generator_set_ai_template(&g,template_12x32,mix))return 0;
    for(unsigned i=0;i<1000;i++)ecg_generator_step(&g,sample);
    for(unsigned i=0;i<5000;i++) {
        ecg_generator_step(&g,sample);
        for(unsigned j=0;j<12;j++)out[j*5000+i]=(float)sample[j]*0.001f;
    }
    return 1;
}

__declspec(dllexport) int generate_host_ai_window(float *out, unsigned category, unsigned bpm,
                                                  unsigned noise, unsigned seed,
                                                  const float *template_12x32, float mix,
                                                  unsigned skip_samples) {
    ecg_generator g; int16_t sample[12];
    if(category>4 || !template_12x32
       || !ecg_generator_init(&g,(uint8_t)(1u<<category),bpm,noise,seed)
       || !ecg_generator_set_ai_template(&g,template_12x32,mix))return 0;
    for(unsigned i=0;i<1000+skip_samples;i++)ecg_generator_step(&g,sample);
    for(unsigned i=0;i<5000;i++) {
        ecg_generator_step(&g,sample);
        for(unsigned j=0;j<12;j++)out[j*5000+i]=(float)sample[j]*0.001f;
    }
    return 1;
}
#endif
