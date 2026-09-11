p='/home/cp/gem5/src/cpu/pyo3/sa-vand-perf-pymtl3/o3/commit_cl.py'
s=open(p).read()
old='''            if squash_rob_req:
                rob_req.rob_squash_req = True
                rob_req.rob_squash_thread = squash_rob_tid
                rob_req.rob_squash_seqnum = squash_rob_seqnum'''
diag='''
                # [VAND-DIAG] env-gated squash-source breakdown (analyzer only;
                # stripped at merge). One line per ROB squash event, tagged by
                # which backward-ctrl source flagged it. Behavior-neutral.
                if os.environ.get(PYO3_VAND_DIAG):
                    _vt = squash_rob_tid
                    if s._next_bc_trap_squash[_vt]:
                        _vs = trap
                    elif s._next_bc_decode_squash[_vt]:
                        _vs = decode
                    elif s._next_bc_iew_squash[_vt]:
                        _vs = iew
                    elif s._next_bc_rename_squash[_vt]:
                        _vs = rename
                    else:
                        _vs = other
                    with open(/tmp/vand_diag.txt, a) as _vfh:
                        print(_vs, file=_vfh)'''
assert s.count(old)==1, ('count', s.count(old))
s=s.replace(old, old+diag)
open(p,'w').write(s)
print('patched commit_cl.py; new len', len(s))
