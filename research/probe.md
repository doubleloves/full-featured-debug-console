# 通用调试板 JTAG/SWD 多电压前端调研备忘

- 日期：2026-12-30；作者：jtag-probe
- 范围：探针主控、1.65–5.5V 电平转换、VTREF 供电、保护/辅助、连接器、隔离对 JTAG/SWD 的影响。
- **已确认架构：FT4232H CH A MPSSE 做 JTAG，RP2040 做 SWD；串口由 FT4232H 类芯片承担。**
- 资料以厂商数据手册、官方仓库和 OpenOCD 源码为准。`[未核实]` 表示本次未取得原始资料或未实测；单价为目录价量级，未询价。

## 0. 结论摘要

1. **RP2040 官方 debugprobe 固件只做 SWD + UART，不支持 JTAG**：`DAP_JTAG=0`，上游 JTAG 需求 issue #44 仍 open；第三方 picoPROBE++ 等支持 JTAG，但成熟度低于官方固件。官方示例用 5 MHz SWD，USB FS 是瓶颈，实用按 1–5 MHz 设计。
2. **FT4232H CH A 的 MPSSE 是原生 JTAG**，OpenOCD `ftdi` 驱动成熟，适合 20-pin JTAG/FPGA；MPSSE 标称上限约 30 MHz，但 OpenOCD 在 ≥10 MHz 提示可能要调 TDO 采样沿，实用 5–15 MHz，起步 1–5 MHz 验证。**FTDI MPSSE 的 SWD 不是原生协议**：OpenOCD 有软件 SWD 模式（需 SWD_EN/SWDIO_OE、TDI/TDO 双脚并 SWDIO），不建议作为主 SWD。
3. **最大架构提醒：FT4232H CH A 被 JTAG 占用后，只剩 B/C/D 三路 UART**。若“2×TTL + RS232(RTS/CTS) + RS485”四路串口都要同时保留，需再加一颗 FT4232H/FT2232H 或其他 UART 桥，或减少一路；CH A 不能同时做 JTAG 和 UART。
4. **FTDI MPSSE JTAG 主要服务 OpenOCD**；Keil 不原生识别 FTDI MPSSE，pyOCD 也以 CMSIS-DAP/ST-Link/J-Link 为主。若“Keil + JTAG”是硬指标，需要另加 CMSIS-DAP/J-Link/ST-Link 类 JTAG 探针，或验证 RP2040 第三方 JTAG 固件。Keil 通过 RP2040 CMSIS-DAP 做 SWD 的识别与下载能力`[需实测]`。
5. **多电压前端首选 LVC 系列**：VCCA=3.3V（探针侧），VCCB=VTREF（1.65–5.5V）；SN74LVC1T45 承担 SWDIO/SWCLK/SWO/复位读回，SN74LVC8T245 承担 JTAG 固定方向。AXC1T45 只能到 3.6V，不能做 5V；TXS/TXB 不适合作为本方案的通用 SWDIO 前端。
6. **隔离首选 USB 隔离，不是逐信号隔离**：ISOUSB211 支持 LS/FS/HS、5700 VRMS，放在 USB-C 与内部 hub 之间，RP2040/FT4232H/UART 全在隔离侧；这样 SWDIO 双向和 MPSSE JTAG 时序完全不受隔离器延迟影响。若改用 ADuM3160/4160（仅 FS 12 Mbps），FT4232H 的 HS 优势会丢失，JTAG 吞吐也会下降。
7. **保护/辅助**：TPD4E05U06（5.5V、0.42–0.5pF）用于高速线；**TPD8E003 是 9pF，不适合高速，只用于 nSRST/nTRST 等慢线**；USBLC6-2SC6 的 ST 数据手册本次未能打开，VRWM/电容`[未核实]`，不作选型依据。串联 22–33Ω；nSRST 用 SN74LVC1G07 开漏；VTREF 用 100k/47k 分压采样。
8. **连接器**：20-pin 2.54 给 FT4232H JTAG；10-pin 1.27 Cortex Debug 与 Tag-Connect TC2030/TC2050 给 RP2040 SWD。不要在 20-pin 的 TMS/TCK 上同时并 FT4232H 和 RP2040 两个驱动器；需要 20-pin 也支持 SWD 时，加 0Ω/mux 明确二选一。SWD 两个连接器可并联，但 stub 要短、加 33Ω；高速时用独立通道或 mux。

