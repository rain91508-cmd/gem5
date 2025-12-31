#include "cpu/pyo3/pyo3_cpu.hh"

#include "sim/faults.hh"
#include "sim/full_system.hh"
#include "sim/system.hh"

namespace gem5
{

PyO3CPU::PyO3CPU(const BasePyO3CPUParams &params)
    : BaseCPU(params),
      memPort(name() + ".mem_port", this),
      fetchEvent([this] { fetch(); }, name())
{}

PyO3CPU::~PyO3CPU()
{}

void
PyO3CPU::init()
{
    BaseCPU::init();
}

void
PyO3CPU::startup()
{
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
    if (!fetchEvent.scheduled()) {
        schedule(fetchEvent, clockEdge(Cycles(0)));
    }

    BaseCPU::activateContext(thread_num);
}

void
PyO3CPU::suspendContext(ThreadID thread_num)
{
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
    // TODO: Implement wakeup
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
    // TODO: Implement instruction fetch
}

bool
PyO3CPU::MemPort::recvTimingResp(PacketPtr pkt)
{
    // TODO: Handle memory response
    return true;
}

void
PyO3CPU::MemPort::recvReqRetry()
{
    // TODO: Handle request retry
}

void
PyO3CPU::MemPort::recvTimingSnoopReq(PacketPtr pkt)
{
    // TODO: Handle snoop request
}

void
PyO3CPU::MemPort::recvFunctionalSnoop(PacketPtr pkt)
{
    // TODO: Handle functional snoop
}

} // namespace gem5
