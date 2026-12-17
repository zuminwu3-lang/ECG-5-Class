#ifndef ECG_LCD_UI_H
#define ECG_LCD_UI_H
#include <stdint.h>
void ecg_lcd_init(const float *raw);
void ecg_lcd_source(int category, unsigned bpm);
void ecg_lcd_wave_ready(void);
void ecg_lcd_stream_ready(const float *ring, uint32_t oldest_sample, uint32_t sample_count);
void ecg_lcd_lead(uint32_t lead, void *user);
void ecg_lcd_progress(uint8_t phase,uint32_t done,uint32_t total,void *user);
void ecg_lcd_result(const float probabilities[5],const float thresholds[5]);
#endif
