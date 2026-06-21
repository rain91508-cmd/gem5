"""RTL BitStruct definitions for BTB — shared between BTBRTL and CL wrapper.

These BitStructs mirror the Python dataclasses in o3/interfaces/bpu_btb_ifc.py
but use PyMTL3 Bits types for synthesizability.

Parameterized bit widths allow small configs for Z3 formal verification.
"""

from pymtl3 import *
from pymtl3.datatypes import mk_bits


def mk_btb_entry_bits(tag_bits, addr_bits=64):
    """Create a BitStruct for a BTB entry.

    Fields:
        valid: 1 bit
        tag: tag_bits
        target: addr_bits
        branch_type: 3 bits (BranchTypeWidth)
        is_call: 1 bit
        is_return: 1 bit
        is_indirect: 1 bit
        is_uncond: 1 bit
        inst_size: 1 bit (1=32-bit, 0=16-bit)
    """
    Tag = mk_bits(tag_bits)
    Addr = mk_bits(addr_bits)

    @bitstruct
    class BTBEntryRTL:
        valid: Bits1
        tag: Tag
        target: Addr
        branch_type: Bits3
        is_call: Bits1
        is_return: Bits1
        is_indirect: Bits1
        is_uncond: Bits1
        inst_size: Bits1

    return BTBEntryRTL


def mk_btb_access_req_bits(addr_bits=64, tid_bits=1):
    """Create a BitStruct for BTB access request.

    Fields:
        req_valid: 1 bit
        pc: addr_bits
        tid: tid_bits
        branch_type: 3 bits
    """
    Addr = mk_bits(addr_bits)
    Tid = mk_bits(tid_bits)

    @bitstruct
    class BTBAccessReqRTL:
        req_valid: Bits1
        pc: Addr
        tid: Tid
        branch_type: Bits3

    return BTBAccessReqRTL


def mk_btb_access_resp_bits(addr_bits=64):
    """Create a BitStruct for BTB access response.

    Fields:
        hit: 1 bit
        target: addr_bits
        branch_type: 3 bits
        is_call: 1 bit
        is_return: 1 bit
        is_indirect: 1 bit
        is_uncond: 1 bit
        inst_size: 1 bit
    """
    Addr = mk_bits(addr_bits)

    @bitstruct
    class BTBAccessRespRTL:
        hit: Bits1
        target: Addr
        branch_type: Bits3
        is_call: Bits1
        is_return: Bits1
        is_indirect: Bits1
        is_uncond: Bits1
        inst_size: Bits1

    return BTBAccessRespRTL


def mk_btb_update_req_bits(addr_bits=64, tid_bits=1):
    """Create a BitStruct for BTB update request.

    Fields:
        update_valid: 1 bit
        pc: addr_bits
        tid: tid_bits
        target: addr_bits
        branch_type: 3 bits
        is_call: 1 bit
        is_return: 1 bit
        is_indirect: 1 bit
        is_uncond: 1 bit
        inst_size: 1 bit
    """
    Addr = mk_bits(addr_bits)
    Tid = mk_bits(tid_bits)

    @bitstruct
    class BTBUpdateReqRTL:
        update_valid: Bits1
        pc: Addr
        tid: Tid
        target: Addr
        branch_type: Bits3
        is_call: Bits1
        is_return: Bits1
        is_indirect: Bits1
        is_uncond: Bits1
        inst_size: Bits1

    return BTBUpdateReqRTL
