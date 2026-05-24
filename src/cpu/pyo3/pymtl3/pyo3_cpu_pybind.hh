#ifndef __CPU_PYO3_PYMTL3_PYO3_CPU_PYBIND_HH__
#define __CPU_PYO3_PYMTL3_PYO3_CPU_PYBIND_HH__

#include "cpu/pyo3/pyo3_cpu.hh"
#include "pybind11/functional.h"
#include "pybind11/pybind11.h"
#include "pybind11/stl.h"

namespace gem5
{

/**
 * Bridge class between gem5 C++ PyO3CPU and PyMTL3 CL model.
 *
 * This class provides pybind11-exposed methods that allow PyMTL3
 * to interact with the C++ CPU model.
 */
class PyO3CPUPyBindBridge
{
  public:
    PyO3CPUPyBindBridge(PyO3CPU *cpu);
    ~PyO3CPUPyBindBridge();

    // Memory interface structures
    struct MemReq
    {
        uint64_t addr;
        uint64_t data;
        uint8_t size;
        bool is_write;
        bool is_fetch;
        uint16_t flags;
    };

    struct MemResp
    {
        uint64_t data;
        uint16_t latency;
        bool error;
    };

    struct TlbReq
    {
        uint64_t vaddr;
        uint64_t size;
        bool is_write;
        bool is_fetch;
    };

    struct TlbResp
    {
        uint64_t paddr;
        bool fault;
        std::string fault_name;
    };

    // Memory interface methods (called from PyMTL3)
    MemResp handleMemRequest(const MemReq &req);
    MemResp handleFunctionalMemRequest(const MemReq &req);
    bool memRequestReady() const;

    // Address translation (called from PyMTL3 MMU component)
    TlbResp translateAddress(const TlbReq &req);

    // Instruction fetch interface (placeholder)
    uint64_t fetchInstruction(uint64_t pc);
    bool fetchReady() const;

    // Execute interface (placeholder)
    uint64_t executeInstruction(uint64_t inst);
    bool executeReady() const;

    // Tick the CPU (placeholder - called from PyMTL3 @update_ff)
    void tick();

    // Get/set CPU state (placeholders)
    uint64_t getPC() const;
    void setPC(uint64_t pc);
    uint64_t getReg(int idx) const;
    void setReg(int idx, uint64_t val);

    // Connect checker CPU to receive trace packets
    void connectCheckerCPU(pybind11::object checker_cpu);

    // Execute syscall by delegating to C++ workload implementation
    // Synchronizes register state between Python and C++ sides
    pybind11::dict executeSyscall(uint64_t syscall_num,
                                   pybind11::dict reg_file);

  private:
    PyO3CPU *cpu;
};

// pybind11 module initialization
void pyo3_cpu_pybind_init(pybind11::module_ &m);

} // namespace gem5

#endif // __CPU_PYO3_PYMTL3_PYO3_CPU_PYBIND_HH__
