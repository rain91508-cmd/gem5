---
name: pymtl3-modeling
description: "\"PyMTL3硬件建模代码生成指南。用于生成RTL(寄存器传输级)、CL(周期级)、FL(功能级)三个抽象级别的硬件组件代码。 涵盖: Bits/BitStruct数据类型、Wire/InPort/OutPort信号、@update/@update_ff/@update_once装饰器、 CL/FL接口(CalleeIfcCL/CallerIfcCL/CalleeIfcFL/CallerIfcFL)、参数化组件(construct(s, nbits, ...))、跨层级桥接、仿真测试。 关键规则: 1) RTL用@update/@update_ff, CL混合@update_once(接口)+@update_ff(状态), FL无装饰器 2) RTL赋值<<=/@=, CL/FL用= 3) 跨层级手动桥接,无通用适配器 4) 参数化用construct(s, ...)而非__init__, 使用mk_bits(n)动态创建位宽 5) RTL可综合: +,-,*,&,|,^,~,<<,>>,concat,sext,zext; 禁止/,%,动态内存\""
---

# PyMTL3 代码生成指南

## 核心规则

```python
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL  # RTL接口

class MyComp(Component):
    def construct(s, param=default):
        # 1. 端口 2. 内部信号 3. 子组件 4. 连接 5. 更新块
```

- 命名: 类`CamelCase`, 端口/信号`snake_case`, 使用`s`而非`self`
- 端口命名: 用`in_`而非`in`(Python关键字)
- 隐式端口: 所有组件都有`clk`和`reset`

---

## 抽象级别

| 需求 | 级别 | 装饰器 | 赋值 | 接口 |
|------|------|--------|------|------|
| 可综合硬件 | RTL | @update, @update_ff | <<=, @= | RecvIfcRTL/SendIfcRTL |
| 架构探索 | CL | @update_once, @update_ff | = | CalleeIfcCL/CallerIfcCL |
| 算法验证 | FL | 无 | = | CalleeIfcFL/CallerIfcFL |

### CL装饰器分工

| 逻辑 | 装饰器 | 说明 |
|------|--------|------|
| 检查rdy()/调用method | @update_once | 接口逻辑,即时响应 |
| 纯组合计算 | @update_once | 无状态 |
| Buffer操作/计数器/FSM | @update_ff | 状态更新,时钟触发 |
| reset处理 | @update_ff | 同步复位 |

### 周期(Cycle)与 Tick

**周期(Cycle)** 是硬件时钟的基本时间单位。一个周期内,信号经历两个阶段:

```
Cycle N:
  ├─ 组合逻辑阶段: 输入信号 + 当前寄存器值 → 计算下一状态
  └─ 时钟上升沿: 将计算结果写入寄存器,成为下一周期的初始状态
```

**`sim_tick()`** 是PyMTL3框架的一部分,用于推进仿真一个周期。调用一次 `sim_tick()`,周期计数器 +1,所有寄存器更新一次。

**`sim_tick()` 执行顺序取决于设计类型:**

**CL 设计** (有 `CalleeIfcCL`/`CallerIfcCL` 或 `@update_once`):

```
[line_trace] → @update_ff → flip → @update | @update_once → check_inports
```

**纯 RTL** (无方法端口,无 `@update_once`):

```
@update → [line_trace] → @update_ff → flip → @update → check_inports
```

纯 RTL 中 `@update` 在时钟沿前先执行一次(让组合逻辑稳定),时钟沿后再次执行(传播新寄存器值)。CL 设计只有时钟沿之后的组合逻辑执行(详见下面核心原则)。

### 三种装饰器的区别

| 特性 | `@update` | `@update_ff` | `@update_once` |
|------|-----------|--------------|----------------|
| 触发时机 | 组合逻辑,信号变化时执行 | 时钟上升沿,每周期一次 | 信号变化时执行,收敛后停止 |
| 执行次数 | 多次,直到收敛 | 每周期一次 | 每周期一次 |
| 赋值符号 | `@=` | `<<=` | `=` |
| 可读 `s.reset` | 否 | 是 | 否 |
| 写入何时可见 | 本 tick 内 | **下 tick** | 本 tick 内 |
| 用途 | RTL 组合逻辑 | 状态寄存器 | CL 接口逻辑 |

**核心区别**: `@update`/`@update_once` 计算的是**本周期**的组合输出;`@update_ff` 的 `<<=` 在**下周期**才生效。

### CL 核心原则: @update_once vs @update_ff

**`@update_once` 是组合逻辑**,所有 `@update_once` 块在本周期内收敛。写入的变量在本周期内对其他 `@update_once` 块可见。

**`@update_ff` 是时钟上升沿触发的**,写入的寄存器值在**下一周期**才生效。

**CL 的 `sim_tick()` 执行顺序: `@update_ff` 先于 `@update_once`。**

```
CL sim_tick():
  [line_trace] → @update_ff → flip → @update | @update_once → check_inports
```

这意味着:
- `@update_ff` 读取的是**上一周期 `@update_once`或者 callee method 写入的 pending 值**
- `@update_once` 读取的是**本周 FD 经 flip 后可见的寄存器值**(即上一周期 `@update_ff` 提交的持久状态)
- `@update_once` 写入的 pending 值在本周期内对 `@update_once` 可见,但对 `@update_ff` 是**下一周期**才可见

**重要: 纯 RTL 的 `sim_tick()` 顺序不同:**

```
RTL sim_tick():
  @update → @update_ff → flip → @update → check_inports
```

纯 RTL 中组合逻辑在时钟沿之前执行一次(让信号稳定),时钟沿之后又执行一次(传播新寄存器值)。而 CL 设计只有时钟沿之后的组合逻辑执行。

**`@update_ff` 执行顺序在组件之间是未定义的。** 父组件的 `@update_ff` 可能在子组件的 `@update_ff` 之前或之后执行。因此:

1. **不能依赖子组件的 `@update_ff` 在父组件的 `@update_ff` 之前执行**来确保数据已提交。
2. **不能依赖父组件的 `@update_ff` 在子组件的 `@update_ff` 之前执行**来确保请求已处理。
3. **跨组件边界的同周期读-after-write是不安全的。** 如果需要读取子组件刚写入的数据,必须通过组合接口(CalleeIfcCL方法)在 `@update_once` 中读取,而不是在 `@update_ff` 中读取子组件的寄存器状态。

**Pending Buffer 示例**: 请求在 Cycle N 的 `@update_once` 缓冲,Cycle N+1 的 `@update_ff` 处理

```python
@update_once
def up_interface():
    if s.recv.rdy():
        s.pending_val = True          # 供下一周期 @update_ff 读取

@update_ff
def up_state():
    if s.pending_val:                 # 读取上一周期 @update_once 设置的值
        s.reg <<= s.recv_msg          # <<= 下周期生效
        s.pending_val = False         # 清除 pending(已被消费)
```

