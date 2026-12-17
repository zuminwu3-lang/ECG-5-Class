"""PC protocol tests. Stub probabilities are never evidence of board inference."""
import ctypes as C
import json
from pathlib import Path
import struct
import sys
import unittest
import zlib
import numpy as np

P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/'PC'))
import ecg250_link as wire

class ExtensionTransport:
    def __init__(self,manifest,decision='argmax'):
        self.pending=bytearray();self.commands=[];self.manifest=manifest
        self.raw=np.linspace(-1,1,60000,dtype='<f4').reshape(12,5000).tobytes()
        self.quantized=np.arange(30000,dtype=np.int32).astype(np.int8).tobytes()
        self.corrupt=False
        self.decision=decision;self.probabilities=[.3,.8,.7,.9,.6];self.result_mask=None
        self.stream_end=0;self.sample=None
        self.drop_snapshot_replies=0;self.drop_raw_replies={}
    @property
    def in_waiting(self):return len(self.pending)
    def put(self,kind,seq,payload):self.pending.extend(wire.encode(kind,seq,payload))
    def read(self,n):
        n=min(n,73,len(self.pending));data=bytes(self.pending[:n]);del self.pending[:n];return data
    def write(self,data):
        decoder=wire.Decoder();decoder.buffer.extend(data);kind,seq,payload=decoder.next();self.commands.append(kind)
        if kind==wire.HELLO:
            self.put(wire.IDENTITY,seq,json.dumps(dict(self.manifest['wire_identity_expected'],model_status=0,
                lcd_extension='E2BP_LCD_AI_ITO_V4',generator_profile=8,continuous_generation=True,
                generator_preprocessing='none_baseline_locked_in_sde',decision=self.decision)).encode())
        elif kind==wire.GENERATE:
            self.sample,category,bpm,noise,seed=struct.unpack('<5I',payload)
            self.put(wire.ACK,seq,struct.pack('<BII',kind,0,5))
            for n in range(0,5001,500):self.put(wire.STATUS,seq,struct.pack('<BII',5,n,5000))
            self.put(wire.GENERATED,seq,struct.pack('<III',self.sample,zlib.crc32(self.raw),240000))
        elif kind in (wire.READ_RAW,wire.READ_Q):
            off,count=struct.unpack('<II',payload);raw=self.raw if kind==wire.READ_RAW else self.quantized
            if kind==wire.READ_RAW and self.drop_raw_replies.get(off,0):
                self.drop_raw_replies[off]-=1
                return len(data)
            block=bytearray(raw[off:off+count])
            if self.corrupt and kind==wire.READ_RAW and off==0:block[0]^=1
            self.put(wire.RAW_DATA if kind==wire.READ_RAW else wire.Q_DATA,seq,struct.pack('<I',off)+block)
        elif kind==wire.RUN:
            self.put(wire.ACK,seq,struct.pack('<BII',kind,240000,2))
            self.put(wire.STATUS,seq,bytes([2]))
            for n in range(1,16):self.put(wire.STATUS,seq,struct.pack('<BII',3,n,15))
            # Scores deliberately disagree with most selected generation targets.
            mask=1<<int(np.argmax(self.probabilities)) if self.decision=='argmax' else sum(1<<i for i,(p,t) in enumerate(zip(self.probabilities,self.manifest['thresholds'])) if p>=t)
            if self.result_mask is not None:mask=self.result_mask
            self.put(wire.RESULT,seq,struct.pack('<IIII5fII',self.sample,44,2000,zlib.crc32(self.quantized),*self.probabilities,mask,zlib.crc32(self.raw)))
        elif kind==wire.DISPLAY:self.put(wire.ACK,seq,struct.pack('<BII',kind,0,0))
        elif kind==wire.STREAM_START:
            self.sample,category,bpm,noise,seed=struct.unpack('<5I',payload);self.stream_end=0
            self.put(wire.ACK,seq,struct.pack('<BII',kind,0,0))
        elif kind==wire.STREAM_READ:
            lead,=struct.unpack('<I',payload);first=self.stream_end;count=500;self.stream_end+=count
            values=(np.sin(np.arange(count,dtype=np.float32)*.04+lead)*700).astype('<i2')
            self.put(wire.STREAM_DATA,seq,struct.pack('<II',first,count)+values.tobytes())
        elif kind==wire.STREAM_SNAPSHOT:
            if self.drop_snapshot_replies:self.drop_snapshot_replies-=1
            else:self.put(wire.GENERATED,seq,struct.pack('<III',self.sample,zlib.crc32(self.raw),240000))
        elif kind==wire.STREAM_STOP:self.put(wire.ACK,seq,struct.pack('<BII',kind,0,0))
        else:raise AssertionError(f'Unexpected command {kind}')
        return len(data)

