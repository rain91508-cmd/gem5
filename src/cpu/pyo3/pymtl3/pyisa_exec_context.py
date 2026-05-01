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
        # NOTE: Currently disabled due to unmapped stack addresses in SE mode
        # The functional memory access via PortProxy fails for stack addresses
        # that are not backed by physical memory in the gem5 memory system.
        # TODO: Re-enable once memory mapping is properly configured
        if False and self._bridge is not None and hasattr(self._bridge, 'pybind_bridge'):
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
        Tries gem5 memory system first, then falls back to local cache.
        """
        return self._access_gem5_memory(addr, size, is_write=False)
    
    def mem_write(self, addr: int, size: int, value: int) -> None:
        """
        Write to memory using unified access method.
        Writes to both gem5 memory and local cache.
        """
        self._access_gem5_memory(addr, size, is_write=True, data=value)
    
    def read_memory(self, addr: int, size: int) -> int:
        """Alias for mem_read - used by generated code."""
        return self.mem_read(addr, size)
    
    def write_memory(self, addr: int, size: int, value: int) -> None:
        """Alias for mem_write - used by generated code."""
        self.mem_write(addr, size, value)
    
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
