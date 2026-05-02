/*
 * Checker CPU for PyO3CPU - Inherits from gem5's CheckerCPU
 *
 * This CPU uses gem5's standard CheckerCPU infrastructure to independently
 * execute instructions and verify execution by comparing results with
 * trace packets from the main CPU.
 */

#ifndef __CPU_PYO3_CHECKER_CPU_HH__
#define __CPU_PYO3_CHECKER_CPU_HH__

#include <string>
#include <vector>

#include "cpu/checker/cpu.hh"
#include "debug/PyMTL3.hh"
#include "params/PyO3CheckerCPU.hh"

// TracePacket structure for PyO3CPU trace packets
struct TracePacket
{
    uint64_t pc;
    uint32_t inst;
    uint8_t opcode;
    uint8_t rd;
    uint8_t rs1;
    uint8_t rs2;
    uint8_t funct3;
    uint8_t funct7;
    int32_t imm;
    bool has_imm;
    bool is_branch;
    bool is_load;
    bool is_store;
    bool is_compressed;
    bool branch_taken;
    uint64_t branch_target;
    uint64_t mem_addr;
    uint8_t mem_size;
    uint64_t mem_data;
    uint64_t result;
    bool has_result;
    uint16_t csr_addr;
    uint64_t csr_data;
    bool is_csr;
    bool exception;
    uint32_t exception_code;
    bool fault;
    std::string fault_type;
    bool valid;

    TracePacket()
        : pc(0),
          inst(0),
          opcode(0),
          rd(0),
          rs1(0),
          rs2(0),
          funct3(0),
          funct7(0),
          imm(0),
          has_imm(false),
          is_branch(false),
          is_load(false),
          is_store(false),
          is_compressed(false),
          branch_taken(false),
          branch_target(0),
          mem_addr(0),
          mem_size(0),
          mem_data(0),
          result(0),
          has_result(false),
          csr_addr(0),
          csr_data(0),
          is_csr(false),
          exception(false),
          exception_code(0),
          fault(false),
          fault_type(""),
          valid(false)
    {}
};

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

namespace gem5
{

/**
 * PyO3CheckerCPU - A golden model CPU for verifying PyO3CPU execution
 *
 * Inherits from gem5's CheckerCPU to use standard execution infrastructure.
 * Receives trace packets from PyO3CPU and verifies execution by:
 * 1. Re-fetching and re-decoding instructions from its own memory
 * 2. Executing using StaticInst::execute() like any other CPU
 * 3. Comparing register and memory updates with trace packets
 * 4. Detecting any mismatches
 */
class PyO3CheckerCPU : public CheckerCPU
{
  public:
    PyO3CheckerCPU(const PyO3CheckerCPUParams &params);
    ~PyO3CheckerCPU();

    void init() override;
    void startup() override;

    /**
     * Process a trace packet from PyO3CPU
     * This is called from Python for each committed instruction
     * Converts trace packet to a format compatible with CheckerCPU
     * verification
     */
    void processTracePacket(const pybind11::dict &trace_dict);

    /**
     * Verify a trace packet using CheckerCPU infrastructure
     */
    void verifyTracePacket(const TracePacket &trace);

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

    // Override ExecContext methods for execution
    RegVal getRegOperand(const StaticInst *si, int idx) override;
    void getRegOperand(const StaticInst *si, int idx, void *val) override;
    void *getWritableRegOperand(const StaticInst *si, int idx) override;
    void setRegOperand(const StaticInst *si, int idx, RegVal val) override;
    void setRegOperand(const StaticInst *si, int idx,
                       const void *val) override;

    Fault readMem(Addr addr, uint8_t *data, unsigned size,
                  Request::Flags flags,
                  const std::vector<bool> &byte_enable) override;
    Fault writeMem(uint8_t *data, unsigned size, Addr addr,
                   Request::Flags flags, uint64_t *res,
                   const std::vector<bool> &byte_enable) override;

    // Port access for memory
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

    Port &getPort(const std::string &if_name,
                  PortID idx = InvalidPortID) override;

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
     * Convert pybind11 dict to TracePacket
     */
    TracePacket dictToTracePacket(const pybind11::dict &trace_dict);

    /**
     * Validate instruction PC and opcode match
     */
    bool validateInst(const TracePacket &trace);

    /**
     * Validate execution results match
     */
    bool validateExecution(const TracePacket &trace);

    /**
     * Validate execution results and collect all mismatches
     */
    bool validateExecution(const TracePacket &trace,
                           std::vector<std::string> &mismatches);

    /**
     * Fetch instruction from memory at given PC
     */
    bool fetchInstruction(Addr pc, uint32_t &inst);

    /**
     * Execute instruction using StaticInst infrastructure
     */
    bool executeInstruction(uint32_t inst, Addr pc, const TracePacket &trace);

  private:
    // Statistics
    uint64_t numChecked;
    uint64_t numMismatches;
    std::string lastMismatch;

    // Current trace being verified
    TracePacket currentTrace;
    bool traceValid;

    // Memory request state
    bool waitingForRetry;

    // Pending memory read data for validation
    uint8_t pendingMemData[8];
    Addr pendingMemAddr;
    unsigned pendingMemSize;
    bool pendingMemValid;

    // Result queue for register writes (matches CheckerCPU's result queue)
    std::queue<std::pair<int, uint64_t>> regResults;
};

} // namespace gem5

#endif // __CPU_PYO3_CHECKER_CPU_HH__
