"""N647-only E2BP/1: board preprocessing, raw float32 upload, NPU inference."""
from __future__ import annotations
from pathlib import Path
import hashlib,json,struct,threading,time,zlib
import numpy as np

P=Path(__file__).resolve().parents[1]
HELLO,BEGIN,DATA,RUN,ABORT,INPUT_CHECK,READ_Q=range(1,8)
GENERATE,READ_RAW,DISPLAY=8,9,10
STREAM_START,STREAM_STOP,STREAM_READ,STREAM_SNAPSHOT=11,12,13,14
GENERATED,RAW_DATA,STREAM_DATA=0x88,0x89,0x8a
ACK,IDENTITY,RESULT,PREP_RESULT,Q_DATA,STATUS,ERROR=0x80,0x81,0x84,0x85,0x86,0x87,0xff
HEADER=struct.Struct('<4sBBHII')
def encode(kind,seq,payload=b''):
    first=struct.pack('<4sBBHI',b'E2BP',1,kind,seq,len(payload))
    return first+struct.pack('<I',zlib.crc32(first+payload))+payload

class Decoder:
    def __init__(self):self.buffer=bytearray()
    def next(self):
        while True:
            pos=self.buffer.find(b'E2BP')
            if pos<0:self.buffer[:]=self.buffer[-3:];return None
            if pos:del self.buffer[:pos]
            if len(self.buffer)<16:return None
            _,version,kind,seq,n,crc=HEADER.unpack_from(self.buffer)
            if version!=1 or n>2048:raise ValueError('设备回复的协议版本或长度错误')
            if len(self.buffer)<16+n:return None
            data=bytes(self.buffer[:16+n]);del self.buffer[:16+n]
            if zlib.crc32(data[:12]+data[16:])!=crc:raise ValueError('设备回复 CRC 错误')
            return kind,seq,data[16:]

def load_package():
    m=json.loads((P/'manifest.json').read_text(encoding='utf-8'))
    for member in m['members']:
        for key,hashkey in [('model_path','phase_sha256'),('optimized_path','optimized_sha256')]:
            path=P/member[key]
            if hashlib.sha256(path.read_bytes()).hexdigest()!=member[hashkey]:raise ValueError('模型文件指纹不匹配')
    path=P/'Samples/fold9_raw_128.npz'
    if hashlib.sha256(path.read_bytes()).hexdigest()!=m['source_sample_sha256']:raise ValueError('样本指纹不匹配')
    with np.load(path,allow_pickle=False) as f:s={k:f[k].copy() for k in f.files}
    return m,s

def canonical_int8(normalized,manifest):
    scale=np.float32(manifest['quantization']['input_scale'])
    x=np.asarray(normalized,np.float32)
    return np.clip(np.rint(x/scale),-128,127).astype(np.int8)

def open_serial(port,baud=921600):
    import serial
    # CH340 DTR/RTS are wired to reset/BOOT0 on this board.
    s=serial.Serial(port=None,baudrate=baud,timeout=.05,write_timeout=5,
                    bytesize=8,parity='N',stopbits=1,rtscts=False,dsrdtr=False)
    s.dtr=False;s.rts=False;s.port=port;s.open();return s

