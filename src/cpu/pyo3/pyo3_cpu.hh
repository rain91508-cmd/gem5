#ifndef __CPU_PYO3_PYO3_CPU_HH__
#define __CPU_PYO3_PYO3_CPU_HH__

#include "cpu/base.hh"
#include "mem/port.hh"
#include "params/BasePyO3CPU.hh"

namespace gem5
{

class PyO3CPU : public BaseCPU
{
  public:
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
            return true;
        }
    };

    MemPort memPort;

    // Event for instruction fetch
    EventFunctionWrapper fetchEvent;

    void fetch();
};

} // namespace gem5

#endif // __CPU_PYO3_PYO3_CPU_HH__
