/*
 * Checker CPU for PyO3CPU
 *
 * This CPU receives trace packets from the PyO3CPU pipeline and
 * verifies the execution by running the same instructions on its
 * own memory system.
 */

#ifndef __CPU_PYO3_CHECKER_CPU_HH__
#define __CPU_PYO3_CHECKER_CPU_HH__

#include "cpu/base.hh"
#include "cpu/simple_thread.hh"
#include "debug/PyMTL3.hh"
#include "mem/port.hh"
#include "params/PyO3CheckerCPU.hh"
#include "sim/process.hh"
#include "sim/system.hh"

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace gem5
{

/**
 * CheckerCPU - A functional CPU for verifying PyO3CPU execution
 *
 * The CheckerCPU receives trace packets from the PyO3CPU pipeline
 * and verifies execution by:
 * 1. Executing the same instruction on its own state
 * 2. Comparing register and memory updates
 * 3. Detecting any mismatches
 */
class PyO3CheckerCPU : public BaseCPU
{
  public:
    PyO3CheckerCPU(const PyO3CheckerCPUParams &params);
    ~PyO3CheckerCPU();

    void init() override;
    void startup() override;

    /**
     * Process a trace packet from PyO3CPU
     * This is called from Python for each committed instruction
     */
    void processTracePacket(const pybind11::dict &trace_dict);

    /**
     * Get the number of instructions checked
     */
    uint64_t
    getNumChecked() const
    {
        return numChecked;
    }

    /**
     * Get the number of mismatches detected
     */
    uint64_t
    getNumMismatches() const
    {
        return numMismatches;
    }

    /**
     * Get the last mismatch information
     */
    std::string
    getLastMismatch() const
    {
        return lastMismatch;
    }

    /**
     * Reset the checker state
     */
    void reset();

    // Required pure virtual functions from BaseCPU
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
    void
    wakeup(ThreadID tid) override
    {}
    Counter
    totalInsts() const override
    {
        return numChecked;
    }
    Counter
    totalOps() const override
    {
        return numChecked;
    }

    Port &
    getPort(const std::string &if_name, PortID idx = InvalidPortID) override
    {
        if (if_name == "mem_port") {
            return memPort;
        } else {
            return BaseCPU::getPort(if_name, idx);
        }
    }

  protected:
    /**
     * Memory port for the checker CPU
     */
    class MemPort : public RequestPort
    {
      public:
        MemPort(const std::string &_name, PyO3CheckerCPU *_cpu)
            : RequestPort(_name, _cpu), cpu(_cpu)
        {}

      protected:
        bool recvTimingResp(PacketPtr pkt) override;
        void recvReqRetry() override;
        void recvTimingSnoopReq(PacketPtr pkt) override;
        void recvFunctionalSnoop(PacketPtr pkt) override;

      private:
        PyO3CheckerCPU *cpu;
    };

    MemPort memPort;

    /**
     * Execute an instruction on the checker CPU
     */
    void executeInstruction(uint64_t inst, uint64_t pc);

    /**
     * Verify a trace packet against checker state
     */
    bool verifyTracePacket(const pybind11::dict &trace_dict);

    /**
     * Send a memory request
     */
    bool sendMemRequest(uint64_t addr, uint64_t size, bool is_write,
                        uint64_t data);

    /**
     * Handle memory response
     */
    void handleMemResponse(PacketPtr pkt);

  private:
    // Checker CPU state
    uint64_t pc;
    uint64_t regFile[32];
    bool regFileValid[32];

    // Statistics
    uint64_t numChecked;
    uint64_t numMismatches;
    std::string lastMismatch;

    // Memory request state
    bool waitingForRetry;

    // Thread context for the checker
    std::vector<ThreadContext *> threadContexts;
};

} // namespace gem5

#endif // __CPU_PYO3_CHECKER_CPU_HH__