## 1. 探针主控比较（核实结果）

| 方案 | USB/协议 | JTAG | SWD | 实际速度/瓶颈 | 工具与结论 |
|---|---|---|---|---|---|
| RP2040 debugprobe | USB FS 12 Mbps；CMSIS-DAP v2（可编译 v1 HID 变体） | 官方不支持（`DAP_JTAG=0`；issue #44）；第三方 picoPROBE++ 支持 | 官方支持 | PIO 每 bit 4 个 sysclk，125 MHz 理论上限 31.25 MHz；官方文档示例 5 MHz；USB FS bulk 理论约 1.2 MB/s，持续 10 MHz SWD 已超带宽，实用 1–5 MHz | OpenOCD 官方支持；pyOCD 走 CMSIS-DAP；Keil 需实测。适合 SWD 主通道 |
| STM32F723/H723 | USB HS 480 Mbps | 需固件实现；DAPLink 官方 board 记录中未见 F723/H723（F7 系列仅 STM32F746ZG） | 同左 | 无官方移植，实际可达时钟无公开可靠数据`[未核实]` | 自己移植 DAPLink/CMSIS-DAP 的软件风险高，不建议作为首发主控 |
| FT4232H CH A MPSSE | USB HS 480 Mbps；MPSSE | 原生 JTAG；OpenOCD `ftdi` 驱动 | 有 OpenOCD ftdi SWD 模式，但非原生：需 SWD_EN/SWDIO_OE、TDI/TDO 并 SWDIO | MPSSE 约 30 MHz 规格；OpenOCD ≥10 MHz 提示试 TDO 采样沿；实用 5–15 MHz；受布局/线缆/隔离影响 | JTAG 成熟；Keil 不认 MPSSE。适合 JTAG 主通道 |
| CH347 | USB HS | 是；OpenOCD `ch347` 驱动，注释标称 JTAG 到 60 MHz | OpenOCD 有 SWD；fw 5.44 上限 5 MHz；旧版 4.41 甚至仅 1 MHz/无 SWD | OpenOCD 文档警告：长 SWD 操作会 USB 断连、AP 读时 SWDIO 异常拉高 392 ns、需串阻缓解 | JTAG 可作低成本备选；**不建议做主 SWD** |

补充：
- 官方 debugprobe 的 `DAP_config.h` 明确 `#define DAP_JTAG 0`；README/官方文档把产品描述为 SWD+UART，官方 Debug Probe 只引出 SWD 3 线和 UART，SWO 不在对外接口上。RP2040 若要做 JTAG，只能依赖第三方固件，本次未对第三方 JTAG 做板级验证，`[未核实]`。
- FT4232H 的 4 路 UART 与 2 个 MPSSE 引擎不能全部同时占用；用 CH A 做 JTAG 后，B/C/D 为 UART。OpenOCD 的 `minimodule-swd.cfg` 给出了 FT4232H 用 CH A/B 做 SWD 的接法，但本次的 JTAG 走 CH A，不需要 SWD 的双脚接法。
- FT4232H I/O 为 3.3V，无 VTREF 供电引脚；JTAG/UART 的 1.65–5.5V 兼容必须靠外部电平转换/隔离收发器完成，不能直接接 5V 或 1.8V 目标。

## 2. 电平转换、SWDIO 方向与 VTREF 供电

### 2.1 器件核实

| 器件 | 电压范围/关键特性 | 用于本板？ |
|---|---|---|
| **SN74LVC1T45** | VCCA/VCCB 均 1.65–5.5V，**无大小关系限制**；DIR 以 VCCA 为参考；Ioff 典型 ±1µA、最大 ±2µA（−40~85°C）；任一 VCC 为 GND 时双端 Hi-Z；DIR 切换期间双端先 Hi-Z；3.3→5V 数据率 420 Mbps，到 1.8V 为 75 Mbps | **SWDIO、SWCLK、SWO、nSRST 读回** |
| **SN74LVC8T245** | VCCA/VCCB 均 1.65–5.5V；DIR/OE 以 VCCA 为参考；Ioff；VCC 隔离；OE 高时全部 Hi-Z；上电期间 OE 应上拉到 VCCA | **JTAG 正向**：TCK/TMS/TDI/nTRST；TDO 反向另用 1T45 |
| SN74AXC1T45 | 0.65–3.6V，Ioff，VCC 隔离；**不能 5V** | 不用于本项目（目标上限 5V）；仅当以后做 1.8V 以下专用版本 |
| TXS0108E | A 1.4–3.6V、B 1.65–5.5V，要求 VCCA≤VCCB；自动方向；内部 40k/4k 上拉、约 30ns one-shot；110 Mbps push-pull、1.2 Mbps open-drain | 不用于主前端。探针 3.3V 时 1.8/2.5V 目标不满足 VCCA≤VCCB；自动方向+内部上拉+one-shot 与 SWDIO 快速换向/线缆电容不匹配 |
| TXB0108 | A 1.2–3.6V、B 1.65–5.5V，要求 VCCA≤VCCB；自动方向；仅 push-pull，外部上拉需 >50kΩ，弱驱动 | 不用于 SWDIO、nSRST 等需要开漏/强驱动的线 |

