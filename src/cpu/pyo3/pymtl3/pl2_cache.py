"""
PyMTL3 Cycle-Level (CL) L2 cache model for PyO3CPU

This module provides the L2 cache interface that connects PyO3CPU
to gem5's memory system through CL caller/callee interfaces.
It multiplexes instruction fetch and data access into a single memory interface.
"""

from pymtl3 import *


class PyO3PL2CacheCL(Component):
    """
    PyMTL3 CL model for PyO3CPU unified memory port (L2 cache interface).

    This component provides cycle-level interface to gem5's memory system
    through CallerIfcCL/CalleeIfcCL interfaces:

    Internal interfaces (from SimplePipelineCL):
    - ifetch_request: CalleeIfcCL - Pipeline requests instruction fetch
    - ifetch_response: CallerIfcCL - PL2 sends instruction to pipeline
    - dmem_request: CalleeIfcCL - Pipeline requests data access
    - dmem_response: CallerIfcCL - PL2 sends data response to pipeline

    External interfaces (to gem5):
    - mem_request: CallerIfcCL - PL2 calls gem5 for memory requests
    - mem_response: CalleeIfcCL - gem5 calls PL2 with responses
    """

    def construct(s):
        """Initialize memory port with CL interfaces"""

        # Instruction fetch interfaces (from SimplePipelineCL)
        # Callee - Pipeline calls PL2 to request instruction fetch
        def ifetch_req_method(req_dict):
            s.handle_ifetch_request(req_dict)

        def ifetch_req_rdy():
            return s.ifetch_req_ready

        s.ifetch_request = CalleeIfcCL(
            method=ifetch_req_method, rdy=ifetch_req_rdy
        )

        # Caller - PL2 calls pipeline with instruction response
        s.ifetch_response = CallerIfcCL(Type=None)  # arg: resp_dict

        # Data memory interfaces (from SimplePipelineCL)
        # Callee - Pipeline calls PL2 to request data access
        def dmem_req_method(req_dict):
            s.handle_dmem_request(req_dict)

        def dmem_req_rdy():
            return s.dmem_req_ready

        s.dmem_request = CalleeIfcCL(method=dmem_req_method, rdy=dmem_req_rdy)

        # Caller - PL2 calls pipeline with data response
        s.dmem_response = CallerIfcCL(Type=None)  # arg: resp_dict

        # External memory interfaces (to gem5)
        # Caller - PL2 calls gem5 to initiate memory request
        s.mem_request = CallerIfcCL(
            Type=None
        )  # arg: req_dict, returns: resp_dict

        # Callee - gem5 calls PL2 with memory response
        def mem_resp_method(resp_dict):
            s.handle_mem_response(resp_dict)

        def mem_resp_rdy():
            return s.mem_resp_ready

        s.mem_response = CalleeIfcCL(method=mem_resp_method, rdy=mem_resp_rdy)

        # Internal state (native Python types)
        s.pending_requests = (
            {}
        )  # addr -> {'type': 'ifetch'|'dmem', 'info': ...}
        s.ifetch_req_ready = True  # Ready to accept ifetch requests
        s.dmem_req_ready = True  # Ready to accept dmem requests
        s.mem_resp_ready = True  # Ready to accept memory responses

        # Arbitration state
        s.last_served = "ifetch"  # Last served request type (for round-robin)

        @update_ff
        def up_state():
            """Update state machine for memory port"""
            if s.reset:
                s.pending_requests = {}
                s.ifetch_req_ready = True
                s.dmem_req_ready = True
                s.mem_resp_ready = True
                s.last_served = "ifetch"

    def handle_ifetch_request(s, req_dict):
        """
        Handle instruction fetch request from pipeline.
        Called by SimplePipelineCL through CalleeIfcCL.

        Args:
            req_dict: dict with keys 'addr'
        """
        addr = int(req_dict.get("addr", 0)) & 0xFFFFFFFFFFFFFFFF

        # Always add to pending first (so we know how to route the response)
        s.pending_requests[addr] = {"type": "ifetch", "addr": addr}

        # Forward to gem5 memory
        if s.mem_request.rdy():
            mem_req = {
                "addr": addr,
                "size": 4,  # 4 bytes for instruction
                "is_write": False,
                "is_fetch": True,
                "data": 0,
                "flags": 0,
            }
            resp = s.mem_request(mem_req)
            # If request was not accepted (needs retry), keep it in pending
            # Response will come back async via handle_mem_response
            if resp.get("error", False):
                # Request needs retry - will be retried
                pass
        else:
            # Memory not ready - will be retried
            pass

    def handle_dmem_request(s, req_dict):
        """
        Handle data memory request from pipeline.
        Called by SimplePipelineCL through CalleeIfcCL.

        Args:
            req_dict: dict with keys 'addr', 'is_write', 'data', 'size'
        """
        addr = int(req_dict.get("addr", 0)) & 0xFFFFFFFFFFFFFFFF
        is_write = req_dict.get("is_write", False)
        data = req_dict.get("data", 0)
        size = req_dict.get("size", 8)  # Default 8 bytes

        # Always add to pending first (so we know how to route the response)
        s.pending_requests[addr] = {
            "type": "dmem",
            "addr": addr,
            "is_write": is_write,
            "size": size,
        }

        # Forward to gem5 memory
        if s.mem_request.rdy():
            mem_req = {
                "addr": addr,
                "size": size,
                "is_write": is_write,
                "is_fetch": False,
                "data": data,
                "flags": 0,
            }
            resp = s.mem_request(mem_req)
            # If request was not accepted (needs retry), keep it in pending
            # Response will come back async via handle_mem_response
            if resp.get("error", False):
                # Request needs retry - will be retried
                pass
        else:
            # Memory not ready - will be retried
            pass

    def handle_mem_response(s, resp_dict):
        """
        Handle memory response from gem5 C++.
        Called by gem5 through CalleeIfcCL.

        Args:
            resp_dict: dict with keys 'addr', 'data', 'latency', 'error'
        """
        addr = int(resp_dict.get("addr", 0)) & 0xFFFFFFFFFFFFFFFF

        # Find and remove pending request
        pending = s.pending_requests.pop(addr, None)

        if pending is None:
            # No pending request for this address
            return

        req_type = pending.get("type", "ifetch")

        # Route response to appropriate interface
        if req_type == "ifetch":
            # Send instruction to pipeline
            if s.ifetch_response.rdy():
                s.ifetch_response(resp_dict)
        else:  # dmem
            # Send data to pipeline
            if s.dmem_response.rdy():
                s.dmem_response(resp_dict)

    def mem_response_rdy(s):
        """
        Check if mem_response is ready to accept a call.
        Called by PyMTL3 CL framework.

        Returns:
            True if ready to accept memory response
        """
        return s.mem_resp_ready
