/* Combined classifier + Itô generator main for the STM32F407VE SPL project. */
#include "stm32f4xx.h"
#include "delay.h"
#include "usart.h"
#include "ecg_protocol.h"
#include "ecg_generator_protocol.h"
#include "ecg_tick.h"
#include "ecg_deployment_config.h"
#include "ecg_network.h"
#include "ecg_network_data.h"
#include <math.h>
#include <stdio.h>
#include <string.h>

static AI_ALIGNED(32) ai_u8 activations[AI_ECG_NETWORK_DATA_ACTIVATIONS_SIZE];
static ai_handle network = AI_HANDLE_NULL;
static ai_buffer *inputs, *outputs;
static ecg_protocol protocol;
static ecg_generator_protocol generator_protocol;
static char line[ECG_LINE_CAPACITY];
static volatile uint32_t milliseconds;

static const float generator_training_mean[12] = {
    -8.29980455e-05f, -9.47145742e-05f, -1.85734511e-06f, 8.87322593e-05f,
    -3.92244862e-05f, -4.69198765e-05f, 1.07632948e-04f, 1.48462090e-04f,
    9.36026389e-05f, -1.75621602e-05f, -1.24763391e-04f, -2.04756013e-04f
};
static const float generator_training_std[12] = {
    0.145968138f, 0.144412392f, 0.136700859f, 0.128109739f,
    0.121551125f, 0.120154648f, 0.203990211f, 0.315215840f,
    0.304511431f, 0.273736843f, 0.240549997f, 0.191921886f
};

void ecg_tick_1ms(void) { ++milliseconds; }

static void transmit(const char *message, void *context) {
    (void)context;
    while (*message) {
        while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET) {}
        USART_SendData(USART1, (uint8_t)*message++);
    }
}

static void transmit_bytes(const uint8_t *data, size_t length, void *context) {
    size_t i;
    (void)context;
    for (i = 0; i < length; ++i) {
        while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET) {}
        USART_SendData(USART1, data[i]);
    }
}

static void transmit_hello(void) {
    char reply[768];
    snprintf(reply, sizeof(reply),
        "{\"type\":\"hello\",\"protocol\":1,\"ready\":%s,\"model\":\"%s\","
        "\"input_shape\":[12,1000],\"preprocessing\":\"host\","
        "\"labels\":[\"NORM\",\"MI\",\"STTC\",\"CD\",\"HYP\"],"
        "\"thresholds\":[%.9g,%.9g,%.9g,%.9g,%.9g],"
        "\"decision\":\"argmax\","
        "\"capabilities\":[\"classify\",\"ito_generate\",\"board_selftest\"],"
        "\"generator\":{\"rate_hz\":100,\"leads\":12,\"frame_bytes\":39,\"profile_version\":1,"
        "\"bpm_range\":[30,220],\"duration_range_s\":[1,60]},"
        "\"selftest\":{\"samples\":1000,\"preprocessing\":\"global_norm_no_filter\"}}\r\n",
        protocol.input ? "true" : "false", protocol.model_sha256,
        protocol.thresholds[0], protocol.thresholds[1], protocol.thresholds[2],
        protocol.thresholds[3], protocol.thresholds[4]);
    transmit(reply, 0);
}

static int infer(float logits[5], uint32_t *elapsed, void *context) {
    uint32_t start = milliseconds;
    ai_i32 batches;
    (void)context;
    batches = ai_ecg_network_run(network, inputs, outputs);
    *elapsed = milliseconds - start;
    if (batches != 1) return 0;
    memcpy(logits, outputs[0].data, sizeof(float) * 5);
    return 1;
}

static void initialize_ai(void) {
    ai_handle pools[] = { activations };
    ai_error error;
    protocol.scale = ECG_INPUT_SCALE;
    protocol.zero_point = ECG_INPUT_ZERO_POINT;
    protocol.thresholds = ECG_THRESHOLDS;
    protocol.decision_mode = ECG_DECISION_ARGMAX;
    protocol.model_sha256 = ECG_MODEL_SHA256;
    protocol.send = transmit;
    protocol.run = infer;
    if (AI_ECG_NETWORK_IN_1_FORMAT != AI_BUFFER_FORMAT_S8
        || AI_ECG_NETWORK_OUT_1_FORMAT != AI_BUFFER_FORMAT_FLOAT
        || AI_ECG_NETWORK_IN_1_SIZE != ECG_SAMPLE_COUNT
        || AI_ECG_NETWORK_OUT_1_SIZE != 5) return;
    error = ai_ecg_network_create_and_init(&network, pools, NULL);
    if (error.type != AI_ERROR_NONE) return;
    inputs = ai_ecg_network_inputs_get(network, NULL);
    outputs = ai_ecg_network_outputs_get(network, NULL);
    if (inputs && outputs && inputs[0].data && outputs[0].data)
        protocol.input = (int8_t *)inputs[0].data;
}

