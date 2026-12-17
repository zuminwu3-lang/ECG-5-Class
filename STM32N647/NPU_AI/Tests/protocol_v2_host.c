/* Test the current firmware parser, with an explicitly substituted inference. */
#define host_init internal_host_init
#define host_feed internal_host_feed
#define host_timeout internal_host_timeout
#include "host_bridge.c"
#undef host_init
#undef host_feed
#undef host_timeout
__declspec(dllexport) void host_init(const char *identity,ecg250_send_fn tx,ecg250_tick_fn tick,ecg250_infer_fn infer) {
    internal_host_init(identity,tx,tick,infer);
}
__declspec(dllexport) void host_feed(const uint8_t *p,uint32_t n){internal_host_feed(p,n);}
__declspec(dllexport) void host_timeout(void){internal_host_timeout();}
