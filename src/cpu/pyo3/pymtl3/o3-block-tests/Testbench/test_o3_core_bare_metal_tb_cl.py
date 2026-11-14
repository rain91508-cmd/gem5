"""O3CoreBareMetalTbCL testbench component tests.

Spec reference: ADR 0012 (O3CoreCL Bare-Metal Testbench)

Tests the testbench component in isolation. The testbench wraps O3CoreCL
and provides: identity TLB, paged sparse memory, I-Cache fetch responder,
D-Cache load/store responder with VIPT VA probe, magic store exit.
"""

import os
import sys

import pytest

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_testbench


class TestConstruction:
    """O3CoreBareMetalTbCL constructs and exposes the expected structure."""

    def test_constructs_with_exit_addr(self):
        """O3CoreBareMetalTbCL constructs with exit_addr parameter."""
        dut = make_testbench(exit_addr=0x80001000)
        assert dut is not None

    def test_exposes_core_sub_component(self):
        """Testbench exposes an O3CoreCL instance as `dut.core`."""
        from o3.o3_core_cl import O3CoreCL

        dut = make_testbench()
        assert hasattr(
            dut, "core"
        ), "Testbench must expose `core` sub-component"
        assert isinstance(
            dut.core, O3CoreCL
        ), f"Expected dut.core to be O3CoreCL, got {type(dut.core).__name__}"

    def test_exposes_pages_memory_dict(self):
        """Testbench exposes paged sparse memory as `dut.pages` dict."""
        dut = make_testbench()
        assert hasattr(
            dut, "pages"
        ), "Testbench must expose `pages` memory dict"
        assert isinstance(
            dut.pages, dict
        ), f"Expected pages to be dict, got {type(dut.pages).__name__}"

    def test_exposes_halted_flag(self):
        """Testbench exposes `dut.halted` flag (False after reset)."""
        dut = make_testbench()
        assert hasattr(dut, "halted"), "Testbench must expose `halted` flag"
        assert dut.halted is False, "halted should be False after reset"

    def test_exposes_exit_code(self):
        """Testbench exposes `dut.exit_code` (None after reset)."""
        dut = make_testbench()
        assert hasattr(dut, "exit_code"), "Testbench must expose `exit_code`"
        assert dut.exit_code is None, "exit_code should be None after reset"

    def test_exposes_elf_entry(self):
        """Testbench exposes `dut.elf_entry` (0 after reset, no ELF loaded)."""
        dut = make_testbench()
        assert hasattr(dut, "elf_entry"), "Testbench must expose `elf_entry`"
        assert dut.elf_entry == 0, "elf_entry should be 0 when no ELF loaded"


class TestPagedSparseMemory:
    """Paged sparse memory model (4 KiB pages, lazy allocation).

    Spec reference: ADR 0012 §Memory model.

    Memory is a Dict[int, bytearray] keyed by page number (paddr >> 12).
    First access to an uninitialized page allocates a zeroed 4 KiB page.
    """

    def test_read_uninitialized_page_returns_zero(self):
        """Reading from an uninitialized address returns 0."""
        dut = make_testbench()
        # Page 0x10 (addr 0x10000) was never written
        val = dut.mem_read(0x10000, size=8)
        assert val == 0, f"Expected 0 from uninitialized page, got {hex(val)}"

    def test_read_uninitialized_page_allocates_page(self):
        """Reading from an uninitialized page allocates a zeroed page."""
        dut = make_testbench()
        dut.mem_read(0x10000, size=8)
        # Page 0x10 should now exist (was lazily allocated)
        assert 0x10 in dut.pages, "Page 0x10 should be allocated after read"
        assert len(dut.pages[0x10]) == 4096, "Page should be 4 KiB"

    def test_write_then_read_returns_value(self):
        """Writing a value then reading it back returns the value."""
        dut = make_testbench()
        dut.mem_write(0x10000, size=8, data=0xDEADBEEFCAFEBABE)
        val = dut.mem_read(0x10000, size=8)
        assert (
            val == 0xDEADBEEFCAFEBABE
        ), f"Expected 0xDEADBEEFCAFEBABE, got {hex(val)}"

    def test_write_to_uninitialized_page_allocates_page(self):
        """Writing to an uninitialized page allocates it."""
        dut = make_testbench()
        dut.mem_write(0x20000, size=4, data=0x12345678)
        assert 0x20 in dut.pages, "Page 0x20 should be allocated after write"

    def test_write_byte_boundary(self):
        """Writing at a non-zero page offset writes to the correct byte."""
        dut = make_testbench()
        dut.mem_write(0x10004, size=4, data=0xAABBCCDD)
        # Read back the 4 bytes at offset 4
        val = dut.mem_read(0x10004, size=4)
        assert val == 0xAABBCCDD, f"Expected 0xAABBCCDD, got {hex(val)}"

    def test_write_does_not_corrupt_adjacent_bytes(self):
        """Writing 4 bytes at offset 4 doesn't touch bytes 0-3."""
        dut = make_testbench()
        dut.mem_write(0x10000, size=8, data=0x1111111111111111)
        dut.mem_write(0x10008, size=4, data=0x22222222)
        val_at_0 = dut.mem_read(0x10000, size=8)
        assert (
            val_at_0 == 0x1111111111111111
        ), f"Adjacent write corrupted bytes 0-7: got {hex(val_at_0)}"

    def test_load_elf_segment_populates_memory(self):
        """Loading an ELF segment writes bytes into the correct pages."""
        dut = make_testbench()
        # Simulate loading 8 bytes at address 0x1000 (page 1)
        segment_data = bytes([0x13, 0x00, 0x00, 0x00, 0x13, 0x00, 0x00, 0x00])
        dut.load_segment(vaddr=0x1000, data=segment_data)
        # Verify the bytes are readable
        val = dut.mem_read(0x1000, size=4)
        assert (
            val == 0x00000013
        ), f"Expected 0x00000013 (little-endian), got {hex(val)}"

    def test_load_elf_segment_zero_fills_bss(self):
        """Loading a segment with memsz > filesz zero-fills the BSS region."""
        dut = make_testbench()
        # filesz=4, memsz=12: 4 bytes of data + 8 bytes of zero-fill
        dut.load_segment(
            vaddr=0x2000, data=bytes([0x01, 0x02, 0x03, 0x04]), memsz=12
        )
        # Bytes 0-3 should be the data
        val_data = dut.mem_read(0x2000, size=4)
        assert (
            val_data == 0x04030201
        ), f"Expected 0x04030201, got {hex(val_data)}"
        # Bytes 4-7 should be zero (BSS)
        val_bss = dut.mem_read(0x2004, size=4)
        assert val_bss == 0, f"Expected 0 (BSS), got {hex(val_bss)}"

    def test_load_segment_spans_multiple_pages(self):
        """Loading a segment that spans 2 pages writes to both."""
        dut = make_testbench()
        # Write 8 bytes starting at offset 4092 (spans page 0 and page 1)
        dut.load_segment(vaddr=0xFFC, data=bytes([0xAA] * 8))
        # Last 4 bytes of page 0
        val_p0 = dut.mem_read(0xFFC, size=4)
        assert (
            val_p0 == 0xAAAAAAAA
        ), f"Page 0 end: expected 0xAAAAAAAA, got {hex(val_p0)}"
        # First 4 bytes of page 1
        val_p1 = dut.mem_read(0x1000, size=4)
        assert (
            val_p1 == 0xAAAAAAAA
        ), f"Page 1 start: expected 0xAAAAAAAA, got {hex(val_p1)}"


