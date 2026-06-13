"""
Bridge between gem5 C++ PyO3CPU and PyMTL3 CL model.

This module provides the integration layer that connects the C++ CPU
with the PyMTL3 cycle-level model through pybind11.
"""

import os
import sys

# Add pyisa paths before any other imports
# This must happen before importing riscv_executor_pyisa
_pymtl3_dir = os.path.dirname(__file__)
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)
_pyisa_out_path = os.path.join(_pymtl3_dir, "pyisa", "out")
if _pyisa_out_path not in sys.path:
    sys.path.insert(0, _pyisa_out_path)

from .pl2_cache import PyO3PL2CacheCL

# Import PyMTL3 model
from .pyo3_cpu_cl import PyO3CPUCL
from .simple_pipeline_types import (
    MemRequest,
    MemResponse,
)

# Import shared utilities
from .utils import (
    set_global_bridge,
    unified_print,
)


class CheckerCPUWrapper:
    """
    Wrapper for PyO3CheckerCPU SimObject to expose process_trace_packet method.

    The gem5 SimObject system doesn't expose C++ methods to Python by default.
    This wrapper uses the pybind11 helper function to call the C++ method.
    """

    def __init__(self, checker_cpu):
        """
        Args:
            checker_cpu: The PyO3CheckerCPU SimObject
        """
        self.checker_cpu = checker_cpu
        # Import the pybind module
        try:
            import pyo3_cpu_pybind

            self.pybind = pyo3_cpu_pybind
        except ImportError:
            self.pybind = None

    def process_trace_packet(self, trace_dict):
        """
        Process a trace packet on the checker CPU.

        Args:
            trace_dict: Dictionary containing trace packet information
        """
        if self.pybind is not None:
            self.pybind.process_trace_packet_on_checker(
                self.checker_cpu, trace_dict
            )
        else:
            # Fallback: try to call method directly (won't work for SimObject)
            raise RuntimeError("pyo3_cpu_pybind module not available")


class MemRequestHandler:
    """
    Handler for memory requests from PyMTL3 to gem5 C++.

    This replaces the CallerIfcCL for mem_request and directly
    calls into the C++ gem5 CPU to handle memory requests.
    """

    def __init__(self, bridge):
        """
        Args:
            bridge: The Gem5PyO3CPUBridge instance
        """
        self.bridge = bridge
        self._rdy = True
        # Queue for pending memory responses (from C++)
        self.pending_responses = []

    def __call__(self, req):
        """Handle memory request from PyMTL3"""
        cycle = self.bridge.tick_count
        addr = req.addr
        size = req.size
        is_write = req.is_write
        is_fetch = req.is_fetch
        data = req.data

        # Log the call
        if self.bridge.debug:
            self.bridge.unified_print(
                f"[PyMTL3->mem_request] cycle={cycle}, addr={addr:x}, size={size}, is_write={is_write}, is_fetch={is_fetch}"
            )

        # Call C++ to send the memory request via pybind11 bridge
        # The response will come back asynchronously via handle_mem_response
        if self.bridge.pybind_bridge:
            try:
                # Get the pybind module from sys.modules (already loaded by gem5)
                import sys

                pybind = sys.modules.get("pyo3_cpu_pybind")
                if pybind is None:
                    # Try direct import
                    import importlib

                    pybind = importlib.import_module("pyo3_cpu_pybind")

                # Mask address and data to 64-bit unsigned to prevent pybind11 conversion errors
                addr_u64 = int(addr) & 0xFFFFFFFFFFFFFFFF
                data_u64 = int(data) & 0xFFFFFFFFFFFFFFFF

                cpp_req = pybind.MemReq()
                cpp_req.addr = addr_u64
                cpp_req.size = size
                cpp_req.is_write = is_write
                cpp_req.is_fetch = is_fetch
                cpp_req.data = data_u64
                cpp_req.flags = 0

                # Send async request to gem5 memory system
                # Response will come back via handle_mem_response
                self.bridge.pybind_bridge.handle_mem_request(cpp_req)
            except Exception as e:
                if self.bridge.debug:
                    self.bridge.unified_print(
                        f"[PyMTL3->mem_request] Error: {e}"
                    )
                return MemResponse(addr=addr, data=0, latency=1, error=True)

        # Return immediate dummy response (actual response comes async)
        return MemResponse(addr=addr, data=0, latency=1, error=False)

    def rdy(self):
        """Check if ready to accept requests"""
        return self._rdy

    def add_response(self, resp_dict):
        """Add a memory response from C++ to be processed"""
        if isinstance(resp_dict, MemResponse):
            self.pending_responses.append(resp_dict)
        else:
            self.pending_responses.append(MemResponse.from_dict(resp_dict))

    def process_pending_responses(self):
        """Process pending memory responses and send to pipeline"""
        if not self.pending_responses:
            return

        # Send all pending responses to the pipeline
        for resp in self.pending_responses:
            if self.bridge.debug:
                self.bridge.unified_print(
                    f"[PyMTL3->mem_response] addr={resp.addr:x}, data={resp.data:08x}"
                )
            # Call the pl2's response handler (which routes to the pipeline)
            if self.bridge.pymtl3_model and hasattr(
                self.bridge.pymtl3_model, "pl2"
            ):
                if hasattr(
                    self.bridge.pymtl3_model.pl2, "handle_mem_response"
                ):
                    self.bridge.pymtl3_model.pl2.handle_mem_response(resp)

        # Clear processed responses
        self.pending_responses = []