- **TXS/TXB 的 B 侧确实可到 5.5V**，不要误以为它们只能 3.6V；它们的根问题是 VCCA≤VCCB 和自动方向/弱驱动，不适合 3.3V 探针 + 1.8–5.5V 目标的全范围前端。
- 若目标最低 1.65V（不是 1.2V），LVC1T45/LVC8T245 的 1.65–5.5V 覆盖足够；AXC 只在需要 0.65–1.65V 时才有意义。

### 2.2 推荐接法与方向控制

- **供电**：电平转换器 VCCA=3.3V（探针侧），VCCB=VTREF（目标 I/O 电压，1.65–5.5V）。VCCA 必须始终存在；VCCB 可先/后上电，LVC 无上电时序要求且不会产生毛刺。
- **SWDIO**：A=RP2040 SWDIO，B=目标 SWDIO；DIR=H 时 A→B（探针驱动目标），DIR=L 时 B→A（目标驱动、探针读）。RP2040 官方 debugprobe 的 PIO 按每个命令设置 SWDIO 方向；带 `PROBE_IO_OEN` 的变体（`probe_oen.pio`）给出**低有效** SWDIO_OEn。直接接 LVC1T45 的 DIR（高有效 A→B）时需要反相（或用固件/三极管/小逻辑反相）。同时强烈建议采用官方 Debug Probe 的 `PROBE_IO_SWDI` 做法：SWDIO 输出与 SWDI 输入分脚，输入经 1T45/缓冲器回读，避免方向切换时 A 侧与 RP2040 争用。
- **SWCLK**：固定 A→B（DIR 接 VCCA 或由固件常高），用 1T45 或 8T245 通道；目标未上电时 LVC 自动 Hi-Z。
- **JTAG（FT4232H CH A）**：TCK/TMS/TDI 固定正向；TDO 固定反向。正向用一颗 SN74LVC8T245（TCK/TMS/TDI/nTRST，OE 可整体控制）；TDO 反向单独用一颗 SN74LVC1T45（B→A）。8T245 的 DIR 对 8 位共用，不能在同一颗里混做正反。若 20-pin 的 nSRST 需要双向，见下。
- **nSRST**：SWD/JTAG 复位是开漏低有效，不能用推挽强拉。推荐 **SN74LVC1G07**：VCC=3.3V，输入阈值 3.3V 兼容 RP2040/FT4232H，开漏输出可上拉到 VTREF（输入/输出均耐 5.5V）；上拉 10kΩ 到 VTREF。目标复位状态经 LVC1T45（B→A，VCCB=VTREF）读回。nTRST 同理，若需要驱动则开漏；若只是上电复位可只用上拉。
- **SWO**：目标→探针，1.65–5.5V；用 LVC1T45 B→A，VCCB=VTREF，串联 33Ω、连接器侧加 ESD。**RP2040 官方 debugprobe 不引出 SWO，官方文档也未列 SWO 功能**；若需要 SWO，可由 FT4232H 的 UART 收异步 SWO（波特率匹配）或外置探针，不能默认 RP2040 CMSIS-DAP 支持 SWO（`[未核实]`，需验证）。
- **VTREF 当 VCCB 是否可行**：可行，且是推荐做法。LVC1T45/LVC8T245 的 Ioff 在断电时限制漏流到 µA 级，且任一 VCC 为 GND 时双端 Hi-Z，目标未上电时不会通过信号线反灌。但要注意：
  1. 目标 VTREF 必须能提供电平转换器的动态电流。5–10 MHz、5V、多路线缆电容下，整组可能需数 mA 到十几 mA；每个 VCCB 引脚就近 100nF，另放 1–10µF；VCCA 同样 100nF+1µF。不要在被测板 VTREF 路径上串大电阻；若 VTREF 只是经高阻/二极管引出，需实测或改用探针侧可调基准。
  2. 所有目标侧上拉（SWDIO、nSRST、TMS 等）必须接 VTREF，不能接 3.3V 探针电源；连接器侧 ESD 的地接目标 GND。
  3. 5V 目标时 VTREF 绝对上限按 5.5V 设计；LVC 器件绝对最大 5.5V，TPD4E05U06 的 VRWM 也是 5.5V，不要用 3.3V 专用 TVS。
