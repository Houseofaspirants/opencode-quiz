## Chapter at a glance

Software is a set of programs and instructions that tells the computer what to do. You can touch hardware, but you cannot touch software. It is of three types: **system software** runs the computer, **application software** does the user's work, and **programming software** helps people write new software.

| Type | Job | Examples |
|---|---|---|
| System software | Runs the hardware and gives other programs a base | Windows, Linux, macOS, Android, BIOS, device drivers, utilities |
| Application software | Does one task for the user | MS Word, Excel, Chrome, VLC, Photoshop |
| Programming software | Used to write, test and correct programs | Eclipse, Notepad++, Sublime Text, Coda |

**Program or software?** A program is one set of instructions for one task. Software is the wider word: one or more programs together with their data and documents. Every program is software, but one software package can hold many programs.

## System software and the operating system

System software is the layer between the machine and everything you open on it. Without it the computer is only a box of parts. The most important system software is the **operating system (OS)**, which stands between the user and the hardware.

| What the OS manages | What that means in daily use |
|---|---|
| Memory | Gives each open program its share of RAM and takes it back when you close it |
| Process | Decides which program the CPU works on next |
| File | Saves, renames, finds and deletes files |
| Device | Sends your page to the printer through its driver |
| Security | Login password, user accounts, file permissions |

The **kernel** is the core of an OS: it stays in memory and controls the CPU, memory and devices. Translating a program into machine code is *not* an OS job. A compiler does that, and examiners like to put it among the options.

A **device driver** is a small system program that lets the OS talk to one piece of hardware: a printer, a scanner, a graphics card. If a new printer does nothing, a missing driver is the usual reason.

## BIOS, POST and booting: what happens when you press the power button

Learn this as one story: 8 of the 18 real questions listed below come out of it.

1. The computer gets power and the **BIOS** (Basic Input Output System) runs first. It is stored in **ROM**; newer machines keep it in flash memory.
2. The BIOS runs the **POST** (Power-On Self-Test), which checks RAM, keyboard, processor and storage.
3. The BIOS finds the **boot program** and loads it into RAM.
4. The boot program loads the **operating system** into RAM, and the desktop appears.

The whole process is called **booting**.

| | Cold boot | Warm boot |
|---|---|---|
| Computer was | Fully switched off | Already running |
| You do | Press the power button | Click Restart |
| Also called | Hard boot | Soft boot, or a restart |

> **Memory trick:** **B-P-B-O**: BIOS, POST, Boot program, Operating system. *Cold* means it was off; *warm* means it was already running.

**Firmware** is software written permanently into a chip. BIOS is the usual example. It is neither pure hardware nor an app you can uninstall.

## Compiler, interpreter and assembler: the difference

A computer understands only 0 and 1. A **language translator** turns the programmer's code (source code) into machine code.

| | Compiler | Interpreter | Assembler |
|---|---|---|---|
| Translates | The whole program at once | One line at a time | Assembly language |
| Errors | Shows them together at the end | Stops at the first error | Reported while assembling |
| Object code | Made and saved | Not made separately | Made |
| Examples | C, C++ | Python, JavaScript | Used for low-level programs |

> **Memory trick:** **C**ompiler = **C**omplete program. **I**nterpreter = **I**ndividual lines.

Think of a book and a speech. A compiler is like a translator who hands you the finished book. An interpreter is like a person who stands beside the speaker and translates each sentence.

## Utility software: the computer's maintenance kit

Utilities are small system programs, also called service programs. They keep the computer healthy; they do not do your office work.

| Utility | What it does |
|---|---|
| Disk formatting | Prepares a disk or pen drive by making a file system on it |
| Disk cleanup | Deletes temporary files, cache and Recycle Bin contents |
| Disk compression | Stores the same data in less space |
| Backup | Keeps a second copy in case the first is lost |
| Debugger | Helps to find and remove errors in a program |
| Defragmentation | Puts the scattered pieces of files together on a hard disk |

Three small words go with the debugger: a **bug** is an error in a program, **debugging** is finding and removing it, and a **patch** is a small update that repairs it. Defragmentation helps a hard disk (HDD). It is not needed on an SSD. Common file systems are **FAT32, NTFS and exFAT**.

## System software vs application software

