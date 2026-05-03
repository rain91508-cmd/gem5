"""
PyISA ExecContext Integration for SimplePipelineCL

This module provides an ExecContext implementation that connects
the generated PyISA RISC-V code to the SimplePipelineCL.
"""

from .trace_packet import MemAccess

# Import from pyisa
import sys
import os

# Add pyisa to path
_pyisa_path = os.path.join(os.path.dirname(__file__), 'pyisa')
if _pyisa_path not in sys.path:
    sys.path.insert(0, _pyisa_path)

from pyisa.riscv.runtime import (
    ExecContext as BaseExecContext,
    RiscvISA,
    RV64,
    sext,
    bits,
)

# Import unified_print from utils for debug output
from .utils import unified_print


class PipelineExecContext(BaseExecContext):
    """
    ExecContext implementation that interfaces with SimplePipelineCL.
    
    This allows the generated PyISA instruction code to execute
    using the pipeline's register file and memory interfaces.
    
    Memory Access Strategy:
    - All memory operations (loads/stores/AMO/vector) use gem5 memory system first
    - Local _memory dict serves as cache/fallback for uninitialized reads
    - Writes go to both gem5 memory and local cache
    """
    
    def __init__(self, pipeline, isa=None, bridge=None):
        """
        Args:
            pipeline: SimplePipelineCL instance
            isa: RiscvISA instance (optional, defaults to RV64)
            bridge: Gem5PyO3CPUBridge instance for direct gem5 memory access (optional)
        """
        self.pipeline = pipeline
        self._isa = isa or RiscvISA(RV64)
        self._bridge = bridge  # Reference to gem5 bridge for memory access
        
        # Local memory cache - serves as fallback for reads
        self._memory = {}
        
        # Vector registers (minimal implementation)
        self._vec_regs = {}
        
        # Floating point registers
        self._float_regs = [0] * 32
        
        # CSR state
        self._csr = {}
        
        # PC/NPC
        self._pc = 0
        self._npc = 0
        
        # Vector state
        self._vl = 0
        self._vtype = 0
        self._vlenb = 16  # Default VLEN/8
        
        # Memory access tracking for trace generation
        self._last_mem_access = None
        
        # Deferred execution mode for split-phase memory operations
        # When enabled, mem_read/mem_write return immediately without accessing memory
        # and store the request info for the pipeline to handle asynchronously
        self._deferred_mode = False
        self._deferred_request = None  # Stores (addr, size, is_write, data)
        
        # LR/SC reservation tracking
        self.lr_reservation = None
        
    def set_deferred_mode(self, enabled: bool):
        """Enable/disable deferred execution mode for split-phase memory ops."""
        self._deferred_mode = enabled
        if not enabled:
            self._deferred_request = None
            
    def is_deferred_mode(self) -> bool:
        """Check if deferred execution mode is enabled."""
        return self._deferred_mode
        
    def get_deferred_request(self):
        """Get the deferred memory request (addr, size, is_write, data)."""
        return self._deferred_request
        
    def clear_deferred_request(self):
        """Clear the deferred request after pipeline handles it."""
        self._deferred_request = None
        
    def complete_deferred_load(self, data: int):
        """Complete a deferred load operation with the read data."""
        if self._deferred_request and not self._deferred_request[2]:  # is_write=False
            addr, size, _, _ = self._deferred_request
            # Cache the data
            for i in range(size):
                byte_addr = addr + i
                byte_val = (data >> (i * 8)) & 0xFF
                self._memory[byte_addr] = byte_val
            # Also record as last access
            self._last_mem_access = MemAccess(
                addr=addr, size=size, data=data, is_write=False
            )
            return data
        return 0
        
    def get_last_mem_access(self):
        """Get the last memory access for trace generation."""
        return self._last_mem_access
        
    def clear_last_mem_access(self):
        """Clear the last memory access record."""
        self._last_mem_access = None
        
    def _access_gem5_memory(self, addr: int, size: int, is_write: bool, data: int = 0) -> int:
        """
        Unified memory access method that tries gem5 memory system first.
        
        Args:
            addr: Memory address
            size: Number of bytes to read/write (1, 2, 4, or 8)
            is_write: True for write, False for read
            data: Data to write (for writes only)
            
        Returns:
            For reads: The data read from memory
            For writes: 0 (success) or error code
        """
        addr = addr & 0xFFFFFFFFFFFFFFFF
        
        # Method 1: Try bridge's direct memory access (highest priority - gem5)
        # Uses functional/timing memory access via gem5 bridge
        # NOTE: For stack addresses in SE mode, may need proper memory mapping
        if self._bridge is not None and hasattr(self._bridge, 'pybind_bridge'):
            try:
                import sys
                pybind = sys.modules.get("pyo3_cpu_pybind")
                if pybind is None:
                    import importlib
                    pybind = importlib.import_module("pyo3_cpu_pybind")
                
                # Create memory request
                req = pybind.MemReq()
                req.addr = addr & 0xFFFFFFFFFFFFFFFF
                req.size = size
                req.is_write = is_write
                req.data = data & 0xFFFFFFFFFFFFFFFF
                req.flags = 0
                
                # Send synchronous functional request to gem5
                resp = self._bridge.pybind_bridge.handle_functional_mem_request(req)
                
                if not resp.error:
                    if is_write:
                        # Update local cache with written data
                        for i in range(size):
                            byte_addr = addr + i
                            byte_val = (data >> (i * 8)) & 0xFF
                            self._memory[byte_addr] = byte_val
                        return 0  # Success
                    else:
                        # Return read data and cache it
                        read_data = resp.data & ((1 << (size * 8)) - 1)
                        for i in range(size):
                            byte_addr = addr + i
                            byte_val = (read_data >> (i * 8)) & 0xFF
                            self._memory[byte_addr] = byte_val
                        return read_data
                # If error, fall through to next method
            except Exception as e:
                unified_print(f"GEM5 memory access error: {e}")
                # Fall through to next method
        
        # Method 2: Try pipeline's memory interface (for standalone testing)
        if hasattr(self.pipeline, 'memory'):
            if is_write:
                for i in range(size):
                    byte_addr = addr + i
                    byte_val = (data >> (i * 8)) & 0xFF
                    self.pipeline.memory[byte_addr] = byte_val
                    self._memory[byte_addr] = byte_val
                return 0
            else:
                result = 0
                for i in range(size):
                    byte_addr = addr + i
                    if byte_addr in self.pipeline.memory:
                        result |= (self.pipeline.memory[byte_addr] & 0xFF) << (i * 8)
                    elif byte_addr in self._memory:
                        result |= (self._memory[byte_addr] & 0xFF) << (i * 8)
                return result
        
        # Method 3: Fallback to local memory cache only
        if is_write:
            for i in range(size):
                byte_addr = addr + i
                byte_val = (data >> (i * 8)) & 0xFF
                self._memory[byte_addr] = byte_val
            return 0
        else:
            result = 0
            for i in range(size):
                byte_addr = addr + i
                if byte_addr in self._memory:
                    result |= (self._memory[byte_addr] & 0xFF) << (i * 8)
            return result
    
    def mem_read(self, addr: int, size: int) -> int:
        """
        Read from memory using unified access method.
        
        In normal mode: Tries gem5 memory system first, then falls back to local cache.
        In deferred mode: Stores request info and returns 0 immediately.
                          The pipeline will handle the async request and call
                          complete_deferred_load() when data arrives.
        """
        # Check if we're in deferred mode (split-phase execution)
        if self._deferred_mode:
            # Store the request for the pipeline to handle
            self._deferred_request = (addr & 0xFFFFFFFFFFFFFFFF, size, False, 0)
            # Record as last access (data will be filled in later)
            self._last_mem_access = MemAccess(
                addr=addr, size=size, data=0, is_write=False
            )
            # Return 0 - actual data will come from async response
            return 0
        
        # Normal mode: access memory immediately
        result = self._access_gem5_memory(addr, size, is_write=False)
        # Record memory access for trace
        self._last_mem_access = MemAccess(
            addr=addr, size=size, data=result, is_write=False
        )
        return result
    
    def mem_write(self, addr: int, size: int, value: int) -> None:
        """
        Write to memory using unified access method.
        
        In normal mode: Writes to both gem5 memory and local cache.
        In deferred mode: Stores request info and returns immediately.
                          The pipeline will handle the async request.
        """
        # Clear LR reservation if writing to the same cache line
        if self.lr_reservation is not None:
            cache_line = addr & ~0x3F
            if cache_line == self.lr_reservation:
                self.lr_reservation = None

        # Check if we're in deferred mode (split-phase execution)
        if self._deferred_mode:
            # Store the request for the pipeline to handle
            self._deferred_request = (addr & 0xFFFFFFFFFFFFFFFF, size, True, value & 0xFFFFFFFFFFFFFFFF)
            # Record as last access
            self._last_mem_access = MemAccess(
                addr=addr, size=size, data=value, is_write=True
            )
            # Return immediately - write will happen async
            return
        
        # Normal mode: access memory immediately
        self._access_gem5_memory(addr, size, is_write=True, data=value)
        # Record memory access for trace
        self._last_mem_access = MemAccess(
            addr=addr, size=size, data=value, is_write=True
        )
    
    def read_memory(self, addr: int, size: int) -> int:
        """Alias for mem_read - used by generated code."""
        return self.mem_read(addr, size)
    
    def write_memory(self, addr: int, size: int, value: int) -> None:
        """Alias for mem_write - used by generated code."""
        self.mem_write(addr, size, value)

    def load_reserved(self, addr: int, size: int) -> int:
        """Load with reservation (LR instruction).

        Reads memory and sets a reservation on the cache line.
        In deferred mode, the load is deferred like a normal mem_read.
        """
        value = self.mem_read(addr, size)
        cache_line = addr & ~0x3F
        self.lr_reservation = cache_line
        return value

    def store_conditional(self, addr: int, size: int, value: int) -> bool:
        """Store conditional (SC instruction).

        Stores only if the reservation is still valid.
        In deferred mode, the store is deferred like a normal mem_write.

        Returns:
            True if store succeeded, False otherwise
        """
        cache_line = addr & ~0x3F
        if self.lr_reservation == cache_line:
            self.mem_write(addr, size, value)
            self.lr_reservation = None
            return True
        self.lr_reservation = None
        return False

    def atomic_rmw(self, addr: int, size: int, value: int, op: str) -> int:
        """Atomic read-modify-write operation."""
        old_val = self.mem_read(addr, size)

        if size == 4:
            old_val_signed = old_val & 0xFFFFFFFF
            if old_val_signed & 0x80000000:
                old_val_signed |= ~0xFFFFFFFF
            value_signed = value & 0xFFFFFFFF
            if value_signed & 0x80000000:
                value_signed |= ~0xFFFFFFFF
        else:
            old_val_signed = old_val
            value_signed = value

        if op == 'add':
            new_val = (old_val_signed + value_signed) & 0xFFFFFFFFFFFFFFFF
        elif op == 'swap':
            new_val = value_signed
        elif op == 'xor':
            new_val = old_val_signed ^ value_signed
        elif op == 'or':
            new_val = old_val_signed | value_signed
        elif op == 'and':
            new_val = old_val_signed & value_signed
        elif op == 'min':
            new_val = min(old_val_signed, value_signed)
        elif op == 'max':
            new_val = max(old_val_signed, value_signed)
        elif op == 'minu':
            new_val = min(old_val_signed & 0xFFFFFFFFFFFFFFFF,
                         value_signed & 0xFFFFFFFFFFFFFFFF)
        elif op == 'maxu':
            new_val = max(old_val_signed & 0xFFFFFFFFFFFFFFFF,
                         value_signed & 0xFFFFFFFFFFFFFFFF)
        else:
            new_val = old_val_signed

        self.mem_write(addr, size, new_val)
        return old_val
    
    def get_int_reg(self, idx: int) -> int:
        """Read integer register."""
        if idx == 0:
            return 0
        return self.pipeline.reg_file[idx]
    
    def set_int_reg(self, idx: int, value: int) -> None:
        """Write integer register."""
        if idx != 0:
            self.pipeline.reg_file[idx] = value & 0xFFFFFFFFFFFFFFFF
    
    def get_float_reg(self, idx: int) -> int:
        """Read floating-point register."""
        return self._float_regs[idx]
    
    def set_float_reg(self, idx: int, value: int) -> None:
        """Write floating-point register."""
        self._float_regs[idx] = value & 0xFFFFFFFFFFFFFFFF
    
    def get_vec_reg(self, idx: int) -> bytes:
        """Read vector register."""
        return self._vec_regs.get(idx, bytes(self._vlenb))
    
    def set_vec_reg(self, idx: int, value: bytes) -> None:
        """Write vector register."""
        self._vec_regs[idx] = value
    
    def get_pc(self) -> int:
        """Get current PC."""
        return self._pc
    
    def set_pc(self, pc: int) -> None:
        """Set PC."""
        self._pc = pc & 0xFFFFFFFFFFFFFFFF
    
    def get_npc(self) -> int:
        """Get next PC."""
        return self._npc
    
    def set_npc(self, npc: int) -> None:
        """Set next PC."""
        self._npc = npc & 0xFFFFFFFFFFFFFFFF
    
    def read_csr(self, csr: int) -> int:
        """Read CSR."""
        return self._csr.get(csr, 0)
    
    def write_csr(self, csr: int, value: int) -> None:
        """Write CSR."""
        self._csr[csr] = value & 0xFFFFFFFFFFFFFFFF
    
    def get_vl(self) -> int:
        """Get vector length."""
        return self._vl
    
    def get_vtype(self) -> int:
        """Get vector type."""
        return self._vtype
    
    def get_vlenb(self) -> int:
        """Get VLEN/8."""
        return self._vlenb
    
    def read_vec_element(self, reg_idx: int, elem_idx: int, sew: int) -> int:
        """Read a vector element."""
        vec_data = self._vec_regs.get(reg_idx, bytes(self._vlenb * 8))
        byte_idx = elem_idx * (sew // 8)
        
        if byte_idx + (sew // 8) > len(vec_data):
            return 0
        
        data = 0
        for i in range(sew // 8):
            data |= vec_data[byte_idx + i] << (i * 8)
        
        # Sign extend if needed
        if sew < 64 and data & (1 << (sew - 1)):
            data = sext(data, sew)
        
        return data
    
    def write_vec_element(self, reg_idx: int, elem_idx: int, sew: int, value: int) -> None:
        """Write a vector element."""
        vec_data = bytearray(self._vec_regs.get(reg_idx, bytes(self._vlenb * 8)))
        byte_idx = elem_idx * (sew // 8)
        
        if byte_idx + (sew // 8) > len(vec_data):
            # Extend vector data
            vec_data.extend(bytes(byte_idx + (sew // 8) - len(vec_data)))
        
        for i in range(sew // 8):
            vec_data[byte_idx + i] = (value >> (i * 8)) & 0xFF
        
        self._vec_regs[reg_idx] = bytes(vec_data)
    
    def tcBase(self):
        """Return thread context base."""
        return self
    
    def pcState(self, new_state=None):
        """Get or set PC state."""
        if new_state is None:
            return self._pc
        self._pc = new_state & 0xFFFFFFFFFFFFFFFF
    
    @property
    def isa(self):
        """Get ISA."""
        return self._isa