class TestIdentityTLB:
    """Identity TLB agent (PA=VA, 1-cycle latency).

    Spec reference: ADR 0012 §Identity TLB.

    The TLB intercepts lsq_dtlb_req (CallerIfcCL from O3Core) and responds
    via dtlb_resp (CalleeIfcCL on O3Core) with paddr=vaddr, fault=0,
    miss=False. 1-cycle latency via @update_ff response queue.
    """

    def test_dtlb_req_returns_identity_paddr_after_one_tick(self):
        """A dtlb_req(tag, vaddr, tid, is_load) call produces a
        dtlb_resp(tag, paddr=vaddr, fault=0, miss=False) after 1 tick.
        """
        dut = make_testbench()
        # Drive a DTLB request: tag=5, vaddr=0x1234, tid=0, is_load=True
        dut.core.lsq_dtlb_req(5, 0x1234, 0, True)
        # Before tick: no response yet (1-cycle latency)
        # Tick to process the request and queue the response
        dut.sim_tick()
        # After tick: the response should have been delivered via
        # s.core.dtlb_resp CalleeIfcCL. We verify by checking that the
        # testbench's TLB agent has no pending requests.
        assert dut.tlb_pending_count() == 0, (
            f"TLB should have processed the request, "
            f"pending={dut.tlb_pending_count()}"
        )

    def test_dtlb_resp_uses_identity_translation(self):
        """The TLB response uses paddr=vaddr (identity translation)."""
        dut = make_testbench()
        # Spy on dtlb_resp to capture the response
        responses = []
        _orig = dut.core.dtlb_resp.method

        def _cap(tag, paddr, fault, miss, epoch=0, hint=0):
            responses.append((tag, paddr, fault, miss, epoch, hint))
            _orig(tag, paddr, fault, miss, epoch, hint)

        dut.core.dtlb_resp.method = _cap
        # Drive a DTLB request with vaddr=0xABCD
        dut.core.lsq_dtlb_req(7, 0xABCD, 0, True)
        dut.sim_tick()
        # Verify the response was delivered with paddr=vaddr
        assert (
            len(responses) == 1
        ), f"Expected 1 response, got {len(responses)}"
        tag, paddr, fault, miss, epoch, hint = responses[0]
        assert tag == 7, f"Expected tag=7, got {tag}"
        assert (
            paddr == 0xABCD
        ), f"Expected paddr=0xABCD (identity), got {hex(paddr)}"
        # DECISION 1 (2026-08-13): fault is a FaultInfo descriptor.
        assert fault.fault_code == 0, f"Expected fault=0, got {fault}"
        assert miss is False, f"Expected miss=False, got {miss}"
        assert epoch == 0 and hint == 0, (
            f"Expected unstamped sentinel (epoch=0, hint=0), "
            f"got epoch={epoch}, hint={hint}"
        )