**重要**: 多个 `@update_ff` 块**不能**互相读取对方 `<<=` 的结果。如果 CL 的 `@update_ff` 分多个 phase(后一个读前一个的状态),RTL 中必须合并成 `@update` 组合链。

### CL 5-Layer Design Pattern

CL components follow a strict 5-layer decomposition.  Each layer has a distinct responsibility,
variable naming convention, and execution phase.  Violating these boundaries is the #1 source
of CL timing bugs.

```
┌──────────────────────────────────────────────────────────────┐
│ Layer 1: Callee methods (combinational, called by test/blocks)│
│   Stores into: pending_* variables                           │
│   Reads from:  state_* variables only                        │
│   rdy() guard: checks pending_* slot availability            │
├──────────────────────────────────────────────────────────────┤
│ Layer 2-4: @update_once blocks (run in update phase)         │
│                                                              │
│   Layer 2 (input processing):  pending_* → next_*            │
│   Layer 3 (intermediate):      next_*    → next_*            │
│   Layer 4 (caller):            pending_*/next_* → ext calls  │
├──────────────────────────────────────────────────────────────┤
│ Layer 5: @update_ff block (runs at clock edge)               │
│   s.reset: clears all state_* variables                      │
│   Normal:  commits next_* → state_* ( <<= or direct write )  │
│   ⚠  MUST NOT clear pending_* — set by Layer 1,              │
│       consumed by the last consumer (Layer 2-4 or Layer 5)   │
│   No interface calls, no complex logic                       │
└──────────────────────────────────────────────────────────────┘
```

**Key timing** (CL mode: `@update_ff` runs before `@update_once`):

1. **Cycle N, @update_ff phase** → Layer 5 commits previous layers' `next_*` → `state_*`
2. **Cycle N, @update_once phase** → Layers 2-4 read committed `state_*`, write new `pending_*`/`next_*`
3. **Cycle N, combinational** → Layer 1 (callee methods) stores into `pending_*`
4. **Cycle N+1, @update_ff phase** → Layer 5 commits this cycle's `next_*`

**Who clears `pending_*`** — **the last consumer clears it.**  There is no fixed layer assignment:

| Scenario | Written by | Last consumer | Cleared by |
|----------|-----------|--------------|------------|
| Callee method → @update_once → _next_* | Layer 1 | Layer 4 (@update_once) reads, processes, and clears `pending_*` | Layer 4 |
| Callee method → pending_op_* → @update_ff applies | Layer 1 or Layer 4 | Layer 5 (@update_ff) reads, applies to state_*, and clears `pending_*` | Layer 5 |

**Critical**: the clearing layer runs AFTER the writing layer in the CL schedule
(`@update_ff` → flip → `@update_once`).  If `@update_once` is the consumer,
it's safe for it to clear because it runs after `@update_ff`.  But if
`@update_ff` is the consumer, it MUST NOT clear `pending_*` that Layer 1
sets for Layer 4 — `@update_ff` runs FIRST and would destroy them.

**Constraint pattern** — each `@update_once` block must declare its dependencies:

```python
# Layer 2 (input processing): runs after callee methods store pending_*
@update_once
def up_process():
    if s.pending_req is not None:
        s.next_val = s.pending_req + 1
        s.pending_req = None          # consumed

s.add_constraints(
    M(s.recv_req) < U(up_process),   # recv stores before process reads
    M(s.recv_req.rdy) < U(up_process),
)

# Layer 4 (caller): runs after its input dependencies
@update_once
def up_caller():
    if s.next_val is not None:
        s.send(s.next_val)
        s.next_val = None

s.add_constraints(
    U(up_process) < U(up_caller),    # process produces before caller consumes
)

# Layer 5 (state commit): no interface calls, no complex logic
@update_ff
def up_state():
    if s.reset:
        s.state_val = 0
    else:
        s.state_val <<= s.next_val   # or s.state_val = s.next_val
```

**Variable naming conventions:**

| Prefix | Written by | Read by | Persistence | Cleared by |
|--------|-----------|---------|-------------|-----------|
| `pending_*` | Layer 1 (CalleeIfcCL) or Layer 4 (@update_once) | Layers 2-4 (@update_once) or Layer 5 (@update_ff) | 1 cycle (until consumed) | Last consumer |
| `next_*`    | @update_once (Layers 2-4) | @update_ff (Layer 5) | 1 cycle (committed at clock edge) | (overwritten next cycle) |
| `state_*`   | @update_ff (Layer 5) | Callee methods, @update_once | Across cycles | (never, persists) |

**Key rule for `pending_*`**: the last consumer always clears. This is NOT tied to a specific layer number — it depends on consumption order.

When `pending_*` is consumed by @update_once → Layer 4 clears it (e.g., `s.pending_req = None`).
When `pending_*` is consumed by @update_ff → Layer 5 clears it after applying (e.g., `s._pending_fq_push_valid[tid] = False`).

**Common violations:**

| Violation | Symptom | Fix |
|-----------|---------|-----|
| Callee writes `state_*` | Persistent state modified outside @update_ff | Buffer through `pending_*` |
| @update_once calls external interface without constraint | Interface call order non-deterministic | Add `M(callee) < U(update_once)` |
| @update_ff contains interface calls | @update_ff ordering undefined across components | Move to @update_once caller |
| @update_ff has complex processing | RTL conversion harder, timing unclear | Move to processing @update_once |
| Multiple layers in one @update_once | Dependency ordering lost | Split into separate @update_once + constraints |
| **@update_ff clears pending_*** | **Pending ops silently lost (runs before Layer 4)** | **Consumer clears; if Layer 4 is consumer, Layer 5 MUST NOT touch pending_*** |
| **CalleeIfcCL mutates state_*** | **Persistent state modified outside @update_ff** | **Buffer through pending_* → @update_once → next_* → @update_ff** |
| **@update_once mutates inline linked-list state** | **Queue/buffer state changed in update phase** | **Buffer ops to pending_* arrays; @update_ff applies them** |


### CL Pending Buffer 模式

这是CL建模中最核心的模式。所有跨组件的状态修改请求都应通过pending buffer传递。

**重要: `@update_ff` 在 `sim_tick()` 中先于 `@update_once` 执行。** pending buffer 跨周期传递数据:

