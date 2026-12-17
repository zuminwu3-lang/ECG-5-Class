"""Offline C SDE -> frozen C preprocessing -> actual converted ONNX ensemble.

This measures preset agreement, NOT diagnostic accuracy or physical NPU validation.
The held-out settings must never be used to choose parameters.
"""
from pathlib import Path
import ctypes as C
import json
import sys
import time
import argparse
import numpy as np

P=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(P/'PC'))
from model_reference import Reference

class Evaluator:
    def __init__(self,baseline=False):
        self.manifest=json.loads((P/'manifest.json').read_text())
        self.model=Reference(self.manifest)
        self.gen=C.CDLL(str(P/'Tests'/('generator_v1_host.dll' if baseline else 'generator_host.dll')))
        self.gen.generate_host.argtypes=[C.POINTER(C.c_float),C.c_uint,C.c_uint,C.c_uint,C.c_uint,C.POINTER(C.c_float)]
        self.pre=C.CDLL(str(P/'Tests/preprocess.dll'))
        self.pre.ecg_preprocess_to_int8.argtypes=[C.POINTER(C.c_float),C.POINTER(C.c_int8)]
    def evaluate(self,category,v=None,bpm=75,noise=120,seed=1234):
        raw=np.empty((12,5000),np.float32);q=np.empty((12,2500),np.int8)
        v=None if v is None else np.ascontiguousarray(v,dtype=np.float32)
        assert self.gen.generate_host(raw.ctypes.data_as(C.POINTER(C.c_float)),category,bpm,noise,seed,None if v is None else v.ctypes.data_as(C.POINTER(C.c_float)))==1
        assert self.pre.ecg_preprocess_to_int8(raw.ctypes.data_as(C.POINTER(C.c_float)),q.ctypes.data_as(C.POINTER(C.c_int8)))==1
        return self.model.predict(q),raw

def parameters(category):
    v=np.array([1.2,-5,30,-7.5,.75,0,.25,.1,.1,.1,.4,.35,-1.2,-.25,0,.25,1.55,.82,-.65,-.30,.25,.75,1,.82],np.float32)
    if category==1:v[4]*=-.75;v[5]=2.2;v[18:21]*=1.25
    if category==2:
        v[1:4]*=.9;v[4:6]=[-.35,-.7];v[18:24]=[-.2,.1,.561138,.715793,.6,.4]
    if category==3:v[7:10]*=1.75;v[13]-=.08;v[15]+=.12
    if category==4:v[2:4]*=1.45;v[18:24]*=1.35
    return v

def decode(category,x):
    v=parameters(category)
    v[:6]=x[:6];v[7:10]*=x[6];v[10]=x[7];v[16]=x[8];v[18:24]=x[9:15]
    return v

def bounds(category):
    # Keep recognizable P/QRS/T structure, valid temporal order, limb identities.
    amp=[(.6,2.4),(-12,-1),(15,48),(-16,-3),(.3,3),(-.15,.15)]
    chest=[(-.9,-.1),(-.55,.3),(.1,.8),(.4,1.2),(.6,1.4),(.4,1.15)]
    width=(.75,1.4)
    if category==1:amp=[(.6,2.4),(-20,-3),(12,40),(-16,-3),(-2,.1),(.4,3)]
    if category==2:amp=[(.6,2.4),(-12,-1),(15,42),(-16,-3),(-2,-.1),(-2,-.3)]
    if category==3:amp[4]=(-1.5,2);width=(.85,1.3)
    if category==4:
        amp[2]=(35,65);amp[3]=(-24,-8);amp[4]=(-1.5,2)
        chest=[(-1.5,-.6),(-1,-.25),(.25,1),(.8,1.6),(1.2,1.9),(1,1.6)]
    return np.array(amp+[width,(.25,.5),(1.15,1.85)]+chest)

def search(evaluator,iterations):
    report=dict(method='bounded cross-entropy search on actual ONNX ensemble + frozen C preprocessing',
                physical_board_validated=False,metric='synthetic preset top-1 agreement, not clinical accuracy',
                training_settings=[dict(bpm=75,noise=120,seed=1234)],classes=[])
    for category,label in enumerate(evaluator.manifest['labels']):
        rng=np.random.default_rng(20261109+category);limits=bounds(category)
        lo,hi=limits.T;v=parameters(category)
        x=np.r_[v[:6],1,v[10],v[16],v[18:24]];mu=(np.clip(x,lo,hi)-lo)/(hi-lo);sigma=np.full(15,.30)
        best=-np.inf;bestx=x;pool=[]
        for generation in range(iterations):
            trials=np.clip(rng.normal(mu,sigma,(32,15)),0,1)
            trials[0]=mu;trials[1]=(np.clip(bestx,lo,hi)-lo)/(hi-lo)
            ranked=[]
            for trial in trials:
                x=lo+(hi-lo)*trial;p,_=evaluator.evaluate(category,decode(category,x))
                margin=float(p[category]-np.max(np.delete(p,category)))
                score=margin+.15*float(p[category])
                ranked.append((score,trial))
                if score>best:best=score;bestx=x.copy();bestp=p.copy()
            ranked.sort(key=lambda a:a[0],reverse=True)
            elite=np.array([x for score,x in ranked[:8]])
            mu=.75*elite.mean(0)+.25*mu;sigma=np.maximum(.75*elite.std(0)+.25*sigma,.035)
            print(label,generation+1,'score',round(best,4),'p',bestp.round(3).tolist(),flush=True)
        report['classes'].append(dict(category=label,parameters=decode(category,bestx).tolist(),training_probabilities=bestp.tolist(),score=best))
        (P/'Evidence/preset_optimization.json').write_text(json.dumps(report,indent=2))
    return report

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--search',type=int,default=0);args=parser.parse_args()
    evaluator=Evaluator();rows=[]
    if args.search:search(evaluator,args.search);return
    for category,label in enumerate(evaluator.manifest['labels']):
        start=time.monotonic();p,raw=evaluator.evaluate(category)
        row=dict(category=label,probabilities=p.tolist(),prediction=evaluator.manifest['labels'][int(p.argmax())],seconds=time.monotonic()-start)
        rows.append(row);print(row,flush=True)
    (P/'Evidence/generator_baseline_reference.json').write_text(json.dumps(rows,indent=2))

if __name__=='__main__':main()
