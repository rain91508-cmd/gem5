"""RTL BitStruct definitions for StorageManager — shared between RTL and CL wrapper.

These BitStructs define the message types for all StorageManager operations.
Parameterized bit widths allow small configs for Z3 formal verification.
"""

from pymtl3 import *


def mk_alloc_msg_bits(tid_bits, entry_nbits):
    """Create a BitStruct for alloc request.

    Fields:
        tid: thread ID
        data_valid: 1 bit (whether data payload is present)
        data: entry data (entry_nbits wide)
    """
    Tid = mk_bits(tid_bits)
    Data = mk_bits(entry_nbits)

    @bitstruct
    class AllocMsgBits:
        tid: Tid
        data_valid: Bits1
        data: Data

    return AllocMsgBits


def mk_push_back_msg_bits(tid_bits):
    """Create a BitStruct for push_back request.

    Fields:
        tid: thread ID
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class PushBackMsgBits:
        tid: Tid

    return PushBackMsgBits


def mk_insert_after_msg_bits(tid_bits, ptr_bits, entry_nbits):
    """Create a BitStruct for insert_after request.

    Fields:
        tid: thread ID
        anchor_idx: index to insert after
        data_valid: 1 bit (whether data payload is present)
        data: entry data (entry_nbits wide)
    """
    Tid = mk_bits(tid_bits)
    Ptr = mk_bits(ptr_bits)
    Data = mk_bits(entry_nbits)

    @bitstruct
    class InsertAfterMsgBits:
        tid: Tid
        anchor_idx: Ptr
        data_valid: Bits1
        data: Data

    return InsertAfterMsgBits


def mk_release_head_msg_bits(tid_bits):
    """Create a BitStruct for release_head request.

    Fields:
        tid: thread ID
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class ReleaseHeadMsgBits:
        tid: Tid

    return ReleaseHeadMsgBits


def mk_squash_to_msg_bits(tid_bits, ptr_bits):
    """Create a BitStruct for squash_to request.

    Fields:
        tid: thread ID
        anchor_idx: index to squash to (becomes new tail)
    """
    Tid = mk_bits(tid_bits)
    Ptr = mk_bits(ptr_bits)

    @bitstruct
    class SquashToMsgBits:
        tid: Tid
        anchor_idx: Ptr

    return SquashToMsgBits


def mk_write_entry_msg_bits(ptr_bits, entry_nbits):
    """Create a BitStruct for write_entry request.

    Fields:
        idx: index to write
        data: entry data (entry_nbits wide)
    """
    Ptr = mk_bits(ptr_bits)
    Data = mk_bits(entry_nbits)

    @bitstruct
    class WriteEntryMsgBits:
        idx: Ptr
        data: Data

    return WriteEntryMsgBits


def mk_pop_front_msg_bits(tid_bits):
    """Create a BitStruct for pop_front request.

    Fields:
        tid: thread ID
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class PopFrontMsgBits:
        tid: Tid

    return PopFrontMsgBits


def mk_clear_msg_bits(tid_bits):
    """Create a BitStruct for clear request.

    Fields:
        tid: thread ID
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class ClearMsgBits:
        tid: Tid

    return ClearMsgBits


def mk_reset_msg_bits(tid_bits):
    """Create a BitStruct for reset request.

    Fields:
        reset_all: 1 bit (1=reset all threads, 0=reset specific tid)
        tid: thread ID (valid only when reset_all=0)
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class ResetMsgBits:
        reset_all: Bits1
        tid: Tid

    return ResetMsgBits


def mk_get_by_index_req_bits(ptr_bits):
    """Create a BitStruct for get_by_index request.

    Fields:
        idx: index to read
    """
    Ptr = mk_bits(ptr_bits)

    @bitstruct
    class GetByIndexReqBits:
        idx: Ptr

    return GetByIndexReqBits


def mk_count_entries_req_bits(tid_bits):
    """Create a BitStruct for count_entries request.

    Fields:
        tid: thread ID
    """
    Tid = mk_bits(tid_bits)

    @bitstruct
    class CountEntriesReqBits:
        tid: Tid

    return CountEntriesReqBits
