/* Exact INT8-only firmware parser; inference explicitly substituted on PC. */
#include "ecg250_protocol.h"
#include "ecg250_identity.h"
#include <string.h>
static float raw[60000];static int8_t q[30000];static uint32_t stage;static ecg250_protocol protocol;
void host_init(const char *identity,ecg250_send_fn tx,ecg250_tick_fn tick,ecg250_infer_fn infer) {
    memset(&protocol,0,sizeof(protocol));
    protocol=(ecg250_protocol){.input=raw,.quantized=q,.identity=identity,.thresholds=ECG250_THRESHOLDS,
      .send=tx,.tick=tick,.infer=infer,.stage=&stage};
}
void host_feed(const uint8_t *p,uint32_t n){ecg250_feed(&protocol,p,n);}
void host_timeout(void){ecg250_timeout(&protocol);}
