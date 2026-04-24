/*
 * Checker CPU implementation for PyO3CPU
 */

#include "cpu/pyo3/checker_cpu.hh"
#include "params/PyO3CheckerCPU.hh"

#include "cpu/thread_context.hh"
#include "mem/packet.hh"
#include "mem/packet_access.hh"
#include "sim/faults.hh"
#include "sim/full_system.hh"
#include "sim/process.hh"
#include "sim/system.hh"

namespace gem5
{

PyO3CheckerCPU::PyO3CheckerCPU(const PyO3CheckerCPUParams &params)
    : BaseCPU(params),
      memPort(name() + ".mem_port", this),
      pc(0),
      numChecked(0),
      numMismatches(0),
      waitingForRetry(false)
{
    // Initialize register file
    for (int i = 0; i < 32; i++) {
        regFile[i] = 0;
        regFileValid[i] = false;
    }
    regFileValid[0] = true; // x0 is always valid (always 0)

    // Create thread contexts
    for (unsigned i = 0; i < numThreads; i++) {
        SimpleThread *thread;
        if (FullSystem) {
            thread = new SimpleThread(this, i, params.system, params.mmu,
                                      params.isa[i], params.decoder[i]);
        } else {
            thread =
                new SimpleThread(this, i, params.system, params.workload[i],
                                 params.mmu, params.isa[i], params.decoder[i]);
        }
        ThreadContext *tc = thread->getTC();
        threadContexts.push_back(tc);
    }
}

PyO3CheckerCPU::~PyO3CheckerCPU()
{
    // Cleanup thread contexts
    for (auto tc : threadContexts) {
        delete tc;
    }
}

void
PyO3CheckerCPU::init()
{
    BaseCPU::init();
}

void
PyO3CheckerCPU::startup()
{
    BaseCPU::startup();

    // Initialize PC from workload entry point
    if (!threadContexts.empty() && threadContexts[0]) {
        pc = threadContexts[0]->pcState().instAddr();
    }
}

void
PyO3CheckerCPU::reset()
{
    pc = 0;
    for (int i = 0; i < 32; i++) {
        regFile[i] = 0;
        regFileValid[i] = false;
    }
    regFileValid[0] = true;
    numChecked = 0;
    numMismatches = 0;
    lastMismatch = "";
}

void
PyO3CheckerCPU::processTracePacket(const pybind11::dict &trace_dict)
{
    // Extract information from trace packet
    uint64_t trace_pc =
        trace_dict.contains("pc") ? trace_dict["pc"].cast<uint64_t>() : 0;
    uint64_t trace_inst =
        trace_dict.contains("inst") ? trace_dict["inst"].cast<uint64_t>() : 0;
    uint64_t trace_opcode = trace_dict.contains("opcode")
                                ? trace_dict["opcode"].cast<uint64_t>()
                                : 0;

    DPRINTF(PyMTL3, "CheckerCPU: Processing trace packet pc=%#x inst=%#x\n",
            trace_pc, trace_inst);

    // Verify the trace packet
    if (!verifyTracePacket(trace_dict)) {
        numMismatches++;
    }

    numChecked++;

    // Advance PC (simplified - assumes 4-byte instruction)
    pc = trace_pc + 4;
}

bool
PyO3CheckerCPU::verifyTracePacket(const pybind11::dict &trace_dict)
{
    // Extract PC and instruction
    uint64_t trace_pc =
        trace_dict.contains("pc") ? trace_dict["pc"].cast<uint64_t>() : 0;
    uint64_t trace_inst =
        trace_dict.contains("inst") ? trace_dict["inst"].cast<uint64_t>() : 0;

    // Check PC matches
    if (pc != trace_pc && numChecked > 0) {
        lastMismatch =
            csprintf("PC mismatch: checker=%#x trace=%#x", pc, trace_pc);
        DPRINTF(PyMTL3, "CheckerCPU: %s\n", lastMismatch);
        return false;
    }

    // Extract GPR accesses
    if (trace_dict.contains("gpr_accesses")) {
        pybind11::list gpr_accesses =
            trace_dict["gpr_accesses"].cast<pybind11::list>();
        for (auto &access : gpr_accesses) {
            pybind11::dict acc_dict = access.cast<pybind11::dict>();
            int reg_idx = acc_dict.contains("reg_idx")
                              ? acc_dict["reg_idx"].cast<int>()
                              : 0;
            uint64_t value = acc_dict.contains("value")
                                 ? acc_dict["value"].cast<uint64_t>()
                                 : 0;
            bool is_write = acc_dict.contains("is_write")
                                ? acc_dict["is_write"].cast<bool>()
                                : false;

            if (is_write && reg_idx != 0) {
                // Update register file
                regFile[reg_idx] = value;
                regFileValid[reg_idx] = true;
            }
        }
    }

    // Extract memory accesses
    if (trace_dict.contains("mem_accesses")) {
        pybind11::list mem_accesses =
            trace_dict["mem_accesses"].cast<pybind11::list>();
        for (auto &access : mem_accesses) {
            pybind11::dict acc_dict = access.cast<pybind11::dict>();
            uint64_t addr = acc_dict.contains("addr")
                                ? acc_dict["addr"].cast<uint64_t>()
                                : 0;
            uint64_t size = acc_dict.contains("size")
                                ? acc_dict["size"].cast<uint64_t>()
                                : 0;
            uint64_t data = acc_dict.contains("data")
                                ? acc_dict["data"].cast<uint64_t>()
                                : 0;
            bool is_write = acc_dict.contains("is_write")
                                ? acc_dict["is_write"].cast<bool>()
                                : false;

            // For loads, we would need to read from memory and compare
            // For stores, we would write to memory
            // This is simplified - full implementation would need proper
            // memory handling
            DPRINTF(PyMTL3, "CheckerCPU: Mem %s addr=%#x size=%d data=%#x\n",
                    is_write ? "write" : "read", addr, size, data);
        }
    }

    return true;
}

void
PyO3CheckerCPU::executeInstruction(uint64_t inst, uint64_t pc_val)
{
    // Simplified instruction execution for checker
    // Full implementation would decode and execute the instruction
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Executing inst=%#x at pc=%#x\n", inst,
            pc_val);
}

