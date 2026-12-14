class O3Params:
    """Design parameters matching gem5 C++ O3 CPU defaults from BaseO3CPU.py."""

    MaxWidth = 8
    RenameWidth = 8
    InsertWidth = min(MaxWidth, RenameWidth)
    # ADR-0052: the cache line is a fixed property of the memory system, not a
    # knob the fetch geometry is tuned against. Fetch no longer reasons in lines
    # at all -- its unit is the fetch target (BAC §0.2(3)) -- so this stays 64 and
    # the only thing it constrains is FtSize below.
    CacheBlkSize = 64
    # ADR-0052 / BAC §0.2(1),(3): one fetch window is the widest last-2-byte slot
    # run a single dispatch group can consume, so it is DERIVED from MaxWidth
    # rather than stated. next_pow2(MaxWidth*4) == 32 at MaxWidth=8, which is the
    # value bac_v2_cl.FT_SIZE and per_thread_fetch_cl.FT_SIZE_BYTES both hardcoded
    # until here -- that equality is what makes this a derivation and not a
    # re-geometry, and the construction check in PerThreadFetchCL is where a width
    # that breaks it (FtSize > CacheBlkSize, i.e. MaxWidth > 16) fails loudly.
    FtSize = 1 << (MaxWidth * 4 - 1).bit_length()
    # Slot count the window's bitmap, BTB offsets and counter window reads index.
    FtSizeSlots = FtSize // 2  # MIN_INST_SIZE = 2
    # ADR-0052 I3: the prefetch data buffer is sized in BYTES of lookahead, not
    # in entries, because ADR-0052 D8 makes an entry one fetch target and a
    # fetch target is FT_SIZE wide -- so counting entries would silently halve
    # the covered address range when the request width moves from a line to a
    # window. 4 lines = 256 B, which is what the pre-ADR-0052 model of four
    # 64-byte entries actually covered.
    FetchLookaheadBytes = 4 * CacheBlkSize
    FetchPdbEntries = FetchLookaheadBytes // FtSize
    MaxThreads = 1
    ROBSize = 192
    IQSize = 64
    # Per-cluster IQ sizes (ADR 0028, 2026-07-09 grilling)
    IQSize_Int = 24
    IQSize_Float = 12
    IQSize_Branch = 8
    IQSize_Vector = 8
    IQSize_Mem = 12
    LQSize = 32
    SQSize = 32
    MaxSrcRegs = 4
    MaxDestRegs = 2
    MaxMiscRegs = 2
    NumPhysIntRegs = 256
    NumPhysFloatRegs = 256
    NumPhysVecRegs = 256
    NumPhysVecPredRegs = 32
    NumPhysCCRegs = 0
    NumPhysMatRegs = 2
    # D9: physical fflags registers (8-bit fcsr composite). The SRAM lives
    # in CSRFileCL (2R+2W ports per D9 GRILL CONSENSUS D9-1) — NOT
    # PhysRegFileCL — to avoid pipeline-wide port fan-out. This is a
    # pymtl3 parameter (default 64).
    NumPhysFFlagsRegs = 64
    # RV64E WS-1 (ruling (a), 2026-11-27): NumArchIntRegs is the SINGLE
    # top-level source of the integer architectural register count.
    # Default 32 (RV64I/G); an RV64E configuration sets it to 16 (via
    # O3CoreCL cfg_num_arch_int_regs, or the bare-metal TB's
    # cfg_num_arch_int_regs / PYO3_ARCH_INT_REGS selection).  Every
    # consumer DERIVES from it -- the per-class list handed to rename
    # (arch_regs_per_class below) and the count handed to decode for
    # E legality -- so no second literal for the int count exists in
    # the model path.
    NumArchIntRegs = 32
    NumArchFloatRegs = 32
    # LR/SC reservation-set granularity (user ruling 2026-11-28): the
    # reservation set is an aligned 2^n-byte range and n is this
    # exponent.  The RISC-V spec leaves the reservation-set size
    # implementation-defined; the ruling bounds it to no larger than
    # the 64B cache line (n <= 6).  Default 6 (64B) preserves the
    # historical line-granularity match.  The ACT DUT configs declare
    # reservation_set_size_exp=3 (8B) in sail.json; the arch-test run
    # path selects that value (TB env PYO3_LRSC_RESERVATION_SET_SIZE_EXP
    # / run_all_arch_tests.sh), mirroring Sail's own parameterization.
    LRSCReservationSetSizeExp = 6
    # D9: single architectural fflags register (RISC-V fcsr/fflags/frm
    # aliased 8-bit composite at CSR 0x003).
    NumArchFFlagsRegs = 1
    NumRegClasses = 9

    @classmethod
    def arch_regs_per_class(cls, num_arch_int_regs=None):
        """Per-class architectural register counts for rename.

        Class order follows interfaces/types.py REG_CLASS_* (INT, FLOAT,
        VEC, VEC_ELEM, VEC_PRED, MAT, CC, FFLAGS).  The INT entry is the
        single-source count (cls.NumArchIntRegs unless an explicit
        configuration value is given); all other classes are unchanged
        from the historical production list.  This is the ONE derivation
        site: O3CoreCL, RenameCL and RenameMapCL all build their list
        here instead of restating literals.
        """
        n = cls.NumArchIntRegs if num_arch_int_regs is None else num_arch_int_regs
        return [n, cls.NumArchFloatRegs, 32, 32, 32, 2, 0, cls.NumArchFFlagsRegs]

    @classmethod
    def lrsc_reservation_granule(cls, exp=None):
        """Reservation-set granule in bytes for an exponent value.

        The granule is 2^exp bytes of aligned address range.  The
        ruling's bound (no larger than 64B) is enforced here so every
        resolution site fails loudly on an out-of-range exponent.
        """
        e = cls.LRSCReservationSetSizeExp if exp is None else exp
        assert 0 <= e <= 6, (
            f"LRSC reservation set size exp {e} out of range: the "
            "granule is 2^n bytes, no larger than 64B (n <= 6)"
        )
        return 1 << e
    SeqNumWidth = 48
    PCStateWidth = 64
    FTSeqNumWidth = 16
    ThreadIdWidth = 4
    OpClassWidth = 5
    BranchTypeWidth = 3
    RegIdWidth = 8
    PhysRegIdWidth = 9
    FaultCodeWidth = 8
    AddrWidth = 64
    DataWidth = 64
    SizeWidth = 4
    FlagsWidth = 8
    HistPtrWidth = 8
    SquashWidth = 8
    MaxPinnedWrites = 4
    FetchQueueDepth = 16
    DCACHE_HIT_CYCLES = 1
    IQ_WAKE_SELECT_CYCLES = 1
    # ADR 0033 §12 Q15: Speculative wakeup timing parameters.
    # ISS_LAT — issue→ReadOperand latency (consumer-side lead, in cycles).
    #   Early-ack fires at `issue + L?_LAT - ISS_LAT` to align the consumer's
    #   counter-decrement arrival with its ReadOperand phase.
    ISS_LAT = 1
    # L1_HIT_LAT — L1 cache hit latency (cycles from PA req / VA probe issue
    #   to L1 hit/miss known). Reuses DCACHE_HIT_CYCLES as the default; if the
    #   D-Cache model returns L1 results later (e.g., 2 cycles), override.
    L1_HIT_LAT = DCACHE_HIT_CYCLES
    # L2_HIT_LAT — L2 cache hit latency (cycles from L1 miss detection to L2
    #   resolve). Invariant: L2_HIT_LAT >= L1_HIT_LAT (enforced at construct
    #   time). Default 10 cycles (typical L2 hit).
    L2_HIT_LAT = 10
    # Spec §6: RF_READ_LATENCY — PhysRegFile read latency: 0 (combinational)
    # or 1 (registered). 0 = rf_read_data and handoff both in Execute cycle;
    # 1 = rf_read_data at Execute+1, handoff at Execute+1 (operand_buf latches
    # fromIQ[] at Execute via @update_ff).
    RF_READ_LATENCY = 0
    # TB I-cache emulation latencies (plan-set #123). These are NOT core
    # timing: no core block reads them. The bare-metal testbench's opt-in
    # random I-cache responder (PYO3_IC_RAND=1) assigns each accepted fetch
    # request one of these classes (90/9/1 percent) and delivers the
    # response at request_cycle + latency, out of request order. Default
    # (PYO3_IC_RAND unset) never uses them: the TB stays zero-latency FIFO.
    L1_IC_LATENCY = 2
    L2_IC_LATENCY = 10
    MEM_IC_LATENCY = 100
    FTQEntries = 8
    maxFTPerCycle = 1  # BAC v2 §9: one fetch target generated per cycle. Was 4
    # (a v1-era/gem5 number that no v2 block enforced — only
    # bac_v2_cl.py:1020's comment and BAC v2 §9 asserted 1, while
    # test_fetch_cl F-341 asserted 4, so the contradiction was tested on both
    # sides and never reconciled). ADR-0021 §5's in-flight bound reads
    # predict_latency x maxFTPerCycle, so this value is load-bearing now.
    maxTakenPredPerCycle = 1
    IssueWidth = 8
    SquashCheckpointInterval = 16
    FreeInProgressBufDepth = 384
    # --- LSQ port tree (2026-09-30 grill; LSQ_Block_Spec §7) ---
    # LoadPorts: load execute per-cycle accept slots (AGU -> translation).
    LoadPorts = 3
    # ADR 0027 STA/STD split: store execute = address (STA) + data (STD)
    # slot pools; STD is issued by ReadOperand, NOT via IQ/FUPool.
    storeAddrPorts = 2
    storeDataPorts = 2
    # Dispatch insert widths (per-thread pending slot arrays, §1.1).
    LoadInsertPorts = 4
    StoreInsertPorts = 4
    # Dependents broadcast per-cycle throttle (round-robin SQ cursor) --
    # decoupled from LoadPorts (§1.12).
    DependentBroadcastWidth = 4
    # ADR-0057 §1: vector-load return paths into WriteBack (the LSQ's
    # vector return is a single merged path in v1, hence 1).  Named so the
    # WritebackWidth_Vec / SbWbSetPeak_Vec formulas below derive from it
    # rather than embedding the count.
    VLoadPorts = 1
    # D-Cache port widths -- independent parameters, NOT derived.
    DcacheReadPorts = 3  # load PA-read width (default = LoadPorts)
    DcacheWritePorts = 1  # store PA-write width; W-wide TSO issue cap
    # Shared DTLB per-cycle service width (upper bound LoadPorts +
    # storeAddrPorts = 5). Batch 5 (2026-09): the engine serves
    # min(DTLBPorts, pending count) per cycle (was 1/cycle before the
    # multi-port batch; the parameter also widens the admission ring).
    DTLBPorts = 5
    # ResponseBufferDepth -- D-Cache response FIFO depth. INDEPENDENT
    # parameter (suggested >= DcacheReadPorts). Batch 6: sized at
    # DcacheReadPorts so the batch resp-drain (@update_once, spec §7) can
    # keep pace with DcacheReadPorts-wide Stage C issue. Backpressure is
    # expressed by dcache_resp rdy() occupancy (no dcache_resp_stall line,
    # spec Q2-5). Ruling R11 (2026-11-02): a power of two (was 3) so the
    # response ring's `% depth` wrap is a bit-mask, not a divider — no
    # behaviour change, only capacity/cycle numbers.
    ResponseBufferDepth = 4
    # GAP-R3-6: LSQDepCheckShift — right-shift addresses before violation CAM
    # comparison. Default 0 = byte-granular. Non-zero for cache-line granularity.
    LSQDepCheckShift = 0
    MaxBPUHistoryDepth = 64
    # P8 (ruling D7): the checkpoint tag is (rob_idx, 2-bit ROB window
    # generation), so one tag window spans 4 per-thread ROB partitions
    # (the 2-bit generation wraps after 4 alloc-pointer wraps).  A
    # checkpoint older than one window aliases, so the pool must be
    # small enough that successive mandatory saves cannot span a window:
    #   MaxCheckpoints * SquashCheckpointInterval < 4 * partition
    # At ROBSize 192 / MaxThreads 1 / Interval 16: 47 * 16 = 752 < 768.
    # The Rename construct asserts this same expression (no literal).
    CheckpointWindowCount = 4
    ROBPartitionSize = (ROBSize + MaxThreads - 1) // MaxThreads
    MaxCheckpoints = (
        CheckpointWindowCount * ROBPartitionSize - 1
    ) // SquashCheckpointInterval
    MDU_WakeupWidth = 4

    # --- MemDepUnit parameters (MemDepUnit_Block_Spec §7) ---
    SSITSize = 1024  # SSIT entries (power of 2)
    SSITAssoc = 1  # direct-mapped (default)
    LFSTSize = 1024  # LFST entries; determines SSID space
    store_set_clear_period = 250000  # memory ops before global predictor clear
    MDU_EntryPoolSize = 64  # MemDepEntry pool slots (>= IQSize)
    MaxMemDependents = 8  # max dependents per producer
    MDU_SquashWidth = 8  # entries squashed per cycle
    StallTimeout = 0  # 0 = disable force-wake (rely on LSQ)

    # --- BPU Configuration (Spec Section 8.1) ---
    # ISA: RISC-V 64-bit, fixed 4-byte instructions
    InstShiftAmt = 2  # log2(4) for RISC-V; 0 for x86
    InstSizeBytes = 4  # RISC-V fixed instruction size; omit instSize field in PredictorHistory

    # Frontend mode: Decoupled (FTQ absorbs multi-cycle BPU latency)
    RequiresBTBHit = (
        True  # RAS/iPred only activate on BTB hit (Spec Section 8.1)
    )
    UpdateBTBAtSquash = False  # Commit-time BTB updates; avoids wrong-path pollution (Spec Section 8.1)
    SpeculativeHistUpdate = (
        True  # cPred history updated speculatively (Spec Section 8.1)
    )
    TakenOnlyHistory = False  # GHR built from all branches (Spec Section 6)

    # BPU pipeline latency: 1 for the one-cycle configuration. TAGE is an L2
    # engine selected by L2Enable + predict_latency = 4 (BPU §1.6.2a/§7.1),
    # not this knob.
    BPULatency = 1

    # BTB configuration (Spec Section 6, Section 8.2)
    BTBEntries = 4096
    BTBWays = 4  # Set-associative; 1 = direct-mapped
    BTBTagBits = 16
    BTBReplPolicy = "lru"  # Replacement policy

    # L1/L2 multi-cycle BPU (ADR-0049 12). Off by default: with L2Enable False
    # the v2 blocks are exactly the one-cycle configuration, and no L2 array is
    # constructed at all.
    L2Enable = False
    # L2 response latency = in-flight bound = skid depth (ADR-0049 12).
    # 2 is the architectural value of BPredUnit v2 7.1: the accept skid is a
    # ring of `predict_latency x maxFTPerCycle` slots per tid (2A.4' T3a), so
    # the storage now holds the whole bound and the default is the spec's, not
    # a downgrade to what the model could keep.
    PredictLatency = 2
    L2SetsMultiplier = 16  # L2Entries = 16 x L1Entries (ways are separate)
    L2Ways = 8

    # 2A.4' T6: cPred-L2 — the second DIRECTION stage (ADR-0049 10/12,
    # BPredUnit v2 1.8/7.1). Off with L2Enable: the stage is constructed with
    # the transport, exactly like the L2 BTB array. Same engine family at a
    # larger, BANKED geometry; its checkpoints are the L1 cPred's list, not a
    # second chain. `TAGE` is phase 2B and requires the armed four-stage
    # transport; it never falls back to a larger gshare table.
    CPredL2Type = "gshare"  # {gshare, bimodal, TAGE}; TAGE needs L2Enable + latency 4
    # ADR-0050 D2: cPred-L1's bank count. Separate from L2's by R2 — the two
    # levels are two tables with two index spaces, and a sweep that moves them
    # ADR-0050 R10 — both counts are sized for a WINDOW-WIDE read, because the BTB
    # and cPred are read in parallel and the slots holding branches are not known
    # when the counter read is issued. The access is therefore the window's 16
    # consecutive 2-byte slots, not its k branch members, and the bank count is
    # chosen against that: with the fold field (slot parity in the field's TOP bit),
    # a 16-slot window peaks at 2 banks' worth at 16 banks and at 1 at 32 banks.
    #
    # The port class travels with the count, and the two levels differ on purpose:
    # L1 is register-implemented (256 cells per column), where an extra read port is
    # a mux, so 16 banks x 2R1W serves the window AND the training RMW without
    # refusal. L2 is SRAM-shaped and gets 32 x 1RW — one port per bank, prediction
    # first, and the training RMW (2 port-cycles) uses the 16 banks the window left
    # idle or defers into that bank's buffer (D3, R1's bypass law).
    CPredNumBanks = 16
    CPredPortClass = "2R1W"
    CPredL2NumCounters = 8192  # 2 x the cPred-L1 table (larger geometry)
    CPredL2GhrWidth = 20
    CPredL2NumBanks = 32
    CPredL2PortClass = "1RW"
    # ADR-0050 D3 / R3: the per-BANK train buffer, one counter cell per entry.
    #
    # The two levels differ because their ports differ, not because one array is
    # busier. L1 is 2R1W: a write owns its port and the RMW read has two, so a
    # prediction cannot starve a train and the queue is provably never used —
    # `train_buf_peak == 0` is a measurement of that, and depth 2 is the slack the
    # assert is written against rather than a capacity anyone expects to spend.
    #
    # L2 is 1RW with ~1,174 deferred trains in a `median` run (R10's column), which
    # spread over 32 banks and ~47k cycles is roughly 0.08 occurrences per bank per
    # cycle — so 4 is slack, not a limit, and a sweep can move it without changing
    # a law. R1 is why either value can exceed 1 at all: the bypass makes a queued
    # cell visible to a lookup at any age, which decouples correctness from depth
    # and leaves depth as a timing question.
    CPredTrainBufDepth = 2
    CPredL2TrainBufDepth = 4

    # RAS configuration (Spec Section 8.2)
    RASDepth = 32
    RASCheckpointWithAddr = (
        True  # Full checkpoint: TOS index + address snapshot
    )

    # Conditional predictor configuration (Spec Section 8.2)
    # Pluggable: "gshare", "tage", "bimodal"
    DefaultCPredType = "gshare"
    GshareGHRWidth = 20  # Global history register width for gshare
    GshareNumCounters = 4096  # Number of 2-bit saturating counters
    BimodalNumEntries = 4096  # Number of 2-bit counters for bimodal
    TAGEMaxHist = 400  # Maximum history length for TAGE
    TAGENumTables = 8  # Number of tagged tables (plus 1 base table)
    TAGEBaseTableSize = 1024  # Base predictor table size
    TAGETaggedTableSize = 1024  # Tagged table size (per table)
    TAGETagBits = 12  # Tag width for tagged tables
    TAGEUsefulBits = 2  # Useful counter width

    # Indirect predictor configuration (Spec Section 8.2)
    # Optional: may be None at elaboration
    DefaultIPredType = "simple"  # "simple" or None
    IndirectTargetCacheEntries = 64
    IndirectGHRWidth = 12
    IndirectTagBits = 8
    IndirectAssoc = 4  # Ways per set in target cache

    # Derived: checkpoint SRAM depths match MaxBPUHistoryDepth (Spec Section 5.2.1)
    CondHistDepth = MaxBPUHistoryDepth
    IndHistDepth = MaxBPUHistoryDepth
    RASHistDepth = MaxBPUHistoryDepth

    # --- O3 Control Subsystem Parameters (ROB_Block_Spec Section 7, Commit_Block_Spec Section 7) ---
    commitWidth = 8  # Max instructions retired per cycle per thread
    CommitPolicy = (
        "RoundRobin"  # SMT commit arbitration: RR + inline backfill
        # (OldestReady deleted per plan-set 2026-09-25 P6, ruling D2)
    )
    robPolicy = "Dynamic"  # ROB SMT sharing: Dynamic, Partitioned, Threshold
    smtROBThreshold = 0  # Per-thread cap for Threshold policy
    trapLatency = 1  # Cycles from trap event to squash initiation
    syscallRetryLatency = 10000  # Latency for SyscallRetryFault
    iewToCommitDelay = 1  # IEW→Commit forward bus latency
    # partitionSize computed in construct (depends on MaxThreads)
    partitionSize = ROBSize  # Default; overwritten if MaxThreads > 1

    # Additional arch register counts (O3_Control_Spec Section 2.2)
    NumArchVecRegs = 32
    NumArchVecElemRegs = 32
    NumArchVecPredRegs = 32
    NumArchMatRegs = 2
    NumArchCCRegs = 0

    # Additional physical register counts (O3_Control_Spec Section 2.3)
    NumPhysVecElemRegs = 32

    # --- O3 Execution Subsystem Parameters (PhysRegFile_Block_Spec Section 7) ---
    # Per-class data widths (Spec §7, §3.1)
    IntDataWidth = 64  # Integer register data width (RegVal)
    FltDataWidth = 64  # Float register data width (RegVal)
    VecDataWidth = (
        128  # Vector register data width (CL-abstracted single-cycle wide)
    )
    VecElemDataWidth = 64  # Vector-element data width (RegVal)
    VecPredDataWidth = 64  # Predicate register data width (CL-abstracted)
    MatDataWidth = 128  # Matrix register data width (CL-abstracted)
    CCDataWidth = 64  # Condition-code data width (RegVal)
    # D9: fflags data width — the 8-bit fcsr composite (frm[7:5]|fflags[4:0]).
    # Kept at 64 (RegVal width) for uniformity with other classes; the
    # composite is masked to 8 bits at the FUPool/CSRFile boundary.
    FFlagsDataWidth = 64
    MaxDataWidth = max(
        IntDataWidth,
        FltDataWidth,
        VecDataWidth,
        VecElemDataWidth,
        VecPredDataWidth,
        MatDataWidth,
        CCDataWidth,
        FFlagsDataWidth,
    )  # Widest class; sizes wide return/buffer widths (Spec §7)
    RegClassWidth = 4  # classValue() field width (9 classes)

    # Per-cluster issue widths (ADR 0008 — 5 IQ+FU clusters: Int, Float, Branch, Vector, Mem)
    IssueWidth_Int = 4
    IssueWidth_Float = 2
    # ADR-0057 §2: the branch issue width matches the two BranchFUs (the
    # CsrSFU never produces a training event, so this is the BranchFU
    # count, NOT NumFUs_Branch = 3).  Every branch-derived width in
    # ADR-0057 is a formula of this parameter.
    IssueWidth_Branch = 2
    IssueWidth_Vector = 1
    # IssueWidth_Mem is DELETED (LSQ refactor 2026-09-30): the mem-cluster
    # issue width is NumFUs_Mem = LoadPorts + storeAddrPorts (AGU count;
    # asserted against the FU_Mem table below).
    NumFUs_Mem = LoadPorts + storeAddrPorts  # = 5

    # ADR-0057 §1: the global WritebackWidth processing cap is DELETED.
    # WriteBack processes under per-class widths (WritebackWidth_<class>),
    # and the per-class PRF write ports equal the class width
    # (WritePorts[class] := WritebackWidth_<class>, superseding ADR-0010's
    # capped derivation; ADR-0010's producer-bound mapping survives as
    # that assertion).  Both are formulas over the FU tables, so they are
    # derived AFTER the FU configuration below (search "ADR-0057 §1").

    # Per-class read ports (Spec §7 — ReadPorts[class])
    # Driver: IQ select logic must limit per-cycle reads to ReadPorts[class] per class.
    ReadPorts_Int = IssueWidth * MaxSrcRegs
    ReadPorts_Float = IssueWidth * MaxSrcRegs
    ReadPorts_Vec = IssueWidth
    ReadPorts_VecElem = IssueWidth
    ReadPorts_VecPred = IssueWidth
    ReadPorts_Mat = IssueWidth
    ReadPorts_CC = IssueWidth

    # --- Scoreboard parameters (Scoreboard_Block_Spec §2.1, §7) ---
    # Flat-index layout (Spec §2.1):
    # [Int][Float][Vec][VecElem][VecPred][Mat][CC][FFlags][Misc]
    # Per-class flat-index bases (contiguous, in class-enum order:
    # Int=0..CC=6, FFlags=7, Misc=8 — D9 inserts FFLAGS before MISC).
    FlatIndexBase_Int = 0
    FlatIndexBase_Float = FlatIndexBase_Int + NumPhysIntRegs
    FlatIndexBase_Vec = FlatIndexBase_Float + NumPhysFloatRegs
    FlatIndexBase_VecElem = FlatIndexBase_Vec + NumPhysVecRegs
    FlatIndexBase_VecPred = FlatIndexBase_VecElem + NumPhysVecElemRegs
    FlatIndexBase_Mat = FlatIndexBase_VecPred + NumPhysVecPredRegs
    FlatIndexBase_CC = FlatIndexBase_Mat + NumPhysMatRegs
    FlatIndexBase_FFlags = FlatIndexBase_CC + NumPhysCCRegs
    FlatIndexBase_Misc = FlatIndexBase_FFlags + NumPhysFFlagsRegs

    # Total renameable physical registers (excludes Misc — Misc has no SRAM
    # but DOES have a Scoreboard bit per spec §2.1/§2.3).
    NumRenameablePhysRegs = (
        NumPhysIntRegs
        + NumPhysFloatRegs
        + NumPhysVecRegs
        + NumPhysVecElemRegs
        + NumPhysVecPredRegs
        + NumPhysMatRegs
        + NumPhysCCRegs
        + NumPhysFFlagsRegs
    )
    # Total Scoreboard entries (renameable + misc).
    NumPhysRegs = NumRenameablePhysRegs + MaxMiscRegs

    # Scoreboard pending-slot dimensions (Spec §2.2, §7).
    # pending_unset:  MaxRenameWidth × MaxDestRegs slots
    # pending_wb_set: ADR-0057 §7 — the SUM of the per-class production
    #   peaks (SbWbSetPeak_<class>), derived with the FU tables below
    #   (search "ADR-0057 §7"); the set is partitioned per register class.
    # pending_sq_set: SquashWidth × MaxDestRegs slots
    # getReg ports:   MaxRenameWidth × MaxSrcRegs slots
    SbPendingUnsetSize = MaxWidth * MaxDestRegs
    SbPendingSqSetSize = SquashWidth * MaxDestRegs
    SbGetRegPorts = MaxWidth * MaxSrcRegs

    # ===================================================================
    # FUPool parameters (FUPool_Block_Spec §2.1, §6, §7)
    # 5 separated clusters per ADR 0008. Each cluster has dedicated FUs.
    # FU config matches gem5 defaults (fu_pool.cc) adapted to the actual
    # opClass values produced by the pyisa decoder.
    # ===================================================================

    # --- Cluster IDs (Spec §2.1, §6) ---
    Cluster_Int = 0
    Cluster_Float = 1
    Cluster_Branch = 2
    Cluster_Vector = 3
    Cluster_Mem = 4
    NumClusters = 5

    # ADR 0033 §1: per-cluster global IQ ID base offsets.
    # Single source of truth for global_id = cluster_base + local_idx.
    # Layout: Int=0..23, Mem=24..35, Branch=36..43, Float=44..55, Vector=56..63.
    # If IQSize_* changes, only these constants need updating (no duplication
    # in iq_cl.py or dispatch_cl.py).
    Cluster_Base_Int = 0
    Cluster_Base_Mem = 24
    Cluster_Base_Branch = 36
    Cluster_Base_Float = 44
    Cluster_Base_Vector = 56

    @classmethod
    def cluster_base(cls, cluster_id):
        """ADR 0033 §1: return the global IQ ID base for a given cluster_id.

        Returns the Cluster_Base_* constant matching the cluster_id enum
        (Cluster_Int=0, Cluster_Float=1, Cluster_Branch=2, Cluster_Vector=3,
        Cluster_Mem=4). Raises ValueError for unknown cluster_id.
        """
        if cluster_id == cls.Cluster_Int:
            return cls.Cluster_Base_Int
        if cluster_id == cls.Cluster_Float:
            return cls.Cluster_Base_Float
        if cluster_id == cls.Cluster_Branch:
            return cls.Cluster_Base_Branch
        if cluster_id == cls.Cluster_Vector:
            return cls.Cluster_Base_Vector
        if cluster_id == cls.Cluster_Mem:
            return cls.Cluster_Base_Mem
        raise ValueError(f"unknown cluster_id: {cluster_id}")

    # Spec §3.7: NoNeedFU sentinel — IQ allocates fu_idx = NoNeedFU (-1) for
    # instructions that need no FU (No_OpClass / NOPs). ReadOperand
    # short-circuits these directly to WriteBack's pending-WB path.
    NoNeedFU = -1

    # --- OpClass constants (matching pyisa decoder output) ---
    # These are the opClass strings set on generated Instruction subclasses.
    OpClass_NoOp = "No_OpClass"  # NOPs, system instructions
    OpClass_IntAlu = "IntAluOp"  # Int ALU (decoder)
    OpClass_CondBranch = (
        "CondBranchOp"  # Conditional branches (BEQ/BNE/...) ADR 0031
    )
    OpClass_DirectBranch = (
        "DirectBranchOp"  # Direct jumps (JAL/JALR/...) ADR 0031
    )
    OpClass_IntMult = "IntMultOp"
    OpClass_IntDiv = "IntDivOp"
    OpClass_FloatAdd = "FloatAddOp"
    OpClass_FloatCmp = "FloatCmpOp"
    OpClass_FloatCvt = "FloatCvtOp"
    OpClass_FloatDiv = "FloatDivOp"
    OpClass_FloatMult = "FloatMultOp"
    OpClass_FloatMultAcc = "FloatMultAccOp"
    OpClass_FloatSqrt = "FloatSqrtOp"
    OpClass_FloatMisc = "FloatMiscOp"
    # D9: flag-raising FPU opClasses. These raise IEEE-754 exception flags
    # (NV/DZ/OF/UF/NX) that must OR-accrue into the renamable fflags register.
    # FloatMisc (fsgnj/fmv/fclass) is deliberately EXCLUDED.
    FFlagsRaisingOpClasses = (
        OpClass_FloatAdd,
        OpClass_FloatCmp,
        OpClass_FloatCvt,
        OpClass_FloatDiv,
        OpClass_FloatMult,
        OpClass_FloatMultAcc,
        OpClass_FloatSqrt,
    )
    OpClass_MemRead = "MemReadOp"
    OpClass_MemWrite = "MemWriteOp"
    OpClass_FloatMemRead = "FloatMemReadOp"
    OpClass_FloatMemWrite = "FloatMemWriteOp"
    OpClass_SimdAdd = "SimdAddOp"  # Vector ops (decoder uses SimdAddOp)
    OpClass_IprAccess = "IprAccessOp"  # ECALL/EBREAK/CSRRW/WFI (pyisa decoder)
    # ADR 0040: SYSTEM_PRIV (SRET/MRET/MNRET) is re-routed from the Int
    # cluster IntALU to the dedicated CSR SFU in the Branch cluster. The
    # decoder emits IntAluOp for these (decoder.py:9241/9280/9284), so the
    # routing change is keyed on the instruction CATEGORY (SYSTEM_PRIV),
    # applied in get_cluster_for_opclass below.
    OpClass_SYSTEM_PRIV_ROUTE = "SYSTEM_PRIV"  # category-based route marker

    # --- opClass → cluster mapping (Spec §6) ---
    # Returns the cluster ID for a given opClass string.
    # No_OpClass → no cluster (NOPs skip FU allocation).
    @classmethod
    def get_cluster_for_opclass(cls, op_class):
        """Map an opClass string to its cluster ID (Spec §6).

        Returns -1 for No_OpClass (no FU needed).
        """
        if op_class in (
            cls.OpClass_IntAlu,
            cls.OpClass_IntMult,
            cls.OpClass_IntDiv,
        ):
            return cls.Cluster_Int
        if op_class in (
            cls.OpClass_CondBranch,
            cls.OpClass_DirectBranch,
            cls.OpClass_IprAccess,
        ):
            # ADR 0031: branches and jumps have their own opClass and
            # route to the Branch cluster (was Int cluster).
            # IprAccessOp (ECALL/EBREAK/CSRRW/WFI) also routes to
            # Branch cluster — these are non-speculative system ops
            # that wait for commit head before executing.
            return cls.Cluster_Branch
        if op_class == cls.OpClass_SYSTEM_PRIV_ROUTE:
            # ADR 0040: SYSTEM_PRIV (SRET/MRET/MNRET) — the decoder emits
            # IntAluOp for these (isa_header.py Sret/Mret/Mnret opClass =
            # "IntAluOp"), so the caller (Dispatch/Decode) resolves the
            # CATEGORY to this marker BEFORE calling get_cluster_for_opclass
            # when the instruction's category is SYSTEM_PRIV. Routes to the
            # Branch cluster's dedicated CSR SFU (removes the latent config
            # inconsistency of BranchFU claiming IntAluOp — SRET/MRET no
            # longer execute on IntALU).
            return cls.Cluster_Branch
        if op_class in (
            cls.OpClass_FloatAdd,
            cls.OpClass_FloatCmp,
            cls.OpClass_FloatCvt,
            cls.OpClass_FloatDiv,
            cls.OpClass_FloatMult,
            cls.OpClass_FloatMultAcc,
            cls.OpClass_FloatSqrt,
            cls.OpClass_FloatMisc,
        ):
            return cls.Cluster_Float
        if op_class in (cls.OpClass_SimdAdd,):
            return cls.Cluster_Vector
        if op_class in (
            cls.OpClass_MemRead,
            cls.OpClass_MemWrite,
            cls.OpClass_FloatMemRead,
            cls.OpClass_FloatMemWrite,
        ):
            return cls.Cluster_Mem
        # LSU_* categories (pyisa decoder output for LW/SW/FLW/FSW per
        # phase_executor.py) also route to Mem cluster for AddressCalcFU.
        if op_class.startswith("LSU_"):
            return cls.Cluster_Mem
        # Backward compatibility: pyisa category strings used by test harness.
        # These are NOT gem5-standard opClass values but are used in gray-box
        # tests to exercise cluster-specific routing.  Map by prefix.
        # ADR 0040: CSR_* categories and SYSTEM_FENCE_I route to the Branch
        # cluster (the CSR SFU accepts them); SYSTEM_FENCE (plain fence) and
        # SYSTEM_VSETVL stay on the Int cluster (no CSR access needed).
        # ORDER MATTERS: SYSTEM_FENCE_I must be checked before the
        # SYSTEM_FENCE prefix (fence.i's category starts with "SYSTEM_FENCE").
        if op_class.startswith("SYSTEM_FENCE_I"):
            # ADR 0040: fence.i executes on the dedicated CSR SFU.
            return cls.Cluster_Branch
        if (
            op_class.startswith("INT_ALU")
            or op_class.startswith("SYSTEM_VSETVL")
            or op_class.startswith("SYSTEM_FENCE")
            or op_class.startswith("ZCMP_")
            or op_class in ("LUI", "AUIPC")
        ):
            return cls.Cluster_Int
        if op_class.startswith("CSR_"):
            # ADR 0040: CSR instructions execute on the dedicated CSR SFU
            # (Branch cluster).
            return cls.Cluster_Branch
        if op_class.startswith("FPU_"):
            return cls.Cluster_Float
        if (
            op_class.startswith("BRANCH")
            or op_class.startswith("JAL")
            or op_class.startswith("SYSTEM_PRIV")
        ):
            return cls.Cluster_Branch
        if op_class.startswith("VEC_"):
            return cls.Cluster_Vector
        # No_OpClass or unknown → no FU
        return -1

    # --- Int opClass → string (reverse of _OPCLASS_MAP in decode_cl.py) ---
    # Used by Dispatch to convert ri_inst_op_class (int) to gem5 opClass string
    # for IQ cluster routing.
    # Note: indices 14/15 were reassigned from IprAccessOp/InstPrefetchOp to
    # CondBranchOp/DirectBranchOp (ADR 0031). The old IprAccessOp/InstPrefetchOp
    # are now at 16/17.
    @classmethod
    def get_opclass_str_for_int(cls, op_class_int):
        """Map an opClass integer (from Decode) to its gem5 string name."""
        # Dict elimination F10: the hand-written int-keyed map is an
        # indexed list (index 17 was absent from the map and read
        # the .get default, NoOp — it carries NoOp here).
        _MAP = [
            cls.OpClass_NoOp,  # 0
            cls.OpClass_IntAlu,  # 1
            cls.OpClass_IntMult,  # 2
            cls.OpClass_IntDiv,  # 3
            cls.OpClass_FloatAdd,  # 4
            cls.OpClass_FloatCmp,  # 5
            cls.OpClass_FloatCvt,  # 6
            cls.OpClass_FloatMult,  # 7
            cls.OpClass_FloatDiv,  # 8
            cls.OpClass_FloatSqrt,  # 9
            cls.OpClass_FloatMemRead,  # 10
            cls.OpClass_FloatMemWrite,  # 11
            cls.OpClass_MemRead,  # 12
            cls.OpClass_MemWrite,  # 13
            cls.OpClass_CondBranch,  # 14 ADR 0031
            cls.OpClass_DirectBranch,  # 15 ADR 0031
            cls.OpClass_IprAccess,  # 16 ECALL/EBREAK/CSRRW/WFI
            cls.OpClass_NoOp,  # 17 (absent from the map: the default)
            cls.OpClass_SimdAdd,  # 18
        ]
        if 0 <= op_class_int and op_class_int < len(_MAP):
            return _MAP[op_class_int]
        return cls.OpClass_NoOp

    @classmethod
    def get_cluster_for_opclass_int(cls, op_class_int):
        """Map an opClass integer to cluster ID. Returns -1 for NoNeedFU."""
        op_str = cls.get_opclass_str_for_int(op_class_int)
        return cls.get_cluster_for_opclass(op_str)

    # --- Per-cluster FU configuration (Spec §6, §7, gem5 defaults) ---
    # Each FU: (name, supported_opClasses, op_latency, pipelined, count)
    # All FUs are modeled as fully pipelined shift-registers per the
    # grilling session decision (CONTEXT.md "Fully pipelined FUs").
    # The 'pipelined' flag is kept for documentation but does not affect
    # the CL model (all FUs accept a new op every cycle).

    # Int cluster FUs (Spec §6: IntALU, IntMult, IntDiv)
    FU_Int = [
        # (name, opClasses, opLatency, pipelined, count)
        ("IntALU", [OpClass_IntAlu], 1, True, 4),  # 4 IntALUs
        ("IntMult", [OpClass_IntMult], 3, True, 1),  # 1 IntMult
        (
            "IntDiv",
            [OpClass_IntDiv],
            20,
            False,
            1,
        ),  # 1 IntDiv (non-pipelined in real HW)
    ]
    NumFUs_Int = sum(fu[4] for fu in FU_Int)  # 6

    # Float cluster FUs (Spec §6: FPMult, FPAdd, FPDiv)
    FU_Float = [
        (
            "FPAdd",
            [
                OpClass_FloatAdd,
                OpClass_FloatCmp,
                OpClass_FloatCvt,
                OpClass_FloatMisc,
            ],
            4,
            True,
            2,
        ),
        ("FPMult", [OpClass_FloatMult, OpClass_FloatMultAcc], 4, True, 1),
        ("FPDiv", [OpClass_FloatDiv, OpClass_FloatSqrt], 12, False, 1),
    ]
    NumFUs_Float = sum(fu[4] for fu in FU_Float)  # 4

    # Branch cluster FUs (Spec §6: BranchFU)
    # ADR 0031: Branches and jumps have their own opClass (CondBranchOp /
    # DirectBranchOp) and route to the Branch cluster with dedicated FUs.
    # IprAccessOp (ECALL/EBREAK/CSRRW/WFI) routes to Branch cluster —
    # these are non-speculative system ops that wait for commit head.
    # ADR 0040: the dedicated CSR SFU (1 instance, latency 1) is the ONLY
    # FU that accesses the general CSR space. It accepts IprAccessOp
    # (ECALL/EBREAK/CSRRW/CSRRS/CSRRC + imm + WFI), SYSTEM_PRIV
    # (SRET/MRET/MNRET — re-routed from the Int cluster; marker
    # OpClass_SYSTEM_PRIV_ROUTE), SYSTEM_FENCE_I (fence.i) and the
    # CSR_* pyisa categories. The old IntAluOp config-fallback on
    # BranchFU is removed (nothing routes IntAluOp there anymore —
    # SYSTEM_PRIV now routes by category marker, eliminating the latent
    # inconsistency the ADR called out).
    FU_Branch = [
        (
            "BranchFU",
            [OpClass_CondBranch, OpClass_DirectBranch, OpClass_IprAccess],
            1,
            True,
            2,
        ),  # 2 BranchFUs (was 0)
        (
            "CsrSFU",
            [
                OpClass_IprAccess,
                OpClass_SYSTEM_PRIV_ROUTE,
                "SYSTEM_FENCE_I",
                "CSR_CSRRW",
                "CSR_CSRRS",
                "CSR_CSRRC",
                "CSR_CSRRWI",
                "CSR_CSRRSI",
                "CSR_CSRRCI",
            ],
            1,
            True,
            1,
        ),  # ADR 0040: dedicated CSR SFU (1 instance)
    ]
    NumFUs_Branch = sum(fu[4] for fu in FU_Branch)  # 3

    # Vector cluster FUs (Spec §6: VecALU, VecMult)
    FU_Vector = [
        ("VecALU", [OpClass_SimdAdd], 1, True, 2),
        ("VecMult", [OpClass_SimdAdd], 4, True, 1),  # placeholder opClass
    ]
    NumFUs_Vector = sum(fu[4] for fu in FU_Vector)  # 3

    # Mem cluster FUs (Spec §6: AddressCalcFU — address calc only, access via LSQ)
    # ADR 0027 Routing B: STA/LDA uops route here for eff_addr computation.
    # LSU_INT_LOAD/LSU_INT_STORE/LSU_FLOAT_LOAD/LSU_FLOAT_STORE are the
    # pyisa-decoded categories for LW/SW/FLW/FSW (per phase_executor.py).
    FU_Mem = [
        (
            "AddressCalcFU",
            [
                OpClass_MemRead,
                OpClass_MemWrite,
                OpClass_FloatMemRead,
                OpClass_FloatMemWrite,
                "LSU_INT_LOAD",
                "LSU_INT_STORE",
                "LSU_FLOAT_LOAD",
                "LSU_FLOAT_STORE",
            ],
            1,
            True,
            5,
        ),
    ]
    # LSQ refactor: 5 AGUs = LoadPorts(3) load-AGU + storeAddrPorts(2)
    # STA-AGU. NumFUs_Mem is declared from the port tree; assert parity.
    assert NumFUs_Mem == sum(fu[4] for fu in FU_Mem), (
        NumFUs_Mem,
        sum(fu[4] for fu in FU_Mem),
    )

    # Per-cluster FU count list (indexed by cluster ID)
    NumFUs_PerCluster = [
        NumFUs_Int,
        NumFUs_Float,
        NumFUs_Branch,
        NumFUs_Vector,
        NumFUs_Mem,
    ]

    # --- Width parameters (Spec §7) ---
    import math

    MaxNumFUs_PerCluster = max(NumFUs_PerCluster) if NumFUs_PerCluster else 1
    FUIdxWidth = max(1, math.ceil(math.log2(MaxNumFUs_PerCluster + 1)))
    MaxOpLatency = max(
        max(fu[2] for fu in FU_Int),
        max(fu[2] for fu in FU_Float),
        max(fu[2] for fu in FU_Branch) if FU_Branch else 1,
        max(fu[2] for fu in FU_Vector),
        max(fu[2] for fu in FU_Mem),
    )
    LatencyWidth = max(1, math.ceil(math.log2(MaxOpLatency + 1)))
    SeqNumWidth = 48  # already defined above as SeqNumWidth=48
    InstListIdxWidth = 16  # IQ instList entry index width
    FaultTypeWidth = 4  # fault type enum width

    # --- Completion width per cluster (Spec §1.2, ADR 0014) ---
    # FUPool fires all completions per cycle (no internal FIFO per ADR 0014).
    # CompletionWidth_c is advisory (max completions per cycle per cluster).
    CompletionWidth_Int = min(IssueWidth_Int, NumFUs_Int)
    CompletionWidth_Float = min(IssueWidth_Float, NumFUs_Float)
    CompletionWidth_Branch = (
        min(IssueWidth_Branch, NumFUs_Branch) if NumFUs_Branch > 0 else 0
    )
    CompletionWidth_Vector = min(IssueWidth_Vector, NumFUs_Vector)
    CompletionWidth_Mem = NumFUs_Mem  # issue width == AGU count (LSQ refactor)

    # ===================================================================
    # ADR-0057 §1: per-class writeback widths — FORMULAS over the FU
    # tables above, never hardcoded literals.  WriteBack's Phase 2 spends
    # these per class; a multi-class bundle defers WHOLE unless every
    # class it writes has width left (whole-bundle deferral replaces the
    # old silent per-dest skip).
    # ===================================================================
    WritebackWidth_Int = NumFUs_Int + DcacheReadPorts + 1  # = 10
    WritebackWidth_Float = NumFUs_Float + DcacheReadPorts  # = 7
    WritebackWidth_Vec = NumFUs_Vector + VLoadPorts  # = 4
    WritebackWidth_FFlags = NumFUs_Float  # = 4
    WritebackWidth_VecElem = IssueWidth_Vector  # = 1 (small class)
    WritebackWidth_VecPred = IssueWidth_Vector  # = 1 (small class)
    WritebackWidth_Mat = IssueWidth_Vector  # = 1 (small class)
    # CC is a small class by elimination (ADR-0057 §1 names VecElem /
    # VecPred / Mat; NumPhysCCRegs = 0 for RISC-V, so this is inert).
    WritebackWidth_CC = IssueWidth_Vector  # = 1 (small class)
    # No-write / faulting completions (effective class mask = empty)
    # spend this per-thread budget in Phase 2 instead of a class width.
    WritebackWidth_Control = 2  # per thread (ADR-0057 §1)

    # ADR-0057 §1: per-class PRF write ports EQUAL the class width
    # (WritePorts[class] := WritebackWidth_<class>).  Exact because a
    # bundle carries at most one dest per register class.
    WritePorts_Int = WritebackWidth_Int
    WritePorts_Float = WritebackWidth_Float
    WritePorts_Vec = WritebackWidth_Vec
    WritePorts_VecElem = WritebackWidth_VecElem
    WritePorts_VecPred = WritebackWidth_VecPred
    WritePorts_Mat = WritebackWidth_Mat
    WritePorts_CC = WritebackWidth_CC
    WritePorts_FFlags = WritebackWidth_FFlags

    # ADR-0057 §6: BAC per-thread training buffer depth.
    BACTrainBufDepth = IssueWidth_Branch * CPredTrainBufDepth  # = 4

    # ADR-0057 (Supersessions): SQStore's borrowed width is renamed — its
    # value is its own (the SQ head batch-pop width), no longer the
    # deleted global's.
    SQCompletePopWidth = 2

    # ===================================================================
    # ADR-0057 §7: Scoreboard production peaks — all writers of a class
    # completing in one cycle.  Deliberately NOT the §1 processing
    # widths: Int's peak (12) exceeds its processing width (10) and
    # FFlags' peak (5) exceeds its (4); sizing acceptance from the
    # processing width would overflow on exactly the maximal-alignment
    # cycle.  The pending_wb_set partitions per class at these sizes and
    # takes ALL requests; a residual overflow is an invariant failure.
    # ===================================================================
    # BranchFU count, derived from the FU_Branch table's first entry
    # (the BranchFU row) — not NumFUs_Branch, which includes the CsrSFU.
    NumBranchFUs = FU_Branch[0][4]  # = 2
    # Int writers: Int cluster (6) + BranchFU (2) + CsrSFU (1) = 9 FUs,
    # plus the LSQ's scalar load returns.
    SbWbSetPeak_Int = (NumFUs_Int + NumBranchFUs + 1) + DcacheReadPorts  # = 12
    SbWbSetPeak_Float = NumFUs_Float + DcacheReadPorts  # = 7
    SbWbSetPeak_Vec = NumFUs_Vector + VLoadPorts  # = 4
    SbWbSetPeak_FFlags = NumFUs_Float + 1  # = 5 (the +1 is the CsrSFU)
    # Small classes (VecElem / VecPred / Mat / CC / Misc) take their
    # peaks from the vector FU count (ADR-0057 §7).
    SbWbSetPeak_Small = NumFUs_Vector  # = 3
    # Total pending_wb_set slots = sum of the per-class partitions
    # (9 classes: Int, Float, Vec, FFlags + 5 small).
    SbPendingWbSetSize = (
        SbWbSetPeak_Int
        + SbWbSetPeak_Float
        + SbWbSetPeak_Vec
        + SbWbSetPeak_FFlags
        + 5 * SbWbSetPeak_Small
    )  # = 43

    # --- issueToExecuteDelay (Spec §4.1, §7) ---
    issueToExecuteDelay = 1  # IQ writes at N, ReadOperand consumes at N+1

    # --- D9: fflags write/read port counts (D9-1) ---
    # The renamable fflags class's physical SRAM lives in CSRFileCL.
    # ADR-0057 §1: the WRITE port count is the class width
    # (WritePorts_FFlags := WritebackWidth_FFlags, derived with the
    # ADR-0057 block above).  The READ port count is not an ADR-0057
    # width; it keeps its pre-ADR value, restated as a formula over the
    # FP issue width (min(IssueWidth_Float, NumFUs_Float) = 2).
    ReadPorts_FFlags = min(IssueWidth_Float, NumFUs_Float)


# ---------------------------------------------------------------------------
# BT2-2: module-level forms of the three routing classmethods.
# The compiled tree's dialect carries module-level functions
# (the mh_ helper machinery) but not classmethod calls on a
# constants class, so Dispatch/IQ call these; they delegate to
# the classmethods above, which remain the single definition.
# ---------------------------------------------------------------------------


def get_cluster_for_opclass(op_class):
    return O3Params.get_cluster_for_opclass(op_class)


def get_opclass_str_for_int(op_class_int):
    return O3Params.get_opclass_str_for_int(op_class_int)


def cluster_base(cluster_id):
    return O3Params.cluster_base(cluster_id)
