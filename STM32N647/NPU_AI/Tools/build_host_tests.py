"""Build native test DLLs from current firmware sources; does not access a board."""
from pathlib import Path
import os
import subprocess
import sys

P=Path(__file__).resolve().parents[1]
A=P/'SoftwarePackage/Projects/99_Applications/998_ECG250_BoardPP/Appli/Core'
env=os.environ.copy();env['ZIG_GLOBAL_CACHE_DIR']=str(P/'Evidence/zig_cache')
for name,sources in [('generator_host',['ecg_generator.c']),('protocol_v2_host',['ecg250_protocol.c','ecg_preprocess.c'])]:
    command=[sys.executable,'-m','ziglang','cc','-shared','-O2','-ffp-contract=off','-fno-fast-math',
             '-I',str(A/'Inc'),str(P/'Tests'/f'{name}.c')]+[str(A/'Src'/s) for s in sources]+['-o',str(P/'Tests'/f'{name}.dll')]
    subprocess.run(command,env=env,check=True)
print('PASS: native DLLs built from current firmware sources')
subprocess.run([sys.executable,'-m','ziglang','cc','-shared','-O2','-ffp-contract=off','-fno-fast-math','-DLEGACY_GENERATOR',
                '-I',str(A/'Inc'),str(P/'Tests/generator_host.c'),str(P/'Tests/generator_v1_snapshot.c'),
                '-o',str(P/'Tests/generator_v1_host.dll')],env=env,check=True)