```
Cycle N sim_tick():
  ├─ 1. @update_ff: 处理上一周期(Cycle N-1)缓冲的 pending 请求
  │   - 修改持久状态 (寄存器、SRAM、链表)
  │   - 用 <<= 写入影子副本
  │   - 示例: 取消 squashed thread 的 alloc → 提交剩余 alloc → 执行 squash
  │
  ├─ 2. 双缓冲翻转 (影子副本对组合逻辑可见)
  │
  └─ 3. @update_once + CalleeIfcCL 方法 (组合阶段)
      ├─ @update_once 读取已提交的持久状态
      ├─ @update_once 调用 CalleeIfcCL 方法 (跨组件通信)
      │   └─ CalleeIfcCL 方法: 缓冲新请求到本组件的 pending 变量
      │      (alloc → _pa_*, squash_to → _ps_*, push → _pp_*)
      └─ @update_once 处理同周期转发 (读取 pending → 调用 CallerIfcCL)

Cycle N+1 sim_tick():
  ├─ 1. @update_ff: 处理 Cycle N 缓冲的 pending 请求
  └─ ...
```

**CalleeIfcCL 方法与 @update_once 的分工:**

| | CalleeIfcCL 方法 | `@update_once` 块 |
|---|---|---|
| 触发 | 被其他组件的 `@update_once` 调用 | 由 `sim_tick()` 的 `update_schedule` 调度执行 |
| 时机 | 在 `@update_once` 执行期间内联调用 | 在 `@update_ff` 和 flip 之后执行 |
| 职责 | 缓冲请求到 pending 变量 | 读取持久状态、调用方法、处理转发 |
| 持久状态 | 只写 pending,不碰持久状态 | 只读不写 |
| 赋值符号 | `=` (Python 变量赋值) | `=` (Python 变量赋值) |

**关键规则:**
- CalleeIfcCL方法只写pending buffer,不碰持久状态
- `@update_once` 只读持久状态(不写 `<<=`),可以处理 pending 的同周期转发
- `@update_ff` 处理所有pending请求,更新持久状态
- **所有跨周期持久状态必须在 `@update_ff` 中更新。** 任何 CalleeIfcCL 方法或 `@update_once` 块都不能直接修改持久状态(寄存器、SRAM、链表指针等)。持久状态的修改只能发生在 `@update_ff` 中。
- 没有组件需要同周期读-after-write — 读的是上一周期已提交的状态
- Pending buffer必须是固定大小的数组,有最大容量限制(协议约束,溢出是调用方bug)

### Inline StorageManager — Pending-Ops Buffer Variant

For large linked-list state (fetch queues, preload/decode buffers), a full `_next_`/`_state_` copy would be wasteful.  Instead, buffer the **operations**:

```
Layer 4 (@update_once):  push/pop/flush → pending_op_*  (tracks count, no state mutation)
Layer 5 (@update_ff):    reads pending_op_*, applies to state_*
```

Same invariant as the scalar `_next_`/`_state_` pattern: **only `@update_ff` modifies `state_*`**.

```python
# Layer 4 — buffer operations (no state mutation)
@update_once
def up_process():
    if s._fq_count[tid] < max_size:
        s._pending_fq_push_tid[tid] = tid       # buffer push
        s._pending_fq_push_inst[tid] = inst
        s._pending_fq_push_valid[tid] = True

    if s._fq_count[tid] > 0:
        inst = s._fq_data[s._fq_head[tid]]       # peek (read committed state)
        s._pending_fq_pop_tid[tid] = tid         # buffer pop
        s._pending_fq_pop_valid[tid] = True
        return inst

# Layer 5 — apply buffered operations to state (only state_* mutation site)
@update_ff
def up_commit():
    if s.reset:
        for tid in range(num_threads):           # reset state_*
            s._fq_head[tid] = 0
            s._fq_tail[tid] = 0
            s._fq_count[tid] = 0
    else:
        for tid in range(num_threads):
            if s._pending_fq_pop_valid[tid]:     # apply pop (Layer 5 clears)
                idx = s._fq_head[tid]
                s._fq_head[tid] = s._fq_next[idx]
                s._fq_count[tid] -= 1
                s._pending_fq_pop_valid[tid] = False
            if s._pending_fq_push_valid[tid]:    # apply push (Layer 5 clears)
                idx = s._fq_free_head
                s._fq_data[idx] = s._pending_fq_push_inst[tid]
                ...
                s._pending_fq_push_valid[tid] = False
```

**Multi-pop same-cycle visibility**: when Layer 4 pops N items from the same
thread in one cycle, a pending-pop counter tracks progress through the linked
list without mutating committed state:

```python
pending = s._pending_fq_pop_count[tid]
if s._fq_count[tid] > pending:
    idx = s._fq_head[tid]
    for _ in range(pending):       # walk forward by already-buffered pops
        idx = s._fq_next[idx]
    s._pending_fq_pop_count[tid] = pending + 1
    return s._fq_data[idx]         # return Nth item, state untouched
```

**Selection guide:**

| Pattern | State shape | Cost | Use when |
|---------|-----------|------|----------|
| `_next_`/`_state_` copy | Scalar/small arrays | Copy entire state every cycle | Counters, GHR, FSM status, BTB entries (small) |
| `pending_op_*` buffer | Large linked-list arrays | Only buffer operations | Fetch queue, preload buffer, decode buffer |

---

## 数据类型

### Bits
- 预定义: `Bits1`-`Bits255`, `Bits384`, `Bits512`; 简写: `b1`-`b255`
- 动态: `mk_bits(n)` 运行时位宽

```python
s.out @= s.a + s.b                    # 算术(模运算,结果宽度=max)
s.out @= s.a & s.b | s.c              # 位运算
s.is_eq @= s.a == s.b                 # 比较 → Bits1
msb = s.data[31:24]                   # 切片 MSB:LSB
s.out @= concat(s.a, s.b)            # 拼接
s.out @= sext(s.a, 16)               # 符号扩展到16位
s.out @= zext(s.a, 16)               # 零扩展
```

### BitStruct

```python
@bitstruct
class Point:
    x: Bits8
    y: Bits8

# 嵌套
@bitstruct
class Line:
    start: Point
    end: Point

# 使用
s.pt = Wire(Point)
s.out @= Point(s.in_.x + 1, s.in_.y + 2)   # @update
s.reg <<= Point(0, 0)                        # @update_ff
pt.to_bits()           # → Bits
Point.from_bits(bits)  # → Point
```

### Nested BitStruct

```python
@bitstruct
class Line:
    start: Point
    end: Point

@update
def up_nested():
    # 访问嵌套字段
    mid_x = (s.in_line.start.x + s.in_line.end.x) >> 1
    mid_y = (s.in_line.start.y + s.in_line.end.y) >> 1
    s.out_mid @= Point(mid_x, mid_y)
```

---

## 信号类型

| 类型 | 声明 | @update | @update_ff | 用途 |
|------|------|:-------:|:----------:|------|
| Wire | Wire(BitsN) | @= | <<= | 内部信号(不暴露) |
| InPort | InPort(BitsN) | 读 | 读 | 输入(只读) |
| OutPort | OutPort(BitsN) | @= | <<= | 输出(可外部连接) |

**Wire vs OutPort**: Wire内部使用; OutPort可被外部连接

---

