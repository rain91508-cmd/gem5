#include "cpu/pyo3/pyo3_cpu.hh"

#include "cpu/thread_context.hh"
#include "mem/packet.hh"
#include "mem/packet_access.hh"
#include "pybind11/embed.h"
#include "sim/faults.hh"
#include "sim/full_system.hh"
#include "sim/process.hh"
#include "sim/system.hh"

namespace gem5
{

PyO3CPU::PyO3CPU(const BasePyO3CPUParams &params)
    : BaseCPU(params),
      memPort(name() + ".mem_port", this),
      fetchEvent([this] { fetch(); }, name())
{
    DPRINTF(PyMTL3, "PyO3CPU constructor called\n");

    // Create thread contexts for each thread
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

PyO3CPU::~PyO3CPU()
{
    DPRINTF(PyMTL3, "PyO3CPU destructor called\n");
}

void
PyO3CPU::init()
{
    DPRINTF(PyMTL3, "PyO3CPU init called\n");
    BaseCPU::init();

    // Initialize Python bridge
    initPythonBridge();
}

void
PyO3CPU::initPythonBridge()
{
    if (pyBridgeInitialized) {
        return;
    }

    DPRINTF(PyMTL3, "Initializing Python bridge\n");

    try {
        // Add the gem5 source directory to Python path
        pybind11::module_ sys = pybind11::module_::import("sys");
        pybind11::list path = sys.attr("path");

        // Get the directory containing this source file
        // We assume the standard gem5 directory structure
        std::string gem5_src = "src";
        path.attr("insert")(0, gem5_src);

        DPRINTF(PyMTL3, "Added %s to Python path\n", gem5_src);

        // Import the gem5_bridge module
        pybind11::module_ gem5_bridge =
            pybind11::module_::import("cpu.pyo3.pymtl3.gem5_bridge");

        // Get the create_pymtl3_cpu function
        pybind11::object create_pymtl3_cpu =
            gem5_bridge.attr("create_pymtl3_cpu");

        // Create a print function that uses DPRINTF
        pybind11::object cpp_print_fn = pybind11::cpp_function(
            [this](const std::string &msg) { DPRINTF(PyMTL3, "%s\n", msg); });

        // Get the initial PC from the thread context
        uint64_t initial_pc = 0;
        if (!threadContexts.empty() && threadContexts[0]) {
            initial_pc = threadContexts[0]->pcState().instAddr();
            DPRINTF(PyMTL3, "Initial PC from thread context: %#x\n",
                    initial_pc);
        }

        // Create the bridge and model
        pybind11::tuple result =
            create_pymtl3_cpu(this,         // gem5_cpu
                              cpp_print_fn, // cpp_print_fn
                              true,         // debug
                              initial_pc    // initial_pc
            );

        pyBridge = result[0];
        pyModel = result[1];

        pyBridgeInitialized = true;
        DPRINTF(PyMTL3, "Python bridge initialized successfully\n");

    } catch (const pybind11::error_already_set &e) {
        DPRINTF(PyMTL3, "Python bridge initialization failed: %s\n", e.what());
        // Continue without Python bridge - CPU will still function
    } catch (const std::exception &e) {
        DPRINTF(PyMTL3, "Python bridge initialization failed: %s\n", e.what());
    }
}

void
PyO3CPU::startup()
{
    DPRINTF(PyMTL3, "PyO3CPU startup called\n");
    BaseCPU::startup();

    if (!params().switched_out) {
        verifyMemoryMode();
    }
}

void
PyO3CPU::drainResume()
{
    if (switchedOut()) {
        return;
    }

    verifyMemoryMode();
}

void
PyO3CPU::switchOut()
{
    assert(!fetchEvent.scheduled());
}

void
PyO3CPU::takeOverFrom(BaseCPU *oldCPU)
{
    BaseCPU::takeOverFrom(oldCPU);
}

void
PyO3CPU::activateContext(ThreadID thread_num)
{
    DPRINTF(PyMTL3, "Activating context for thread %d\n", thread_num);

    // Set the initial PC in the Python model
    // Get the PC from the workload's entry point
    if (pyBridgeInitialized && thread_num < params().workload.size()) {
        Process *process = params().workload[thread_num];
        if (process) {
            uint64_t initial_pc = process->getStartPC();
            DPRINTF(PyMTL3,
                    "Setting initial PC from workload entry point: %#x\n",
                    initial_pc);
            try {
                pybind11::object set_pc_fn = pyBridge.attr("set_pc");
                set_pc_fn(initial_pc);
            } catch (const pybind11::error_already_set &e) {
                DPRINTF(PyMTL3, "Failed to set initial PC: %s\n", e.what());
            }
        }
    }

    if (!fetchEvent.scheduled()) {
        schedule(fetchEvent, clockEdge(Cycles(0)));
    }

    BaseCPU::activateContext(thread_num);
}

void
PyO3CPU::suspendContext(ThreadID thread_num)
{
    DPRINTF(PyMTL3, "Suspending context for thread %d\n", thread_num);

    if (fetchEvent.scheduled()) {
        deschedule(fetchEvent);
    }

    BaseCPU::suspendContext(thread_num);
}

DrainState
PyO3CPU::drain()
{
    if (switchedOut()) {
        return DrainState::Drained;
    }

    if (!fetchEvent.scheduled()) {
        return DrainState::Drained;
    } else {
        return DrainState::Draining;
    }
}

void
PyO3CPU::verifyMemoryMode() const
{
    if (!system->isTimingMode()) {
        fatal("The PyO3CPU requires the memory system to be in "
              "'timing' mode.\n");
    }
}

void
PyO3CPU::wakeup(ThreadID tid)
{
    DPRINTF(PyMTL3, "Wakeup called for thread %d\n", tid);
}

Counter
PyO3CPU::totalInsts() const
{
    return 0;
}

Counter
PyO3CPU::totalOps() const
{
    return 0;
}

void
PyO3CPU::fetch()
{
    // This function is called by the event wrapper
    // All CPU work is done in Python via tick()
    tick();

    // Reschedule for next cycle
    schedule(fetchEvent, clockEdge(Cycles(1)));
}

void
PyO3CPU::tick()
{
    DPRINTF(PyMTL3, "Tick called at tick %lu\n", curTick());

    if (!pyBridgeInitialized) {
        return;
    }

    try {
        // Call the Python bridge tick function
        pybind11::object tick_fn = pyBridge.attr("tick");
        tick_fn(curTick());
    } catch (const pybind11::error_already_set &e) {
        DPRINTF(PyMTL3, "Python tick failed: %s\n", e.what());
    } catch (const std::exception &e) {
        DPRINTF(PyMTL3, "Python tick failed: %s\n", e.what());
    }
}

bool
PyO3CPU::sendMemRequest(uint64_t addr, uint64_t size, bool is_write,
                        uint64_t data)
{
    DPRINTF(PyMTL3,
            "Sending memory request: addr=%#x, size=%lu, is_write=%d\n", addr,
            size, is_write);

    // Create a request with proper flags
    // For instruction fetch, we need to set the INST_FETCH flag
    Request::FlagsType flags = 0;
    if (!is_write) {
        // This is an instruction fetch
        flags |= Request::INST_FETCH;
    }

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
        // Copy write data
        memcpy(pkt_data, &data, size);
    }
    pkt->dataDynamic(pkt_data);

    // Try to send the request
    if (!memPort.sendTimingReq(pkt)) {
        // Need to wait for retry
        DPRINTF(PyMTL3, "Memory request needs retry\n");
        delete pkt;
        waitingForRetry = true;
        return false;
    }

    DPRINTF(PyMTL3, "Memory request sent successfully\n");
    return true;
}

void
PyO3CPU::handleMemResponse(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "Handling memory response: addr=%#x, size=%lu\n",
            pkt->getAddr(), pkt->getSize());

