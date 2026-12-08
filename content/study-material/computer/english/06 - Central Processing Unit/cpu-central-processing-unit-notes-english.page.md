## Chapter at a glance

The **Central Processing Unit (CPU)** is the most important part of a computer and is called the **brain of the computer**. It is also called the processor, central processor or microprocessor. Without it, a computer cannot run programs, process data or talk to its input and output devices. This chapter covers:

- what the CPU does and where it sits
- its three parts: **Control Unit (CU)**, **Arithmetic Logic Unit (ALU)** and **registers**
- the **fetch → decode → execute → store** cycle
- clock speed, cores, and the main CPU makers

## What the CPU does

1. **Executes instructions** given by software programs.
2. **Performs calculations:** addition, subtraction, multiplication and division.
3. **Processes data** into meaningful information.
4. **Controls** and coordinates every activity of the computer.
5. **Manages input and output**: keyboard and mouse to CPU, CPU to monitor and printer.
6. **Runs software:** the operating system, applications, games and web browsers.

The CPU is fitted into the **CPU socket** on the **motherboard**.

> **Exam point:** the world's first microprocessor was the **Intel 4004**, made by **Intel in 1971**.

## Parts of the CPU

The CPU has three main parts: the **Control Unit (CU)**, the **Arithmetic Logic Unit (ALU)** and the **registers (memory unit)**.

### 1. Control Unit (CU)

The CU **controls and coordinates** all operations of the computer. It does not process data itself; it manages the other units, like a **traffic police officer** directing the flow of information.

What the CU does:
- **Controls data flow** between the CPU, memory, input and output devices
- **Decodes instructions** into signals the hardware understands
- **Coordinates** and synchronises all hardware
- **Keeps instructions in the right order**
- **Generates control signals** for every part of the CPU

> **Memory trick:** CU = Control Unit = Controls everything.

### 2. Arithmetic Logic Unit (ALU)

The ALU is the **calculator and decision-maker** of the CPU.

- **Arithmetic operations:** +, −, ×, ÷. Example: 25 + 15 = 40 is worked out by the ALU.
- **Logical operations:** comparisons such as =, >, <, ≥, ≤. Example: for "50 > 30" the ALU decides whether it is true or false.

| Feature | Control Unit (CU) | Arithmetic Logic Unit (ALU) |
|---|---|---|
| Function | Controls operations | Performs calculations |
| Processes data | No | Yes |
| Decisions | Coordinates | Makes logical decisions |
| Role | Supervisor | Calculator |

### 3. Registers (memory unit)

Registers are **very small, very fast memory locations inside the CPU**. They hold instructions, addresses and intermediate results.

| Register | What it holds |
|---|---|
| Program Counter (PC) | Address of the **next** instruction |
| Instruction Register (IR) / Current Instruction Register (CIR) | The instruction being carried out now |
| Memory Address Register (MAR) | The memory address being read or written |
| Memory Data Register (MDR) | The data being read or written |

> **Exam point:** registers are the **fastest memory** in a computer.

## The instruction cycle (fetch–decode–execute)

To carry out each instruction, the CPU repeats the same cycle:

**Fetch → Decode → Execute → Store**, then repeat.

| Step | What happens |
|---|---|
| **1. Fetch** | The instruction is brought from main memory into the CIR. The **Program Counter**, which holds the address of the next instruction, is updated. |
| **2. Decode** | The instruction decoder works out what it means. The **opcode** says *which operation* to do; the **operand** says *on which data*. Any data needed is fetched. |
| **3. Execute** | The CU sends control signals and the **ALU** does the work: an addition, a comparison or a data transfer. |
| **4. Store** | The result is saved in a register, in memory or sent to an output device. |

Then the next instruction is fetched and the cycle continues.

## Clock speed

**Clock speed** is the number of clock cycles a processor completes per second. It is measured in **hertz (Hz)**; modern CPUs run in **gigahertz (GHz)**. A 4.0 GHz processor completes about **4 billion cycles per second**. A higher clock speed generally means better performance.

## Cores

A **core** is an individual processing unit inside the CPU. More cores let the CPU work on more tasks at the same time.

| CPU type | Cores |
|---|---|
| Single-core | 1 |
| Dual-core | 2 |
| Quad-core | 4 |
| Hexa-core | 6 |
| Octa-core | 8 |
| Multi-core | More than 2 |

## CPU manufacturers

| Company | Example processors |
|---|---|
| **Intel** | Core i3, i5, i7, i9 |
| **AMD** | Ryzen 3, 5, 7, 9 |

## Quick revision

- CPU = Central Processing Unit = **brain of the computer**.
- First microprocessor: **Intel 4004 (1971)**.
- CPU = **CU + ALU + registers**. CU controls; ALU does arithmetic and logic.
- Registers are the **fastest memory**; the **Program Counter** stores the address of the next instruction.
- Instruction cycle: **Fetch → Decode → Execute → Store**. Opcode = what to do; operand = on what.
- Clock speed is measured in **GHz**.
- Main makers: **Intel and AMD**.

Practise this chapter in the [Computer MCQs](/category-computer-06-central-processing-unit). Next, see how the CPU fits with the rest of the machine in [Computer System](/material-computer-system-notes-english).