- **FT4232H 侧的电平**：CH A MPSSE 和 UART 都是 3.3V；1.65–5.5V 目标需要 LVC 电平转换（JTAG 用 8T245+1T45；TTL UART 每根信号按方向用 1T45 或 2T45，注意 Ioff），RS232/RS485 走隔离收发器。不能把 FT4232H 直接接到 5V 或 1.8V 目标。

## 3. 保护、ESD、限流与辅助电路

| 器件 | 核实参数 | 适用 |
|---|---|---|
| **TPD4E05U06** | 4 通道；VRWM **5.5V**；VBR ≥6.5V；IO 电容 0.42–0.5pF；IEC 61000-4-2 ±12kV contact / ±15kV air；漏电 ≤10nA | SWDIO/SWCLK/SWO/nSRST、JTAG TCK/TMS/TDI/TDO 等高速线 |
| **TPD8E003** | 8 通道；VRWM 5.5V；VBR ≥6V；**IO 电容 9pF（典型）**；±12kV contact / ±15kV air | 仅 nSRST/nTRST/慢速 GPIO 等；**不能当低容值高速 ESD** |
| USBLC6-2SC6 | ST 数据手册本次 403，VRWM/电容未取得 | `[未核实]`，暂不选；需取得 ST 原厂 datasheet 后再比较 |

- **串联电阻**：在 ESD 与驱动器/电平转换器之间、靠近源端放 22–33Ω（线缆较长/10 MHz 以上用 22Ω，一般 33Ω；不建议超过 47–100Ω，会拖慢边沿）。LVC 输出边沿快、驱动强，TI 数据手册明确提醒要按阻抗/负载处理以防振铃；ESD 放在连接器侧，串联电阻在其后。
- **VTREF 采样**：100kΩ/47kΩ 分压（5.5V→约 1.76V），并联 100nF，ADC 端串 10kΩ + BAT54S 钳位到 3.3V，接 RP2040 ADC。高阻分压对 VTREF 负载可忽略；目标未上电读 0。按 12-bit ADC，1.8V 对应约 0.58V，分辨率足够做“是否上电/电压档位”判断。
- **目标供电/电流测量**：若板上可选供电，优先放在隔离侧，用 INA226（高边、0–36V 共模、I²C）测电流。注意很多 eFuse/限流芯片最低工作电压为 2.5–2.7V，**不能覆盖 1.8V**；1.65–5.5V 全范围限流需要低压负载开关/分立限流方案，或限定仅对 2.5V 以上启用限流。目标供电与检测都必须保持在隔离侧，不能把主机地引入。
- **未上电防倒灌清单**：VTREF 供电给 LVC VCCB；所有目标侧上拉接 VTREF；ESD 接目标 GND；UART 也需 Ioff/隔离（FT4232H 的 3.3V 引脚会反灌未上电目标）；不要让任何 3.3V 上拉或 5V 容忍缓冲器把电流灌入未上电目标。目标未上电时 LVC 双端 Hi-Z、Ioff ≤2µA 是基础保证；外部 ESD/串联电阻/D 触发器另算。

## 4. 连接器与多连接器并联

- **接口规划**：
  - **20-pin 2.54mm ARM JTAG（IDC，ARM Multi-ICE 兼容）**：接 FT4232H CH A MPSSE，面向传统 ARM JTAG、FPGA/CPLD 和调试座。
  - **10-pin 1.27mm Cortex Debug**：接 RP2040 SWD，主用现代 Cortex-M 调试。
  - **Tag-Connect TC2030-IDC（6-pin，pogo/no-legs，0.05" IDC）和/或 TC2050-IDC（10-pin，0.05" IDC）**：作为小尺寸量产/实验室点测焊盘，接 RP2040 SWD；TC2050-IDC-050 是给 Cortex 10-pin 0.050" 排线用的反向/LEMTA 方向，注意别与通用 10-pin 0.05" IDC 混用。
  - 6-pin 2.54mm SWD 和 4-pin SWD 是常见但**非 ARM 标准**的命名/线序，容易接错；若保留，必须明确丝印与线序，不建议作为唯一接口。