class TraceRequestHandler:
    """
    Handler for trace requests from PyMTL3 pipeline to checker CPU.

    This captures trace packets from committed instructions and forwards
    them to a checker CPU for verification.
    """

    def __init__(self, bridge):
        """
        Args:
            bridge: The Gem5PyO3CPUBridge instance
        """
        self.bridge = bridge
        self._rdy = True
        self.trace_buffer = []  # Buffer for trace packets
        self.checker_cpu = None  # Will be set when checker CPU is connected

    def __call__(self, trace_dict):
        """
        Handle trace packet from PyMTL3 pipeline.

        Args:
            trace_dict: Dictionary containing trace packet data
        """
        cycle = self.bridge.tick_count

        # Add cycle information to trace packet
        trace_dict["cycle"] = cycle

        # Log the trace (always show when checker is connected)
        pc = trace_dict.get("pc", 0)
        opcode = trace_dict.get("opcode", 0)
        rd = trace_dict.get("rd", 0)
        mem_accesses = trace_dict.get("mem_accesses", [])
        load_data_str = ""
        if mem_accesses and not mem_accesses[0].get("is_write", False):
            load_data = mem_accesses[0].get("data", 0)
            load_data_str = f" load_data={load_data:x}"

        checker_status = "[CHECKER]" if self.checker_cpu is not None else ""
        self.bridge.unified_print(
            f"[PyMTL3->trace] cycle={cycle}, pc={pc:x}, op={opcode:02x}, rd={rd}{load_data_str} {checker_status}"
        )

        # Buffer the trace packet
        self.trace_buffer.append(trace_dict)

        # Forward to checker CPU if connected
        if self.checker_cpu is not None:
            try:
                self.checker_cpu.process_trace_packet(trace_dict)
                self.bridge.unified_print(
                    f"[PyMTL3->trace] Checker comparison DONE for pc={pc:x}"
                )
            except Exception as e:
                self.bridge.unified_print(
                    f"[PyMTL3->trace] ERROR forwarding to checker: {e}"
                )

        return True

    def rdy(self):
        """Check if ready to accept trace packets"""
        return self._rdy

    def set_checker_cpu(self, checker_cpu):
        """
        Connect a checker CPU to receive trace packets.

        Args:
            checker_cpu: PyO3CheckerCPU SimObject or wrapper with process_trace_packet method
        """
        # Wrap the checker CPU to provide process_trace_packet method
        self.checker_cpu = CheckerCPUWrapper(checker_cpu)
        self.bridge.unified_print(
            f"[PyMTL3->trace] Checker CPU connected: {checker_cpu}"
        )

        # Process any buffered trace packets
        if self.trace_buffer:
            self.bridge.unified_print(
                f"[PyMTL3->trace] Processing {len(self.trace_buffer)} buffered traces"
            )
            for trace_dict in self.trace_buffer:
                try:
                    self.checker_cpu.process_trace_packet(trace_dict)
                except Exception as e:
                    self.bridge.unified_print(
                        f"[PyMTL3->trace] Error forwarding buffered trace: {e}"
                    )
            self.trace_buffer = []

    def get_trace_buffer(self):
        """Get the current trace buffer"""
        return self.trace_buffer

    def clear_trace_buffer(self):
        """Clear the trace buffer"""
        self.trace_buffer = []