class Link:
    def __init__(self,transport,manifest):
        self.transport=transport;self.manifest=manifest;self.seq=0;self.decoder=Decoder();self.identity=None
        self.io_lock=threading.RLock();self.stream_record=None
        # A snapshot is taken while the board is still producing samples and
        # refreshing its LCD.  Give that transaction more time than a normal
        # ACK and retry only idempotent snapshot/read commands.
        self.snapshot_timeout=15
        self.snapshot_attempts=3
        self.readback_timeout=8
        self.readback_attempts=3
    def receive(self,seq,kinds,timeout=3,progress=None):
        end=time.monotonic()+timeout
        while time.monotonic()<end:
            frame=self.decoder.next()
            if frame:
                kind,s,payload=frame
                if s!=seq:continue
                if kind==ERROR:raise RuntimeError('芯片错误：'+payload.decode('utf-8',errors='replace'))
                if kind==STATUS:
                    if progress and payload:
                        phase={2:'input_checking',3:'inference',5:'generation'}.get(payload[0],'inference')
                        fraction=None
                        if len(payload)==9:
                            done,total=struct.unpack_from('<II',payload,1)
                            if total:fraction=min(1.0,done/total)
                        progress(phase,fraction)
                    continue
                if kind not in kinds:raise ValueError(f'设备回复类型错误：{kind:#x}')
                return payload
            # Read available bytes, rather than waiting for 4096 bytes on every
            # tiny acknowledgement. This avoids one serial timeout per block.
            count=max(1,min(4096,getattr(self.transport,'in_waiting',0)))
            data=self.transport.read(count)
            if data:self.decoder.buffer.extend(data)
        raise TimeoutError('等待设备回复超时；当前结果已记录，需检查状态和板端诊断。')
    def send(self,kind,payload=b''):
        self.seq=(self.seq+1)&0xffff;frame=encode(kind,self.seq,payload)
        if self.transport.write(frame)!=len(frame):raise IOError('串口写入不完整')
        return self.seq
    def request(self,kind,payload=b'',expected=ACK,timeout=3):
        with self.io_lock:
            seq=self.send(kind,payload);return seq,self.receive(seq,(expected,),timeout=timeout)
    def handshake(self):
        try:_,data=self.request(HELLO,expected=IDENTITY)
        except TimeoutError as e:raise TimeoutError('串口已打开，但芯片没有 E2BP 回复；检查本版固件启动和 USB UART 端口。') from e
        actual=json.loads(data)
        for key,value in self.manifest['wire_identity_expected'].items():
            if actual.get(key)!=value:raise ValueError(f'芯片身份不匹配：{key}；需要 N647 250 Hz 三模型 板端预处理 E2BP 固件')
        self.identity=actual;return actual
    def abort(self):self.request(ABORT)
    def display_lead(self,lead):
        if not 0<=lead<12:raise ValueError('lead must be 0..11')
        self.request(DISPLAY,struct.pack('<I',lead))
    def start_stream(self,category,bpm=75,noise=120,seed=1234):
        if not self.identity or self.identity.get('lcd_extension')!='E2BP_LCD_AI_ITO_V4':
            raise RuntimeError('当前固件不支持连续生成')
        if not 0<=category<5 or not 30<=bpm<=220 or not 0<=noise<=1000 or not 0<=seed<=0xffffffff:
            raise ValueError('波形参数超出范围')
        sample_id=0xf1000000+category
        with self.io_lock:
            _,answer=self.request(STREAM_START,struct.pack('<5I',sample_id,category,bpm,noise,seed),timeout=15)
            if struct.unpack('<BII',answer)[0]!=STREAM_START:raise ValueError('连续生成启动确认错误')
        self.stream_record=sample_id
        return sample_id
    def stop_stream(self):
        with self.io_lock:
            last_error=None
            for attempt in range(3):
                try:
                    _,answer=self.request(STREAM_STOP,timeout=8)
                    if struct.unpack('<BII',answer)[0]!=STREAM_STOP:raise ValueError('连续生成停止确认错误')
                    last_error=None
                    break
                except TimeoutError as error:
                    last_error=error
                    if attempt<2:time.sleep(.10)
            if last_error is not None:raise last_error
        self.stream_record=None
    def read_stream(self,lead):
        if not 0<=lead<12:raise ValueError('lead must be 0..11')
        with self.io_lock:
            _,payload=self.request(STREAM_READ,struct.pack('<I',lead),STREAM_DATA,timeout=8)
        if len(payload)<10:raise ValueError('连续波形数据长度错误')
        first,count=struct.unpack_from('<II',payload)
        if not 0<count<=500 or len(payload)!=8+count*2:raise ValueError('连续波形数据格式错误')
        values=np.frombuffer(payload,dtype='<i2',offset=8,count=count).astype(np.float32)*np.float32(0.001)
        return first,values
    def snapshot_stream(self,progress=None):
        with self.io_lock:
            if self.stream_record is None:raise RuntimeError('当前没有可快照的板内生成波形')
            answer=None;last_error=None
            for attempt in range(self.snapshot_attempts):
                try:
                    seq=self.send(STREAM_SNAPSHOT)
                    answer=self.receive(seq,(GENERATED,),timeout=self.snapshot_timeout,progress=progress)
                    last_error=None
                    break
                except TimeoutError as error:
                    last_error=error
                    if attempt+1<self.snapshot_attempts:time.sleep(.15)
            if last_error is not None:raise TimeoutError('板内生成快照连续三次无回复，生成仍保持运行，可再次分类。') from last_error
            if len(answer)!=12:raise ValueError('连续快照长度错误')
            record,crc,length=struct.unpack('<III',answer)
            if record!=self.stream_record or length!=240000:raise ValueError('连续快照标识错误')
            data=bytearray()
            for offset in range(0,length,1024):
                count=min(1024,length-offset)
                block=None;last_error=None
                for attempt in range(self.readback_attempts):
                    try:
                        _,block=self.request(READ_RAW,struct.pack('<II',offset,count),RAW_DATA,
                                             timeout=self.readback_timeout)
                        last_error=None
                        break
                    except TimeoutError as error:
                        last_error=error
                        if attempt+1<self.readback_attempts:time.sleep(.05)
                if last_error is not None:
                    raise TimeoutError(f'读取板内生成快照超时（偏移 {offset}）；生成仍保持运行，可再次分类。') from last_error
                if len(block)!=count+4 or struct.unpack_from('<I',block)[0]!=offset:raise ValueError('连续快照偏移错误')
                data.extend(block[4:])
                if progress:progress('wave_readback',(offset+count)/length)
            if zlib.crc32(data)!=crc:raise ValueError('连续快照 CRC 不一致')
            raw=np.frombuffer(bytes(data),dtype='<f4').reshape(12,5000).copy()
            if not np.isfinite(raw).all():raise ValueError('连续快照包含非有限值')
            self.generated_record=(record,crc)
            return raw,record
    def generate(self,category,bpm=75,noise=120,seed=1234,progress=None):
        if not self.identity or self.identity.get('lcd_extension') not in ('E2BP_LCD_SDE_V1','E2BP_LCD_SDE_V2','E2BP_LCD_SDE_V3','E2BP_LCD_SDE_V4','E2BP_LCD_AI_ITO_V1','E2BP_LCD_AI_ITO_V2','E2BP_LCD_AI_ITO_V3','E2BP_LCD_AI_ITO_V4'):
            raise RuntimeError('请烧录带 LCD 和板内波形发生功能的新 02 固件')
        if not 0<=category<5 or not 30<=bpm<=220 or not 0<=noise<=1000 or not 0<=seed<=0xffffffff:
            raise ValueError('波形参数超出范围')
        sample_id=0xf0000000+category
        self.generated_record=None
        seq,_=self.request(GENERATE,struct.pack('<5I',sample_id,category,bpm,noise,seed))
        answer=self.receive(seq,(GENERATED,),timeout=60,progress=progress)
        if len(answer)!=12:raise ValueError('生成结果长度错误')
        record,crc,length=struct.unpack('<III',answer)
        if record!=sample_id or length!=240000:raise ValueError('生成记录标识错误')
        data=bytearray()
        for offset in range(0,length,1024):
            count=min(1024,length-offset)
            block=None;last_error=None
            for attempt in range(self.readback_attempts):
                try:
                    _,block=self.request(READ_RAW,struct.pack('<II',offset,count),RAW_DATA,
                                         timeout=self.readback_timeout)
                    last_error=None
                    break
                except TimeoutError as error:
                    last_error=error
                    if attempt+1<self.readback_attempts:time.sleep(.05)
            if last_error is not None:
                raise TimeoutError(f'读取10秒生成波形超时（偏移 {offset}），请重新生成。') from last_error
            if len(block)!=count+4 or struct.unpack_from('<I',block)[0]!=offset:raise ValueError('波形读回偏移错误')
            data.extend(block[4:])
            if progress:progress('wave_readback',(offset+count)/length)
        if zlib.crc32(data)!=crc:raise ValueError('生成波形 CRC 不一致')
        raw=np.frombuffer(bytes(data),dtype='<f4').reshape(12,5000).copy()
        if not np.isfinite(raw).all():raise ValueError('生成波形包含非有限值')
        self.generated_record=(sample_id,crc)
        return raw,sample_id
    def read_quantized(self,progress=None):
        data=bytearray()
        for offset in range(0,30000,1024):
            count=min(1024,30000-offset)
            _,payload=self.request(READ_Q,struct.pack('<II',offset,count),Q_DATA)
            if len(payload)!=count+4 or struct.unpack_from('<I',payload)[0]!=offset:raise ValueError('量化输入读回偏移错误')
            data.extend(payload[4:])
            if progress:progress('readback',(offset+count)/30000)
        return np.frombuffer(bytes(data),np.int8).reshape(12,2500)
    def predict(self,raw,expected_q,ecg_id,preprocess_only=False,readback=True,progress=None,reuse_generated=False):
        with self.io_lock:
            return self._predict(raw,expected_q,ecg_id,preprocess_only,readback,progress,reuse_generated)
    def _predict(self,raw,expected_q,ecg_id,preprocess_only=False,readback=True,progress=None,reuse_generated=False):
        if self.identity is None:raise RuntimeError('先连接并核对固件身份')
        if not preprocess_only and self.identity['model_status']!=0:raise RuntimeError('模型启动检查未通过；可先验证输入传输')
        raw=np.asarray(raw,dtype='<f4',order='C');q=None if expected_q is None else np.asarray(expected_q,np.int8,order='C')
        if raw.shape!=(12,5000) or (q is not None and q.shape!=(12,2500)) or not np.isfinite(raw).all():raise ValueError('需要有限数值的 raw[12,5000] / q[12,2500] 原始 mV 波形')
        # Only raw float32 is uploaded. q is a frozen PC reference used for validation.
        pc_ms=0.0
        payload=raw.tobytes();raw_crc=zlib.crc32(payload);q_crc=zlib.crc32(q.tobytes()) if q is not None else 0;start=time.monotonic()
        if reuse_generated:
            if getattr(self,'generated_record',None)!=(int(ecg_id),raw_crc):raise ValueError('板内生成记录已变化，请重新生成')
            self.generated_record=None
        else:
            self.generated_record=None
            _,a=self.request(BEGIN,struct.pack('<IIII',int(ecg_id),240000,raw_crc,q_crc))
            if struct.unpack('<BII',a)!=(BEGIN,0,1):raise ValueError('BEGIN 确认错误')
            for offset in range(0,240000,1024):
                block=payload[offset:offset+1024];_,a=self.request(DATA,struct.pack('<I',offset)+block)
                if struct.unpack('<BII',a)!=(DATA,offset+len(block),1):raise ValueError('DATA 确认错误')
                if progress:progress('upload',(offset+len(block))/240000)
        upload=0.0 if reuse_generated else time.monotonic()-start;cmd=INPUT_CHECK if preprocess_only else RUN
        seq,a=self.request(cmd)
        if struct.unpack('<BII',a)!=(cmd,240000,2):raise ValueError('执行命令确认错误')
        r=self.receive(seq,(PREP_RESULT if preprocess_only else RESULT,),timeout=60,progress=progress)
        if preprocess_only:
            if len(r)!=16:raise ValueError('输入检查结果长度错误')
            sample,prep,actual_q_crc,actual_raw_crc=struct.unpack('<IIII',r)
            result={'operation':'input_check','preprocessing_ms':prep,'inference_ms':None}
        else:
            if len(r)!=44:raise ValueError('分类结果长度错误')
            sample,prep,infer,actual_q_crc,*rest=struct.unpack('<IIII5fII',r)
            p=np.asarray(rest[:5],np.float64);mask,actual_raw_crc=rest[5:]
            if not np.isfinite(p).all() or np.any((p<0)|(p>1)):raise ValueError('芯片概率非法')
            rule=self.identity.get('decision','thresholds')
            if rule=='argmax':decision=np.arange(5)==int(np.argmax(p))
            elif rule=='thresholds':decision=p>=np.asarray(self.manifest['thresholds'],np.float32)
            else:raise ValueError('不支持的固件分类规则：'+str(rule))
            if sum((1<<i) for i,hit in enumerate(decision) if hit)!=mask:raise ValueError('芯片分类规则与返回掩码不一致')
            result={'operation':'preprocess_and_infer','preprocessing_ms':prep,'inference_ms':infer,
                    'decision':rule,'probabilities':p.tolist(),'mask':mask,'predicted_labels':[x for x,b in zip(self.manifest['labels'],decision) if b]}
        if sample!=ecg_id or actual_raw_crc!=raw_crc:raise ValueError('记录 ID 或原始波形 CRC 不匹配')
        result.update(ecg_id=sample,input_crc32=actual_raw_crc,pc_preprocessing_ms=pc_ms,wire_input_bytes=0 if reuse_generated else 240000,preprocessing_location='board',quantized_crc32=actual_q_crc,expected_quantized_crc32=q_crc,
                      quantized_crc_matches=(actual_q_crc==q_crc) if q is not None else None,upload_seconds=upload,source='board_generated' if reuse_generated else 'uploaded')
        if readback:
            if progress:progress('readback',None)
            actual=self.read_quantized(progress);different=int(np.count_nonzero(actual!=q)) if q is not None else None
            if zlib.crc32(actual.tobytes())!=actual_q_crc:raise ValueError('量化数据读回 CRC 错误')
            result.update(quantized_bytes_read_back=30000,quantized_different_values=different,
                          quantized_values_identical=(different==0) if q is not None else None,readback_crc_verified=True)
        result['total_seconds']=time.monotonic()-start
        return result
