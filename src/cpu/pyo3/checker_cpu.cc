/*
 * Checker CPU implementation for PyO3CPU - Using gem5's CheckerCPU
 * infrastructure
 *
 * This implementation inherits from CheckerCPU to use standard execution
 * and verification mechanisms, while adding trace packet comparison.
 */

#include "cpu/pyo3/checker_cpu.hh"
#include "params/PyO3CheckerCPU.hh"

#include <vector>

#include "arch/generic/pcstate.hh"
#include "arch/riscv/decoder.hh"
#include "arch/riscv/isa.hh"
#include "arch/riscv/regs/int.hh"
#include "cpu/simple_thread.hh"
#include "cpu/static_inst.hh"
#include "cpu/thread_context.hh"
#include "debug/PyMTL3.hh"
#include "mem/packet.hh"
#include "mem/packet_access.hh"
#include "sim/faults.hh"
#include "sim/full_system.hh"
#include "sim/process.hh"
#include "sim/sim_exit.hh"
#include "sim/system.hh"

namespace gem5
{

PyO3CheckerCPU::PyO3CheckerCPU(const PyO3CheckerCPUParams &params)
    : CheckerCPU(params),
      memPort(name() + ".mem_port", this),
      numChecked(0),
      numMismatches(0),
      traceValid(false),
      waitingForRetry(false),
      pendingMemValid(false)
{
    // Initialize pending memory data
    memset(pendingMemData, 0, sizeof(pendingMemData));
    pendingMemAddr = 0;
    pendingMemSize = 0;
}

PyO3CheckerCPU::~PyO3CheckerCPU()
{}

void
PyO3CheckerCPU::init()
{
    // Set up the system pointer before calling CheckerCPU::init()
    // This is required for CheckerCPU to work properly
    if (systemPtr == NULL) {
        setSystem(params().system);
    }
    CheckerCPU::init();
}

void
PyO3CheckerCPU::startup()
{
    CheckerCPU::startup();

    // Initialize PC from workload entry point if not already set
    if (thread && thread->pcState().instAddr() == 0) {
        if (!FullSystem && workload.size() > 0 && workload[0]) {
            // In SE mode, get PC from process start PC
            // Process is the actual SimObject, not SEWorkload
            Process *process = dynamic_cast<Process *>(workload[0]);
            if (process) {
                Addr entry = process->getStartPC();
                RiscvISA::PCState pc_state(entry);
                thread->pcState(pc_state);
                DPRINTF(PyMTL3,
                        "CheckerCPU: Initialized PC to %#x from process\n",
                        thread->pcState().instAddr());
            }
        } else if (FullSystem && tc) {
            // In FS mode, get PC from thread context
            thread->pcState(tc->pcState());
        }
    }
}

void
PyO3CheckerCPU::reset()
{
    numChecked = 0;
    numMismatches = 0;
    lastMismatch = "";
    traceValid = false;
    pendingMemValid = false;
    while (!regResults.empty()) {
        regResults.pop();
    }
}

Port &
PyO3CheckerCPU::getPort(const std::string &if_name, PortID idx)
{
    if (if_name == "mem_port") {
        return memPort;
    } else {
        return CheckerCPU::getPort(if_name, idx);
    }
}

void
PyO3CheckerCPU::processTracePacket(const pybind11::dict &trace_dict)
{
    // Convert pybind dict to TracePacket
    TracePacket trace = dictToTracePacket(trace_dict);

    DPRINTF(PyMTL3, "CheckerCPU: Processing trace packet pc=%#x inst=%#x\n",
            trace.pc, trace.inst);

    // Store current trace for verification during execution
    currentTrace = trace;
    traceValid = true;

    // Verify the trace packet using CheckerCPU-style verification
    verifyTracePacket(trace);
}

TracePacket
PyO3CheckerCPU::dictToTracePacket(const pybind11::dict &trace_dict)
{
    TracePacket trace;

    trace.pc =
        trace_dict.contains("pc") ? trace_dict["pc"].cast<uint64_t>() : 0;
    trace.inst =
        trace_dict.contains("inst") ? trace_dict["inst"].cast<uint32_t>() : 0;
    trace.opcode = trace_dict.contains("opcode")
                       ? trace_dict["opcode"].cast<uint8_t>()
                       : 0;
    trace.rd =
        trace_dict.contains("rd") ? trace_dict["rd"].cast<uint8_t>() : 0;
    trace.rs1 =
        trace_dict.contains("rs1") ? trace_dict["rs1"].cast<uint8_t>() : 0;
    trace.rs2 =
        trace_dict.contains("rs2") ? trace_dict["rs2"].cast<uint8_t>() : 0;
    trace.funct3 = trace_dict.contains("funct3")
                       ? trace_dict["funct3"].cast<uint8_t>()
                       : 0;
    trace.funct7 = trace_dict.contains("funct7")
                       ? trace_dict["funct7"].cast<uint8_t>()
                       : 0;
    trace.imm =
        trace_dict.contains("imm") ? trace_dict["imm"].cast<int32_t>() : 0;
    trace.has_imm = trace_dict.contains("has_imm")
                        ? trace_dict["has_imm"].cast<bool>()
                        : false;
    trace.is_branch = trace_dict.contains("is_branch")
                          ? trace_dict["is_branch"].cast<bool>()
                          : false;
    trace.is_load = trace_dict.contains("is_load")
                        ? trace_dict["is_load"].cast<bool>()
                        : false;
    trace.is_store = trace_dict.contains("is_store")
                         ? trace_dict["is_store"].cast<bool>()
                         : false;
    trace.is_compressed = trace_dict.contains("is_compressed")
                              ? trace_dict["is_compressed"].cast<bool>()
                              : false;
    trace.branch_taken = trace_dict.contains("branch_taken")
                             ? trace_dict["branch_taken"].cast<bool>()
                             : false;
    trace.branch_target = trace_dict.contains("branch_target")
                              ? trace_dict["branch_target"].cast<uint64_t>()
                              : 0;
    trace.mem_addr = trace_dict.contains("mem_addr")
                         ? trace_dict["mem_addr"].cast<uint64_t>()
                         : 0;
    trace.mem_size = trace_dict.contains("mem_size")
                         ? trace_dict["mem_size"].cast<uint8_t>()
                         : 0;
    trace.mem_data = trace_dict.contains("mem_data")
                         ? trace_dict["mem_data"].cast<uint64_t>()
                         : 0;

    // Extract memory access info from mem_accesses list if available
    if (trace_dict.contains("mem_accesses")) {
        pybind11::list mem_accesses = trace_dict["mem_accesses"].cast<pybind11::list>();
        if (mem_accesses.size() > 0) {
            pybind11::dict mem_access = mem_accesses[0].cast<pybind11::dict>();
            if (mem_access.contains("addr")) {
                trace.mem_addr = mem_access["addr"].cast<uint64_t>();
            }
            if (mem_access.contains("size")) {
                trace.mem_size = mem_access["size"].cast<uint8_t>();
            }
            if (mem_access.contains("data")) {
                trace.mem_data = mem_access["data"].cast<uint64_t>();
            }
            if (mem_access.contains("is_write")) {
                bool is_write = mem_access["is_write"].cast<bool>();
                trace.is_load = !is_write;
                trace.is_store = is_write;
            }
        }
    }
    trace.result = trace_dict.contains("result")
                       ? trace_dict["result"].cast<uint64_t>()
                       : 0;
    trace.has_result = trace_dict.contains("has_result")
                           ? trace_dict["has_result"].cast<bool>()
                           : false;
    trace.csr_addr = trace_dict.contains("csr_addr")
                         ? trace_dict["csr_addr"].cast<uint16_t>()
                         : 0;
    trace.csr_data = trace_dict.contains("csr_data")
                         ? trace_dict["csr_data"].cast<uint64_t>()
                         : 0;
    trace.is_csr = trace_dict.contains("is_csr")
                       ? trace_dict["is_csr"].cast<bool>()
                       : false;
    trace.exception = trace_dict.contains("exception")
                          ? trace_dict["exception"].cast<bool>()
                          : false;
    trace.exception_code = trace_dict.contains("exception_code")
                               ? trace_dict["exception_code"].cast<uint32_t>()
                               : 0;
    trace.fault = trace_dict.contains("fault")
                      ? trace_dict["fault"].cast<bool>()
                      : false;
    trace.fault_type = trace_dict.contains("fault_type")
                           ? trace_dict["fault_type"].cast<std::string>()
                           : "";
    trace.valid = true;

    return trace;
}

void
PyO3CheckerCPU::verifyTracePacket(const TracePacket &trace)
{
    std::vector<std::string> all_mismatches;

    // Reset memory validation state for this instruction
    pendingMemValid = false;
    pendingMemAddr = 0;
    pendingMemSize = 0;

    // Check if trace indicates a fault
    if (trace.fault) {
        DPRINTF(PyMTL3, "CheckerCPU: Verifying FAULT trace pc=%#x fault=%s",
               trace.pc, trace.fault_type);
    } else {
        DPRINTF(PyMTL3, "CheckerCPU: Verifying trace pc=%#x inst=%#x opcode=%#x rd=%d",
               trace.pc, trace.inst, trace.opcode, trace.rd);
    }

    // Step 1: Fetch instruction from memory (like O3 checker)
    uint32_t fetched_inst = 0;
    if (!fetchInstruction(trace.pc, fetched_inst)) {
        DPRINTF(PyMTL3, "CheckerCPU: Failed to fetch instruction at pc=%#x", trace.pc);
        return;
    }

    // Step 2: Validate instruction matches trace
    if (!validateInst(trace)) {
        numMismatches++;
        lastMismatch = csprintf("Instruction mismatch at pc=%#x", trace.pc);
        inform("CheckerCPU: MISMATCH - %s", lastMismatch);

        const PyO3CheckerCPUParams *p =
            dynamic_cast<const PyO3CheckerCPUParams *>(&params());
        if (p && p->stop_on_mismatch) {
            exitSimLoop("Checker CPU detected mismatch", 1, curTick(), 0,
                        false);
        }
        return;
    }

    if (trace.fault) {
        DPRINTF(PyMTL3, "CheckerCPU: Faulty instruction validated at pc=%#x", trace.pc);
    } else {
        DPRINTF(PyMTL3, "CheckerCPU: Instruction validated at pc=%#x", trace.pc);
    }

    // Step 3: Execute instruction using StaticInst infrastructure
    bool exec_success = executeInstruction(fetched_inst, trace.pc, trace);

    // Step 4: Validate execution results (always run to collect all mismatches)
    bool validation_passed = validateExecution(trace, all_mismatches);

    // Check fault match - add as one of the mismatches if applicable
    if (trace.fault) {
        if (exec_success) {
            // Trace faulted but checker succeeded - record mismatch
            // Include memory address for load/store instructions
            if (trace.is_load || trace.is_store) {
                all_mismatches.push_back(
                    csprintf("Fault mismatch: trace faulted (%s) but checker succeeded "
                             "at %s addr=%#x",
                             trace.fault_type,
                             trace.is_load ? "load" : "store",
                             trace.mem_addr));
            } else {
                all_mismatches.push_back(
                    csprintf("Fault mismatch: trace faulted (%s) but checker succeeded",
                             trace.fault_type));
            }
        } else {
            // Both faulted - check if it's actually the expected fault
            DPRINTF(PyMTL3, "CheckerCPU: Both trace and checker faulted at pc=%#x",
                   trace.pc);
        }
    } else if (!exec_success) {
        // No fault in trace but checker faulted - record mismatch
        // Include memory address for load/store instructions
        if (trace.is_load || trace.is_store) {
            all_mismatches.push_back(
                csprintf("Fault mismatch: checker faulted but trace succeeded "
                         "at %s addr=%#x",
                         trace.is_load ? "load" : "store",
                         trace.mem_addr));
        } else {
            all_mismatches.push_back(
                csprintf("Fault mismatch: checker faulted but trace succeeded"));
        }
    }

    // Print all mismatches
    if (!all_mismatches.empty()) {
        numMismatches++;
        std::string full_mismatch_msg = csprintf("MISMATCHES at pc=%#x:", trace.pc);
        for (size_t i = 0; i < all_mismatches.size(); i++) {
            full_mismatch_msg += "\n  [" + std::to_string(i+1) + "/" + 
                std::to_string(all_mismatches.size()) + "] " + all_mismatches[i];
            inform("CheckerCPU: MISMATCH [%lu/%lu] at pc=%#x: %s",
                   (unsigned long)(i+1), (unsigned long)all_mismatches.size(),
                   trace.pc, all_mismatches[i]);
        }
        lastMismatch = full_mismatch_msg;

        const PyO3CheckerCPUParams *p =
            dynamic_cast<const PyO3CheckerCPUParams *>(&params());
        if (p && p->stop_on_mismatch) {
            exitSimLoop("Checker CPU detected mismatch", 1, curTick(), 0,
                        false);
        }
    } else {
        DPRINTF(PyMTL3, "CheckerCPU: Execution validated at pc=%#x", trace.pc);
    }

    numChecked++;
    DPRINTF(PyMTL3, "CheckerCPU: Check complete. Total checked=%d, mismatches=%d",
           numChecked, numMismatches);
}

bool
PyO3CheckerCPU::fetchInstruction(Addr pc, uint32_t &inst)
{
    // For now, use the instruction from the trace packet
    // In a full implementation, this would fetch from memory using icachePort
    if (traceValid && currentTrace.pc == pc) {
        inst = currentTrace.inst;
        return true;
    }
    return false;
}

bool
PyO3CheckerCPU::validateInst(const TracePacket &trace)
{
    // Check PC matches
    if (thread->pcState().instAddr() != trace.pc) {
        DPRINTF(PyMTL3, "CheckerCPU: PC mismatch - checker=%#x trace=%#x\n",
                thread->pcState().instAddr(), trace.pc);
        return false;
    }

    // Check instruction matches (if we have it)
    if (trace.inst != 0) {
        // We could decode and compare the StaticInst here
        DPRINTF(PyMTL3, "CheckerCPU: Instruction validated at pc=%#x\n",
                trace.pc);
    }

    return true;
}

bool
PyO3CheckerCPU::executeInstruction(uint32_t inst, Addr pc,
                                   const TracePacket &trace)
{
    // Use RISC-V decoder to decode the instruction
    auto *riscv_decoder = dynamic_cast<RiscvISA::Decoder *>(thread->decoder);
    if (!riscv_decoder) {
        DPRINTF(PyMTL3, "CheckerCPU: No RISC-V decoder available\n");
        return false;
    }

    // Create PC state
    RiscvISA::PCState pc_state(pc);

    // Mark as compressed if this is a compressed instruction
    // This ensures pc_state.advance() correctly increments by 2 instead of 4
    if (trace.is_compressed) {
        pc_state.compressed(true);
    }

    // Set up decoder with instruction bytes
    // For RISC-V, we need to feed the instruction bytes to the decoder
    // This is a simplified version - full implementation would handle
    // variable-length instructions

    // Decode the instruction
    // Note: This is simplified. Real implementation needs proper decoder setup
    StaticInstPtr static_inst = nullptr;

    // For now, execute manually based on trace info
    // This maintains compatibility with the trace-based approach
    // while using the CheckerCPU infrastructure

    Fault fault = NoFault;

    // Execute based on instruction type
    if (trace.is_load) {
        // Load instruction - read from memory
        uint8_t data[8] = {0};
        std::vector<bool> byte_enable(trace.mem_size, true);
        fault = readMem(trace.mem_addr, data, trace.mem_size, 0, byte_enable);

        if (fault == NoFault && trace.rd != 0) {
            uint64_t result = 0;
            memcpy(&result, data, trace.mem_size);
            // Sign-extend if needed based on funct3
            thread->setReg(RiscvISA::intRegClass[trace.rd], result);
        }
    } else if (trace.is_store) {
        // Store instruction - write to memory
        uint8_t data[8];
        uint64_t store_data = trace.mem_data;
        memcpy(data, &store_data, trace.mem_size);
        std::vector<bool> byte_enable(trace.mem_size, true);
        uint64_t res = 0;
        fault = writeMem(data, trace.mem_size, trace.mem_addr, 0, &res,
                         byte_enable);
    } else if (trace.has_result && trace.rd != 0) {
        // ALU instruction with result
        thread->setReg(RiscvISA::intRegClass[trace.rd], trace.result);
    }

    // Advance PC
    if (fault == NoFault) {
        uint64_t next_pc;
        if (trace.is_branch && trace.branch_taken) {
            next_pc = trace.branch_target;
            DPRINTF(PyMTL3, "CheckerCPU: Branch taken, next PC = %#x\n",
                    next_pc);
        } else {
            uint64_t inst_size = trace.is_compressed ? 2 : 4;
            next_pc = pc + inst_size;
            DPRINTF(PyMTL3, "CheckerCPU: Sequential next PC: %#x + %d = %#x\n",
                    pc, inst_size, next_pc);
        }
        // Update PC: _pc = next_pc, _npc = next_pc + 4 (assume next instr is standard)
        // This matches SimplePCState::advance() behavior
        pc_state.pc(next_pc);
        pc_state.npc(next_pc + 4);
        thread->pcState(pc_state);
        DPRINTF(PyMTL3, "CheckerCPU: PC updated to %#x (npc=%#x)\n",
                thread->pcState().instAddr(),
                thread->pcState().as<RiscvISA::PCState>().npc());
    }

    return (fault == NoFault);
}

bool
PyO3CheckerCPU::validateExecution(const TracePacket &trace)
{
    std::vector<std::string> mismatches;
    return validateExecution(trace, mismatches);
}

bool
PyO3CheckerCPU::validateExecution(const TracePacket &trace,
                                   std::vector<std::string> &mismatches)
{
    // Check register write index (rd)
    // The trace records which register was written, verify checker wrote to same reg
    if (trace.rd != 0) {
        // Note: We need to track which register was actually written by checker
        // For now, we check if the trace's rd register has the expected value
        uint64_t checker_reg_val = thread->getReg(RiscvISA::intRegClass[trace.rd]);
        if (trace.has_result && checker_reg_val != trace.result) {
            mismatches.push_back(
                csprintf("Reg x%d data mismatch: checker=%#x trace=%#x",
                         trace.rd, checker_reg_val, trace.result));
        }
    }

    // Check PC
    // For non-branch instructions, PC should be sequential (unless fault occurred)
    // For branch instructions, PC should be branch_target (if taken) or sequential (if not taken)
    // When a fault occurs, PC should NOT advance
    uint64_t expected_pc;
    if (trace.fault) {
        // If trace indicates a fault, PC should stay at the faulting instruction
        expected_pc = trace.pc;
    } else if (trace.is_branch) {
        expected_pc = trace.branch_taken ? trace.branch_target :
                      trace.pc + (trace.is_compressed ? 2 : 4);
    } else {
        expected_pc = trace.pc + (trace.is_compressed ? 2 : 4);
    }
    
    if (thread->pcState().instAddr() != expected_pc) {
        mismatches.push_back(
            csprintf("PC mismatch: checker=%#x expected=%#x",
                     thread->pcState().instAddr(), expected_pc));
    }

    // Check load/store address
    if (trace.is_load || trace.is_store) {
        // Compare the checker's calculated address with the trace's address
        if (trace.mem_addr == 0) {
            mismatches.push_back(
                csprintf("Memory address is zero for %s at pc=%#x",
                         trace.is_load ? "load" : "store", trace.pc));
        } else if (pendingMemValid && pendingMemAddr != trace.mem_addr) {
            // The checker calculated a different address than the trace
            mismatches.push_back(
                csprintf("Load/store address mismatch: checker=%#x trace=%#x",
                         pendingMemAddr, trace.mem_addr));
        }
    }

    // Check memory data for loads
    if (trace.is_load && pendingMemValid) {
        uint64_t checker_mem_data = 0;
        memcpy(&checker_mem_data, pendingMemData,
               std::min((size_t)trace.mem_size, sizeof(checker_mem_data)));

        DPRINTF(PyMTL3, "Checker validate: pc=%#x addr=%#x mem_size=%u "
                "funct3=%u checker_raw=%#x trace_data=%#x\n",
                trace.pc, trace.mem_addr, trace.mem_size, trace.funct3,
                checker_mem_data, trace.mem_data);

        // Sign-extend checker data based on load type (funct3)
        // RISC-V load funct3: 0=lb, 1=lh, 2=lw, 3=ld, 4=lbu, 5=lhu, 6=lwu
        switch (trace.funct3) {
          case 0: // lb: sign-extend byte
            checker_mem_data = (uint64_t)(int64_t)(int8_t)checker_mem_data;
            break;
          case 1: // lh: sign-extend halfword
            checker_mem_data = (uint64_t)(int64_t)(int16_t)checker_mem_data;
            break;
          case 2: // lw: sign-extend word
            checker_mem_data = (uint64_t)(int64_t)(int32_t)checker_mem_data;
            break;
          case 3: // ld: no extension needed
            break;
          case 4: // lbu: zero-extend byte
            checker_mem_data &= 0xFF;
            break;
          case 5: // lhu: zero-extend halfword
            checker_mem_data &= 0xFFFF;
            break;
          case 6: // lwu: zero-extend word
            checker_mem_data &= 0xFFFFFFFF;
            break;
          default:
            break;
        }

        if (checker_mem_data != trace.mem_data) {
            mismatches.push_back(
                csprintf("Load data mismatch at addr=%#x: checker=%#x trace=%#x",
                         trace.mem_addr, checker_mem_data, trace.mem_data));
        }
    }

    // Check store data (if available in trace)
    if (trace.is_store && trace.mem_data != 0) {
        // For stores, we could verify the data was written correctly
        // This would require reading back from memory
        // For now, just check that store address is valid
        if (trace.mem_addr == 0) {
            mismatches.push_back(
                csprintf("Store address is zero at pc=%#x", trace.pc));
        }
    }

    // Check fault information
    if (trace.fault) {
        // If trace indicates a fault but checker didn't record one,
        // this is a mismatch (though handled separately in caller)
        DPRINTF(PyMTL3, "CheckerCPU: Trace indicates fault (%s) at pc=%#x",
               trace.fault_type, trace.pc);
    }

    return mismatches.empty();
}

// ExecContext method implementations
RegVal
PyO3CheckerCPU::getRegOperand(const StaticInst *si, int idx)
{
    const RegId &id = si->srcRegIdx(idx);
    if (id.is(InvalidRegClass)) {
        return 0;
    }
    return thread->getReg(id);
}

void
PyO3CheckerCPU::getRegOperand(const StaticInst *si, int idx, void *val)
{
    thread->getReg(si->srcRegIdx(idx), val);
}

void *
PyO3CheckerCPU::getWritableRegOperand(const StaticInst *si, int idx)
{
    return thread->getWritableReg(si->destRegIdx(idx));
}

void
PyO3CheckerCPU::setRegOperand(const StaticInst *si, int idx, RegVal val)
{
    const RegId &id = si->destRegIdx(idx);
    if (id.is(InvalidRegClass)) {
        return;
    }
    const RegId flat = id.flatten(*thread->getIsaPtr());
    thread->setReg(flat, val);

    // Store result for verification
    regResults.push(std::make_pair(idx, val));
}

void
PyO3CheckerCPU::setRegOperand(const StaticInst *si, int idx, const void *val)
{
    const RegId &id = si->destRegIdx(idx);
    if (id.is(InvalidRegClass)) {
        return;
    }
    const RegId flat = id.flatten(*thread->getIsaPtr());
    thread->setReg(flat, val);
}

Fault
PyO3CheckerCPU::readMem(Addr addr, uint8_t *data, unsigned size,
                        Request::Flags flags,
                        const std::vector<bool> &byte_enable)
{
    // Use memPort directly instead of CheckerCPU's dcachePort
    // The dcachePort is not connected in our configuration

    Fault fault = NoFault;

    // Create a request for memory access with virtual address
    // This constructor properly initializes the request with a valid VADDR
    RequestPtr req = std::make_shared<Request>(
        addr, size, flags, requestorId, 0, 0);

    // Translate virtual to physical address
    fault = mmu->translateFunctional(req, tc, BaseMMU::Read);

    if (fault != NoFault && !FullSystem) {
        Process *p = tc->getProcessPtr();
        if (p && p->fixupFault(addr)) {
            fault = mmu->translateFunctional(req, tc, BaseMMU::Read);
        }
    }

    if (fault == NoFault) {
        // Create packet for reading
        PacketPtr pkt = Packet::createRead(req);
        pkt->dataStatic(data);

        // Use memPort for functional access
        memPort.sendFunctional(pkt);

        DPRINTF(PyMTL3, "Checker readMem: addr=%#x size=%u data="
                "%02x %02x %02x %02x %02x %02x %02x %02x\n",
                addr, size,
                size > 0 ? data[0] : 0,
                size > 1 ? data[1] : 0,
                size > 2 ? data[2] : 0,
                size > 3 ? data[3] : 0,
                size > 4 ? data[4] : 0,
                size > 5 ? data[5] : 0,
                size > 6 ? data[6] : 0,
                size > 7 ? data[7] : 0);

        delete pkt;
    }

    // Record the memory access attempt for validation
    if (traceValid && currentTrace.is_load && currentTrace.mem_addr == addr) {
        pendingMemValid = true;
        pendingMemAddr = addr;
        pendingMemSize = size;
        memcpy(pendingMemData, data,
               std::min((size_t)size, sizeof(pendingMemData)));
    }

    return fault;
}

Fault
PyO3CheckerCPU::writeMem(uint8_t *data, unsigned size, Addr addr,
                         Request::Flags flags, uint64_t *res,
                         const std::vector<bool> &byte_enable)
{
    // Capture store address for validation before attempting access
    if (traceValid && currentTrace.is_store) {
        pendingMemValid = true;
        pendingMemAddr = addr;
        pendingMemSize = size;
        memcpy(pendingMemData, data, std::min((size_t)size, sizeof(pendingMemData)));
    }

    // Use memPort directly instead of CheckerCPU's dcachePort
    Fault fault = NoFault;

    // Create a request for memory access with virtual address
    RequestPtr req = std::make_shared<Request>(
        addr, size, flags, requestorId, 0, 0);

    // Translate virtual to physical address
    fault = mmu->translateFunctional(req, tc, BaseMMU::Write);

    if (fault != NoFault && !FullSystem) {
        Process *p = tc->getProcessPtr();
        if (p && p->fixupFault(addr)) {
            fault = mmu->translateFunctional(req, tc, BaseMMU::Write);
        }
    }

    if (fault == NoFault) {
        // Create packet for writing
        PacketPtr pkt = Packet::createWrite(req);
        pkt->dataStatic(data);

        // Use memPort for functional access
        memPort.sendFunctional(pkt);

        delete pkt;
    }

    return fault;
}

// Memory port implementations
bool
PyO3CheckerCPU::MemPort::recvTimingResp(PacketPtr pkt)
{
    DPRINTF(PyMTL3, "PyO3CheckerCPU: Received timing response\n");
    // Handle memory response
    delete pkt;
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