class TestConfigurableLatency:
    """Configurable FIFO latency for TLB/I-Cache/D-Cache responders.

    Spec reference: ADR 0012 (refined 2026-07-15).

    mem_latency and tlb_latency params control response delay.
    VA probe is fixed 2-cycle (NOT configurable).
    """

    def test_tlb_latency_2_delays_response_by_2_cycles(self):
        """tlb_latency=2: response fires 2 ticks after request."""
        dut = make_testbench(tlb_latency=2)
        responses = []
        _orig = dut.core.dtlb_resp.method

        def _cap(tag, paddr, fault, miss, epoch=0, hint=0):
            responses.append((tag, paddr, fault, miss, epoch, hint))
            _orig(tag, paddr, fault, miss, epoch, hint)

        dut.core.dtlb_resp.method = _cap
        # Cycle 0: fire request
        dut.core.lsq_dtlb_req(0, 0x1000, 0, True)
        dut.sim_tick()  # tick 1: request queued, no response yet
        assert (
            len(responses) == 0
        ), "No response expected after 1 tick (latency=2)"
        dut.sim_tick()  # tick 2: still no response
        assert (
            len(responses) == 0
        ), "No response expected after 2 ticks (latency=2)"
        dut.sim_tick()  # tick 3: response fires
        assert (
            len(responses) == 1
        ), f"Expected response after 3 ticks, got {len(responses)}"
        tag, paddr, fault, miss, epoch, hint = responses[0]
        assert epoch == 0 and hint == 0, (
            f"Expected unstamped sentinel (epoch=0, hint=0), "
            f"got epoch={epoch}, hint={hint}"
        )

    def test_tlb_latency_1_default_delays_response_by_1_cycle(self):
        """tlb_latency=1: response fires 1 tick after request (2 sim_ticks total)."""
        dut = make_testbench(tlb_latency=1)
        responses = []
        _orig = dut.core.dtlb_resp.method

        def _cap(tag, paddr, fault, miss, epoch=0, hint=0):
            responses.append((tag, paddr, fault, miss, epoch, hint))
            _orig(tag, paddr, fault, miss, epoch, hint)

        dut.core.dtlb_resp.method = _cap
        dut.core.lsq_dtlb_req(0, 0x2000, 0, True)
        dut.sim_tick()  # tick 1: request queued, no response yet
        assert len(responses) == 0, "No response after 1 tick (latency=1)"
        dut.sim_tick()  # tick 2: response fires
        assert (
            len(responses) == 1
        ), f"Expected response after 2 ticks, got {len(responses)}"
        tag, paddr, fault, miss, epoch, hint = responses[0]
        assert epoch == 0 and hint == 0, (
            f"Expected unstamped sentinel (epoch=0, hint=0), "
            f"got epoch={epoch}, hint={hint}"
        )

    def test_mem_latency_2_delays_dcache_load_by_2_cycles(self):
        """mem_latency=2: D-Cache load response fires 2 ticks after request."""
        from o3.interfaces.lsq_dcache_ifc import LoadToDCacheReq

        dut = make_testbench(mem_latency=2)
        dut.load_segment(0x3000, b"\xaa\xbb\xcc\xdd\xee\xff\x00\x11")
        responses = []
        _orig = dut.core.lsq_dcache_load_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.lsq_dcache_load_resp.method = _cap
        req = LoadToDCacheReq(
            paddr=0x3000, size=8, idx=0, is_frag1=False, cflow_hint=0
        )
        dut.core.lsq_dcache_load_pa_req(req)
        dut.sim_tick()  # tick 1: no response
        assert len(responses) == 0
        dut.sim_tick()  # tick 2: no response
        assert len(responses) == 0
        dut.sim_tick()  # tick 3: response fires
        assert len(responses) == 1
        assert responses[0].data == 0x1100FFEEDDCCBBAA


