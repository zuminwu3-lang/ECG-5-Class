"""Intel HEX helpers extracted unchanged from the original firmware builder."""
def ihex_segments(path):
    """Validate checksums, EOF, address extensions and reject overlaps."""
    base=0;segments=[];end=False
    for ln,line in enumerate(path.read_text().splitlines(),1):
        if not line.strip():continue
        if end:raise ValueError(f'data after EOF: {path}:{ln}')
        if not line.startswith(':'):raise ValueError('bad hex prefix')
        b=bytes.fromhex(line[1:]);n=b[0]
        if len(b)!=n+5 or sum(b)&255:raise ValueError(f'bad HEX checksum {path}:{ln}')
        a=int.from_bytes(b[1:3],'big');kind=b[3];data=b[4:-1]
        if kind==0:
            addr=base+a
            if segments and segments[-1][0]+len(segments[-1][1])==addr:segments[-1][1].extend(data)
            else:segments.append((addr,bytearray(data)))
        elif kind==1:end=True
        elif kind==4:base=int.from_bytes(data,'big')<<16
        elif kind==2:base=int.from_bytes(data,'big')<<4
        elif kind not in (3,5):raise ValueError(f'unsupported HEX record {kind}')
    if not end:raise ValueError('missing HEX EOF')
    segments.sort(key=lambda x:x[0])
    for a,b in zip(segments,segments[1:]):
        if a[0]+len(a[1])>b[0]:raise ValueError('overlapping HEX regions')
    return [(a,bytes(b)) for a,b in segments]

def write_hex(path,segments):
    segments=sorted(segments,key=lambda x:x[0]);prev_end=0;upper=None
    with path.open('w',encoding='ascii',newline='\n') as f:
        def record(a,k,data):
            b=bytes([len(data),(a>>8)&255,a&255,k])+data
            f.write(':'+b.hex().upper()+f'{(-sum(b))&255:02X}\n')
        for start,data in segments:
            if start<prev_end:raise ValueError('HEX overlap')
            prev_end=start+len(data)
            off=0
            while off<len(data):
                addr=start+off;hi=addr>>16
                if hi!=upper:record(0,4,hi.to_bytes(2,'big'));upper=hi
                n=min(32,len(data)-off,0x10000-(addr&65535))
                record(addr&65535,0,data[off:off+n]);off+=n
        record(0,1,b'')
