#include "cpu/pyo3/pyo3_cpu.hh"

#include "arch/riscv/pcstate.hh"
#include "arch/riscv/regs/int.hh"
#include "cpu/thread_context.hh"
#include "mem/packet.hh"
#include "mem/packet_access.hh"
#include "pybind11/embed.h"
#include "pybind11/stl.h"
#include "sim/faults.hh"
#include "sim/full_system.hh"
#include "sim/process.hh"
#include "sim/system.hh"

namespace gem5
{

PyO3CPU::PyO3CPU(const BasePyO3CPUParams &params)
    : BaseCPU(params),
      memPort(name() + ".mem_port", this),
      fetchEvent([this] { fetch(); }, name()),
      usePhasedExecution(params.use_phased_execution)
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

        // Add virtual environment site-packages to Python path
        // This is needed to find pymtl3 and other installed packages
        std::string venv_site_packages = ".venv/lib/python3.12/site-packages";
        path.attr("insert")(0, venv_site_packages);
        DPRINTF(PyMTL3, "Added %s to Python path\n", venv_site_packages);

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
        pybind11::tuple result = create_pymtl3_cpu(
            this,           // gem5_cpu
            cpp_print_fn,   // cpp_print_fn
            DTRACE(PyMTL3), // debug - enabled if PyMTL3 flag is set
            initial_pc,     // initial_pc
            usePhasedExecution  // use_phased_execution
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

    // Sync registers from ThreadContext after process initialization
    // This is needed because the stack pointer is set in argsInit() which
    // is called after activateContext()
    if (pyBridgeInitialized) {
        try {
            pybind11::object sync_regs_fn =
                pyBridge.attr("sync_registers_from_thread_context");
            sync_regs_fn();
            DPRINTF(PyMTL3,
                    "Registers synced from ThreadContext in startup\n");
        } catch (const pybind11::error_already_set &e) {
            DPRINTF(PyMTL3, "Failed to sync registers in startup: %s\n",
                    e.what());
        }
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

    // Set the initial PC and registers in the Python model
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
        schedule(fetchEvent, clockEdge(Cycles(1)));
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

PyO3CPU::TranslateResult
PyO3CPU::translateAddress(uint64_t vaddr, uint64_t size, bool is_write,
                          bool is_fetch)
{
    TranslateResult result;
    result.paddr = vaddr;
    result.fault = false;
    result.fault_name = "";

    if (threadContexts.size() == 0) {
        return result;
    }

    ThreadContext *tc = threadContexts[0];
    BaseMMU *mmu = tc->getMMUPtr();
    if (!mmu) {
        return result;
    }

    BaseMMU::Mode mode;
    if (is_write) {
        mode = BaseMMU::Write;
    } else if (is_fetch) {
        mode = BaseMMU::Execute;
    } else {
        mode = BaseMMU::Read;
    }

    Request::FlagsType flags = 0;
    if (is_fetch) {
        flags |= Request::INST_FETCH;
    }

    RequestorID req_id = is_fetch ? instRequestorId() : dataRequestorId();

    RequestPtr req = std::make_shared<Request>();
    req->taskId(taskId());
    req->setContext(threadContexts[0]->contextId());
    req->setVirt(vaddr, size, flags, req_id, vaddr);

    Fault fault = mmu->translateAtomic(req, tc, mode);
    if (fault != NoFault) {
        DPRINTF(PyMTL3, "MMU translation failed: %s\n", fault->name());

        if (!FullSystem) {
            Process *p = tc->getProcessPtr();
            bool handled = p->fixupFault(vaddr);
            if (handled) {
                DPRINTF(PyMTL3,
                        "Page fault fixed for addr=%#x, "
                        "retrying translation\n",
                        vaddr);
                fault = mmu->translateAtomic(req, tc, mode);
            }
        }

        if (fault != NoFault) {
            DPRINTF(PyMTL3, "MMU translation still failed after fixup: %s\n",
                    fault->name());
            result.fault = true;
            result.fault_name = fault->name();
            return result;
        }
    }

    result.paddr = req->getPaddr();
    DPRINTF(PyMTL3, "MMU translated: vaddr=%#x -> paddr=%#x\n", vaddr,
            result.paddr);
    return result;
}

bool
PyO3CPU::sendMemRequest(uint64_t addr, uint64_t size, bool is_write,
                        uint64_t data, bool is_fetch)
{
    DPRINTF(PyMTL3,
            "Sending memory request: paddr=%#x, size=%lu, is_write=%d, "
            "is_fetch=%d\n",
            addr, size, is_write, is_fetch);

    Request::FlagsType flags = 0;
    if (is_fetch) {
        flags |= Request::INST_FETCH;
    }

    RequestorID req_id = is_fetch ? instRequestorId() : dataRequestorId();

    RequestPtr req = std::make_shared<Request>();
    req->taskId(taskId());
    if (threadContexts.size() > 0) {
        req->setContext(threadContexts[0]->contextId());
    }

    req->setVirt(addr, size, flags, req_id, addr);
    req->setPaddr(addr);

    DPRINTF(PyMTL3, "Request created: paddr=%#x, size=%u\n", req->getPaddr(),
            req->getSize());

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

    DPRINTF(PyMTL3, "Packet created: addr=%#x, size=%u, cmd=%s\n",
            pkt->getAddr(), pkt->getSize(), pkt->cmdString());

    // Verify the request is valid
    DPRINTF(PyMTL3, "Request flags: vaddr_valid=%d, paddr_valid=%d\n",
            req->hasVaddr(), req->hasPaddr());

    // Try to send the request
    if (!memPort.sendTimingReq(pkt)) {
        // Need to wait for retry
        DPRINTF(PyMTL3, "Memory request needs retry\n");
        // Save packet for retry instead of deleting
        pendingPkt = pkt;
        waitingForRetry = true;
        return false;
    }

    DPRINTF(PyMTL3, "Memory request sent successfully\n");
    return true;
}

void
PyO3CPU::sendErrorResponseToPipeline(uint64_t addr, uint64_t size,
                                      const std::string &fault_name)
{
    DPRINTF(PyMTL3, "Sending error response to pipeline for addr=%#x, fault=%s\n",
            addr, fault_name);

    // Pass error response to Python bridge
    if (pyBridgeInitialized) {
        try {
            pybind11::object handle_resp_fn =
                pyBridge.attr("handle_mem_response");
            pybind11::dict resp;
            resp["addr"] = addr & 0xFFFFFFFFFFFFFFFF;
            resp["data"] = 0;
            resp["size"] = size;
            resp["latency"] = 1;
            resp["error"] = true;
            resp["fault"] = fault_name;
            handle_resp_fn(resp);
            DPRINTF(PyMTL3, "Error response sent to Python: fault=%s\n", fault_name);
        } catch (const pybind11::error_already_set &e) {
            DPRINTF(PyMTL3, "Failed to pass error response to Python: %s\n",
                    e.what());
        }
    }
}

void
PyO3CPU::handleMemResponse(PacketPtr pkt)
{
    Addr vaddr = pkt->req->hasVaddr() ? pkt->req->getVaddr() : pkt->getAddr();
    DPRINTF(PyMTL3,
            "Handling memory response: paddr=%#x, vaddr=%#x, size=%lu\n",
            pkt->getAddr(), vaddr, pkt->getSize());

    // Extract data from packet
    uint64_t data = 0;
    if (pkt->isRead()) {
        memcpy(&data, pkt->getPtr<uint8_t>(), pkt->getSize());
        DPRINTF(
            PyMTL3,
            "Memory response data: raw bytes=%02x %02x %02x %02x, data=%#x\n",
            pkt->getPtr<uint8_t>()[0], pkt->getPtr<uint8_t>()[1],
            pkt->getPtr<uint8_t>()[2], pkt->getPtr<uint8_t>()[3], data);
    }

    // Pass response to Python
    if (pyBridgeInitialized) {
        try {
            pybind11::object handle_resp_fn =
                pyBridge.attr("handle_mem_response");
            pybind11::dict resp;
            // Use virtual address if available, otherwise physical address
            // This ensures the PL2 cache can match the response to the pending
            // request
            Addr resp_addr =
                pkt->req->hasVaddr() ? pkt->req->getVaddr() : pkt->getAddr();
            resp["addr"] = resp_addr & 0xFFFFFFFFFFFFFFFF;
            resp["data"] = data & 0xFFFFFFFFFFFFFFFF;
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

void
PyO3CPU::connectCheckerCPU(pybind11::object checker_cpu)
{
    DPRINTF(PyMTL3, "Connecting checker CPU to trace handler\n");

    if (!pyBridgeInitialized) {
        DPRINTF(PyMTL3,
                "Cannot connect checker CPU: Python bridge not initialized\n");
        return;
    }

    try {
        // Call the Python bridge's connect_checker_cpu method
        pybind11::object connect_fn = pyBridge.attr("connect_checker_cpu");
        connect_fn(checker_cpu);
        DPRINTF(PyMTL3, "Checker CPU connected successfully\n");
    } catch (const pybind11::error_already_set &e) {
        DPRINTF(PyMTL3, "Failed to connect checker CPU: %s\n", e.what());
    } catch (const std::exception &e) {
        DPRINTF(PyMTL3, "Failed to connect checker CPU: %s\n", e.what());
    }
}

bool
PyO3CPU::isHalted() const
{
    if (!pyBridgeInitialized) {
        return false;
    }

    try {
        // Call the Python bridge's is_halted method
        pybind11::object is_halted_fn = pyBridge.attr("is_halted");
        pybind11::object result = is_halted_fn();
        return result.cast<bool>();
    } catch (const pybind11::error_already_set &e) {
        DPRINTF(PyMTL3, "Failed to check halted state: %s\n", e.what());
    } catch (const std::exception &e) {
        DPRINTF(PyMTL3, "Failed to check halted state: %s\n", e.what());
    }

    return false;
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

pybind11::dict
PyO3CPU::executeSyscall(uint64_t syscall_num, pybind11::dict reg_file)
{
    DPRINTF(PyMTL3, "Executing syscall: num=%lu\n", syscall_num);

    if (threadContexts.empty()) {
        DPRINTF(PyMTL3, "Error: No thread contexts available\n");
        pybind11::dict err_result;
        err_result["result"] = static_cast<uint64_t>(-1);
        err_result["halted"] = false;
        err_result["next_pc"] = static_cast<uint64_t>(0);
        return err_result;
    }

    ThreadContext *tc = threadContexts[0];

    // 1. SYNC: Copy Python registers to C++ ThreadContext
    for (int i = 0; i < 32; i++) {
        std::string key = std::to_string(i);
        if (reg_file.contains(key.c_str())) {
            uint64_t val = reg_file[key.c_str()].cast<uint64_t>();
            tc->setReg(RiscvISA::intRegClass[i], val);
        }
    }

    // 2. Set syscall number in a7 (x17)
    tc->setReg(RiscvISA::intRegClass[17], syscall_num);

    // 3. CALL: Use existing EmuLinux::syscall implementation
    // This handles all syscalls through the workload's syscall handler
    try {
        tc->getSystemPtr()->workload->syscall(tc);
    } catch (const std::exception &e) {
        DPRINTF(PyMTL3, "Syscall execution failed: %s\n", e.what());
        pybind11::dict err_result;
        err_result["result"] = static_cast<uint64_t>(-1);
        err_result["halted"] = false;
        err_result["next_pc"] = static_cast<uint64_t>(0);
        return err_result;
    }

    // 4. GET: Return value from a0 (x10)
    uint64_t result = tc->getReg(RiscvISA::intRegClass[10]);

    // 5. Check if process halted
    bool halted = (tc->status() == ThreadContext::Halted);

    // 6. Get next PC
    uint64_t next_pc = tc->pcState().instAddr();

    // 7. SYNC BACK: Copy all registers back to Python
    pybind11::dict updated_regs;
    for (int i = 0; i < 32; i++) {
        std::string key = std::to_string(i);
        updated_regs[key.c_str()] = tc->getReg(RiscvISA::intRegClass[i]);
    }

    DPRINTF(PyMTL3, "Syscall %lu completed: result=%#lx, halted=%d, next_pc=%#lx\n",
            syscall_num, result, halted, next_pc);

    pybind11::dict res;
    res["result"] = result;
    res["halted"] = halted;
    res["next_pc"] = next_pc;
    res["updated_regs"] = updated_regs;
    return res;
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

    // Retry the pending packet if there is one
    if (cpu->pendingPkt != nullptr) {
        DPRINTF(PyMTL3, "Retrying memory request: addr=%#x\n",
                cpu->pendingPkt->getAddr());

        if (sendTimingReq(cpu->pendingPkt)) {
            // Retry successful, clear pending state
            cpu->pendingPkt = nullptr;
            cpu->waitingForRetry = false;
            DPRINTF(PyMTL3, "Memory request retry successful\n");
        } else {
            // Still blocked, will retry again later
            DPRINTF(PyMTL3, "Memory request retry failed, still waiting\n");
        }
    } else {
        // No pending packet, just clear the flag
        cpu->waitingForRetry = false;
    }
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
