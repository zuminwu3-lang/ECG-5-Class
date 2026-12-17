"""Reproducible held-out evaluation; never changes optimized parameters."""
from pathlib import Path
import json
import hashlib
import argparse
import numpy as np
from tune_presets import Evaluator,P

SETTINGS=[dict(bpm=bpm,noise=noise,seed=seed)
          for bpm in (65,75,85) for noise,seed in ((0,7),(120,42),(240,2026))]

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--installed',action='store_true');parser.add_argument('--baseline',action='store_true');args=parser.parse_args()
    search=json.loads((P/'Evidence/preset_optimization.json').read_text())
    evaluator=Evaluator(baseline=args.baseline);rows=[]
    if args.baseline:search['classes']=[dict(category=label) for label in evaluator.manifest['labels']]
    assert len(search['classes'])==5
    for category,item in enumerate(search['classes']):
        for settings in SETTINGS:
            p,raw=evaluator.evaluate(category,None if args.installed or args.baseline else item['parameters'],**settings)
            predicted=int(p.argmax());others=np.delete(p,category)
            row=dict(category=item['category'],**settings,probabilities=p.tolist(),
                     prediction=evaluator.manifest['labels'][predicted],match=predicted==category,
                     target_margin=float(p[category]-max(others)),
                     clipped_fraction=float(np.mean(np.abs(raw)>=5)),
                     max_abs_mv=float(np.max(np.abs(raw))))
            rows.append(row)
        group=rows[-len(SETTINGS):]
        print(item['category'],sum(r['match'] for r in group),'/',len(group),'worst margin',round(min(r['target_margin'] for r in group),3),flush=True)
    preset_header=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Inc/ecg_generator_presets.h'
    generator_source=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core/Src/ecg_generator.c'
    report=dict(metric='synthetic preset agreement with converted ONNX ensemble; not clinical accuracy',
                physical_board_validated=False,held_out=True,settings=SETTINGS,rows=rows,
                count=len(rows),matches=sum(r['match'] for r in rows),
                optimization_sha256=hashlib.sha256((P/'Evidence/preset_optimization.json').read_bytes()).hexdigest(),
                generator_presets_sha256=hashlib.sha256(preset_header.read_bytes()).hexdigest(),
                generator_contract='baseline fixed at zero inside Ito SDE; no post-generation filtering or centering',
                generator_source_sha256=hashlib.sha256(generator_source.read_bytes()).hexdigest(),
                installed_c_parameters=args.installed,baseline=args.baseline)
    path=P/'Evidence'/('preset_validation_baseline.json' if args.baseline else 'preset_validation_installed.json' if args.installed else 'preset_validation.json')
    path.write_text(json.dumps(report,indent=2));print(str(path),flush=True)

if __name__=='__main__':main()