| Point | System software | Application software |
|---|---|---|
| Purpose | Runs the computer | Does the user's task |
| Needed to run the computer? | Yes | No |
| Starts | First, when the computer boots | After the OS, when you open it |
| Works with | Hardware | The system software below it |
| Example | Windows | MS Word |

Old names still appear in questions. Match each with its type:

| Type of application | Names to remember |
|---|---|
| Word processing | WordStar, MS Word, OpenOffice Writer |
| Spreadsheet | Lotus 1-2-3, MS Excel, OpenOffice Calc |
| Presentation | Harvard Graphics, MS PowerPoint, OpenOffice Impress |
| Database | dBASE, MS Access, OpenOffice Base |

## Open source, freeware and shareware

**Software piracy** means copying, sharing or using software without the owner's permission. What you are allowed to do depends on the licence:

| | Open source | Freeware | Shareware |
|---|---|---|---|
| Price | Usually free | Free | Free for a trial, then paid |
| Source code given? | Yes | No | No |
| Can you change it? | Yes | No | No |
| Examples | Linux, Firefox, LibreOffice | Adobe Acrobat Reader, Google Chrome | WinRAR |

**Nagware** is shareware that keeps showing a "please buy" message. Remember the one test that separates the first two: *free to use* is freeware, *free to use and free to change* is open source.

## Asked in real papers

We searched the question papers on this site for this chapter. Eight of the 18 below are on BIOS and booting alone.

**BIOS, POST and booting**

| Question, in short | Answer | Paper |
|---|---|---|
| Where is the system boot program stored? | ROM | Intelligence Assistant 2021 |
| What does a warm boot mean? | Restart | Head Constable 2021 |
| What does the BIOS chip do first? | Power-On Self-Test | Head Constable 2021 |
| Where is the BIOS stored? | ROM | Head Constable 2021 |
| The process of starting a computer is called? | Booting | Sub Inspector 2023 |
| Which non-volatile memory holds the BIOS? | ROM | Sub Inspector 2023 |
| Full form of BIOS? | Basic Input Output System | Sub Inspector 2023 |
| A computer does not boot without? | Operating system | Jail Warder 2021 |

**Types of software, OS and translators**

| Question, in short | Answer | Why |
|---|---|---|
| Which is not application software? (Intelligence Assistant 2021) | Windows | It is an operating system |
| The OS is an example of? (Head Constable 2021) | System software | It runs the hardware |
| Which is not an operating system? (Head Constable 2021) | JVM | It only runs Java programs on top of an OS |
| Which one is a translator? (Head Constable 2021) | Interpreter | The other options were hardware |
| Central part of an OS? (Head Constable 2021) | Kernel | It controls CPU, memory and devices |
| Firmware is? (Head Constable 2021) | A program embedded on a chip | BIOS is the usual example |
| Which is not system software? (Sub Inspector 2023) | Word processor | It does the user's task |
| Which is not a function of an OS? (Sub Inspector 2023) | Compiling a high-level program | That is the compiler's job |
| Which is an open-source browser? (Sub Inspector 2023) | Mozilla Firefox | Its source code is public |
| What turns an entire program into machine language? (Jail Warder 2021) | Compiler | *Entire* is the clue |

The Punjab Police answers come from the official response sheets. We hold no official key for the Jail Warder paper, so those two answers are ours.

## Common mistakes

- **Calling BIOS an application.** It is system software kept in ROM.
- **"The OS runs first."** The BIOS runs first; the OS is loaded at the end of booting.
- **Mixing up POST and booting.** POST is only the hardware check inside booting.
- **"Free means open source."** Chrome is free, but it is freeware. The open-source project behind it is called Chromium.
- **"A compiler goes line by line."** That is the interpreter.

## Quick revision

- Software: system, application, programming.
- Order at start: BIOS, POST, boot program, OS.
- BIOS is in ROM; the running OS is in RAM.
- Cold boot = from off. Warm boot = restart.
- Compiler = whole program. Interpreter = line by line. Assembler = assembly language.
- Bug = error. Patch = the repair.
- Defragment an HDD, not an SSD.
- Shareware = trial first, pay later.

Now test yourself: [Software MCQs, part 1](/quiz-computer-08-software-part1) and [part 2](/quiz-computer-08-software-part2). Read before this: [Computer System: motherboard and ports](/material-computer-system-notes-english).