    // Extract data from packet
    uint64_t data = 0;
    if (pkt->isRead()) {
        memcpy(&data, pkt->getPtr<uint8_t>(), pkt->getSize());
    }

    // Pass response to Python
    if (pyBridgeInitialized) {
        try {
            pybind11::object handle_resp_fn =
                pyBridge.attr("handle_mem_response");
            pybind11::dict resp;
            resp["addr"] = pkt->getAddr();
            resp["data"] = data;
            resp["size"] = pkt->getSize();
            resp["latency"] = 1;
            resp["error"] = false;
            handle_resp_fn(resp);
        } catch (const pybind11::error_already_set &e) {
            DPRINTF(PyMTL3, "Failed to pass memory response to Python: %s\n",
                    e.what());
        }
    }

    // Delete the packet
    delete pkt;
}

void
PyO3CPU::pyPrint(const std::string &msg)
{
    DPRINTF(PyMTL3, "%s\n", msg);
}

pybind11::dict
PyO3CPU::executeInstruction(uint64_t inst, uint64_t pc)
{
    DPRINTF(PyMTL3, "Executing instruction: inst=%#x, pc=%#x\n", inst, pc);

    pybind11::dict result;
    result["success"] = false;
    result["new_pc"] = pc + 4; // Default: PC + 4
    result["reg_writes"] = pybind11::list();
    result["mem_reads"] = pybind11::list();
    result["mem_writes"] = pybind11::list();
    result["syscall"] = false;
    result["fault"] = false;

    // Instruction execution is now done entirely in Python
    // (simple_pipeline.py) This function is kept for API compatibility but is
    // not used The Python pipeline handles all instruction decoding and
    // execution

    result["success"] = true;
    result["new_pc"] = pc + 4; // Assume 4-byte instruction

    DPRINTF(PyMTL3, "Instruction execution delegated to Python\n");
    return result;
}

bool
PyO3CPU::MemPort::recvTimingResp(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "Received timing response\n");
    // Pass to CPU to handle
    cpu->handleMemResponse(pkt);
    return true;
}

void
PyO3CPU::MemPort::recvReqRetry()
{
    DPRINTF(PyMTL3, "Received request retry\n");
    // TODO: Handle request retry
    cpu->waitingForRetry = false;
}

void
PyO3CPU::MemPort::recvTimingSnoopReq(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "Received timing snoop request\n");
    // TODO: Handle snoop request
}

void
PyO3CPU::MemPort::recvFunctionalSnoop(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "Received functional snoop\n");
    // TODO: Handle functional snoop
}

} // namespace gem5
