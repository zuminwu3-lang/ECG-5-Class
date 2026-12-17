"""Actual INT8-only host C parser + ONNX Runtime. Does not run M55 CPU model code."""
from pathlib import Path
import ctypes as C,json,time
import numpy as np
from ecg250_link import P
class SimTransport:
    def __init__(self,manifest):
        self.pending=bytearray();self.closed=False;self.manifest=manifest;self.callback_error=None
        self.lib=C.CDLL(str(P/'Tests/ecg250_host.dll'))
        from model_reference import Reference
        self.reference=Reference(manifest)
        self.TX=C.CFUNCTYPE(None,C.POINTER(C.c_uint8),C.c_uint32,C.c_void_p)
        self.TICK=C.CFUNCTYPE(C.c_uint32,C.c_void_p)
        self.INFER=C.CFUNCTYPE(C.c_int,C.POINTER(C.c_int8),C.POINTER(C.c_float),C.POINTER(C.c_uint32),C.c_void_p)
        self.tx=self.TX(lambda p,n,u:self.pending.extend(C.string_at(p,n)))
        self.tick=self.TICK(lambda u:int(time.monotonic()*1000)&0xffffffff)
        def infer(q,out,ms,u):
            try:
                start=time.monotonic();a=np.ctypeslib.as_array(q,shape=(30000,)).copy().reshape(12,2500)
                probabilities=self.reference.predict(a)
                for i,v in enumerate(probabilities):out[i]=float(v)
                ms[0]=int((time.monotonic()-start)*1000);return 0
            except Exception as e:self.callback_error=e;return -1
        self.infer=self.INFER(infer)
        self.identity=json.dumps(dict(manifest['wire_identity_expected'],model_status=0,cpu_hz=0)).encode()
        self.lib.host_init.argtypes=[C.c_char_p,self.TX,self.TICK,self.INFER]
        self.lib.host_feed.argtypes=[C.POINTER(C.c_uint8),C.c_uint32]
        self.lib.host_init(self.identity,self.tx,self.tick,self.infer)
    @property
    def in_waiting(self):return len(self.pending)
    def write(self,data):
        if self.closed:raise IOError('模拟传输已关闭')
        # Feed fragmented byte ranges through the real C state machine.
        for offset in range(0,len(data),37):
            part=data[offset:offset+37];b=(C.c_uint8*len(part)).from_buffer_copy(part);self.lib.host_feed(b,len(part))
        return len(data)
    def read(self,n):
        if not self.pending:time.sleep(.001);return b''
        n=min(n,73,len(self.pending));data=bytes(self.pending[:n]);del self.pending[:n];return data
    def close(self):self.closed=True