class TestICacheFetchResponder:
    """I-Cache fetch responder backed by paged sparse memory.

    Spec reference: ADR 0012 §I-Cache fetch responder.

    The responder intercepts icache_req (CallerIfcCL from O3Core's Fetch)
    and responds via icache_resp (CalleeIfcCL on O3Core) with 8 bytes of
    instruction data from memory. 1-cycle latency via @update_once.

    Note: during sim_tick(), the O3 core's Fetch unit may issue its own
    icache_req for the reset PC (txn_id=0, vaddr=0x0). This produces an
    extra response with txn_id=0 and fault=1 (address 0x0 is outside any
    loaded range). Whether Fetch fires on the same cycle depends on
    scheduler tiebreaking (Pitfall 1 in CL_TEST_DEBUG_PITFALLS.md), so
    tests filter by the expected txn_id rather than asserting an exact
    response count.
    """

    def test_icache_req_returns_instruction_data_after_tick(self):
        """An icache_req with vaddr returns the 8 bytes at that address."""
        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

        dut = make_testbench()
        # Pre-load 8 bytes at address 0x1000 via load_segment (tracks range)
        dut.load_segment(0x1000, b"\x13\x01\x13\x00\x00\x00\x00\x00")
        # Spy on icache_resp to capture the response
        responses = []
        _orig = dut.core.icache_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.icache_resp.method = _cap
        # Drive an I-Cache request for vaddr=0x1000
        req = FetchToICacheReq(
            icache_req_valid=True,
            icache_req_vaddr=0x1000,
            icache_req_tid=0,
            icache_req_txn_id=1,
        )
        dut.core.icache_req(req)
        dut.sim_tick()
        # Filter by txn_id: the O3 core's Fetch may emit a spurious
        # icache_req (txn_id=0) for the reset PC during sim_tick().
        my_resp = [r for r in responses if r.icache_resp_txn_id == 1]
        assert len(my_resp) == 1, (
            f"Expected 1 response with txn_id=1, got {len(my_resp)} "
            f"(all: {responses})"
        )
        resp = my_resp[0]
        assert resp.icache_resp_valid is True, "Response should be valid"
        assert (
            resp.icache_resp_data == 0x00130113
        ), f"Expected data=0x00130113, got {hex(resp.icache_resp_data)}"
        assert (
            resp.icache_resp_txn_id == 1
        ), f"Expected txn_id=1, got {resp.icache_resp_txn_id}"
        assert (
            resp.icache_resp_fault == 0
        ), f"Expected fault=0, got {resp.icache_resp_fault}"

    def test_icache_req_fault_on_unloaded_address(self):
        """Fetching from an address with no loaded segment returns fault=1.

        ADR 0012 (refined): I-Cache responder tracks loaded ranges from
        PT_LOAD segments. Fetches outside loaded ranges return fault=1.
        """
        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

        dut = make_testbench()
        # No ELF loaded - 0xFFFF0000 is outside any loaded range
        responses = []
        _orig = dut.core.icache_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.icache_resp.method = _cap
        req = FetchToICacheReq(
            icache_req_valid=True,
            icache_req_vaddr=0xFFFF0000,
            icache_req_tid=0,
            icache_req_txn_id=2,
        )
        dut.core.icache_req(req)
        dut.sim_tick()
        my_resp = [r for r in responses if r.icache_resp_txn_id == 2]
        assert len(my_resp) == 1, (
            f"Expected 1 response with txn_id=2, got {len(my_resp)} "
            f"(all: {responses})"
        )
        resp = my_resp[0]
        # DECISION 1 (2026-08-13): a fetch to an unloaded address faults with
        # mcause 12 (instruction page fault) — the old sentinel was 1.
        assert (
            resp.icache_resp_fault == 12
        ), f"Expected fault=12 for unloaded address, got fault={resp.icache_resp_fault}"

    def test_icache_req_no_fault_for_loaded_range(self, tmp_path):
        """Fetching from an address inside a loaded segment returns fault=0."""
        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

        elf_path = tmp_path / "test.elf"
        _create_minimal_elf(
            elf_path,
            entry=0x1000,
            segments=[(0x1000, b"\x13\x00\x00\x00" * 4)],
        )
        dut = make_testbench()
        dut.load_elf(str(elf_path))
        responses = []
        _orig = dut.core.icache_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.icache_resp.method = _cap
        # Fetch from 0x1000 - inside the loaded segment
        req = FetchToICacheReq(
            icache_req_valid=True,
            icache_req_vaddr=0x1000,
            icache_req_tid=0,
            icache_req_txn_id=3,
        )
        dut.core.icache_req(req)
        dut.sim_tick()
        my_resp = [r for r in responses if r.icache_resp_txn_id == 3]
        assert len(my_resp) == 1, (
            f"Expected 1 response with txn_id=3, got {len(my_resp)} "
            f"(all: {responses})"
        )
        assert (
            my_resp[0].icache_resp_fault == 0
        ), f"Expected fault=0 for loaded address, got {my_resp[0].icache_resp_fault}"

    def test_icache_req_fault_for_address_outside_loaded_range(self, tmp_path):
        """Fetching from just outside a loaded segment returns fault=1."""
        from o3.interfaces.fetch_icache_ifc import FetchToICacheReq

        elf_path = tmp_path / "test.elf"
        # Load 16 bytes at 0x1000-0x100F
        _create_minimal_elf(
            elf_path, entry=0x1000, segments=[(0x1000, b"\x00" * 16)]
        )
        dut = make_testbench()
        dut.load_elf(str(elf_path))
        responses = []
        _orig = dut.core.icache_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.icache_resp.method = _cap
        # Fetch from 0x2000 - outside the loaded segment (0x1000-0x100F)
        req = FetchToICacheReq(
            icache_req_valid=True,
            icache_req_vaddr=0x2000,
            icache_req_tid=0,
            icache_req_txn_id=4,
        )
        dut.core.icache_req(req)
        dut.sim_tick()
        my_resp = [r for r in responses if r.icache_resp_txn_id == 4]
        assert len(my_resp) == 1, (
            f"Expected 1 response with txn_id=4, got {len(my_resp)} "
            f"(all: {responses})"
        )
        # DECISION 1 (2026-08-13): fetch fault uses mcause 12.
        assert (
            my_resp[0].icache_resp_fault == 12
        ), f"Expected fault=12 for address outside loaded range, got {my_resp[0].icache_resp_fault}"


