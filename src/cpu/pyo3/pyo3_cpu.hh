#ifndef __CPU_PYO3_PYO3_CPU_HH__
#define __CPU_PYO3_PYO3_CPU_HH__

#include "cpu/base.hh"
#include "cpu/simple_thread.hh"
#include "debug/PyMTL3.hh"
#include "mem/port.hh"
#include "params/BasePyO3CPU.hh"
#include "pybind11/pybind11.h"

namespace gem5
{

class PyO3CPU : public BaseCPU
{
  public:
    struct TranslateResult
    {
        uint64_t paddr;
        bool fault;
        std::string fault_name;
    };

    PyO3CPU(const BasePyO3CPUParams &params);
    ~PyO3CPU();

    void init() override;

    Port &
    getDataPort() override
    {
        return memPort;
    }
    Port &
    getInstPort() override
    {
        return memPort;
    }

    void wakeup(ThreadID tid) override;

    Counter totalInsts() const override;
    Counter totalOps() const override;

    void startup() override;
    void drainResume() override;
    void switchOut() override;
    void takeOverFrom(BaseCPU *oldCPU) override;

    void activateContext(ThreadID thread_num) override;
    void suspendContext(ThreadID thread_num) override;

    DrainState drain() override;

    void verifyMemoryMode() const override;

    Port &
    getPort(const std::string &if_name, PortID idx = InvalidPortID) override
    {
        if (if_name == "mem_port") {
            return memPort;
        } else {
            return BaseCPU::getPort(if_name, idx);
        }
    }

    // Tick function called from fetch event
    void tick();

    // Execute an instruction using AtomicSimpleCPU-like functionality
    // Returns a dict with: new_pc, register_writes, mem_requests, etc.
    pybind11::dict executeInstruction(uint64_t inst, uint64_t pc);

    // Send memory request from Python to gem5 memory system
    // addr is expected to be a physical address (MMU translation done in
    // Python)
    bool sendMemRequest(uint64_t addr, uint64_t size, bool is_write,
                        uint64_t data, bool is_fetch = false);

    // Translate a virtual address to physical using the MMU
    TranslateResult translateAddress(uint64_t vaddr, uint64_t size,
                                     bool is_write, bool is_fetch);

    // Send error response to pipeline (for MMU faults)
    void sendErrorResponseToPipeline(uint64_t addr, uint64_t size,
                                      const std::string &fault_name);

    // Handle memory response from gem5 (called by MemPort)
    void handleMemResponse(PacketPtr pkt);

    // Print function for Python bridge
    void pyPrint(const std::string &msg);

    // Connect a checker CPU to receive trace packets
    void connectCheckerCPU(pybind11::object checker_cpu);

    // Get the Python bridge object (for connecting checker CPU from Python)
    pybind11::object
    getPyBridge()
    {
        return pyBridge;
    }

    // Check if the CPU is halted (e.g., after sys_exit syscall)
    bool isHalted() const;

    // Execute a syscall by delegating to C++ workload implementation
    // Synchronizes register state between Python and C++ sides
    pybind11::dict executeSyscall(uint64_t syscall_num,
                                   pybind11::dict reg_file);

  private:
    class MemPort : public RequestPort
    {
      public:
        MemPort(const std::string &_name, PyO3CPU *_cpu)
            : RequestPort(_name, _cpu), cpu(_cpu)
        {}

      protected:
        PyO3CPU *cpu;

        bool recvTimingResp(PacketPtr pkt) override;
        void recvReqRetry() override;
        void recvTimingSnoopReq(PacketPtr pkt) override;
        void recvFunctionalSnoop(PacketPtr pkt) override;
        bool
        isSnooping() const override
        {
            // Return false to allow use with RangeAddrMapper
            // PyO3CPU doesn't have caches that need snooping
            return false;
        }
    };

    MemPort memPort;

    // Event for instruction fetch
    EventFunctionWrapper fetchEvent;

    void fetch();

    // Python bridge integration
    pybind11::object pyBridge; // Gem5PyO3CPUBridge Python object
    pybind11::object pyModel;  // PyO3CPUCL Python model
    bool pyBridgeInitialized = false;

    // Initialize Python bridge
    void initPythonBridge();

    // Pending memory request tracking
    PacketPtr pendingPkt = nullptr;
    bool waitingForRetry = false;

    // Phased execution flag (from SimObject params)
    bool usePhasedExecution = false;
};

} // namespace gem5

#endif // __CPU_PYO3_PYO3_CPU_HH__
