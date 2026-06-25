class O3Params:
    """Design parameters matching gem5 C++ O3 CPU defaults from BaseO3CPU.py."""

    MaxWidth = 8
    RenameWidth = 8
    InsertWidth = min(MaxWidth, RenameWidth)
    MaxThreads = 1
    ROBSize = 192
    IQSize = 64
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
    NumArchIntRegs = 32
    NumArchFloatRegs = 32
    NumRegClasses = 8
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
    FTQEntries = 8
    maxFTPerCycle = 4
    maxTakenPredPerCycle = 1
    IssueWidth = 8
    SquashCheckpointInterval = 16
    FreeInProgressBufDepth = 384
    LoadPorts = 4
    StorePorts = 2
    MaxBPUHistoryDepth = 64
    MaxCheckpoints = 64
    MDU_WakeupWidth = 4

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

    # BPU pipeline latency: 1 or 2 cycles (Spec Section 8.1)
    BPULatency = 1  # Default single-cycle; set to 2 for TAGE

    # BTB configuration (Spec Section 6, Section 8.2)
    BTBEntries = 4096
    BTBWays = 4  # Set-associative; 1 = direct-mapped
    BTBTagBits = 16
    BTBReplPolicy = "lru"  # Replacement policy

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
    CommitPolicy = "RoundRobin"  # SMT commit arbitration: RoundRobin or OldestReady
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
