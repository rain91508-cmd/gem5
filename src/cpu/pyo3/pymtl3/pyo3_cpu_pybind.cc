#include "cpu/pyo3/pymtl3/pyo3_cpu_pybind.hh"

#include "cpu/pyo3/pyo3_cpu.hh"
#include "mem/packet.hh"
#include "mem/request.hh"
#include "pybind11/functional.h"
#include "pybind11/pybind11.h"
#include "pybind11/stl.h"
#include "python/pybind_init.hh"

namespace gem5
{

PyO3CPUPyBindBridge::PyO3CPUPyBindBridge(PyO3CPU *_cpu) : cpu(_cpu)
{}

PyO3CPUPyBindBridge::~PyO3CPUPyBindBridge()
{}

PyO3CPUPyBindBridge::MemResp
PyO3CPUPyBindBridge::handleMemRequest(const MemReq &req)
{
    MemResp resp;
    resp.data = 0;
    resp.latency = 1;
    resp.error = false;

    // Call the CPU's sendMemRequest method
    if (cpu) {
        bool success =
            cpu->sendMemRequest(req.addr, req.size, req.is_write, req.data);
        if (!success) {
            resp.error = true;
        }
    }

    return resp;
}

bool
PyO3CPUPyBindBridge::memRequestReady() const
{
    // TODO: Check if memory port is ready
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
    // TODO: Get register value from CPU
    return 0;
}

void
PyO3CPUPyBindBridge::setReg(int idx, uint64_t val)
{
    // TODO: Set register value in CPU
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
        .def_readwrite("flags", &PyO3CPUPyBindBridge::MemReq::flags);

    // Bind MemResp struct
    pybind11::class_<PyO3CPUPyBindBridge::MemResp>(m, "MemResp")
        .def(pybind11::init<>())
        .def_readwrite("data", &PyO3CPUPyBindBridge::MemResp::data)
        .def_readwrite("latency", &PyO3CPUPyBindBridge::MemResp::latency)
        .def_readwrite("error", &PyO3CPUPyBindBridge::MemResp::error);

    // Bind PyO3CPUPyBindBridge class
    pybind11::class_<PyO3CPUPyBindBridge>(m, "PyO3CPUPyBindBridge")
        .def(pybind11::init<PyO3CPU *>())
        .def("handle_mem_request", &PyO3CPUPyBindBridge::handleMemRequest)
        .def("mem_request_ready", &PyO3CPUPyBindBridge::memRequestReady)
        .def("fetch_instruction", &PyO3CPUPyBindBridge::fetchInstruction)
        .def("fetch_ready", &PyO3CPUPyBindBridge::fetchReady)
        .def("execute_instruction", &PyO3CPUPyBindBridge::executeInstruction)
        .def("execute_ready", &PyO3CPUPyBindBridge::executeReady)
        .def("tick", &PyO3CPUPyBindBridge::tick)
        .def("get_pc", &PyO3CPUPyBindBridge::getPC)
        .def("set_pc", &PyO3CPUPyBindBridge::setPC)
        .def("get_reg", &PyO3CPUPyBindBridge::getReg)
        .def("set_reg", &PyO3CPUPyBindBridge::setReg);

    // Note: PyO3CPU class is already registered by gem5's main module
    // We don't re-register it here to avoid "already registered" errors
}

// Use gem5's pybind11 module initialization macro
GEM5_PYBIND_MODULE_INIT(pyo3_cpu_pybind, pyo3_cpu_pybind_init);

} // namespace gem5