- **20-pin 与 10-pin 不要共驱动**：若把 FT4232H 的 TCK/TMS 与 RP2040 的 SWCLK/SWDIO 同时接到 20-pin 的同一引脚，两路输出会互相争用；应二选一（0Ω/跳线/mux），或 20-pin 只做 JTAG、10-pin/TC2030 只做 SWD。按已确认架构，建议**20-pin JTAG 与 10-pin/TC2030 SWD 分开，天然形成两个独立通道**。
- **多连接器并联的 stub**：10-pin Cortex、TC2030、TC2050、6-pin 若都并在同一 SWD 总线上，未插的座子就是 stub。SWD 在 1–5 MHz 下，短 stub（尽量 <2–3cm）、33Ω 串联、低容 ESD 通常可用；超过 5–10 MHz、线缆较长或 stubs 较长时，振铃/边沿退化会显现。LVC 输出边沿快，更需要串联阻尼。**不建议为普通 SWD 加总线开关/mux**：会额外增加 3–8pF、导通电阻和 ESD 复杂度；若确实需要高速/多连接器，优先做两个独立通道（RP2040 SWD 与 FT4232H JTAG 已天然两通道），或仅在 3.3V 探针侧加 mux（放在电平转换前，避免 5V 域）。
- **Xilinx/Altera 转接线**：物理上可用无源转接（20-pin 到 Xilinx 14-pin 2mm 或 Altera 10-pin 2.54），TMS/TDI/TCK/TDO/GND/VTREF 映射后由本板 1.65–5.5V 前端覆盖；但 Vivado/Quartus 通常只认自家/兼容下载器，OpenOCD 对 FPGA 的支持因型号而异。建议作为选配转接板，并逐型号验证工具链，不要作为“通用全功能”的主卖点。
- 引脚级标准（20-pin/10-pin Cortex Debug）以 ARM IHI0031/CoreSight 调试接口规范为准；20-pin 2.54mm IDC 的机械/兼容性可参考 SEGGER J-Link 接口说明。

## 5. 隔离方案对 JTAG/SWD 的影响（重点）

### 5.1 USB 隔离（推荐主方案）

- 把隔离放在 **USB-C 与内部 hub 之间**：USB-C/CC 在主机侧，隔离器副边接 USB hub，RP2040、FT4232H、UART 收发器全部在隔离侧，目标 GND 只属于隔离侧。这样 SWDIO 双向、MPSSE JTAG、UART 全都在同一地参考内，**不存在逐信号隔离的方向/延迟问题**。
- **隔离器选型**：FT4232H 和 hub 是 USB HS，必须用支持 480 Mbps 的 **ISOUSB211**（LS/FS/HS，5700 VRMS，2.4–5.5V 供电，内部 3.3V/1.8V LDO）。**ADuM3160/ADuM4160 只支持 FS/LS（12 Mbps）**；若用它们，FT4232H 会降到 FS，MPSSE JTAG 的 USB 吞吐和整体 HS 优势都会下降（JTAG 仍可能工作，但不推荐）。RP2040 本身是 FS，用 ISOUSB211 也完全兼容。
- **隔离电源**：隔离副边需要独立 5V/3.3V；ADuM5000 只有 2.5kV/0.5W 量级，不够整板（RP2040+FT4232H+hub+收发器，若还要目标供电更不够）。建议 2–3W 或更大隔离 DC-DC/隔离模块（如 SN6505B+变压器），并按目标供电功率单独核算。隔离器的 5700 VRMS 与 DC-DC/连接器/PCB 爬电距离要匹配；隔离带两侧地不得短接，USB-C 屏蔽壳接主机/机壳侧，不接隔离侧 GND；E-Cap/Y 电容按 EMC/安规要求评估（如 1nF/2kV 可选，非必须）。
- **USB-C/供电**：USB-C 只走 USB2.0（D+/D-），CC 用 5.1kΩ Rd；内部 4 口 HS hub（如 USB2514B 类）给 RP2040、FT4232H 及扩展口。USB-C 默认 5V/500mA 通常不够探针+多路收发器+目标供电；目标供电或高功率场景需 USB-C PD 或外部隔离电源。若目标自供电，只接目标 GND/VTREF，切勿把板上目标电源输出并上去。
- **隔离与串口地环路**：USB 隔离只隔开主机与目标侧；RS232/RS485 电缆若接外部有地设备，会把隔离侧地再连到外部设备地。若要求全隔离，RS232 用 **ADM3252E**（2 Tx/2 Rx、3.3/5V、460 kbps、2.5kV、集成 isoPower；2 对收发正好可做 TXD/RXD + RTS/CTS），RS485 用 **ISO3082**（半双工、2.5kV、逻辑侧 3.15–5.5V、总线侧 5V）并给总线侧隔离 5V。这样即便 USB 隔离，串口侧也不会破坏隔离屏障。

