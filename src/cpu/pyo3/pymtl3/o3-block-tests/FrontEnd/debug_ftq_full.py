from .test_frontend_cl import make_frontend, make_tick_req, _tick_frontend, _tick_ftq
from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq

fe = make_frontend(ftq_entries=2)
print('After make_frontend:')
print('  reset:', fe.reset)
print('  FTQ count:', fe.bac.ftq._state_ftq_count[0], 'next:', fe.bac.ftq._next_ftq_count[0])

_tick_frontend(fe, tick_req=make_tick_req())
print('After initial tick:')
print('  reset:', fe.reset)
print('  FTQ count:', fe.bac.ftq._state_ftq_count[0], 'next:', fe.bac.ftq._next_ftq_count[0])
print('  pending_bac_insert:', fe.bac.ftq._pending_bac_insert)
print('  pending_insert:', fe.bac.ftq._pending_insert)