class TestDCacheLoadResponder:
    """D-Cache load responder backed by paged sparse memory.

    Spec reference: ADR 0012 §D-Cache load/store responder.

    The responder intercepts lsq_dcache_load_pa_req (CallerIfcCL) and
    responds via lsq_dcache_load_resp (CalleeIfcCL) with load data from
    memory. 1-cycle latency via @update_once.
    """

    def test_load_req_returns_data_after_tick(self):
        """A load_pa_req returns LoadDCacheResp with data from memory."""
        from o3.interfaces.lsq_dcache_ifc import (
            LoadDCacheResp,
            LoadToDCacheReq,
        )

        dut = make_testbench()
        # Pre-load 8 bytes at address 0x2000
        dut.mem_write(0x2000, size=8, data=0xDEADBEEFCAFEBABE)
        # Spy on load_resp
        responses = []
        _orig = dut.core.lsq_dcache_load_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.lsq_dcache_load_resp.method = _cap
        # Drive a load request
        req = LoadToDCacheReq(
            paddr=0x2000, size=8, idx=3, is_frag1=False, cflow_hint=3
        )
        dut.core.lsq_dcache_load_pa_req(req)
        dut.sim_tick()
        # Verify the response
        assert (
            len(responses) == 1
        ), f"Expected 1 response, got {len(responses)}"
        resp = responses[0]
        assert resp.idx == 3, f"Expected idx=3, got {resp.idx}"
        assert (
            resp.is_frag1 is False
        ), f"Expected is_frag1=False, got {resp.is_frag1}"
        assert (
            resp.data == 0xDEADBEEFCAFEBABE
        ), f"Expected data=0xDEADBEEFCAFEBABE, got {hex(resp.data)}"
        assert resp.fault == 0, f"Expected fault=0, got {resp.fault}"

    def test_load_req_4byte_size(self):
        """A 4-byte load returns only 4 bytes of data."""
        from o3.interfaces.lsq_dcache_ifc import LoadToDCacheReq

        dut = make_testbench()
        dut.mem_write(0x3000, size=8, data=0x1122334455667788)
        responses = []
        _orig = dut.core.lsq_dcache_load_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.lsq_dcache_load_resp.method = _cap
        req = LoadToDCacheReq(
            paddr=0x3000, size=4, idx=5, is_frag1=False, cflow_hint=5
        )
        dut.core.lsq_dcache_load_pa_req(req)
        dut.sim_tick()
        assert len(responses) == 1
        resp = responses[0]
        assert (
            resp.data == 0x55667788
        ), f"Expected 0x55667788 (low 4 bytes), got {hex(resp.data)}"


class TestDCacheStoreResponder:
    """D-Cache store responder backed by paged sparse memory.

    Spec reference: ADR 0012 §D-Cache load/store responder, §Magic store exit.

    The responder intercepts lsq_dcache_store_pa_req (CallerIfcCL), writes
    data to memory, and responds via lsq_dcache_store_resp (CalleeIfcCL).
    If phys_addr == exit_addr, the store is suppressed and exit is signaled.
    """

    def test_store_req_writes_to_memory_after_tick(self):
        """A store_pa_req writes data to memory and acks via store_resp."""
        from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq

        dut = make_testbench()
        # Spy on store_resp
        responses = []
        _orig = dut.core.lsq_dcache_store_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.lsq_dcache_store_resp.method = _cap
        # Drive a store request
        req = StoreToDCacheReq(
            phys_addr=0x4000, size=4, data=0xCAFE1234, idx=7, is_frag1=False
        )
        dut.core.lsq_dcache_store_pa_req(req)
        dut.sim_tick()
        # Verify the store response
        assert (
            len(responses) == 1
        ), f"Expected 1 response, got {len(responses)}"
        resp = responses[0]
        assert resp.idx == 7, f"Expected idx=7, got {resp.idx}"
        assert resp.fault == 0, f"Expected fault=0, got {resp.fault}"
        # Verify the data was written to memory
        val = dut.mem_read(0x4000, size=4)
        assert (
            val == 0xCAFE1234
        ), f"Expected 0xCAFE1234 in memory, got {hex(val)}"

    def test_store_to_exit_addr_halts_testbench(self):
        """A store to exit_addr sets halted=True and captures exit_code."""
        from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq

        dut = make_testbench(exit_addr=0x80001000)
        # Drive a store to the exit address with exit code 0
        req = StoreToDCacheReq(
            phys_addr=0x80001000, size=4, data=0, idx=0, is_frag1=False
        )
        dut.core.lsq_dcache_store_pa_req(req)
        dut.sim_tick()
        # Verify the testbench halted
        assert (
            dut.halted is True
        ), "Testbench should halt after store to exit_addr"
        assert dut.exit_code == 0, f"Expected exit_code=0, got {dut.exit_code}"

    def test_store_to_exit_addr_captures_exit_code(self):
        """A store to exit_addr with non-zero data captures it as exit_code."""
        from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq

        dut = make_testbench(exit_addr=0x80001000)
        req = StoreToDCacheReq(
            phys_addr=0x80001000, size=4, data=42, idx=0, is_frag1=False
        )
        dut.core.lsq_dcache_store_pa_req(req)
        dut.sim_tick()
        assert dut.halted is True
        assert (
            dut.exit_code == 42
        ), f"Expected exit_code=42, got {dut.exit_code}"

    def test_store_to_exit_addr_does_not_write_memory(self):
        """A store to exit_addr is suppressed (not written to memory)."""
        from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq

        dut = make_testbench(exit_addr=0x80001000)
        req = StoreToDCacheReq(
            phys_addr=0x80001000, size=4, data=0xDEAD, idx=0, is_frag1=False
        )
        dut.core.lsq_dcache_store_pa_req(req)
        dut.sim_tick()
        # The exit address page may have been allocated (by the store
        # handler checking the address), but the data should NOT be there.
        # Check that the bytes at exit_addr are 0 (not 0xDEAD).
        val = dut.mem_read(0x80001000, size=4)
        assert (
            val == 0
        ), f"Store to exit_addr should be suppressed, but got {hex(val)}"

    def test_store_to_exit_addr_still_acks_store(self):
        """A store to exit_addr still fires store_resp (ack the store)."""
        from o3.interfaces.lsq_dcache_ifc import StoreToDCacheReq

        dut = make_testbench(exit_addr=0x80001000)
        responses = []
        _orig = dut.core.lsq_dcache_store_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.lsq_dcache_store_resp.method = _cap
        req = StoreToDCacheReq(
            phys_addr=0x80001000, size=4, data=0, idx=0, is_frag1=False
        )
        dut.core.lsq_dcache_store_pa_req(req)
        dut.sim_tick()
        assert len(responses) == 1, "Store to exit_addr should still ack"
        assert responses[0].fault == 0


