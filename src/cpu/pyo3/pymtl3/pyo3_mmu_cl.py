"""
PyMTL3 Cycle-Level (CL) MMU component for PyO3CPU

This component handles virtual-to-physical address translation
by calling into C++ gem5 MMU through the pybind bridge.

It provides a pure translation service — it does NOT forward
memory requests. The core translates addresses here, then sends
the translated physical address directly to PL2.

Request/response interfaces use seqnum to match responses to
requests, enabling future multi-cycle translation (TLB misses).
"""

from pymtl3 import *

from .utils import unified_print


class PyO3MMUCL(Component):
    """
    PyMTL3 CL model for PyO3CPU MMU (address translation unit).

    Interfaces facing the core (SimplePipelineCL):
    - ifetch_request: CalleeIfcCL - Core requests ifetch address translation
    - ifetch_response: CallerIfcCL - MMU sends translation result to core
    - dmem_request: CalleeIfcCL - Core requests data address translation
    - dmem_response: CallerIfcCL - MMU sends translation result to core
    """

    def construct(s, bridge=None):
        s.bridge = bridge

        def ifetch_req_method(req_dict):
            s.handle_ifetch_translation(req_dict)

        def ifetch_req_rdy():
            return s.ifetch_req_ready

        s.ifetch_request = CalleeIfcCL(
            method=ifetch_req_method, rdy=ifetch_req_rdy
        )

        s.ifetch_response = CallerIfcCL(Type=None)

        def dmem_req_method(req_dict):
            s.handle_dmem_translation(req_dict)

        def dmem_req_rdy():
            return s.dmem_req_ready

        s.dmem_request = CalleeIfcCL(method=dmem_req_method, rdy=dmem_req_rdy)

        s.dmem_response = CallerIfcCL(Type=None)

        s.ifetch_req_ready = True
        s.dmem_req_ready = True

        @update_ff
        def up_state():
            if s.reset:
                s.ifetch_req_ready = True
                s.dmem_req_ready = True

    def _get_pybind_bridge(s):
        if s.bridge and s.bridge.pybind_bridge:
            return s.bridge.pybind_bridge
        return None

    def _translate_address(s, vaddr, size, is_write, is_fetch):
        pybind = s._get_pybind_bridge()
        if pybind is None:
            return {"paddr": vaddr, "fault": True, "fault_name": "NoBridge"}

        try:
            import sys

            module = sys.modules.get("pyo3_cpu_pybind")
            if module is None:
                import importlib

                module = importlib.import_module("pyo3_cpu_pybind")

            req = module.TlbReq()
            req.vaddr = int(vaddr) & 0xFFFFFFFFFFFFFFFF
            req.size = int(size)
            req.is_write = bool(is_write)
            req.is_fetch = bool(is_fetch)

            resp = pybind.translate_address(req)
            return {
                "paddr": resp.paddr,
                "fault": resp.fault,
                "fault_name": resp.fault_name,
            }
        except Exception as e:
            unified_print(f"[PyO3MMUCL] translate_address error: {e}")
            return {"paddr": vaddr, "fault": True, "fault_name": str(e)}

    def handle_ifetch_translation(s, req_dict):
        vaddr = int(req_dict.get("addr", 0)) & 0xFFFFFFFFFFFFFFFF
        size = int(req_dict.get("size", 4))
        seqnum = int(req_dict.get("seqnum", 0))

        unified_print(
            f"[PyO3MMUCL] ifetch translate: vaddr={vaddr:x} seq={seqnum}"
        )

        result = s._translate_address(vaddr, size, False, True)

        if result["fault"]:
            unified_print(
                f"[PyO3MMUCL] ifetch translation fault: vaddr={vaddr:x} "
                f"fault={result['fault_name']} seq={seqnum}"
            )
        else:
            unified_print(
                f"[PyO3MMUCL] ifetch translated: vaddr={vaddr:x} -> "
                f"paddr={result['paddr']:x} seq={seqnum}"
            )

        if s.ifetch_response.rdy():
            s.ifetch_response(
                {
                    "paddr": result["paddr"],
                    "fault": result["fault"],
                    "fault_name": result["fault_name"],
                    "seqnum": seqnum,
                }
            )

    def handle_dmem_translation(s, req_dict):
        vaddr = int(req_dict.get("addr", 0)) & 0xFFFFFFFFFFFFFFFF
        size = int(req_dict.get("size", 8))
        is_write = bool(req_dict.get("is_write", False))
        seqnum = int(req_dict.get("seqnum", 0))

        unified_print(
            f"[PyO3MMUCL] dmem translate: vaddr={vaddr:x} "
            f"size={size} is_write={is_write} seq={seqnum}"
        )

        result = s._translate_address(vaddr, size, is_write, False)

        if result["fault"]:
            unified_print(
                f"[PyO3MMUCL] dmem translation fault: vaddr={vaddr:x} "
                f"fault={result['fault_name']} seq={seqnum}"
            )
        else:
            unified_print(
                f"[PyO3MMUCL] dmem translated: vaddr={vaddr:x} -> "
                f"paddr={result['paddr']:x} seq={seqnum}"
            )

        if s.dmem_response.rdy():
            s.dmem_response(
                {
                    "paddr": result["paddr"],
                    "fault": result["fault"],
                    "fault_name": result["fault_name"],
                    "seqnum": seqnum,
                }
            )