## RTL建模

### 更新块

```python
@update              # 组合逻辑 - 运行到收敛; 不能读s.reset
def up_comb():
    s.out @= s.in_ + 1           # 阻塞赋值

@update_ff           # 时序逻辑 - 每周期一次; 唯一可读s.reset的地方
def up_seq():
    if s.reset:
        s.reg <<= 0              # 非阻塞赋值
    else:
        s.reg <<= s.in_
```

### 连接

```python
s.sub.in_ //= s.in_port          # 信号到信号
connect(s.recv, s.in_q.enq)      # 接口到接口
```

### 接口与队列

```python
s.recv = RecvIfcRTL(Bits128)     # .msg, .val, .rdy
s.send = SendIfcRTL(Bits32)

# 多接口
class RouterRTL(Component):
    def construct(s):
        s.in_ = RecvIfcRTL(Bits32)
        s.out0 = SendIfcRTL(Bits32)
        s.out1 = SendIfcRTL(Bits32)

# 接口数组
s.in_ = [RecvIfcRTL(Bits32) for _ in range(n)]
```

**RTL队列** (来自 `pymtl3.stdlib.queues`):

三种延迟变体,使用 `@update`/`@update_ff` 和信号接口(RecvIfcRTL/SendIfcRTL):

| 队列 | 延迟 | 行为 |
|------|------|------|
| **PipeQueueRTL** | 1-cycle pipe | `recv.rdy <= send.rdy \| ~full`(前视),接受背靠背传输 |
| **NormalQueueRTL** | 1-cycle | 标准FIFO: `recv.rdy <= ~full`,数据至少延迟1周期 |
| **BypassQueueRTL** | same-cycle bypass | 空时旁路mux选通`recv.msg`, `send.val <= (count>0) \| recv.val` |

```python
from pymtl3.stdlib.queues import PipeQueueRTL, NormalQueueRTL, BypassQueueRTL

# PipeQueueRTL — 管线缓冲(前视rdy,接受背靠背)
s.pipe_q = PipeQueueRTL(Bits32, num_entries=2)
s.pipe_q.enq //= s.recv      # RecvIfcRTL → 队列
s.send //= s.pipe_q.deq       # 队列 → SendIfcRTL

# NormalQueueRTL — 标准FIFO
s.norm_q = NormalQueueRTL(Bits32, num_entries=4)

# BypassQueueRTL — 同周期旁路
s.bypass_q = BypassQueueRTL(Bits32, num_entries=2)
# 空时: recv.msg 直接出现在 deq.send.msg (零周期延迟)
# 非空时: 表现如正常FIFO

# 1-entry专用变体(优化面积):
from pymtl3.stdlib.queues import PipeQueue1EntryRTL, NormalQueue1EntryRTL, BypassQueue1EntryRTL
s.q1 = PipeQueue1EntryRTL(Bits32)
```

**选择指南**:
- **Pipe**: 流水线寄存器。需要前视rdy(当send端可以接收时,recv端可以同时接收新数据)。
- **Normal**: 标准缓冲。简单FIFO行为,数据至少延迟1周期。
- **Bypass**: 旁路。空时零延迟转发,避免不必要的流水线停顿。

### 可综合约束

**允许**: `+`, `-`, `*`, `&`, `|`, `^`, `~`, `<<`, `>>`, `==`/`!=`/`<`/`>`/`<=`/`>=`, `concat`, `sext`, `zext`, `reduce_and/or/xor`, `if-else`(无变量边界循环)

**禁止**: `/`, `%`, 动态内存, Python变量边界循环

**信号索引数组的限制**: `@update` 中不能用信号值作为数组索引:

```python
# 错误 - 不可综合
tid = s.some_input
s.out @= s.ftq_status[tid]   # tid 是信号,不是常量

# 正确 - 小数组用 MUX 树
for t in range(max_threads):
    if tid == mk_bits(tid_bits)(t):
        s.out @= s.ftq_status[t]

# 正确 - 大数组用 SRAM
s.rd_addr @= tid
s.out @= s.mem[s.rd_addr]
```

**阈值**: MUX 树适用于 ≤16 个元素。超过 16 个元素应使用 SRAM。

### RTL模板

```python
class {Name}RTL(Component):
    def construct(s, nbits={default}):
        s.in_ = InPort(mk_bits(nbits))
        s.out = OutPort(mk_bits(nbits))

        @update_ff
        def up_seq():
            if s.reset:
                s.out <<= 0
            else:
                s.out <<= {logic}
```

### 参数化组件模板

```python
class {Name}(Component):
    def construct(s, nbits=32, num_entries=8):
        # 使用参数定义端口
        s.in_ = InPort(mk_bits(nbits))
        s.out = OutPort(mk_bits(nbits))
        s.addr = InPort(mk_bits(max(1, (num_entries-1).bit_length())))

        # 使用参数创建信号数组
        s.regs = [Wire(mk_bits(nbits)) for _ in range(num_entries)]

        # 参数用于比较时需转换为Bits类型
        max_addr = mk_bits(s.addr.dtype.nbits)(num_entries - 1)

        @update_ff
        def up_logic():
            if s.reset:
                for i in range(num_entries):
                    s.regs[i] <<= 0
            elif s.addr <= max_addr:
                s.out <<= s.regs[s.addr]

# 实例化
dut = {Name}(nbits=16, num_entries=4)
```

---

## CL建模

### 接口

```python
s.recv = CalleeIfcCL(Type=Bits128)   # 被调用; Type=None支持Python对象
s.send = CallerIfcCL(Type=Bits32)    # 调用他人

# 多接口
class ArbitratorCL(Component):
    def construct(s):
        s.recv0 = CalleeIfcCL(Type=Bits32)
        s.recv1 = CalleeIfcCL(Type=Bits32)
        s.send = CallerIfcCL(Type=Bits32)

# 接口数组
s.recv = [CalleeIfcCL(Type=Bits32) for _ in range(n)]

# 队列连接
s.in_q = PipeQueueCL(Type=Bits32, num_entries=2)
s.in_q.enq //= s.recv

# 必须检查rdy()
@update_once
def up_cl():
    if s.in_q.deq.rdy() and s.send.rdy():
        s.send(process(s.in_q.deq()))
```

### @non_blocking 装饰器

`@non_blocking` 是创建 `CalleeIfcCL` 的简写语法,定义在 `ComponentLevel6`:

```python
# 这两个写法等价:

# 写法1: @non_blocking 简写
@non_blocking(lambda s: len(s.queue) > 0)
def deq(s):
    return s.queue.pop()

# 写法2: 显式创建 CalleeIfcCL
def deq(s):
    return s.queue.pop()
def deq_rdy():
    return len(s.queue) > 0
s.deq = CalleeIfcCL(Type=None, method=deq, rdy=deq_rdy)
```