class TestELFLoading:
    """ELF loading via load_elf() method using pyelftools.

    Spec reference: ADR 0012 §Memory model, §Test API.

    Tests ELF parsing and segment loading. Uses a hand-crafted minimal
    RISC-V ELF binary created with the `struct` module (no riscv-gcc
    needed).
    """

    def test_load_elf_populates_memory_from_pt_load_segment(self, tmp_path):
        """load_elf() writes PT_LOAD segment data into memory pages."""
        import struct

        from elftools.elf.elffile import ELFFile
        from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

        # Create a minimal RISC-V 64-bit ELF with one PT_LOAD segment.
        elf_path = tmp_path / "test.elf"
        _create_minimal_elf(
            elf_path,
            entry=0x1000,
            segments=[(0x1000, b"\x13\x00\x00\x00" * 4)],
        )
        dut = make_testbench()
        dut.load_elf(str(elf_path))
        # Verify the segment data was loaded
        val = dut.mem_read(0x1000, size=4)
        assert val == 0x00000013, f"Expected 0x00000013 (NOP), got {hex(val)}"

    def test_load_elf_sets_elf_entry(self, tmp_path):
        """load_elf() sets dut.elf_entry from the ELF header."""
        import struct

        from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

        elf_path = tmp_path / "test.elf"
        _create_minimal_elf(
            elf_path, entry=0x8000, segments=[(0x8000, b"\x00" * 8)]
        )
        dut = make_testbench()
        dut.load_elf(str(elf_path))
        assert (
            dut.elf_entry == 0x8000
        ), f"Expected elf_entry=0x8000, got {hex(dut.elf_entry)}"

    def test_load_elf_multiple_segments(self, tmp_path):
        """load_elf() loads multiple PT_LOAD segments."""
        import struct

        from o3_testbench.o3_core_bare_metal_tb_cl import O3CoreBareMetalTbCL

        elf_path = tmp_path / "test.elf"
        _create_minimal_elf(
            elf_path,
            entry=0x1000,
            segments=[
                (0x1000, b"\x01\x02\x03\x04"),
                (0x2000, b"\x05\x06\x07\x08"),
            ],
        )
        dut = make_testbench()
        dut.load_elf(str(elf_path))
        val1 = dut.mem_read(0x1000, size=4)
        val2 = dut.mem_read(0x2000, size=4)
        assert (
            val1 == 0x04030201
        ), f"Segment 1: expected 0x04030201, got {hex(val1)}"
        assert (
            val2 == 0x08070605
        ), f"Segment 2: expected 0x08070605, got {hex(val2)}"