class Gem5PyO3CPUBridge:
    """
    Bridge class that connects gem5 C++ PyO3CPU with PyMTL3 CL model.

    This class:
    1. Creates a PyMTL3 PyO3CPUCL model
    2. Provides tick counter synchronized with gem5
    3. Provides unified print function that outputs through gem5
    4. Handles memory request/response between PyMTL3 and gem5
    5. Wraps CallerIfcCL interfaces for proper logging/interception
    """

    def __init__(self, gem5_cpu, cpp_print_fn=None, debug=False, initial_pc=0,
                 use_phased_execution=False):
        """
        Args:
            gem5_cpu: The gem5 C++ PyO3CPU object
            cpp_print_fn: C++ function to print to gem5's stdout
            debug: Enable debug logging
            initial_pc: Initial program counter from ELF entry point
            use_phased_execution: If True, use three-phase execute_phased()
                                  instead of monolithic execute()
        """
        self.gem5_cpu = gem5_cpu
        self.cpp_print_fn = cpp_print_fn
        self.debug = debug
        self.initial_pc = initial_pc
        self.use_phased_execution = use_phased_execution

        # Tick counter - synchronized with gem5 C++ tick
        self.tick_count = 0

        # Create PyMTL3 model
        self.pymtl3_model = None
        self.pybind_bridge = None

    def create_pymtl3_model(self):
        """Create and return the PyMTL3 CL model with wrapped interfaces"""
        # Add pyisa parent path to sys.path before creating the model
        # Note: We need the PARENT of pyisa, not pyisa itself
        import os
        import sys

        pymtl3_dir = os.path.dirname(__file__)
        if pymtl3_dir not in sys.path:
            sys.path.insert(0, pymtl3_dir)
            self.unified_print(f"Added pymtl3 path: {pymtl3_dir}")

        # Create the pybind11 bridge to C++
        if self.gem5_cpu:
            try:
                # Get the pybind module from sys.modules (already loaded by gem5)
                pybind = sys.modules.get("pyo3_cpu_pybind")
                if pybind is None:
                    # Try direct import
                    import importlib

                    pybind = importlib.import_module("pyo3_cpu_pybind")

                self.pybind_bridge = pybind.PyO3CPUPyBindBridge(self.gem5_cpu)
                self.unified_print("PyO3CPUPyBindBridge created successfully")
            except Exception as e:
                self.unified_print(
                    f"Failed to create PyO3CPUPyBindBridge: {e}"
                )
                self.pybind_bridge = None
        else:
            self.pybind_bridge = None

        # Create model with bridge reference for gem5 memory access
        self.pymtl3_model = PyO3CPUCL(bridge=self,
                                       use_phased_execution=self.use_phased_execution)

        # Elaborate the model to instantiate subcomponents
        self.pymtl3_model.elaborate()

        # Set global bridge reference for unified_print
        set_global_bridge(self)

        # Replace the mem_request CallerIfcCL with our handler
        # This allows PyMTL3 to call into gem5 C++ for memory requests
        self.pymtl3_model.pl2.mem_request = MemRequestHandler(self)

        # Create and connect trace request handler
        self.trace_handler = TraceRequestHandler(self)
        self.pymtl3_model.core.trace_request = self.trace_handler

        # Apply default passes for simulation
        from pymtl3.passes import DefaultPassGroup

        self.pymtl3_model.apply(DefaultPassGroup())

        # Set the initial PC from the ELF entry point
        if self.initial_pc != 0:
            self.pymtl3_model.set_pc(self.initial_pc)
            self.unified_print(f"Initial PC set to {self.initial_pc:x}")

        return self.pymtl3_model

    def sync_registers_from_thread_context(self):
        """Sync registers from gem5 ThreadContext to PyMTL3 model.

        This is called after the process is initialized to get the initial
        register values (especially the stack pointer x2).
        """
        if self.pybind_bridge and self.pymtl3_model:
            self.unified_print(f"Syncing registers from ThreadContext...")
            for i in range(32):
                reg_val = self.pybind_bridge.get_reg(i)
                if reg_val != 0:
                    self.unified_print(f"  x{i} = {reg_val:x}")
                    self.pymtl3_model.set_reg(i, reg_val)
                    if i == 2:  # Stack pointer
                        self.unified_print(
                            f"Stack pointer (x2) initialized to {reg_val:x}"
                        )
            # Verify x2 was set
            x2_val = self.pybind_bridge.get_reg(2)
            self.unified_print(f"Verified x2 in ThreadContext: {x2_val:x}")

    def execute_syscall(self, syscall_num, reg_file):
        """Execute a syscall by delegating to C++ workload implementation.

        Synchronizes register state between Python and C++ sides,
        calls the existing EmuLinux syscall handler, and returns
        the results back to Python.

        Args:
            syscall_num: The syscall number (from a7 register)
            reg_file: Dictionary mapping register indices to values

        Returns:
            Dictionary with keys: result, halted, next_pc, updated_regs
        """
        if self.pybind_bridge and hasattr(
            self.pybind_bridge, "execute_syscall"
        ):
            return self.pybind_bridge.execute_syscall(syscall_num, reg_file)
        return None

    def tick(self, gem5_tick):
        """
        Advance one cycle - called by gem5 C++.

        Args:
            gem5_tick: Current tick count from gem5 C++
        """
        self.tick_count = gem5_tick

        # Process pending memory responses first
        # This delivers memory responses to the pipeline before it ticks
        if hasattr(self.pymtl3_model, "pl2") and hasattr(
            self.pymtl3_model.pl2, "mem_request"
        ):
            mem_handler = self.pymtl3_model.pl2.mem_request
            if isinstance(mem_handler, MemRequestHandler):
                mem_handler.process_pending_responses()

        # Call PyMTL3 simulation tick if model exists
        # This executes all @update_ff blocks in the PyMTL3 model
        if self.pymtl3_model is not None:
            try:
                self.pymtl3_model.sim_tick()
            except Exception as e:
                unified_print(
                    f"[Gem5PyO3CPUBridge] Error in PyMTL3 sim_tick: {e}"
                )

    def unified_print(self, *args, **kwargs):
        """
        Unified print function that outputs through gem5's stdout.
        Automatically prepends current tick count.
        Only prints if debug mode is enabled.

        Usage:
            bridge.unified_print("Hello", "world")
            # Output: [tick 1234] Hello world
        """
        if not self.debug:
            return

        msg = " ".join(str(arg) for arg in args)
        formatted_msg = f"[tick {self.tick_count}] {msg}"

        if self.cpp_print_fn:
            # Pass to C++ for output
            self.cpp_print_fn(formatted_msg)
        else:
            # Fallback to Python print
            print(formatted_msg, **kwargs)

    def handle_mem_response(self, resp_dict):
        """
        Handle memory response from gem5 C++.
        Called by gem5, queues response to be processed on next tick.

        Args:
            resp_dict: dict from C++ pybind11 with keys 'addr', 'data', 'latency', 'error'
        """
        # Convert dict to MemResponse dataclass
        if isinstance(resp_dict, MemResponse):
            resp = resp_dict
        else:
            resp = MemResponse.from_dict(resp_dict)

        # Queue the response in the mem_request handler
        # It will be processed on the next tick
        if self.pymtl3_model and hasattr(self.pymtl3_model, "pl2"):
            mem_handler = self.pymtl3_model.pl2.mem_request
            if isinstance(mem_handler, MemRequestHandler):
                mem_handler.add_response(resp)

    def set_pc(self, pc):
        """
        Set the program counter in the Python model.
        Called from C++ during activateContext.

        Args:
            pc: The initial program counter value (entry point)
        """
        if self.pymtl3_model:
            try:
                self.pymtl3_model.set_pc(pc)
                self.unified_print(f"PC set to {pc:x} in Python model")
            except Exception as e:
                self.unified_print(f"Failed to set PC in Python model: {e}")
        else:
            self.unified_print(
                f"Cannot set PC: Python model not initialized yet"
            )

    def get_reg(self, idx):
        """Get register value"""
        return 0

    def set_reg(self, idx, val):
        """Set register value in the Python model"""
        if self.pymtl3_model:
            try:
                self.pymtl3_model.set_reg(idx, val)
            except Exception as e:
                self.unified_print(
                    f"Failed to set register x{idx} in Python model: {e}"
                )

    def is_halted(self):
        """
        Check if the CPU is halted (e.g., after sys_exit syscall).

        Returns:
            True if the CPU has halted, False otherwise
        """
        if self.pymtl3_model and hasattr(self.pymtl3_model, "core"):
            try:
                return self.pymtl3_model.core.halted
            except Exception as e:
                self.unified_print(f"Error checking halted state: {e}")
                return False
        return False

    def connect_checker_cpu(self, checker_cpu):
        """
        Connect a checker CPU to receive trace packets.

        The checker CPU should have a process_trace_packet method that
        accepts trace packet dictionaries.

        Args:
            checker_cpu: Object with process_trace_packet(trace_dict) method
        """
        if hasattr(self, "trace_handler"):
            self.trace_handler.set_checker_cpu(checker_cpu)
            self.unified_print("Checker CPU connected to trace handler")
        else:
            self.unified_print(
                "Cannot connect checker CPU: trace handler not initialized"
            )

    def get_trace_buffer(self):
        """Get the current trace buffer for debugging"""
        if hasattr(self, "trace_handler"):
            return self.trace_handler.get_trace_buffer()
        return []

    def clear_trace_buffer(self):
        """Clear the trace buffer"""
        if hasattr(self, "trace_handler"):
            self.trace_handler.clear_trace_buffer()


def create_pymtl3_cpu(gem5_cpu, cpp_print_fn=None, debug=False, initial_pc=0,
                      use_phased_execution=False):
    """
    Factory function to create a PyMTL3 CPU model connected to gem5.

    Args:
        gem5_cpu: The gem5 C++ PyO3CPU object
        cpp_print_fn: C++ function to print to gem5's stdout
        debug: Enable debug logging
        initial_pc: Initial program counter from ELF entry point
        use_phased_execution: If True, use three-phase execute_phased()

    Returns:
        Tuple of (Gem5PyO3CPUBridge, PyO3CPUCL)
    """
    bridge = Gem5PyO3CPUBridge(gem5_cpu, cpp_print_fn, debug, initial_pc,
                                use_phased_execution=use_phased_execution)
    pymtl3_model = bridge.create_pymtl3_model()
    return bridge, pymtl3_model