`@non_blocking(rdy, Type=None)` 的参数:
- `rdy`: 一个函数/lambda,在被调用时返回就绪状态(True/False),作为 `.rdy()` 方法的实现
- `Type`: 可选,消息的数据类型(如 `Bits32`),用于类型检查

**机理**: 在组件构造阶段(`_handle_decorated_methods`),`@non_blocking` 检测到方法上的 `_non_blocking_rdy` 属性,自动将方法替换为一个 `CalleeIfcCL` 实例,其中 `.method` 指向原方法,`.rdy` 指向 rdy 函数。

### Python对象

**CL 建模完成检查**: 在声明 CL 模型完成之前,必须对照 [CL_MODELING_CHECKLIST.md](CL_MODELING_CHECKLIST.md) 逐项检查。如果任何一项未通过,修复后再继续。 checklist 涵盖: 状态更新规范、算法复杂度、数据结构、接口设计、数据类型、复位初始化、时序周期精度、冗余代码清理、文档注释。

### CL模板 (混合使用)

```python
class {Name}CL(Component):
    def construct(s):
        s.queue = []
        s.send_en = False

        def {method}({args}):
            return {result}

        def {method}_rdy():
            return {condition}

        s.{ifc} = CalleeIfcCL(method={method}, rdy={method}_rdy)

        @update_once
        def up_interface():
            if s.{ifc}.rdy() and s.queue:
                s.{ifc}()
                s.send_en = True
            else:
                s.send_en = False

        @update_ff
        def up_state():
            if s.reset:
                s.queue = []
            elif s.send_en and s.queue:
                s.queue.pop(0)
```

### CL纯组合模板

```python
class {Name}CL(Component):
    def construct(s):
        def {method}({args}):
            {logic}
            return {result}

        s.{ifc} = CalleeIfcCL(method={method})
        # 纯组合只用@update_once,无需@update_ff
```

### CL队列

CL队列使用 Python `deque` 作为存储,通过 `@non_blocking` 方法接口(`enq`/`deq`/`peek`)访问。有三种延迟变体:

| 队列 | 约束 | 延迟 | 行为 |
|------|------|------|------|
| **PipeQueueCL** | `M(deq) < M(enq)` | **1周期**: enq在N, deq在N+1 | deq先读旧数据 → enq再存新数据。同一周期不能enq又deq。 |
| **BypassQueueCL** | `M(enq) < M(deq)` | **同周期**: enq和deq可在同一周期 | enq先存 → deq后读。相当于带存储的"寄存器"(不被消费则保持)。 |
| **NormalQueueCL** | `U(up_pulse) < M(rdy)` | **同周期**,但rdy由@update计算 | 组合逻辑计算`enq_rdy`/`deq_rdy`,方法guard引用这些计算值。 |

```python
from pymtl3.stdlib.queues import PipeQueueCL, BypassQueueCL, NormalQueueCL

# PipeQueueCL — 管道缓冲(1周期延迟)
s.pipe_q = PipeQueueCL(num_entries=2)
s.pipe_q.enq //= s.recv                     # 连接CalleeIfcCL

@update_once
def up_forward():
    if s.pipe_q.deq.rdy() and s.send.rdy():
        s.send(process(s.pipe_q.deq()))      # 1周期后才可见

# BypassQueueCL — 同周期转发(zero-cycle bypass)
s.bypass_q = BypassQueueCL(num_entries=2)
s.bypass_q.enq //= s.recv

@update_once
def up_bypass():
    if s.bypass_q.deq.rdy() and s.send.rdy():
        s.send(s.bypass_q.deq())              # 同一周期可见

# NormalQueueCL — 同周期转发+组合rdy
s.norm_q  = NormalQueueCL(num_entries=2)
s.norm_q.enq //= s.recv

@update_once
def up_normal():
    if s.norm_q.deq.rdy() and s.send.rdy():
        s.send(s.norm_q.deq())
```

**选择指南**:
- **PipeQueueCL**: 管线级隔离。需要明确1周期延迟(如寄存器输出)。读旧→写新。
- **BypassQueueCL**: 同周期转发。需要零延迟转发(stdlib中默认选择)。写新→读新。
- **NormalQueueCL**: rdy信号需要组合逻辑计算(如跨周期状态),或rdy依赖于多个信号。

### CL延迟管线

```python
from pymtl3.stdlib.delays import DelayPipeDeqCL, DelayPipeSendCL

# DelayPipeDeqCL: 可配置延迟(deq接口)
s.delay = DelayPipeDeqCL(delay=3)
s.delay.enq //= s.recv

@update_once
def up_delay():
    if s.delay.deq.rdy() and s.send.rdy():
        s.send(s.delay.deq())

# delay=0: 同周期旁路(M(enq) < M(deq))
# delay>=1: @update_once每周期推进管线
#   U(up_delay) < M(peek/deq/enq) — 管线推进在所有方法之前

# DelayPipeSendCL: 可配置延迟(send接口)
s.delay2 = DelayPipeSendCL(delay=3)
s.delay2.enq //= s.recv                   # delay=0时: connect(enq, send) 纯组合
# delay>=1: @update_once从管线尾转发到send
```

### 约束 (add_constraints)

`add_constraints` 告诉调度器**更新块和方法之间的执行顺序**。约束系统构建由 `GenDAGPass` 消费的有向无环图(DAG),然后由 `SimpleSchedulePass`/`DynamicSchedulePass` 拓扑排序生成扁平调度。

**约束类型** (定义在 `ConstraintTypes.py`):

| 类型 | 引用对象 | 示例 |
|------|----------|------|
| `U(f)` | `@update`/`@update_once` 块 | `U(up_forward)` |
| `M(m)` | CalleePort方法 | `M(s.recv)`, `M(s.enq)` |
| `RD(sig)` | 读信号 | `RD(s.out)` |
| `WR(sig)` | 写信号 | `WR(s.send.en)` |

**语法**:

```python
s.add_constraints(
    M(s.recv) < U(up_forward),    # recv方法 在 up_forward之前
    U(up_forward) < M(s.send),    # up_forward 在 send方法之前
    U(up_pulse) < M(s.enq.rdy),   # update块 在 rdy guard之前
    M(s.enq) < M(s.deq),          # enq方法 在 deq方法之前
    M(s.recv) > M(s.give),        # recv方法 在 give方法之后 (等价于 M(give) < M(recv))
)
```

**隐式约束** (自动生成):

**`WR(x) < RD(x)`** — 写信号`x`的更新块,在**所有**读`x`的块之前执行。这是 `GenDAGPass` 自动从信号读写分析生成的,处理嵌套字段、切片和祖先信号:

```python
# 如果 up_A 写 s.x, up_B 读 s.x
# 自动生成: U(up_A) < U(up_B) — 写者在读者之前
```

**显式约束的应用场景**:

