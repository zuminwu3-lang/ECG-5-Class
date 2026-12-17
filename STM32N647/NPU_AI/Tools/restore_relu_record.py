from pathlib import Path
import onnx,json,hashlib,shutil
P=Path(r'D:/MyProject/college/ecg1/N647_ECG250_BoardPreprocess');m=json.loads((P/'manifest.json').read_text())
for row in m['members']:
 seed=row['seed'];g=onnx.load(str(P/f'Model/seed{seed}/phase_explicit.onnx'));ini={x.name:onnx.numpy_helper.to_array(x) for x in g.graph.initializer};nodes=[];count=0
 for n in g.graph.node:
  if n.op_type=='QuantizeLinear' and 'Relu' in n.name:
   assert int(ini[n.input[2]])==-128
   old=n.input[0];new=old+'_explicit_relu';nodes.append(onnx.helper.make_node('Relu',[old],[new],name=n.name+'_explicit_relu'));n.input[0]=new;count+=1
  nodes.append(n)
 del g.graph.node[:];g.graph.node.extend(nodes);onnx.checker.check_model(g,full_check=True);p=P/f'Model/seed{seed}/phase_relu.onnx';onnx.save(g,str(p));row.update(model_path=str(p.relative_to(P)).replace('\\','/'),phase_sha256=hashlib.sha256(p.read_bytes()).hexdigest(),explicit_relu_nodes_restored=count)
(P/'manifest.json').write_text(json.dumps(m,ensure_ascii=False,indent=2));print('Restored equivalent explicit ReLU semantics before zero=-128 quantizers',count)
gen=Path(r'C:/Users/鱼/AppData/Local/Temp/n647250_generate.py').read_text().replace("generation_seed{seed}","generation_relu_seed{seed}").replace("phase_explicit.onnx","phase_relu.onnx").replace("/Generated'","/Generated_relu'")
Path(r'C:/Users/鱼/AppData/Local/Temp/n647250_generate_relu.py').write_text(gen,encoding='utf-8')