### 5.2 逐信号数字隔离（备选，不推荐用于 SWDIO）

- **JTAG 固定方向**可以逐信号隔离：如 **ISO7741**（2.25–5.5V、100 Mbps、10.7 ns 典型、5 kVrms，EN1/EN2 可整侧 Hi-Z）。但 ISO7741 最低 2.25V，**1.8V 目标还要再加 LVC/AXC 电平转换**；JTAG 有 TCK/TMS/TDI/TDO/nTRST 5 根，需按方向组合多片。
- **SWDIO 是难点**：需要两条单向通道（探针→目标、目标→探针），且必须按方向三态。ISO7741 的 EN1/EN2 是**每侧所有输出一起使能**，不是每通道独立 OE；若用它关断 SWDIO 正向通道，SWCLK 也会被一起关断。可行做法是：另用一路隔离的 DIR 信号，在目标侧控制一个三态缓冲器（如 LVC1G125 类）来门控 SWDIO，或把 SWDIO 编解码放到目标侧 CPLD/MCU 做协议桥；前者需要隔离器+缓冲器的传播/使能延迟匹配，5 MHz（周期 200ns）下很紧，稳妥只能降到约 1–2 MHz；后者成本/开发量更高。
- 结论：**若需求只是“主机与目标隔离”，用 USB 隔离即可**；逐信号隔离只在“必须保留主机参考的探针侧”或“通道间隔离”时考虑，且要为 SWD 降速/加协议桥。按本板带 FT4232H 多串口、又要求 1.65–5.5V 全范围的定位，USB 隔离是明显更优解。

## 6. 推荐、备选与风险

### 6.1 推荐（匹配 lead 已确认架构）

- **SWD**：RP2040 + 官方 debugprobe（CMSIS-DAP v2）+ LVC1T45 前端（SWDIO/SWCLK/复位读回/可选 SWO），10-pin 1.27 Cortex Debug + TC2030/TC2050，33Ω + TPD4E05U06。
- **JTAG**：FT4232H CH A MPSSE（USB HS）+ SN74LVC8T245 正向（TCK/TMS/TDI/nTRST）+ SN74LVC1T45 反向（TDO）；nSRST 用 LVC1G07 开漏；20-pin 2.54 JTAG，33Ω + TPD4E05U06。
- **隔离**：USB-C → ISOUSB211（HS）→ 隔离 5V（2–3W+）→ USB2514B 类 4 口 HS hub → RP2040 / FT4232H（CH A JTAG + B/C/D UART）；目标侧 UART 经 LVC 电平转换或 ADM3252E/ISO3082 隔离；目标供电可选用隔离侧 INA226 电流测量。
- **FPGA/老设备**：20-pin JTAG 可经无源转接板接 Xilinx 14-pin 2mm/Altera 10-pin 2.54，按需验证 OpenOCD/Vivado/Quartus 工具链。

### 6.2 备选

- **省一颗 FT4232H、但仍要 4 路 UART**：用 **第二颗 FT4232H**（或 FT2232H 补 2 路 UART/FT232H 补 1 路）承担 UART；CH A 继续做 JTAG。代价是 BOM/面积/功率增加。
- **必须 Keil + JTAG**：FTDI MPSSE 路线不满足；需要增加 CMSIS-DAP/J-Link/ST-Link 类 JTAG 探针，或验证 RP2040 第三方 JTAG 固件（picoPROBE++ 等，成熟度风险）。若 Keil 只用于 SWD，则 RP2040 CMSIS-DAP 可作为 SWD 路径，但需在目标 MDK 版本实测`[未核实]`。
- **极低 BOM、可接受第三方固件**：RP2040 跑 picoPROBE++（SWD+JTAG）+ FT4232H 做 UART；省掉 FTDI JTAG 通道，但 JTAG 稳定性/工具认证风险高，不作为首选。
- **逐信号隔离备选**：ISO7741 + 目标侧三态/CPLD 桥；仅当系统要求探针侧必须主机参考时考虑。