class FrozenCTransport:
    """Frozen original C parser/preprocessor; inference deliberately stubbed."""
    def __init__(self,manifest,current=False,probabilities=None):
        self.pending=bytearray()
        self.dll=C.CDLL(str(P/'Tests'/('protocol_v2_host.dll' if current else 'ecg250_host.dll')))
        self.TX=C.CFUNCTYPE(None,C.POINTER(C.c_uint8),C.c_uint32,C.c_void_p)
        self.TICK=C.CFUNCTYPE(C.c_uint32,C.c_void_p)
        self.INFER=C.CFUNCTYPE(C.c_int,C.POINTER(C.c_int8),C.POINTER(C.c_float),C.POINTER(C.c_uint32),C.c_void_p)
        self.tx=self.TX(lambda p,n,u:self.pending.extend(C.string_at(p,n)))
        self.tick=self.TICK(lambda u:100)
        def infer(q,p,ms,u):
            for i in range(5):p[i]=probabilities[i] if probabilities is not None else .9 if i==0 else .1
            ms[0]=0;return 0
        self.infer=self.INFER(infer)
        self.identity=json.dumps(dict(manifest['wire_identity_expected'],model_status=0,decision='argmax' if current else 'thresholds')).encode()
        self.dll.host_init.argtypes=[C.c_char_p,self.TX,self.TICK,self.INFER]
        self.dll.host_feed.argtypes=[C.POINTER(C.c_uint8),C.c_uint32]
        self.dll.host_init(self.identity,self.tx,self.tick,self.infer)
    @property
    def in_waiting(self):return len(self.pending)
    def read(self,n):
        n=min(n,73,len(self.pending));data=bytes(self.pending[:n]);del self.pending[:n];return data
    def write(self,data):
        for offset in range(0,len(data),37):
            part=data[offset:offset+37];self.dll.host_feed((C.c_uint8*len(part)).from_buffer_copy(part),len(part))
        return len(data)

class LinkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.manifest,cls.samples=wire.load_package()
    def test_original_sample_compatibility_with_frozen_c(self):
        transport=FrozenCTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake()
        for index in (0,2,21):
            q=wire.canonical_int8(self.samples['ecg'][index],self.manifest)
            result=link.predict(self.samples['raw_mv'][index],q,int(self.samples['ecg_id'][index]),preprocess_only=True)
            self.assertTrue(result['quantized_values_identical']);self.assertTrue(result['readback_crc_verified'])
        with self.assertRaises(RuntimeError):link.generate(0)
    def test_current_c_parser_argmax_not_thresholds(self):
        for p,expected in [([.1]*5,0),([.2,.8,.7,.95,.8],3)]+[(list(np.eye(5)[i]*.7+.1),i) for i in range(5)]:
            transport=FrozenCTransport(self.manifest,current=True,probabilities=p)
            link=wire.Link(transport,self.manifest);link.handshake()
            q=wire.canonical_int8(self.samples['ecg'][0],self.manifest)
            result=link.predict(self.samples['raw_mv'][0],q,int(self.samples['ecg_id'][0]))
            self.assertEqual(result['mask'],1<<expected)
            self.assertTrue(result['quantized_values_identical'])
    def test_all_presets_crc_and_real_progress(self):
        for label in range(5):
            transport=ExtensionTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake();events=[]
            raw,record=link.generate(label,progress=lambda s,f:events.append((s,f)))
            result=link.predict(raw,None,record,reuse_generated=True,progress=lambda s,f:events.append((s,f)))
            self.assertEqual(raw.shape,(12,5000));self.assertNotIn(wire.DATA,transport.commands)
            self.assertEqual(result['predicted_labels'],['CD']);self.assertEqual(result['mask'],8)
            self.assertIsNone(result['quantized_values_identical']);self.assertTrue(result['readback_crc_verified'])
            self.assertEqual([f for s,f in events if s=='inference'],[n/15 for n in range(1,16)])
            self.assertEqual([f for s,f in events if s=='generation'][-1],1)
            with self.assertRaises(ValueError):link.predict(raw,None,record,reuse_generated=True)
    def test_corrupt_raw_rejected(self):
        transport=ExtensionTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake();transport.corrupt=True
        with self.assertRaisesRegex(ValueError,'CRC'):link.generate(0)
    def test_tie_low_scores_and_all_five_classes(self):
        cases=[([.1]*5,0)]+[(list(np.eye(5)[i]*.2+.1),i) for i in range(5)]
        for scores,expected in cases:
            transport=ExtensionTransport(self.manifest);transport.probabilities=scores
            link=wire.Link(transport,self.manifest);link.handshake();raw,record=link.generate(0)
            result=link.predict(raw,None,record,reuse_generated=True)
            self.assertEqual(result['mask'],1<<expected)
    def test_incorrect_device_mask_rejected(self):
        transport=ExtensionTransport(self.manifest);transport.result_mask=26
        link=wire.Link(transport,self.manifest);link.handshake();raw,record=link.generate(0)
        with self.assertRaisesRegex(ValueError,'掩码'):link.predict(raw,None,record,reuse_generated=True)
    def test_old_threshold_firmware_not_silently_relabelled(self):
        transport=ExtensionTransport(self.manifest,decision='thresholds')
        link=wire.Link(transport,self.manifest);link.handshake();raw,record=link.generate(0)
        result=link.predict(raw,None,record,reuse_generated=True)
        self.assertEqual(result['predicted_labels'],['MI','STTC','CD'])
    def test_invalid_controls_rejected_before_sending(self):
        transport=ExtensionTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake()
        before=len(transport.commands)
        for args in ((5,75,120,1),(0,29,120,1),(0,75,1001,1),(0,75,120,-1)):
            with self.assertRaises(ValueError):link.generate(*args)
        self.assertEqual(len(transport.commands),before)
    def test_continuous_stream_preview_snapshot_and_classification(self):
        transport=ExtensionTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake()
        record=link.start_stream(2,75,120,1234)
        first,preview=link.read_stream(1)
        self.assertEqual(first,0);self.assertEqual(preview.shape,(500,))
        raw,snapshot_record=link.snapshot_stream()
        self.assertEqual(snapshot_record,record);self.assertEqual(raw.shape,(12,5000))
        result=link.predict(raw,None,record,reuse_generated=True)
        self.assertEqual(result['predicted_labels'],['CD'])
        link.stop_stream()
        self.assertIn(wire.STREAM_START,transport.commands)
        self.assertIn(wire.STREAM_SNAPSHOT,transport.commands)
        self.assertIn(wire.STREAM_STOP,transport.commands)

    def test_continuous_snapshot_retries_idempotent_commands(self):
        transport=ExtensionTransport(self.manifest);link=wire.Link(transport,self.manifest);link.handshake()
        record=link.start_stream(2,75,120,1234)
        transport.drop_snapshot_replies=1
        transport.drop_raw_replies[1024]=1
        link.snapshot_timeout=.001;link.snapshot_attempts=2
        link.readback_timeout=.001;link.readback_attempts=2
        raw,snapshot_record=link.snapshot_stream()
        self.assertEqual(snapshot_record,record);self.assertEqual(raw.shape,(12,5000))
        self.assertEqual(transport.commands.count(wire.STREAM_SNAPSHOT),2)
        self.assertEqual(transport.commands.count(wire.READ_RAW),236)

if __name__=='__main__':unittest.main(verbosity=2)
