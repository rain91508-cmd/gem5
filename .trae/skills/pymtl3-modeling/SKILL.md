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

**PyMTL3 仿真执行顺序**(每个 `sim_tick()` 内部):

```
1. 评估 @update_once 块 (CL 接口逻辑,组合)
2. 评估 @update 块 (RTL 组合逻辑)
3. 重复步骤 2 直到组合逻辑收敛(信号稳定)
4. 时钟上升沿: 执行 @update_ff 块 (写入寄存器),周期计数 +1
```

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

**重要: `@update_ff` 执行顺序在组件之间是未定义的。** 父组件的 `@update_ff` 可能在子组件的 `@update_ff` 之前或之后执行。因此:

1. **不能依赖子组件的 `@update_ff` 在父组件的 `@update_ff` 之前执行**来确保数据已提交。
2. **不能依赖父组件的 `@update_ff` 在子组件的 `@update_ff` 之前执行**来确保请求已处理。
3. **跨组件边界的同周期读-after-write是不安全的。** 如果需要读取子组件刚写入的数据,必须通过组合接口(CalleeIfcCL方法)在 `@update_once` 中读取,而不是在 `@update_ff` 中读取子组件的寄存器状态。

**示例**: CL 模型用 `@update_once` 缓冲请求,`@update_ff` 在同一 tick 的时钟沿处理

```python
@update_once
def up_interface():
    if s.recv.rdy():
        s.pending_val = True          # 本 tick 内 @update_ff 可见

@update_ff
def up_state():
    if s.pending_val:
        s.reg <<= s.recv_msg          # 下 tick 生效
        s.pending_val = False
```

**重要**: 多个 `@update_ff` 块**不能**互相读取对方 `<<=` 的结果。如果 CL 的 `@update_ff` 分多个 phase(后一个读前一个的状态),RTL 中必须合并成 `@update` 组合链。

### CL Pending Buffer 模式

这是CL建模中最核心的模式。所有跨组件的状态修改请求都应通过pending buffer传递:

```
组合阶段 (CalleeIfcCL方法 / @update_once):
  ├─ 方法只缓冲请求到 pending 变量
  ├─ 不修改任何持久状态
  └─ 示例: alloc() → _pa_*, squash_to() → _ps_*

时钟沿 (@update_ff):
  ├─ 按顺序处理所有 pending 请求
  ├─ 修改持久状态 (寄存器、SRAM、链表)
  └─ 示例: 取消 squashed thread 的 alloc → 提交剩余 alloc → 执行 squash
```

```
Cycle N:
  ├─ 组合阶段: CalleeIfcCL方法缓冲请求到 pending 变量
  │   (alloc → _pa_*, squash_to → _ps_*, push → _pp_*)
  ├─ 时钟沿: @update_ff 处理 pending 请求
  │   (取消 → 提交 → 执行)
  └─ Cycle N+1 组合阶段: 其他组件读取已提交的状态
```

**关键规则:**
- CalleeIfcCL方法只写pending buffer,不碰持久状态
- `@update_ff` 处理所有pending请求,更新持久状态
- **所有跨周期持久状态必须在 `@update_ff` 中更新。** 任何 CalleeIfcCL 方法或 `@update_once` 块都不能直接修改持久状态(寄存器、SRAM、链表指针等)。持久状态的修改只能发生在 `@update_ff` 中。
- 没有组件需要同周期读-after-write — 读的是上一周期已提交的状态
- Pending buffer必须是固定大小的数组,有最大容量限制(协议约束,溢出是调用方bug)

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
s.q = PipeQueueRTL(Bits32, num_entries=2)

# 多接口
class RouterRTL(Component):
    def construct(s):
        s.in_ = RecvIfcRTL(Bits32)
        s.out0 = SendIfcRTL(Bits32)
        s.out1 = SendIfcRTL(Bits32)

# 接口数组
s.in_ = [RecvIfcRTL(Bits32) for _ in range(n)]

# 连接
s.q.enq //= s.recv
s.send //= s.q.deq
```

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

### Python对象

```python
s.queue = []     # Python list - 用=赋值
s.counter = 0    # Python int

@update_ff
def up_seq():
    if s.reset:
        s.queue = []; s.counter = 0
    else:
        if s.queue:
            s.queue.pop(0)
            s.counter += 1
```

**警告**: 非Bits类型不能转RTL; PyMTL3不能追踪Python对象内部 - 用@update_ff或@update_once而非@update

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

---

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