### 6.3 关键 BOM（参考单价为 USD 量级，未询价）

| 器件 | 用途 | 数量 | 参考单价 |
|---|---|---|---|
| RP2040（+必要外围/晶振/Flash） | SWD 主控，debugprobe | 1 | 1–2 |
| FT4232H | CH A JTAG + B/C/D 3×UART | 1 | 5–9 |
| ISOUSB211 | USB HS 隔离（含 FS 兼容） | 1 | 8–15 |
| USB2514B 类 | 内部 4 口 HS hub | 1 | 2–3 |
| SN74LVC1T45 | SWDIO/SWCLK/SWO/复位读回 | 4 | 0.3–0.7 |
| SN74LVC8T245 | JTAG 固定方向 | 1 | 0.7–1.5 |
| SN74LVC1G07 | nSRST 开漏驱动 | 1 | 0.1–0.3 |
| TPD4E05U06 | 高速 ESD（5.5V，0.5pF） | 2–3 | 0.4–0.9 |
| TPD8E003 | 慢速/辅助 ESD（9pF） | 1 | 0.3–0.6 |
| ADM3252E | 隔离 RS232（2Tx/2Rx，含 RTS/CTS） | 1 | 8–12 |
| ISO3082 | 隔离半双工 RS485 | 1 | 4–6 |
| INA226 | 目标供电电流测量 | 1 | 1.5–2.5 |
| 隔离 DC-DC（2–3W 级） | 隔离侧供电 | 1 | 3–8 |
| 第二颗 FT4232H/FT2232H/FT232H | 补足第 4 路 UART（若需要） | 1 | 2–9 |

### 6.4 最大风险与验证项

1. **UART 通道数冲突（最高优先）**：CH A 做 JTAG 后只有 3 路 UART；必须确认“2×TTL + RS232 + RS485”四路是否同时使用，否则加芯片或减路。不要把 CH A 同时设计成 JTAG 和 UART。
2. **工具链边界**：FT4232H MPSSE JTAG 是 OpenOCD 方案，Keil/pyOCD 不等于支持；RP2040 官方 debugprobe 不支持 JTAG、SWO 未引出；Keil CMSIS-DAP v2 与 pyOCD 的版本兼容性需要实测。若 Keil+JTAG 为硬需求，需增加支持 Keil 的 JTAG 探针。
3. **5V/未上电/隔离安全**：VTREF 供电能力、5V 绝对上限、Ioff 漏流、UART 反灌、RS232/RS485 地环路、ISOUSB211 隔离电源与爬电距离，都要在 1.8V/5V 两端和“目标断电”工况下实测；USB 隔离与逐信号隔离不可混用在同一地网。
4. **信号完整性/时序**：RP2040 SWD 1–5 MHz；FT4232H MPSSE JTAG 起步 1–5 MHz，逐步到 5–15 MHz；注意 OpenOCD TDO 采样沿设置、33Ω 串联、stub 长度、ESD 电容、LVC 方向切换/使能时间；SWDIO 的 OEn 极性与 DIR 反相别接错。
5. **目标供电限流**：1.8V 目标可能低于常见 eFuse 最低工作电压（2.5–2.7V）；INA226 测流可覆盖，限流器件需另选或限制适用范围。

## 7. 参考链接