bool
PyO3CheckerCPU::sendMemRequest(uint64_t addr, uint64_t size, bool is_write,
                               uint64_t data)
{
    DPRINTF(PyMTL3,
            "PyO3CheckerCPU: Sending memory request: addr=%#x, size=%lu, "
            "is_write=%d\n",
            addr, size, is_write);

    // Create a request
    Request::FlagsType flags = 0;
    RequestPtr req = std::make_shared<Request>(addr, size, flags, 0);
    req->taskId(taskId());
    if (threadContexts.size() > 0) {
        req->setContext(threadContexts[0]->contextId());
    }

    // Create a packet
    MemCmd cmd = is_write ? MemCmd::WriteReq : MemCmd::ReadReq;
    PacketPtr pkt = new Packet(req, cmd);

    // Allocate data for the packet
    uint8_t *pkt_data = new uint8_t[size];
    if (is_write) {
        memcpy(pkt_data, &data, size);
    }
    pkt->dataDynamic(pkt_data);

    // Try to send the request
    if (!memPort.sendTimingReq(pkt)) {
        DPRINTF(PyMTL3, "PyO3CheckerCPU: Memory request needs retry\n");
        delete pkt;
        waitingForRetry = true;
        return false;
    }

    DPRINTF(PyMTL3, "PyO3CheckerCPU: Memory request sent successfully\n");
    return true;
}

void
PyO3CheckerCPU::handleMemResponse(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Handling memory response: addr=%#x\n",
            pkt->getAddr());

    // Process memory response
    // For loads, update register file
    // For stores, just acknowledge

    delete pkt;
}

bool
PyO3CheckerCPU::MemPort::recvTimingResp(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Received timing response\n");
    cpu->handleMemResponse(pkt);
    return true;
}

void
PyO3CheckerCPU::MemPort::recvReqRetry()
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Received request retry\n");
    cpu->waitingForRetry = false;
}

void
PyO3CheckerCPU::MemPort::recvTimingSnoopReq(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Received timing snoop request\n");
}

void
PyO3CheckerCPU::MemPort::recvFunctionalSnoop(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Received functional snoop\n");
}

} // namespace gem5