1. **同周期转发**: 确保CalleeIfcCL方法在`@update_once`之前存储数据

```python
s.entry = None

@non_blocking(lambda s: s.entry is None)
def recv(s, msg):
    s.entry = msg

@update_once
def up_forward():
    if s.entry is not None and s.send.rdy():
        s.send(s.entry)
        s.entry = None

s.add_constraints(
    M(s.recv) < U(up_forward),     # recv存储 → forward发送(同周期)
    M(s.recv.rdy) < U(up_forward), # rdy检查 → forward发送(同周期)
)
```

2. **管线推进优先**: 确保`@update_once`管线旋转在方法调用之前

```python
# DelayPipeDeqCL (delay>=1) 内部:
# @update_once up_delay 每周期旋转 deque
# 确保旋转发生在 enq/deq/peek 之前
s.add_constraints(
    U(up_delay) < M(s.enq),
    U(up_delay) < M(s.deq),
    U(up_delay) < M(s.peek),
    U(up_delay) < M(s.enq.rdy),
)
```

3. **Bypass队列**: enq在deq前,实现同周期旁路

```python
# BypassQueueCL 内部:
s.add_constraints(
    M(s.enq) < M(s.deq),     # enq先存 → deq后读(同周期可见)
    M(s.enq) < M(s.peek),    # enq先存 → peek后读(同周期可见)
)
```

4. **Pipe队列**: deq在enq前,实现1周期延迟

```python
# PipeQueueCL 内部:
s.add_constraints(
    M(s.peek) < M(s.enq),    # peek读旧数据 → enq存新数据
    M(s.deq)  < M(s.enq),    # deq读旧数据 → enq存新数据
)
```

**约束的边界: 仅同周期数据依赖 (CRITICAL)**

约束 (`M<U`, `U<U`, `M<M`) 只表达**同一 tick 内**的组合数据依赖。`@update_once` 块与 `CalleeIfcCL` 方法均为**组合逻辑**,在本 tick 内读 `pending_*`/`next_*`、写本 tick 可见的输出——约束只声明"谁写在谁读之前",且都在同一周期。

- **跨周期传递是 `@update_ff` 的职责,不是约束。** `@update_ff` 在时钟沿把 `next_*`/`pending_*` 提交成 `state_*`,提供 1 周期寄存器延迟。用约束强制"先处理上周期数据、再接收本周期数据"是误用组合约束表达跨周期关系——该寄存器边界本就存在。
- **反面模式: 用 U<U 父-子排序做跨周期序列化。** 勿写 `U(child.up_process) < U(parent.up_process)`(或反向)来让子块先处理上周期数据、父块再写本周期数据。这会把同周期组合约束误用于跨周期关系:既在本周期内强制错误顺序,又会**产生组合环**(与合法的 `M(callee) < U(child)` 配对后传播成 `U(parent) < U(child)` 环)。
- **跨周期顺序的正确做法(勿用约束):**
  - 同一周期内排序 `CalleeIfcCL` 写与其消费的 `@update_once`: `M(callee) < U(block)`(合法同周期 M→U 依赖)。
  - 块内两阶段在同周期排序: 拆分块并加 `U(phase1) < U(phase2)`。
  - 数据跨周期传递: 依赖 `@update_ff`(寄存器)。**勿为此加约束。**
- **硬件心智模型:** `pending_*`/`next_*` 是组合线(同周期可见);`state_*` 是寄存器(边沿提交)。约束排序线,寄存器分隔周期。用约束跨越周期 = 在硬件有寄存器的地方建模组合环——调度器会拒绝(`UpblkCyclicError`)或产生错误同周期顺序。

> 完整检查清单见 [CL_MODELING_CHECKLIST.md](CL_MODELING_CHECKLIST.md) → **Constraint discipline — constraints express SAME-CYCLE data dependencies only**。

**方法与方法(M-M)约束**: 两个方法之间的执行顺序

```python
s.add_constraints(
    M(s.peek) < M(s.enq),     # peek在enq之前(先读后写)
    M(s.deq)  < M(s.enq),     # deq在enq之前
)
```

**方法等价(M==M)**: 声明两个方法在调度中处于同一位置

```python
s.add_constraints(
    M(s.enq) == M(s.deq),     # enq和deq在同一调度位置
)
```

**调度算法**: 约束图经过 `GenDAGPass` 构建后,由以下调度器之一处理:

| 调度器 | 方法 | 特点 |
|--------|------|------|
| `SimpleSchedulePass` | Kahn拓扑排序+随机shuffle | 简单,等价块随机排序 |
| `DynamicSchedulePass` | Kosaraju SCC分解+拓扑排序 | 处理组合环,禁止@update_once参与环 |
| `Mamba2020Pass` | SCC+分支度优先级 | 为PyPy JIT优化trace长度 |

**执行顺序**(每个 `sim_tick()`):
1. `@update_ff` 块 (时钟沿)
2. double-buffer flip (影子寄存器交换)
3. `@update` + `@update_once` 混合调度
4. 顶层InPort检查

`@update` 和 `@update_once` 在**同一个扁平调度**中混合排序,区分仅在于 `@update_once` 允许调用方法端口。

---

## FL建模

- 零延迟 - 立即执行,无需`sim_tick()`
- 任意Python类型
- 无需`rdy()`检查

```python
class AdderFL(Component):
    def construct(s):
        s.add = CalleeIfcFL(method=lambda a, b: a + b)

dut = AdderFL()
dut.elaborate()
dut.apply(DefaultPassGroup())
result = dut.add(10, 20)   # → 30
```

### 多FL接口

```python
class MemFL(Component):
    def construct(s):
        s.mem = {}
        s.read = CalleeIfcFL(method=lambda a: s.mem.get(a, 0))
        s.write = CalleeIfcFL(method=lambda a, v: s.mem.update({a: v}) or True)
```

### 连接FL组件

```python
class PipelineFL(Component):
    def construct(s):
        s.src = ProducerFL()
        s.dst = ConsumerFL()
        s.get = CallerIfcFL()
        s.push = CallerIfcFL()
        s.get //= s.src.produce
        s.push //= s.dst.consume

    @update_once
    def up_pipe():
        s.push(s.get())
```

### FL接口总结

| 元素 | 语法 | 说明 |
|------|------|------|
| Callee | `s.p = CalleeIfcFL(method=func)` | method=关键字必需 |
| Caller | `s.p = CallerIfcFL()` | 无函数参数 |
| 连接 | `s.caller //= s.callee` | 用//=而非// |
| 调用 | `result = dut.port(args)` | 如Python函数 |

---

## 跨层级连接

**无通用CL2RTL_Adapter或RTL2CL_Adapter**

| From | To | 方法 |
|------|-----|------|
| RTL | RTL | `s.a //= s.b` |
| CL | CL | `s.a //= s.b` |
| FL | FL | `s.a //= s.b` |
| CL | RTL | 手动@update_once桥接 |
| FL | CL | 手动桥接(检查rdy()) |