**RP2040 / debugprobe**
- Raspberry Pi Debug Probe 官方文档：https://www.raspberrypi.com/documentation/microcontrollers/debug-probe.html （官方示例 `adapter speed 5000`；仅 SWD+UART）
- debugprobe 仓库：https://github.com/raspberrypi/debugprobe
- [`DAP_config.h`：`DAP_JTAG 0`](https://github.com/raspberrypi/debugprobe/blob/master/include/DAP_config.h)
- [debugprobe issue #44：Add JTAG support（仍 open）](https://github.com/raspberrypi/debugprobe/issues/44)
- [debugprobe issue #49：速度与 `adapter speed 5000`](https://github.com/raspberrypi/debugprobe/issues/49)
- [`probe_oen.pio`：低有效 SWDIO_OEn](https://github.com/raspberrypi/debugprobe/blob/master/src/probe_oen.pio)
- [picoPROBE++（第三方 SWD+JTAG）](https://github.com/Terstegge/picoPROBEpp)

**FTDI / OpenOCD / CH347 / DAPLink**
- FT4232H 官方数据手册：https://ftdichip.com/wp-content/uploads/2024/05/DS_FT4232H.pdf （本次 403，参数以该 PDF 为准）
- OpenOCD `ftdi` 驱动：https://github.com/openocd-org/openocd/blob/master/src/jtag/drivers/ftdi.c
- OpenOCD FT4232H SWD 参考配置：https://github.com/openocd-org/openocd/blob/master/tcl/interface/ftdi/minimodule-swd.cfg
- OpenOCD 文档（ftdi/ch347 驱动）：https://github.com/openocd-org/openocd/blob/master/doc/openocd.texi
- OpenOCD CH347 驱动：https://github.com/openocd-org/openocd/blob/master/src/jtag/drivers/ch347.c
- WCH CH347 数据手册：https://www.wch-ic.com/downloads/CH347DS1_PDF.html
- Arm DAPLink：https://github.com/ARMmbed/DAPLink （官方 board 记录未见 STM32F723/H723）

**电平转换 / 保护 / 辅助**
- SN74LVC1T45：https://www.ti.com/lit/ds/symlink/sn74lvc1t45.pdf
- SN74LVC8T245：https://www.ti.com/lit/ds/symlink/sn74lvc8t245.pdf
- SN74AXC1T45：https://www.ti.com/lit/ds/symlink/sn74axc1t45.pdf
- TXS0108E：https://www.ti.com/lit/ds/symlink/txs0108e.pdf
- TXB0108：https://www.ti.com/lit/ds/symlink/txb0108.pdf
- TPD4E05U06：https://www.ti.com/lit/ds/symlink/tpd4e05u06.pdf
- TPD8E003：https://www.ti.com/lit/ds/symlink/tpd8e003.pdf
- SN74LVC1G07：https://www.ti.com/lit/ds/symlink/sn74lvc1g07.pdf
- INA226：https://www.ti.com/lit/ds/symlink/ina226.pdf
- TPS2595（2.7V 起，1.8V 限流不可直接用）：https://www.ti.com/lit/ds/symlink/tps2595.pdf
- USBLC6-2SC6：https://www.st.com/resource/en/datasheet/usblc6-2.pdf （本次 403，未核实）

**隔离 / 串口**
- ISOUSB211：https://www.ti.com/lit/ds/symlink/isousb211.pdf
- ISO7741：https://www.ti.com/lit/ds/symlink/iso7741.pdf
- ISO3082：https://www.ti.com/lit/ds/symlink/iso3082.pdf
- ADM3252E：https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3252E.pdf
- ADM3251E（单通道参考）：https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3251E.pdf
- ADuM3160：https://www.analog.com/media/en/technical-documentation/data-sheets/ADuM3160.pdf
- ADuM4160：https://www.analog.com/media/en/technical-documentation/data-sheets/ADuM4160.pdf
- ADuM5000：https://www.analog.com/media/en/technical-documentation/data-sheets/ADuM5000.pdf

**连接器 / 标准**
- SEGGER J-Link 接口说明（20-pin 2.54 IDC、ARM Multi-ICE 兼容）：https://www.segger.com/products/debug-probes/j-link/technology/interface-description/
- ARM Debug Interface / CoreSight 调试连接器规范：https://developer.arm.com/documentation/ihi0031/latest/ （本次 403；以 ARM 官方版本为准）
- Tag-Connect TC2030-IDC（6-pin）：https://www.tag-connect.com/product/tc2030-idc
- Tag-Connect TC2050-IDC（10-pin）：https://www.tag-connect.com/product/tc2050-idc
- pyOCD debug probes（CMSIS-DAP/ST-Link/J-Link）：https://pyocd.io/docs/debug_probes

> 备注：本次无法使用网页搜索接口，以上结论来自直接抓取的数据手册、官方仓库和 OpenOCD 源码；未取得或未实测的项目已标 `[未核实]`。正式投板前建议按 6.4 的清单做 1.8V/2.5V/3.3V/5V、目标断电、ESD、隔离和 Keil/pyOCD/OpenOCD 六项实测。