static int validate_generated(ecg_generator *generator, uint32_t sequence,
                              uint8_t target_mask, void *context) {
    float logits[5], probabilities[5];
    uint32_t elapsed = 0u, sample, lead;
    unsigned predicted = 0u, best = 0u, raw_mask = 0u;
    char reply[512];
    (void)context;
    if (!protocol.input || !protocol.run || !isfinite(protocol.scale)
            || protocol.scale <= 0.0f) return 0;
    for (sample = 0u; sample < 1000u; ++sample) {
        int16_t leads[ECG_GENERATOR_LEADS];
        ecg_generator_step(generator, leads);
        for (lead = 0u; lead < ECG_GENERATOR_LEADS; ++lead) {
            float millivolts = (float)leads[lead] * 0.001f;
            float normalized = (millivolts - generator_training_mean[lead])
                / generator_training_std[lead];
            float quantized = nearbyintf(normalized / protocol.scale)
                + (float)protocol.zero_point;
            if (quantized > 127.0f) quantized = 127.0f;
            if (quantized < -128.0f) quantized = -128.0f;
            protocol.input[lead * 1000u + sample] = (int8_t)quantized;
        }
    }
    if (!protocol.run(logits, &elapsed, protocol.context)) return 0;
    for (lead = 0u; lead < 5u; ++lead) {
        float value = logits[lead];
        if (!isfinite(value)) return 0;
        probabilities[lead] = value >= 0.0f ? 1.0f / (1.0f + expf(-value))
            : expf(value) / (1.0f + expf(value));
        if (probabilities[lead] >= protocol.thresholds[lead]) raw_mask |= 1u << lead;
        if (probabilities[lead] > probabilities[best]) best = (unsigned)lead;
    }
    predicted = 1u << best;
    snprintf(reply, sizeof(reply),
        "{\"type\":\"selftest_result\",\"seq\":%lu,\"target_mask\":%u,"
        "\"probabilities\":[%.9g,%.9g,%.9g,%.9g,%.9g],\"predicted_mask\":%u,"
        "\"target_detected\":%s,\"exact_match\":%s,\"inference_ms\":%lu,"
        "\"preprocessing\":\"global_norm_no_filter\",\"decision\":\"argmax\","
        "\"raw_threshold_mask\":%u}\r\n",
        (unsigned long)sequence, (unsigned)target_mask,
        probabilities[0], probabilities[1], probabilities[2], probabilities[3],
        probabilities[4], predicted,
        (predicted & target_mask) == target_mask ? "true" : "false",
        predicted == target_mask ? "true" : "false", (unsigned long)elapsed, raw_mask);
    transmit(reply, 0);
    return 1;
}

int main(void) {
    uint32_t last_change, last_count = 0;
    NVIC_PriorityGroupConfig(NVIC_PriorityGroup_2);
    delay_init();
    uart_init(115200);
    SysTick_Config(SystemCoreClock / 1000u);
    initialize_ai();
    ecg_generator_protocol_init(&generator_protocol, transmit, transmit_bytes,
                                validate_generated, 0);
    last_change = milliseconds;
    while (1) {
        uint32_t status = USART_RX_STA;
        uint32_t count = status & 0x3FFFu;
        if (count != last_count) { last_change = milliseconds; last_count = count; }
        if (status & 0x8000u) {
            if (count >= sizeof(line)) ecg_protocol_abort(&protocol, "line_too_long");
            else if (count) {
                memcpy(line, USART_RX_BUF, count); line[count] = 0;
                USART_RX_STA = 0;
                if (!strcmp(line, "$P")) transmit_hello();
                else if (line[0] == '$' && (line[1] == 'G' || line[1] == 'S'
                        || line[1] == 'V')) {
                    if (line[1] == 'G' || line[1] == 'V') protocol.active = 0;
                    ecg_generator_protocol_line(&generator_protocol, line, milliseconds);
                } else if (generator_protocol.active) {
                    transmit("{\"type\":\"error\",\"seq\":0,\"code\":\"generator_busy\"}\r\n", 0);
                } else ecg_protocol_line(&protocol, line);
            }
            USART_RX_STA = 0;
            last_count = 0; last_change = milliseconds;
        } else if ((protocol.active || count) && milliseconds - last_change > 5000u) {
            USART_RX_STA = 0; last_count = 0; last_change = milliseconds;
            ecg_protocol_abort(&protocol, "receive_timeout");
        }
        ecg_generator_protocol_poll(&generator_protocol, milliseconds);
    }
}
