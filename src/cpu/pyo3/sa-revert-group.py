#!/usr/bin/env python3
import os, subprocess, sys
REPO='/home/cp/gem5'
PREFIX='src/cpu/pyo3/pymtl3/'
COPY=os.environ['PYO3_PYMTL3_COPY']
GROUPS={
 'g1':['o3/gshare_cl.py'],
 'g2':['o3/bpred_unit_cl.py','o3/interfaces/bpu_cpred_ifc.py'],
 'g3':['o3/btb_cl.py','o3/interfaces/bpu_btb_ifc.py'],
 'g4':['o3/decode_cl.py'],
 'g5':['o3/bac_cl.py'],
 'g6':['o3/per_thread_fetch_cl.py'],
 'g7':['o3/perf_counters.py','o3_testbench/o3_core_bare_metal_tb_cl.py'],
 'all':['o3/gshare_cl.py','o3/bpred_unit_cl.py','o3/interfaces/bpu_cpred_ifc.py','o3/btb_cl.py','o3/interfaces/bpu_btb_ifc.py','o3/decode_cl.py','o3/bac_cl.py','o3/per_thread_fetch_cl.py','o3/perf_counters.py','o3_testbench/o3_core_bare_metal_tb_cl.py'],
}
REV=sys.argv[1]
keys=[a for a in sys.argv[2:] if not a.startswith('-')]
paths=[]
for k in keys:
    paths+=GROUPS[k]
bad=0
for rel in paths:
    data=subprocess.run(['git','-C',REPO,'show',f'{REV}:{PREFIX}{rel}'],check=True,stdout=subprocess.PIPE).stdout
    tgt=os.path.join(COPY,rel)
    os.makedirs(os.path.dirname(tgt),exist_ok=True)
    with open(tgt,'wb') as fh: fh.write(data)
    cur=open(tgt,'rb').read()
    if cur==data and len(data)>0:
        print(f'OK   {rel} ({len(data)}B) <- {REV}')
    else:
        print(f'BAD  {rel} wrote {len(data)} disk {len(cur)} <- {REV}'); bad+=1
sys.exit(1 if bad else 0)