### CL→RTL桥接

```python
@update_once
def up_bridge():
    if s.cl_src.gen.rdy():
        s.rtl_dst.recv.msg @= s.cl_src.gen()
        s.rtl_dst.recv.val @= 1
    else:
        s.rtl_dst.recv.val @= 0
```

---

## 参数化与结构组合

```python
class RegFile(Component):
    def construct(s, nbits=32, num_entries=8):
        addr_bits = max(1, (num_entries - 1).bit_length())
        s.addr = InPort(mk_bits(addr_bits))
        s.regs = [Wire(mk_bits(nbits)) for _ in range(num_entries)]

        max_addr = mk_bits(addr_bits)(num_entries - 1)  # Bits与int比较需转换

        @update_ff
        def up_rf():
            if s.reset:
                for i in range(num_entries): s.regs[i] <<= 0
            elif s.addr <= max_addr:
                s.out <<= s.regs[s.addr]

# 结构连接
class Top(Component):
    def construct(s):
        s.sub = SubComp()
        s.sub.in_ //= s.in_
        s.out //= s.sub.out
```

每组唯一参数生成独立Verilog模块(如`Adder__nbits_8`)

---

## 仿真与测试

### 基本周期

```python
dut = MyComponent()
dut.apply(DefaultPassGroup())
dut.sim_reset()        # reset=1一周期,然后reset=0

dut.in_ @= value       # tick前应用输入
dut.sim_tick()         # 推进一周期(RTL/CL; FL无需tick)
assert dut.out == expected
```

### 调试选项

```python
dut.apply(DefaultPassGroup(linetrace=True))       # 每周期线迹
dut.apply(DefaultPassGroup(vcdwave="wave"))       # VCD波形
dut.apply(DefaultPassGroup(textwave=True))        # 文本波形
dut.print_textwave()                               # 仿真后打印

# 自定义线迹
class MyComp(Component):
    def line_trace(s):
        return f"{s.in_} > ({s.reg}) > {s.out}"
```

### Pytest模板

```python
def test_comp(cmdline_opts):
    dut = config_model_with_cmdline_opts(MyComponent(), cmdline_opts)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.in_ @= 0x01; dut.sim_tick()
    assert dut.out == 0x02
```

---

## 常见错误

| # | 错误 | 修正 |
|---|------|------|
| 1 | CL方法在@update_ff中 | 用@update_once |
| 2 | 在@update中读s.reset | 只在@update_ff中读 |
| 3 | <<=/@=用于Python变量 | Python变量用= |
| 4 | @update用于Python对象 | 用@update_ff或@update_once |
| 5 | Bits与Python int直接比较 | 转换: `mk_bits(n)(value)` |
| 6 | //而非//=连接FL | 用//= |
| 7 | FL组件调用sim_tick() | FL零延迟,无需tick |
| 8 | 跨层级直接//=连接 | 手动桥接 |
| 9 | @update_ff输出延迟困惑 | @update_ff结果**下周期**可见 |
| 10 | 有状态CL只用@update_once | 混合@update_once(接口)+@update_ff(状态) |
| 11 | `@update_ff` 多 phase 依赖 | 同一周期内 `@update_ff` 块之间不能读取 `<<=` 结果; 转为 `@update` 组合链 |
| 12 | 信号索引数组 | `@update` 中不能用信号值索引数组; 用 MUX 树(≤16)或 SRAM(>16) |
| 13 | 非2的幂次环形缓冲区 | `% N` 需要硬件除法器; 用2的幂次大小(位与操作)或比较器环绕 |
| 14 | 缺少M<U约束导致随机结果 | CalleeIfcCL写state被@update_once读时,**必须**`M(callee)<U(update_once)` |
| 15 | 约束环:拆分@update_once | 添加约束产生环(A<B<A)时,拆分为`U(phase1)<U(phase2)`,不要接受1周期延迟(见ADR 0005) |

### 错误详情

**Bits vs int (错误5)**:
```python
# 错误
if s.addr < num_entries: ...
# 正确
if s.addr <= mk_bits(addr_bits)(num_entries - 1): ...
```

**跨层级连接 (错误8)**:
```python
# 错误
s.fl.out //= s.cl.in_
# 正确 - 在@update_once中手动桥接
```

**缺少M<U约束 (错误14)**:
`SimpleSchedulePass` 使用 `random.shuffle(Q)` 对无约束的 `@update_once` 块随机排序。
如果 `CalleeIfcCL` 方法写入了 `@update_once` 块读取的 state，**必须**添加 `M(callee) < U(update_once)` 约束。

```python
# 错误 - CalleeIfcCL写pending_buf，up_process读它，但无约束
def _callee_method(msg):
    s.pending_buf = msg  # CalleeIfcCL写入
s.callee = CalleeIfcCL(method=_callee_method)

@update_once
def up_process():
    if s.pending_buf is not None:  # @update_once读取
        process(s.pending_buf)
    s.pending_buf = None  # 清除

# 正确 - 添加M<U约束
s.add_constraints(M(s.callee) < U(up_process))
```

症状: 相同 PYTHONHASHSEED 下测试时好时坏。`Component.reset_test_state()` 设置 `random.seed(42)` 使pytest确定性运行，但掩盖了bug。直接脚本(无reset_test_state)每次结果不同。

测试方法: 运行测试时不设固定seed(或用`--seed`参数控制)，运行50次。如果结果不一致，说明缺少约束。

**约束环:拆分@update_once (错误15)**:
添加 `M<U` 约束可能产生环(A<B<A)。当单个 `@update_once` 块同时调用两个 `CalleeIfcCL`：一个写入组件X的pending buffer，另一个读取组件X的另一个pending buffer（由X的@update_once填充）。

```python
# 错误 - up_process同时调用fu_operand和bypass_query，产生约束环
@update_once
def up_process():
    s.fu_operand(req)        # 写FUPool.pending_fast_path_completes
    val = s.bypass_query(pr) # 读WriteBack.state_completion_buf
    # 需要: M(fu_operand) < U(FUPool.up_fire_completions) < M(bypass_query) < U(up_process) = 环

# 正确 - 拆分为两个phase
@update_once
def up_process_phase1():
    s.fu_operand(req)  # 只调用"写"方向的CalleeIfcCL

@update_once
def up_process_phase2():
    val = s.bypass_query(pr)  # 只调用"读"方向的CalleeIfcCL

s.add_constraints(U(up_process_phase1) < U(up_process_phase2))
# FUPool.up_fire_completions自然排在phase1和phase2之间(通过M<U传递)
```

不要用"接受1周期延迟"来绕过环——pending buffer有list-clear语义(`= []`)时，reader先执行会丢失entries。见ADR 0005。