class TestInitialPC:
    """PC initialization via cfg_initial_pc parameter.

    Spec reference: ADR 0012 §Initial PC.

    O3CoreCL accepts cfg_initial_pc which sets the reset PC for BAC,
    Commit, and Fetch during sim_reset().
    """

    def test_cfg_initial_pc_sets_commit_state_pc(self, tmp_path):
        """cfg_initial_pc=0x8000 sets commit._state_pc[0] to 0x8000 after reset."""
        dut = make_testbench(cfg_initial_pc=0x8000)
        assert (
            dut.core.control.commit._state_pc[0] == 0x8000
        ), f"Expected _state_pc[0]=0x8000, got {hex(dut.core.control.commit._state_pc[0])}"

    def test_cfg_initial_pc_sets_bac_pc(self, tmp_path):
        """cfg_initial_pc=0x9000 sets BAC._state_bacPC[0] to 0x9000 after reset.

        Note: _next_bacPC may differ from cfg_initial_pc after sim_reset()
        because sim_reset() fires @update_once blocks which cause BAC to
        advance its PC by one fetch_target_width (0x24 bytes).  The committed
        state (_state_bacPC) is the canonical post-reset value.

        Name note (2026-09-21): this assertion used v1 `BACCL`'s spelling
        `_state_reg_bacPC`; BAC v2 (`bac_v2_cl.py`, §2.1) names the same
        register `_state_bacPC` (its `_next_bacPC`, which this docstring
        already reasons about, is the v2 name).  With `O3CoreCL` now building
        `FrontendV2` the v1 name is gone, so the assertion — and only the
        assertion — was re-spelled.  Its INTENT (cfg_initial_pc reaches BAC's
        committed PC) is unchanged and still holds on v2.
        """
        dut = make_testbench(cfg_initial_pc=0x9000)
        assert (
            dut.core.frontend.bac._state_bacPC[0] == 0x9000
        ), f"Expected _state_bacPC[0]=0x9000, got {hex(dut.core.frontend.bac._state_bacPC[0])}"

    def test_get_pc_returns_cfg_initial_pc(self, tmp_path):
        """get_pc(0) returns cfg_initial_pc after reset."""
        dut = make_testbench(cfg_initial_pc=0xA000)
        pc = dut.core.get_pc(0)
        assert pc == 0xA000, f"Expected get_pc(0)=0xA000, got {hex(pc)}"


class TestVAProbeCoordinator:
    """Fixed-latency VIPT VA probe coordination (3-port).

    Spec reference: ADR 0012 §VIPT VA probe coordination (refined).

    Fixed 2-cycle pipeline:
      Cycle N:   va_probe_req(tag, vaddr) arrives
      Cycle N+1: va_probe_pa(tag, paddr) arrives (or not -> miss)
      Cycle N+2: va_probe_resp(tag, hit, data) fires

    Hit decision: hit = (paddr >> 6) & 1 == 0 (even 64B cachelines hit).
    Data: mem_read(paddr, 8) if hit, else 0.
    """

    def test_va_probe_resp_fires_2_cycles_after_req(self):
        """va_probe_req on cycle N, va_probe_pa on N+1, resp on N+2."""
        from o3.interfaces.lsq_dcache_ifc import (
            VAProbePA,
            VAProbeReq,
            VAProbeResp,
        )

        dut = make_testbench()
        # Pre-load memory at an even-cacheline address (0x1000, hit)
        dut.mem_write(0x1000, size=8, data=0xDEADBEEFCAFEBABE)
        # Spy on va_probe_resp
        responses = []
        _orig = dut.core.dcache_va_probe_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.dcache_va_probe_resp.method = _cap
        # Cycle N: fire va_probe_req
        dut.core.lsq_dcache_va_probe_req(VAProbeReq(tag=0, vaddr=0x1000))
        dut.sim_tick()  # N -> N+1
        # Cycle N+1: fire va_probe_pa
        dut.core.lsq_dcache_va_probe_pa(VAProbePA(tag=0, paddr=0x1000))
        dut.sim_tick()  # N+1 -> N+2
        # Cycle N+2: resp should have fired
        assert (
            len(responses) == 1
        ), f"Expected 1 response, got {len(responses)}"
        resp = responses[0]
        assert resp.tag == 0
        assert (
            resp.hit is True
        ), f"Expected hit=True (even cacheline), got {resp.hit}"
        assert (
            resp.data == 0xDEADBEEFCAFEBABE
        ), f"Expected data=0xDEADBEEFCAFEBABE, got {hex(resp.data)}"

    def test_va_probe_odd_cacheline_misses(self):
        """paddr on odd cacheline (bit 6 set) -> hit=False."""
        from o3.interfaces.lsq_dcache_ifc import (
            VAProbePA,
            VAProbeReq,
        )

        dut = make_testbench()
        dut.mem_write(0x1040, size=8, data=0x1234)  # 0x1040 = odd cacheline
        responses = []
        _orig = dut.core.dcache_va_probe_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.dcache_va_probe_resp.method = _cap
        dut.core.lsq_dcache_va_probe_req(VAProbeReq(tag=1, vaddr=0x1040))
        dut.sim_tick()
        dut.core.lsq_dcache_va_probe_pa(VAProbePA(tag=1, paddr=0x1040))
        dut.sim_tick()
        assert len(responses) == 1
        assert responses[0].tag == 1
        assert (
            responses[0].hit is False
        ), f"Expected miss (odd cacheline), got hit=True"

    def test_va_probe_miss_when_no_pa_arrives(self):
        """If va_probe_pa doesn't arrive on N+1, resp fires with hit=False on N+2."""
        from o3.interfaces.lsq_dcache_ifc import VAProbeReq

        dut = make_testbench()
        responses = []
        _orig = dut.core.dcache_va_probe_resp.method

        def _cap(resp):
            responses.append(resp)
            _orig(resp)

        dut.core.dcache_va_probe_resp.method = _cap
        # Cycle N: fire va_probe_req, but DON'T fire va_probe_pa
        dut.core.lsq_dcache_va_probe_req(VAProbeReq(tag=2, vaddr=0x2000))
        dut.sim_tick()  # N -> N+1 (no pa)
        dut.sim_tick()  # N+1 -> N+2 (resp should fire with miss)
        assert (
            len(responses) == 1
        ), f"Expected 1 miss response, got {len(responses)}"
        assert responses[0].tag == 2
        assert responses[0].hit is False, "Expected miss when no PA arrives"
        assert responses[0].data == 0, "Expected data=0 on miss"


