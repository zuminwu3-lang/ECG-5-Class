"""Reproduce phase-packed ONNX graphs into a NEW directory; frozen models are never overwritten."""
from pathlib import Path
import argparse,json,tempfile,shutil,onnx
from phase_transform import transform
P=Path(__file__).resolve().parents[1]
def explicit_qdq(m):
 prod={o:n for n in m.graph.node for o in n.output};nodes=[]
 for n in m.graph.node:
  if n.op_type=='Reshape' and n.name.endswith('_reshape_in'):
   dq=next(k for k in m.graph.node if k.op_type=='DequantizeLinear' and k.input[0]==n.input[0]);n.input[0]=dq.output[0]
  if n.op_type=='DequantizeLinear' and n.name.endswith('_packed_dq'):
   prefix=n.name[:-len('_packed_dq')];nodes.append(onnx.helper.make_node('QuantizeLinear',[n.input[0],n.input[1],n.input[2]],[prefix+'_packq'],name=prefix+'_pack_quant'));n.input[0]=prefix+'_packq'
  if n.op_type=='Reshape' and '_g' in n.name and n.name.endswith('_reshape_out'):
   q=prod[n.input[0]];out=n.input[0]+'_float';nodes.append(onnx.helper.make_node('DequantizeLinear',[q.output[0],q.input[1],q.input[2]],[out],name=n.name+'_dq'));n.input[0]=out
  if n.op_type=='Reshape' and n.name.endswith('_original_order'):
   out=n.output[0];dq=next(k for k in m.graph.node if k.op_type=='DequantizeLinear' and k.input[0]==out);n.output[0]=out+'_float_reordered';nodes.append(n);nodes.append(onnx.helper.make_node('QuantizeLinear',[n.output[0],dq.input[1],dq.input[2]],[out],name=n.name+'_requant'));continue
  nodes.append(n)
 del m.graph.node[:];m.graph.node.extend(nodes);del m.graph.value_info[:];onnx.checker.check_model(m,full_check=True);return m
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--output',type=Path,required=True);args=ap.parse_args();out=args.output.resolve();out.mkdir(parents=True,exist_ok=False)
 for seed in [42,43,44]:
  folder=out/f'seed{seed}';folder.mkdir();source=P/f'Model/percentile9999/seed{seed}/model_int8.onnx'
  onnx.utils.extract_model(str(source),str(folder/'body_full.onnx'),['ecg'],['/Relu_1_output_0_DequantizeLinear_Output'])
  m=onnx.load(str(folder/'body_full.onnx'));m.graph.input[0].type.tensor_type.shape.dim[3].dim_value=768;m.graph.output[0].type.tensor_type.shape.dim[3].dim_value=768;del m.graph.value_info[:];onnx.save(m,str(folder/'body_tile.onnx'))
  transform(folder/'body_tile.onnx',folder/'phase_raw.onnx');m=explicit_qdq(onnx.load(str(folder/'phase_raw.onnx')));onnx.save(m,str(folder/'model_int8.onnx'));shutil.copy2(P/f'Model/phase_dq/seed{seed}/head_fp32.npz',folder/'head_fp32.npz')
  print('Re-exported seed',seed,flush=True)
if __name__=='__main__':main()