---

## 测试pitfalls

参考本skill目录下的CL_TEST_DEBUG_PITFALLS.md文件

## Verilog 生成

PyMTL3 RTL 组件可以通过 `VerilogTranslationPass` 转换为 SystemVerilog。

### 使用脚本生成 Verilog

项目提供了 `pymtl3_to_verilog.py` 脚本，支持命令行一键生成 Verilog：

```bash
# 基本用法
python3 pymtl3_to_verilog.py <module_path> <class_name> -I <import_path>

# 示例：生成 FTQRTL 的 Verilog
python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3

# 指定输出文件名和模块名
python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3 \
    -o ftq.v --module-name MyFTQ

# 传递构造参数（Python 字面量）
python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3 \
    --params "ftq_entries=16,max_threads=4"

# 详细模式
python3 pymtl3_to_verilog.py o3_rtl.ftq_rtl FTQRTL -I src/cpu/pyo3/pymtl3 -v
```

**脚本参数说明：**

| 参数 | 说明 |
|------|------|
| `module_path` | Python 模块导入路径，如 `o3_rtl.ftq_rtl` |
| `class_name` | 组件类名，如 `FTQRTL` |
| `-I <path>` | 添加到 `sys.path` 的目录（可多次使用） |
| `-o <file>` | 输出 Verilog 文件名 |
| `--module-name <name>` | 生成的 Verilog 模块名 |
| `--params "k1=v1,k2=v2"` | 构造参数（自动解析 Python 字面量） |
| `--no-synthesis` | 在 `` `ifndef SYNTHESIS `` 中包裹模块 |
| `--no-clk` | 移除 clk 引脚（需 `--no-synthesis`） |
| `--no-reset` | 移除 reset 引脚（需 `--no-synthesis`） |
| `-v` | 详细输出 |

### 在 Python 代码中生成 Verilog

```python
from pymtl3 import *
from pymtl3.passes.backends.verilog import VerilogTranslationPass

dut = MyRTLComponent()
dut.elaborate()
dut.set_metadata(VerilogTranslationPass.enable, True)
dut.apply(VerilogTranslationPass())
# 在当前目录生成 <ModuleName>__<params>__pickled.v
```

**常用配置选项：**

```python
# 显式指定输出文件名
dut.set_metadata(VerilogTranslationPass.explicit_file_name, "my_module.v")

# 显式指定模块名
dut.set_metadata(VerilogTranslationPass.explicit_module_name, "MyModule")

# 不综合（用于仿真桩）
dut.set_metadata(VerilogTranslationPass.no_synthesis, True)
```

### RTL 转 Verilog 的限制

PyMTL3 的 Verilog 翻译只支持 RTL 子集：

| 支持 | 不支持 |
|------|--------|
| `@update`, `@update_ff` | `@update_once`（CL 装饰器） |
| `if-else`, `for i in range(N)` | `while`, `break`, `continue` |
| `+`, `-`, `*`, `&`, `\|`, `^`, `~`, `<<`, `>>` | `/`, `%` |
| `concat`, `sext`, `zext`, `trunc` | 任意 Python 函数调用 |
| `BitsN`, `BitStruct` | Python `list`, `dict`, `set` |
| 数组索引 `s.arr[i]` | 动态内存分配 |

**关键注意事项：**
- 循环边界必须是编译时常量（`range(N)` 中的 `N` 需为常数）
- 切片 `[:N]` 和 `[N:]` 中的 `N` 需为常数
- BitStruct 构造支持关键字参数：`Point(x=1, y=2)`
- 派生参数建议作为 `construct` 参数并设置默认值，以确保被识别为常量

---

## Codon 翻译（CL 模型原生加速）

`pymtl3_submodule/tools/codon_cl/gen_engine.py` 把一个 CL 模型的**解释部分**
（调度、更新块、接口方法）机械地翻译为 Codon 原生引擎；模型本身仍纯
PyMTL3 编写，elaboration 仍在 CPython 中。设计与方言（dialect）约定见
`pymtl3_submodule/tools/codon_cl/DESIGN.md`（Grills 1–14）与 `README.md`。只需模型类，
不需要 testbench：

```sh
# 1. 生成 Codon 引擎（--param 传 construct 标量参数，可重复）
PYTHONPATH=~/gem5/pymtl3_submodule:~/gem5/src/cpu/pyo3/pymtl3 \
  ~/gem5/venv/bin/python ~/gem5/pymtl3_submodule/tools/codon_cl/gen_engine.py \
  --module o3.ftq_cl --class FTQCL --param cfg_ftq_entries=8 \
  --out gen_engine.codon --fields fields.json \
  --report gen_report.txt --map gen_engine.map.json

# 2. 编译为共享库
/Local/chenpeng/codon-test/codon/bin/codon build -o libengine.so gen_engine.codon
```

产物经 ctypes 以句柄 ABI 驱动（`eng_create/eng_configure/eng_reset/
eng_tick` + 每接口方法/字段表读写导出）；参数在运行时经 `eng_configure`
设置。验证用锁步差分（demo 见 `pymtl3_submodule/tools/codon_cl/gen_tb.py`：与 PyMTL3
逐 tick 比对输出、检查点比对全状态，含强制的 reset 后检查点）。

**问题报告**：翻译不了的构造不静默跳过——全部收集进 `--report` 报告，
每条带类别、模型文件:行号、源码片段与修复指引；有任何问题即拒绝生成
（exit 2，不产出引擎）：

| 类别 | 含义 |
|------|------|
| `OUT_OF_DIALECT` | 模型违反方言（如 try/except、reset 覆盖缺失），须改模型 |
| `NOT_IMPLEMENTED` | 设计允许但本版生成器未实现（如 Bits 字段、dict 状态） |
| `ERROR` | 悬空引用或 elaboration 失败（附 PyMTL3 自身的定位） |

`gen_engine.map.json` 把生成代码行映射回模型源码行，Codon 编译错误可
据此定位。已知真实案例：FTQCL 仅剩 2 条 `OUT_OF_DIALECT`（pop_head 的
try/except；perf 计数器 `_state_perf_ftq_term_no_target` 未在 reset 臂
赋值——真实模型 bug）。

---

## 快速参考

| 方面 | RTL | CL | FL |
|------|-----|-----|-----|
| 装饰器 | @update, @update_ff | @update_once, @update_ff | 无 |
| 赋值 | <<=, @= | = | = |
| 接口 | RecvIfcRTL/SendIfcRTL | CalleeIfcCL/CallerIfcCL | CalleeIfcFL/CallerIfcFL |
| 数据类型 | Bits | Bits + Python | 任意Python |
| 时序 | 周期精确 | 周期近似 | 无定时 |
| 可综合 | 是 | 否 | 否 |
| 用途 | 实现 | 架构探索 | 算法验证 |
