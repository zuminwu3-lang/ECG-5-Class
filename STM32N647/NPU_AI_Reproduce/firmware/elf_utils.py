from pathlib import Path
import json,struct

def read_elf(path):
    b=path.read_bytes();assert b[:6]==b'\x7fELF\x01\x01'
    shoff=struct.unpack_from('<I',b,32)[0];shsize,shnum,shstr=struct.unpack_from('<HHH',b,46)
    sh=[struct.unpack_from('<10I',b,shoff+i*shsize) for i in range(shnum)]
    def name(tab,i):return tab[i:tab.find(b'\0',i)].decode('utf-8','replace')
    symbols={}
    for h in sh:
        if h[1]!=2:continue
        strings=b[sh[h[6]][4]:sh[h[6]][4]+sh[h[6]][5]]
        for off in range(h[4],h[4]+h[5],h[9]):
            ni,value,size,info,other,index=struct.unpack_from('<IIIBBH',b,off)
            n=name(strings,ni)
            if n:symbols[n]=(value,size)
    phoff=struct.unpack_from('<I',b,28)[0];phsize,phnum=struct.unpack_from('<HH',b,42)
    segments=[struct.unpack_from('<8I',b,phoff+i*phsize) for i in range(phnum)]
    def get(address,length):
        for h in segments:
            typ,off,vaddr,paddr,fs,ms,flags,align=h
            if typ==1 and vaddr<=address and address+length<=vaddr+fs:
                return b[off+address-vaddr:off+address-vaddr+length]
        raise ValueError(hex(address))
    return symbols,get

