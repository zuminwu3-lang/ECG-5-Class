#include <stdint.h>
#ifndef ECG250_IDENTITY_H
#define ECG250_IDENTITY_H
static const float ECG250_THRESHOLDS[5]={0.439999998f,0.349999994f,0.479999989f,0.720000029f,0.660000026f};
static const uint32_t WEIGHT_ADDRESS[3]={0x70180000u,0x70650000u,0x70b20000u};
static const uint32_t WEIGHT_BYTES[3]={5007937u,5007937u,5007937u};
static const uint32_t WEIGHT_CRC[3]={0xfdd7d9f8u,0x4ef26904u,0x188987dau};
static const int32_t OUTPUT_ZERO[3]={-128,-128,-128};
#define ECG250_IDENTITY_FORMAT "{\"firmware_id\":\"N647_IT3_250_NPU_BOARDPP_V1\",\"platform\":\"STM32N647\",\"backend\":\"Neural-ART NPU + M55 QDQ tail\",\"sampling_rate_hz\":250,\"raw_sampling_rate_hz\":500,\"samples_per_lead\":2500,\"leads\":12,\"raw_dtype\":\"float32_mV_chfirst_500Hz\",\"preprocessing\":\"board\",\"model_sha256\":\"39db67ba9c0458b071891a6dd55266056b84b5d691ed754a89ff6309272144a5\",\"preprocessing_sha256\":\"69337ef1a34bb65886837cf5542d2b2e48bee01b396aca05d2a675f625bd4de8\",\"npu_code_sha256\":\"7d963b23f7bb90d8b7787ad4525bf6d0dc5eab6f6aba53da9f15e026ab568dea\",\"npu_weights_sha256\":\"0521bcbb92b6ee6692dbf0e2f6d64f41378e9d59c732c6efa54f70a9a96a6b05\",\"model_status\":%ld,\"cpu_hz\":%lu}"
#endif