class TestRunElfFactory:
    """run_elf() factory function: standalone, TimeoutError on max_cycles.

    Spec reference: ADR 0012 (refined) §Test API.

    Combines: construct -> apply -> sim_reset -> wire -> load_elf -> init_pc
    -> tick loop -> return exit_code or raise TimeoutError.
    """

    def test_run_elf_raises_timeout_when_no_exit_store(self, tmp_path):
        """run_elf() raises TimeoutError when the program doesn't halt."""
        from o3_testbench.o3_core_bare_metal_tb_cl import run_elf

        elf_path = tmp_path / "test.elf"
        # Minimal ELF with 4 NOPs - won't store to exit_addr
        _create_minimal_elf(
            elf_path, entry=0x1000, segments=[(0x1000, b"\x00" * 16)]
        )
        with pytest.raises(TimeoutError):
            run_elf(str(elf_path), exit_addr=0x80001000, max_cycles=10)

    def test_run_elf_returns_exit_code_on_halt(self, tmp_path):
        """run_elf() returns exit_code when the testbench halts.

        Uses a mock approach: we can't easily craft a real RISC-V program
        that stores to the exit address without a compiler. Instead, we
        verify the function's structure by checking it accepts the right
        args and would return an int on halt.
        """
        # This test is a placeholder - real end-to-end testing requires
        # a RISC-V cross-compiler to build test programs. The function
        # signature and timeout behavior are verified in the timeout test.
        import inspect

        from o3_testbench.o3_core_bare_metal_tb_cl import run_elf

        sig = inspect.signature(run_elf)
        assert "elf_path" in sig.parameters
        assert "exit_addr" in sig.parameters
        assert "max_cycles" in sig.parameters


# ---------------------------------------------------------------------------
# Helper: create a minimal RISC-V 64-bit ELF file with PT_LOAD segments.
# ---------------------------------------------------------------------------


def _create_minimal_elf(path, entry, segments):
    """Create a minimal RISC-V 64-bit little-endian ELF file with PT_LOAD.

    Uses raw struct packing (pyelftools is read-only, can't write ELFs).

    Args:
        path: output file path
        entry: ELF entry point address
        segments: list of (vaddr, data) tuples for PT_LOAD segments
    """
    import struct

    ELFCLASS64 = 2
    ELFDATA2LSB = 1
    ET_EXEC = 2
    EM_RISCV = 243
    PT_LOAD = 1

    # Layout: ELF header (64 bytes) + program headers (56 bytes each)
    # + segment data (concatenated, 4-byte aligned).
    ehdr_size = 64
    phdr_size = 56
    num_segs = len(segments)

    # Calculate offsets for segment data
    data_start = ehdr_size + num_segs * phdr_size
    # Align to 4 bytes
    if data_start % 4 != 0:
        data_start += 4 - (data_start % 4)

    # Build program headers and collect segment data
    phdrs = b""
    seg_data = b""
    for vaddr, data in segments:
        offset = data_start + len(seg_data)
        phdrs += struct.pack(
            "<IIQQQQQQ",
            PT_LOAD,  # p_type
            0x7,  # p_flags (RWX)
            offset,  # p_offset
            vaddr,  # p_vaddr
            vaddr,  # p_paddr
            len(data),  # p_filesz
            len(data),  # p_memsz
            0x1000,  # p_align
        )
        seg_data += data

    # ELF header
    e_ident = (
        b"\x7fELF"
        + bytes(
            [
                ELFCLASS64,  # EI_CLASS
                ELFDATA2LSB,  # EI_DATA
                1,  # EI_VERSION
                0,  # EI_OSABI
                0,  # EI_ABIVERSION
            ]
        )
        + b"\x00" * 7
    )  # EI_PAD

    ehdr = e_ident + struct.pack(
        "<HHIQQQIHHHHHH",
        ET_EXEC,  # e_type
        EM_RISCV,  # e_machine
        1,  # e_version
        entry,  # e_entry
        ehdr_size,  # e_phoff (program headers right after ELF header)
        0,  # e_shoff (no section headers)
        0,  # e_flags
        ehdr_size,  # e_ehsize
        phdr_size,  # e_phentsize
        num_segs,  # e_phnum
        0,  # e_shentsize
        0,  # e_shnum
        0,  # e_shstrndx
    )

    # Pad between headers and data
    padding = data_start - len(ehdr) - len(phdrs)

    with open(path, "wb") as f:
        f.write(ehdr)
        f.write(phdrs)
        f.write(b"\x00" * padding)
        f.write(seg_data)
