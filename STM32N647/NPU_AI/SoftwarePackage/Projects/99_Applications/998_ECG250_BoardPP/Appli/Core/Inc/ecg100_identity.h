#ifndef ECG100_IDENTITY_H
#define ECG100_IDENTITY_H
#define ECG100_WEIGHTS_BYTES 113137u
#define ECG100_WEIGHTS_CRC32 0xef18285bu
#define ECG100_IDENTITY_FORMAT "{\"firmware_id\":\"N647_SEED44_100_NPU_BOARDPP_V1\",\"platform\":\"STM32N647\",\"backend\":\"Neural-ART NPU\",\"sampling_rate_hz\":100,\"samples_per_lead\":1000,\"leads\":12,\"raw_dtype\":\"float32_mV_chfirst\",\"preprocessing\":\"board\",\"model_sha256\":\"ef31602cf10e211c13b1dd99597fd4750d8d2c7e1032dbc9e1a756d9cdf3f610\",\"preprocessing_sha256\":\"121588eb2f65e4f7127ee880cff67b6a3959775b59b1bf3abdc86d4da12fcfa8\",\"npu_code_sha256\":\"d1f4891318a95fbd08b63b689d58250fb6da3afed7dc6d1b14f648f6d3b20728\",\"npu_weights_sha256\":\"f2d7a42eab6ac3c959e668970bc658f47a091aa6ed46d9937ed16e7ec6acc4fe\",\"model_status\":%ld,\"cpu_hz\":%lu}"
static const float ECG100_THRESHOLDS[5]={0.55f,0.6f,0.55f,0.75f,0.65f};
#endif
