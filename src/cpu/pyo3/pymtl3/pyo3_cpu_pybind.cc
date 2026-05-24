#include "cpu/pyo3/pymtl3/pyo3_cpu_pybind.hh"

#include "arch/riscv/regs/int.hh"
#include "cpu/pyo3/checker_cpu.hh"
#include "cpu/pyo3/pyo3_cpu.hh"
#include "mem/packet.hh"
#include "mem/port_proxy.hh"
#include "mem/request.hh"
#include "pybind11/functional.h"
#include "pybind11/pybind11.h"
#include "pybind11/stl.h"
#include "python/pybind_init.hh"
#include "sim/process.hh"
#include "sim/se_signal.hh"

namespace gem5
{

PyO3CPUPyBindBridge::PyO3CPUPyBindBridge(PyO3CPU *_cpu) : cpu(_cpu)
{}

PyO3CPUPyBindBridge::~PyO3CPUPyBindBridge()
{}

PyO3CPUPyBindBridge::TlbResp
PyO3CPUPyBindBridge::translateAddress(const TlbReq &req)
{
    TlbResp resp;
    resp.paddr = req.vaddr;
    resp.fault = false;
    resp.fault_name = "";

    if (cpu) {
        PyO3CPU::TranslateResult result = cpu->translateAddress(
            req.vaddr, req.size, req.is_write, req.is_fetch);
        resp.paddr = result.paddr;
        resp.fault = result.fault;
        resp.fault_name = result.fault_name;
    } else {
        resp.fault = true;
        resp.fault_name = "NoCPU";
    }

    return resp;
}

PyO3CPUPyBindBridge::MemResp
PyO3CPUPyBindBridge::handleMemRequest(const MemReq &req)
{
    // Async memory access - sends request to gem5 memory system
    // Response comes back later via handleMemResponse
    MemResp resp;
    resp.data = 0;
    resp.latency = 1;
    resp.error = false;

    if (cpu) {
        // Send the request to gem5's memory system
        // The response will come back asynchronously through
        // PyO3CPU::recvTimingResp -> handleMemResponse
        cpu->sendMemRequest(req.addr, req.size, req.is_write, req.data,
                            req.is_fetch);
    } else {
        resp.error = true;
    }

    return resp;
}

PyO3CPUPyBindBridge::MemResp
PyO3CPUPyBindBridge::handleFunctionalMemRequest(const MemReq &req)
{
    // Synchronous functional memory access using PortProxy
    // This is used by the PyISA executor for load/store instructions
    MemResp resp;
    resp.data = 0;
    resp.latency = 1;
    resp.error = false;

    if (cpu) {
        ThreadContext *tc = cpu->getThreadContext(0);
        if (tc) {
            try {
                // Create a PortProxy from the ThreadContext for functional access
                PortProxy proxy(tc, 64);  // 64-byte cache line size

                if (req.is_write) {
                    // Synchronous write
                    uint8_t *data_bytes = new uint8_t[req.size];
                    for (int i = 0; i < req.size; i++) {
                        data_bytes[i] = (req.data >> (i * 8)) & 0xFF;
                    }
                    proxy.writeBlob(req.addr, data_bytes, req.size);
                    delete[] data_bytes;
                } else {
                    // Synchronous read
                    uint8_t *data_bytes = new uint8_t[req.size];
                    proxy.readBlob(req.addr, data_bytes, req.size);

                    // Convert bytes to uint64_t (little endian)
                    resp.data = 0;
                    for (int i = 0; i < req.size; i++) {
                        resp.data |= ((uint64_t)data_bytes[i]) << (i * 8);
                    }
                    delete[] data_bytes;
                }
            } catch (...) {
                // PortProxy may throw if address is not mapped
                // Return error so caller can fall back to local memory
                resp.error = true;
            }
        } else {
            resp.error = true;
        }
    } else {
        resp.error = true;
    }

    return resp;
}

bool
PyO3CPUPyBindBridge::memRequestReady() const
{
    // Always ready for functional memory access
    return true;
}

uint64_t
PyO3CPUPyBindBridge::fetchInstruction(uint64_t pc)
{
    // TODO: Fetch instruction from memory
    return 0;
}

bool
PyO3CPUPyBindBridge::fetchReady() const
{
    // TODO: Check if fetch is ready
    return true;
}

uint64_t
PyO3CPUPyBindBridge::executeInstruction(uint64_t inst)
{
    // TODO: Execute instruction
    return 0;
}

bool
PyO3CPUPyBindBridge::executeReady() const
{
    // TODO: Check if execute is ready
    return true;
}

void
PyO3CPUPyBindBridge::tick()
{
    // Called from PyMTL3 @update_ff to advance CPU state
    // Note: Cannot call cpu->fetch() directly as it's private
}

uint64_t
PyO3CPUPyBindBridge::getPC() const
{
    // TODO: Get PC from CPU
    return 0;
}

void
PyO3CPUPyBindBridge::setPC(uint64_t pc)
{
    // TODO: Set PC in CPU
}

uint64_t
PyO3CPUPyBindBridge::getReg(int idx) const
{
    // Get register value from CPU's ThreadContext
    if (cpu) {
        ThreadContext *tc = cpu->getThreadContext(0);
        if (tc && idx >= 0 && idx < 32) {
            // RISC-V has 32 integer registers (x0-x31)
            // Use the intRegClass to get the register ID
            return tc->getReg(RiscvISA::intRegClass[idx]);
        }
    }
    return 0;
}

void
PyO3CPUPyBindBridge::setReg(int idx, uint64_t val)
{
    // Set register value in CPU's ThreadContext
    if (cpu) {
        ThreadContext *tc = cpu->getThreadContext(0);
        if (tc && idx >= 0 && idx < 32) {
            tc->setReg(RiscvISA::intRegClass[idx], val);
        }
    }
}

void
PyO3CPUPyBindBridge::connectCheckerCPU(pybind11::object checker_cpu)
{
    // Forward to the CPU's connectCheckerCPU method
    if (cpu) {
        cpu->connectCheckerCPU(checker_cpu);
    }
}

pybind11::dict
PyO3CPUPyBindBridge::executeSyscall(uint64_t syscall_num, pybind11::dict reg_file)
{
    if (cpu) {
        return cpu->executeSyscall(syscall_num, reg_file);
    }
    pybind11::dict result;
    result["result"] = static_cast<uint64_t>(-1);
    result["halted"] = false;
    result["next_pc"] = static_cast<uint64_t>(0);
    result["updated_regs"] = reg_file;
    return result;
}

// Helper function to connect checker CPU to PyO3CPU
// This is called from Python after m5.instantiate()
void
connectPyO3CheckerCPU(PyO3CPU *cpu, pybind11::object checker_cpu)
{
    if (cpu) {
        cpu->connectCheckerCPU(checker_cpu);
    }
}

// Helper function to process a trace packet on the checker CPU
void
processTracePacketOnChecker(PyO3CheckerCPU *checker, pybind11::dict trace_dict)
{
    if (checker) {
        checker->processTracePacket(trace_dict);
    }
}

// pybind11 module initialization function
void
pyo3_cpu_pybind_init(pybind11::module_ &m)
{
    // Bind MemReq struct
    pybind11::class_<PyO3CPUPyBindBridge::MemReq>(m, "MemReq")
        .def(pybind11::init<>())
        .def_readwrite("addr", &PyO3CPUPyBindBridge::MemReq::addr)
        .def_readwrite("data", &PyO3CPUPyBindBridge::MemReq::data)
        .def_readwrite("size", &PyO3CPUPyBindBridge::MemReq::size)
        .def_readwrite("is_write", &PyO3CPUPyBindBridge::MemReq::is_write)
        .def_readwrite("is_fetch", &PyO3CPUPyBindBridge::MemReq::is_fetch)
        .def_readwrite("flags", &PyO3CPUPyBindBridge::MemReq::flags);

    // Bind MemResp struct
    pybind11::class_<PyO3CPUPyBindBridge::MemResp>(m, "MemResp")
        .def(pybind11::init<>())
        .def_readwrite("data", &PyO3CPUPyBindBridge::MemResp::data)
        .def_readwrite("latency", &PyO3CPUPyBindBridge::MemResp::latency)
        .def_readwrite("error", &PyO3CPUPyBindBridge::MemResp::error);

    // Bind TlbReq struct
    pybind11::class_<PyO3CPUPyBindBridge::TlbReq>(m, "TlbReq")
        .def(pybind11::init<>())
        .def_readwrite("vaddr", &PyO3CPUPyBindBridge::TlbReq::vaddr)
        .def_readwrite("size", &PyO3CPUPyBindBridge::TlbReq::size)
        .def_readwrite("is_write", &PyO3CPUPyBindBridge::TlbReq::is_write)
        .def_readwrite("is_fetch", &PyO3CPUPyBindBridge::TlbReq::is_fetch);

    // Bind TlbResp struct
    pybind11::class_<PyO3CPUPyBindBridge::TlbResp>(m, "TlbResp")
        .def(pybind11::init<>())
        .def_readwrite("paddr", &PyO3CPUPyBindBridge::TlbResp::paddr)
        .def_readwrite("fault", &PyO3CPUPyBindBridge::TlbResp::fault)
        .def_readwrite("fault_name",
                       &PyO3CPUPyBindBridge::TlbResp::fault_name);

    // Bind PyO3CPUPyBindBridge class
    pybind11::class_<PyO3CPUPyBindBridge>(m, "PyO3CPUPyBindBridge")
        .def(pybind11::init<PyO3CPU *>())
        .def("handle_mem_request", &PyO3CPUPyBindBridge::handleMemRequest)
        .def("handle_functional_mem_request",
             &PyO3CPUPyBindBridge::handleFunctionalMemRequest,
             "Synchronous functional memory access for PyISA executor")
        .def("translate_address", &PyO3CPUPyBindBridge::translateAddress,
             "Translate virtual address to physical via MMU")
        .def("mem_request_ready", &PyO3CPUPyBindBridge::memRequestReady)
        .def("fetch_instruction", &PyO3CPUPyBindBridge::fetchInstruction)
        .def("fetch_ready", &PyO3CPUPyBindBridge::fetchReady)
        .def("execute_instruction", &PyO3CPUPyBindBridge::executeInstruction)
        .def("execute_ready", &PyO3CPUPyBindBridge::executeReady)
        .def("tick", &PyO3CPUPyBindBridge::tick)
        .def("get_pc", &PyO3CPUPyBindBridge::getPC)
        .def("set_pc", &PyO3CPUPyBindBridge::setPC)
        .def("get_reg", &PyO3CPUPyBindBridge::getReg)
        .def("set_reg", &PyO3CPUPyBindBridge::setReg)
        .def("connect_checker_cpu", &PyO3CPUPyBindBridge::connectCheckerCPU,
             "Connect a checker CPU to receive trace packets")
        .def("execute_syscall", &PyO3CPUPyBindBridge::executeSyscall,
             "Execute a syscall by delegating to C++ workload implementation",
             pybind11::arg("syscall_num"), pybind11::arg("reg_file"));

    // Expose the helper function to connect checker CPU
    m.def("connect_py_o3_checker_cpu", &connectPyO3CheckerCPU,
          "Connect a checker CPU to a PyO3CPU", pybind11::arg("cpu"),
          pybind11::arg("checker_cpu"));

    // Expose the helper function to process trace packets on checker CPU
    m.def("process_trace_packet_on_checker", &processTracePacketOnChecker,
          "Process a trace packet on the checker CPU",
          pybind11::arg("checker"), pybind11::arg("trace_dict"));
}

// Use gem5's pybind11 module initialization macro
GEM5_PYBIND_MODULE_INIT(pyo3_cpu_pybind, pyo3_cpu_pybind_init);

} // namespace gem5
