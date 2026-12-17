"""Rewrite long temporal INT8 convolutions as short phase-packed convolutions."""
from pathlib import Path
import onnx,numpy as np,shutil
P=Path(__file__).resolve().parents[1]
def transform(source,destination):
 m=onnx.load(str(source));prod={o:n for n in m.graph.node for o in n.output};initial={v.name:onnx.numpy_helper.to_array(v) for v in m.graph.initializer};cons={}
 for n in m.graph.node:
  for a in n.input:cons.setdefault(a,[]).append(n)
 removed=set();nodes=[];count=0
 def arr(name,a):m.graph.initializer.append(onnx.numpy_helper.from_array(np.asarray(a),name));return name
 def op(kind,inputs,outputs,name,**kw):nodes.append(onnx.helper.make_node(kind,inputs,outputs,name=name,**kw))
 for n in m.graph.node:
  if n.name in removed:continue
  if n.op_type!='Conv' or not any(a.name=='auto_pad' and a.s==b'SAME_UPPER' for a in n.attribute):nodes.append(n);continue
  inp=prod[n.input[0]];weight=prod[n.input[1]];bias=prod[n.input[2]];assert inp.op_type==weight.op_type==bias.op_type=='DequantizeLinear'
  w=initial[weight.input[0]];b=initial[bias.input[0]];O,C,_,K=w.shape;left=(K-1)//2;F=8;N=768;U=N//F
  qnodes=[x for x in cons[n.output[0]] if x.op_type=='QuantizeLinear'];assert len(qnodes)==1 and len(cons[n.output[0]])==1;oldq=qnodes[0];removed.add(oldq.name)
  pre='phase'+str(count);count+=1
  shape=arr(pre+'_shape_in',np.asarray([1,C,U,F],np.int64));op('Reshape',[inp.input[0],shape],[pre+'_in4'],pre+'_reshape_in')
  op('Transpose',[pre+'_in4'],[pre+'_transposed'],pre+'_transpose_in',perm=[0,1,3,2])
  shape=arr(pre+'_shape_flat',np.asarray([1,C*F,1,U],np.int64));op('Reshape',[pre+'_transposed',shape],[pre+'_packed'],pre+'_reshape_packed')
  op('DequantizeLinear',[pre+'_packed',inp.input[1],inp.input[2]],[pre+'_packed_float'],pre+'_packed_dq')
  groups={}
  for phase in range(F):groups.setdefault((phase-left)//F,[]).append(phase)
  outputs=[]
  for g,(qmin,phases) in enumerate(groups.items()):
   qmax=max((p+K-1-left)//F for p in phases);kernel=qmax-qmin+1;assert kernel<=6
   weights=np.zeros((O*len(phases),C*F,1,kernel),np.int8)
   for out in range(O):
    for j,p in enumerate(phases):
     for k in range(K):
      v=p+k-left;q,r=divmod(v,F);weights[out*len(phases)+j,np.arange(C)*F+r,0,q-qmin]=w[out,:,0,k]
   gn=pre+'_g'+str(g);qw=arr(gn+'_w',weights);ws=arr(gn+'_ws',np.repeat(initial[weight.input[1]],len(phases)));wz=arr(gn+'_wz',np.repeat(initial[weight.input[2]],len(phases)))
   qb=arr(gn+'_b',np.repeat(b,len(phases)));bs=arr(gn+'_bs',np.repeat(initial[bias.input[1]],len(phases)));bz=arr(gn+'_bz',np.repeat(initial[bias.input[2]],len(phases)))
   op('DequantizeLinear',[qw,ws,wz],[gn+'_wf'],gn+'_wdq',axis=0);op('DequantizeLinear',[qb,bs,bz],[gn+'_bf'],gn+'_bdq',axis=0)
   op('Conv',[pre+'_packed_float',gn+'_wf',gn+'_bf'],[gn+'_conv'],gn+'_conv_node',kernel_shape=[1,kernel],pads=[0,-qmin,0,qmax],strides=[1,1],dilations=[1,1],group=1)
   op('QuantizeLinear',[gn+'_conv',oldq.input[1],oldq.input[2]],[gn+'_q'],gn+'_quantize')
   shape=arr(gn+'_shape',np.asarray([1,O,len(phases),U],np.int64));op('Reshape',[gn+'_q',shape],[gn+'_phases'],gn+'_reshape_out');outputs.append(gn+'_phases')
  op('Concat',outputs,[pre+'_all'],pre+'_concat',axis=2);op('Transpose',[pre+'_all'],[pre+'_time'],pre+'_transpose_out',perm=[0,1,3,2])
  shape=arr(pre+'_original_shape',np.asarray([1,O,1,N],np.int64));op('Reshape',[pre+'_time',shape],[oldq.output[0]],pre+'_original_order')
 del m.graph.node[:];m.graph.node.extend(nodes);del m.graph.value_info[:]
 # Remove original unused initializer weights; leave only tensors reached by graph.
 used=set(a for n in m.graph.node for a in n.input);keep=[i for i in m.graph.initializer if i.name in used];del m.graph.initializer[:];m.graph.initializer.extend(keep)
 onnx.checker.check_model(m,full_check=True);onnx.save(m,str(destination));return count
if __name__=='__main__':
 for seed in [42,43,44]:
  f=P/f'Model/phase/seed{seed}';f.mkdir(parents=True,exist_ok=True);count=transform(P/f'Model/tiled/seed{seed}/model_int8.onnx',f/'model_int8.onnx');shutil.copy2(P/f'Model/tiled/seed{seed}/head_fp32.npz',f/'head_fp32.npz');print(seed,count,(f/'model_int8.onnx').stat().st_size,flush=True)
