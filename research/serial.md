# 串口子系统调研备忘（TTL / RS232 / RS485）

日期：2026-12-30。范围：2×TTL UART（每路独立 1.8/3.3/5V，至少 TX/RX，最好 RTS/CTS）、1×RS232（TX/RX/RTS/CTS，可扩 9 线）、1×RS485 半双工；目标侧隔离、可选限流 5V/500mA 供电。价格除注明外为立创商城单片零售快照（人民币、未税、不含运费），仅用于量级判断，不代表批量价或长期供货。

## 1. 结论与通道分配

按最新分工，建议 **RP2040 出 2 路 TTL + 做探针，FT4232H 的 C/D 做 RS232/RS485**：

| 接口 | 主器件 | 方向/说明 |
|---|---|---|
| TTL1 / TTL2 | RP2040 UART0 / UART1 → 每路 SN74LVC1T45 → 6-pin 接口 | 每路独立 VIO=1.8/3.3/5V；TX/RX 固定方向电平转换，RTS/CTS 可选再加两片 LVC1T45 |
| RS232 | FT4232H Channel C（TXD/RXD/RTS/CTS）→ MAX3243E → DB9 公头 DTE | MAX3243E 3 发 5 收，可保留全 9 线扩展 |
| RS485 | FT4232H Channel D → THVD1426 → 3.5mm A/B/GND | 自动方向，无需 DE 信号；外置可切换 120Ω 与 TVS |
| 扩展 | FT4232H Channel A/B | 可配 UART 或 MPSSE（JTAG/SPI/I²C）；本方案留作备用/扩展。若 TTL 要跑 3Mbps 以上或要硬件流控，改由 A/B 接管 TTL，RP2040 只做探针 |

**通道复用已核实**：FT4232H 的四个通道都可配异步 UART，其中 A/B 可独立选 MPSSE；C/D 只能 UART/其他非 MPSSE 模式。A/B 作 MPSSE 时是“2 路 UART + 2 路 MPSSE”，不是 A/B 不能做 UART。FT4232H C/D 具备完整 MODEM 信号（TXD/RXD/RTS/CTS/DTR/DSR/DCD/RI）并支持 TXDEN，适合 RS232/RS485。[FT4232H 数据手册](https://ftdichip.com/wp-content/uploads/2024/05/DS_FT4232H.pdf)

> 代价：FT4232H 单片约 **¥282.61**，只使用 C/D 两路不经济；本板把 A/B 留给可选 MPSSE/扩展，靠“稳定 VCP + 高速 USB + 4 路齐全”摊薄。若产品化后确认不需要 A/B 和 12Mbaud，可改用 CP2108（4 UART、¥26.31）或 CH348（8 UART、¥22.07）降本，见第 2 节。

## 2. 多串口桥接/主控比较

| 方案 | UART 与速率 | USB | 驱动/OS | 供货与参考价 | 评价 |
|---|---|---|---|---|---|
| FT4232H | 4 UART；A/B 可选 MPSSE；最高 12Mbaud | HS 480Mbps | FTDI VCP/D2XX，官方列 Windows/Linux/Mac/Android；Linux 有 ftdi_sio | LCSC ¥282.61，库存约 534；Datasheet 2024 仍在更新 | 驱动最成熟、通道全、带完整 MODEM/TXDEN；贵，适合高质量调试板 |
| CH348 | 8 UART；1200bps–6Mbps；RTS/CTS/DTR/DSR/DCD/RI；TNOW 可做 RS485 方向 | HS 480Mbps | 官方 Windows；Linux/macOS 需核对 WCH 厂商驱动，本次在 Linux 主线 `drivers/usb/serial` 未见到独立 CH348 驱动 | LCSC ¥22.07，库存约 736 | 性价比最高；VIO 支持 1.8/2.5/3.3V，5V 需外加电平转换；软件兼容性需实测 |
| CP2108 | 4 UART；最高 2Mbps；全 MODEM；16 GPIO | FS 12Mbps | Silicon Labs VCP，datasheet 列 Windows/Mac OS X/Linux | LCSC ¥26.31，库存约 3767 | 成熟且便宜；但 FS、2Mbps 上限；VIO 3.0–VDD，1.8V 不能直连，需外加电平转换 |
| RP2040 | 2 UART；USB 1.1 FS；SDK/PIO 灵活 | FS 12Mbps | 无厂商 VCP，需 TinyUSB CDC 固件；免驱但需开发/维护 | LCSC ¥6.64 | 做 SWD/JTAG 探针和 2 路 TTL 很合适；不适合直接替代 4–8 路桥接芯片 |
| STM32 多 UART（如 STM32F723） | 多路 USART/UART（型号而异） | 部分型号集成 HS PHY | 需自写 USB CDC/复合设备，驱动兼容和调试成本高 | 本次未完整核价/核供货 | 可做“探针 + 多 UART”单芯片，但固件工作量远大于桥接 IC；本轮不选 |

**选型判断**：实验室全功能、驱动稳定优先 → FT4232H + RP2040 组合；成本优先且能接受厂商驱动/较低速率 → CP2108（4 路）或 CH348（8 路）。RP2040 适合“探针 + 2 UART”，不足以单独承担 4 路桥接。

## 3. TTL 电平转换与 VIO

- **推荐固定方向方案，不推荐 TXS0108E 作主方案。** 每路 TTL 用 **SN74LVC1T45**：双电源 1.65–5.5V、单比特固定方向、带 VCC 隔离（任一电源为 0V 时端口高阻）和局部掉电保护、输出驱动可达 ±24mA；TX（板→目标）和 RX（目标→板）各一片，RTS/CTS 再加两片。LVC8T245 适合“多路同方向”并行总线；UART 的 TX/RX 天然反向，8 路还要两组，反而不如 LVC1T45 灵活。[SN74LVC1T45](https://www.ti.com/lit/ds/symlink/sn74lvc1t45.pdf)
- **不建议 TXS0108E 用于 UART/RTS/CTS**：它是自动方向、开漏弱驱动、带边沿加速的通用电平转换器，8 通道共用两侧电源，既无法给每通道独立 VIO，也容易在长线/大电容下产生边沿振铃和误触发；只适合低速 GPIO/I²C 类场景。[TXS0108E](https://www.ti.com/lit/ds/symlink/txs0108e.pdf)
- **每路独立 VIO 实现**：每通道用三档拨码/滑动开关或跳线，选择 1.8V、3.3V、5V 三路限流电源，再供给该通道 LVC1T45 的目标侧 VCC；建议保留“跟随目标 VTREF”档，VTREF 经分压/比较器做电源正常指示，目标未上电时不要默认把板载 5V 加到目标 RX 上。1.8V/3.3V 轨需有足够裕量（建议每路 ≥100mA），5V 可用隔离后的 5V 经限流。**VIO 只作 I/O 参考，不应承担 500mA 目标主供电**；500mA 走独立“目标电源”接口。
- **防倒灌/目标未上电**：LVC1T45 的 VCC 隔离和 Ioff 可避免一端掉电时通过输出级倒灌；仍建议 TX/RX/RTS/CTS 串 100Ω，连接器侧加低电容 TVS（如 USBLC6-2SC6 类，按信号数选型），并在目标未上电时使能 VIO 跟随/关断。若板载强制给 VIO 供电，等于给目标 I/O 域供电；此时应使用限流电源并接受“目标可能被部分上电”的后果，不能与“完全不给未上电目标加电”同时保证。
- **5V 容限**：LVC1T45 B 侧可工作到 5.5V，5V 摆幅由 B 侧 VCC 决定；FT4232H I/O 为 3.3V、输入 5V 容限，但中间加 LVC1T45 仍更利于隔离、限流和保护。
- **1.2V**：本需求不需要。LVC1T45 最低 1.65V；若未来要 1.2V，换 SN74AVC1T45 一类 1.2V 器件。当前按 1.8V 下限设计即可。

## 4. RS232

- **推荐 MAX3243E**：3 驱动器/5 接收器、3–5.5V 供电、最高 500kbps、4×0.1µF 电荷泵电容、±8kV IEC 接触/±15kV 空气 ESD、自动掉电；可直接用 FT4232H C 的 TXD/RXD/RTS/CTS，多余通道留作 DTR/DSR/DCD/RI，支持全 9 线 DTE。注意 **MAX3243（无 E）最高 250kbps**，MAX3243E 为 500kbps。[MAX3243E](https://www.ti.com/lit/ds/symlink/max3243e.pdf)
- 若实验需要 921.6kbps/1Mbps，MAX3243E 的 500kbps 是瓶颈；改用 **TRSF3243E（3 发 5 收、1Mbps）** 或仅 4 线时用 **TRSF3232E（2 发 2 收、1Mbps）**，封装/外围基本同系。[TRSF3243E](https://www.ti.com/lit/ds/symlink/trsf3243e.pdf)｜[TRSF3232E](https://www.ti.com/lit/ds/symlink/trsf3232e.pdf)
- **隔离选项**：ADM3252E 为 2 发 2 收、460kbps、2.5kV、集成隔离电源，可一次覆盖 TX/RX/RTS/CTS，但为 BGA 且 LCSC 单价约 **¥208.42**，成本高、焊接/返修不便；ADM3251E 为单发单收、5V、460kbps，只有 TX/RX，不满足 RTS/CTS。更经济的隔离方式是 **ISO7742（4 通道、2 正/2 反、2.25–5.5V）+ MAX3243E + 隔离 5V**；整板 USB 隔离时则直接用非隔离 MAX3243E，省掉该隔离器。[ADM3252E](https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3252E.pdf)｜[ADM3251E](https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3251E.pdf)
- MAX3243E 芯片已带连接器侧 ESD；实验室长期插拔若需更高等级，可在 DB9 的 TX/RX 上加低电容 TVS 阵列和 10Ω 脉冲电阻，注意不要破坏 500kbps/1Mbps 眼图。

## 5. RS485

- **默认 THVD1426（半双工、自动方向）**：3–5.5V、12Mbps、±16kV HBM、±12kV IEC 接触、±15kV 空气、±4kV EFT、±16V 总线故障保护；1/8 单位负载，最多 256 节点；开路/短路/空闲总线 fail-safe。将 SHDN、RE 接高，D 接 UART TX 即可自动收发，**不占用 DE 引脚**，隔离时只需 TX/RX 两路，而不是 TX/RX/DE 三路；代价是无片内 120Ω。[THVD1426](https://www.ti.com/lit/ds/symlink/thvd1426.pdf)
- **端接与保护**：A/B 间预留 **120Ω 1% 电阻 + 跳线/拨码**，仅总线两端接入；芯片内部 fail-safe，一般不需要外部偏置（若总线上有老设备需要偏置，再接 560Ω–1kΩ 上下拉并核算负载）。TI 参考设计给出 10Ω 脉冲耐受电阻 + Bourns **CDSOT23-SM712** 双向 TVS；推荐保留该组合，另加可选共模电感与自恢复保险丝（PTC）。PTC 会引入串联电阻，12Mbps 下须验证眼图/上升沿；实验室板可不默认焊 PTC，只留焊盘。
- **备选/高阶**：
  - **THVD1424**：20Mbps、片内 120Ω 可切换、引脚可选半/全双工，逻辑侧 1.65–5.5V，但使用 DE/RE，需多一隔离通道；适合“全双工可切换”版本。[THVD1424](https://www.ti.com/lit/ds/symlink/thvd1424.pdf)
  - **THVD1450**：50Mbps、±18kV IEC ESD，传统 DE/RE，无片内端接；高速/长线场景备选。[THVD1450](https://www.ti.com/lit/ds/symlink/thvd1450.pdf)
  - **隔离收发器**：ADM2582E（16Mbps、2.5kV、集成 isoPower，LCSC ¥55.22–71.40）/ADM2587E（500kbps、2.5kV）；fail-safe，±15kV ESD，可配半/全双工。优势是信号+隔离电源一颗搞定；但 **ADM2582E 没有可对外供电的 VISO 余量**，ADM2587E 在 54Ω/500kbps 下对外仅约 15mA，不能用来做 5V/500mA 目标电源。[ADM2582E/2587E](https://www.analog.com/media/en/technical-documentation/data-sheets/adm2582e-2587e.pdf)
  - **ISO3082**：2.5kV、最高 20Mbps 隔离 RS-485 收发器，价格较低（LCSC ¥4.60），但需外部隔离 5V、且无自动方向；适合成本敏感的隔离半双工设计。[ISO3082](https://www.ti.com/lit/ds/symlink/iso3082.pdf)
  - **MAX13487E**：5V 自动方向较早器件，本次未核实其具体速率/供货；若用需核对后缀与隔离方案，不作为首选。
- **半双工 vs 全双工**：默认半双工 3 线（A/B/GND）足够；如必须 4 线全双工，改 THVD1424 或 ADM2582E，并换 4-pin/DB9 端子，隔离通道增加。PS：A/B 的 120Ω 与终端匹配只在物理两端接，不是每块板都接。

## 6. 隔离路线与 5V/500mA 电源

**两条路线的核心差异**：整板隔离把 USB 当隔离边界，隔离后的地就是目标地，所有串口和 SWD 都自然隔离；逐接口隔离把 USB 侧留在主机地，每个接口（以及探针 SWD）单独跨隔离带。要实现 500mA 目标供电，两条路线都需要隔离 DC-DC；逐接口方案并不能靠 ADM2582E/ADM3252E 的片内电源带 500mA。

| 项目 | A. 整板 USB 隔离（推荐） | B. 逐接口隔离 |
|---|---|---|
| USB/隔离器件 | ISOUSB211（HS 480Mbps，5.7kVrms UL，外部供隔离 5V；LCSC ¥52.56）；后接 USB HS hub（如 USB2514B，需核对）再连 FT4232H + RP2040 | 无需 HS USB 隔离器/hub；FT4232H 与 RP2040 留在主机侧 |
| TTL | RP2040 UART → LVC1T45，VIO 独立；无需额外隔离器 | 每路 ISO7742（4 通道 2/2，2.25–5.5V，100Mbps）+ LVC1T45；若只 TX/RX 可用 2 通道隔离器 |
| RS232 | FT4232H C → 非隔离 MAX3243E | ISO7742 + MAX3243E + 隔离 5V；或 ADM3252E（贵/460kbps/BGA） |
| RS485 | FT4232H D → THVD1426 | ISO7742（2 通道即可，自动方向）+ THVD1426 + 隔离 5V；或 ADM2582E/ISO3082 |
| SWD/探针 | RP2040 在隔离侧，直接接目标 SWD/JTAG | RP2040 在主机侧，SWDCLK/SWDIO/NRST/SWO 也需隔离（如再一片 ISO7742），否则隔离被旁路 |
| 5V/500mA | 单路隔离 5V/500mA 供目标与隔离侧电路，输入需外部 5V/2A 级 | 同样需隔离 5V/500mA；若各接口要求独立浮地，还要多路隔离电源，成本/体积明显上升 |
| 相对成本 | 隔离 USB ¥53 + HS hub 约 ¥10–20 + 5V 隔离电源约 ¥25–40；合计约 ¥90–120（不含连接器） | 约 4 片 ISO7742（约 ¥10–20/片，需询价）+ 收发器 + 5V 隔离电源；约 ¥70–120；若用 ADM3252E/ADM2582E 则分别再加约 ¥208/¥55–71 |

**结论**：实验室“全功能、目标侧隔离 + 500mA 供电”优先选 **整板 USB 隔离**：一个隔离边界同时覆盖 TTL/RS232/RS485/SWD，器件少、功耗预算清楚；代价是 HS USB 隔离器、hub 和 500mA 隔离电源的 EMC/布局要求。逐接口隔离适合“只隔离部分接口/需要 USB 侧保持主机地”的模块化设计，或者没有 500mA 供电需求的场景。

### 5V/500mA 隔离电源 feasiblity

- **推荐 SN6505B + 隔离变压器 + 整流 + LDO**：SN6505B 为 1A 推挽变压器驱动器（2.25–5.5V 输入，1A 开关，低 EMI/扩频），配 **Coilcraft DA2303-AL（1:1.5，2.5kVrms，1A，按 TI 表格用于 5V→5V/1A 且需 LDO）** 或同等级 3W 变压器，整流后用 5V/≥700mA 低噪声 LDO（如 TPS7A4700，1A；需核算压差/热）得到 5V/500mA。TI 表中 5V→5V、1A 的 750315371（1:1.1，2.5kVrms）也可作为无 LDO/较低精度方案参考，但 LDO 方案应选带更高次级电压的变压器并核对。[SN6505B](https://www.ti.com/lit/ds/symlink/sn6505b.pdf)
- **输入功率**：5V/500mA 输出为 2.5W；按 70–80% 估算，5V 输入需约 0.65–0.9A，加板载 FT4232H/RP2040/LDO 损耗应预留 **5V/2A 外部输入**或 USB-C 5V/3A（需 CC/PD 协商）。**不能假设普通 USB 2.0 500mA 口可带 500mA 负载**。
- **替代**：ADM LTM2884 集成隔离 USB + 隔离电源，但仅 FS 12Mbps，1ku 约 $25.80；USB 总线供电仅 1W（5V/200mA），外部 8.6–16.5V 输入才可 2.5W（5V/500mA）。其 500mA 是隔离侧总预算，还要分给隔离侧逻辑，通常不够“500mA 给目标 + 板载电路”；若可接受 FS 且外部供电，可作为紧凑方案。[LTM2884](https://www.analog.com/en/products/ltm2884.html)
- **隔离等级**：ISOUSB211 可达 5.7kVrms，但整板实际等级受变压器/光耦/PCB 爬电距离限制；DA2303-AL 为 2.5kVrms。若需要 5kV 级加强绝缘，必须换更高等级变压器、重新做安规/爬电/间隙设计，不能只看 USB 隔离器规格。
- 目标 5V 输出建议加限流负载开关/电子保险丝（如 500mA 级）与反接/过压保护；VIO 的 1.8/3.3/5V 则可在隔离后由小电流 LDO/负载开关产生。

## 7. 连接器与引脚建议

- **TTL 1.27mm 6-pin（Molex PicoBlade 类，带锁扣）**：1 GND、2 TX（板输出，接目标 RX）、3 RX（板输入，接目标 TX）、4 RTS（板输出）、5 CTS（板输入）、6 VIO（I/O 参考）。**6-pin 不输出 5V VCC**，避免把 500mA 电源误灌到信号线；目标主电源走独立 2-pin 防呆连接器。VIO 默认跟随目标 VTREF，或由板载 1.8/3.3/5 档位经限流提供（仅参考/小电流）。
- **TTL 2.54mm 方案**：优先 **2×5 带框防呆简牛**（或带 key 的 2×5 排针）：1 GND、2 TX、3 RX、4 RTS、5 CTS、6 VIO、7 VCC（可选、限流）、8 GND、9/10 空脚/防呆；比 1×6 排针更防反插、更适合实验室。若空间允许，2.54mm 比 1.27mm 更耐频繁插拔；1.27mm 用于紧凑/线束固定场景。
- **RS232**：推荐 **DB9 公头、按 DTE 接线**：1 DCD、2 RXD、3 TXD、4 DTR、5 GND、6 DSR、7 RTS、8 CTS、9 RI。板为 DTE 时，直连目标 DCE；目标也是 DTE 时用交叉线（TX/RX、RTS/CTS 对调）。丝印明确标 DTE，避免和 DCE 直连纠纷。若只做 4 线，可仍用 DB9 但标明实际可用信号。
- **RS485**：默认 **3.5mm 3-pin 可插拔端子**（A、B、GND，带锁扣），旁边放 120Ω 跳线/拨码；这是实验室最方便且防呆可控的选择。DB9 方案可选，但 RS485 在 DB9 上**没有统一引脚定义**，建议固定标注为 1=A、2=B、5=GND 并在手册声明；Mini-XLR 更牢固但线缆通用性差、成本高，适合现场固定布线，不作为默认。
- **防误插**：TTL/RS232/RS485 使用不同连接器家族和颜色；TTL 使用带框/带锁连接器；目标电源独立连接器并带极性/限流；连接器旁标 TX/RX 方向和电压范围；避免 1×6 排针反插。

## 8. 推荐 BOM 与主要风险

### 关键 BOM（单片/单套，人民币，2026-12-30；LCSC 价已核实，其余为估算）

| 器件 | 关键参数/用途 | 参考单价 |
|---|---|---:|
| FT4232H-56Q-REEL | 4 UART/2 MPSSE，HS 480Mbps | ¥282.61（LCSC） |
| RP2040 | 2 UART + 探针 MCU | ¥6.64（LCSC） |
| ISOUSB211DPR | HS USB 隔离器，5.7kVrms | ¥52.56（LCSC） |
| ISO7742（逐接口路线） | 4 通道 2/2 数字隔离，100Mbps | 约 ¥10–20（待询价） |
| SN74LVC1T45DBVR | 1-bit 双电源电平转换 | ¥0.50（LCSC） |
| MAX3243E | RS232 3 发 5 收，500kbps | 约 ¥8–12（估） |
| TRSF3243E / TRSF3232E | RS232 1Mbps 备选 | 约 ¥20–30 / ¥10–15（估） |
| THVD1426 | RS485 自动方向，12Mbps，±12kV IEC | 约 ¥8–15（估） |
| ADM2582E（隔离备选） | 隔离 RS485，16Mbps，2.5kV | ¥55.22–71.40（LCSC） |
| ADM3252E（隔离备选） | 隔离 RS232 2 发 2 收，460kbps，2.5kV | ¥208.42（LCSC） |
| SN6505B + DA2303-AL + TPS7A4700 | 5V/500mA 隔离电源（1A 变压器 + LDO） | 约 ¥40–60（估） |
| 120Ω/1%、CDSOT23-SM712、10Ω 脉冲电阻、连接器 | RS485 端接/浪涌保护/接口 | 约 ¥10–20（估） |

**整板隔离主方案核心物料估算（1 片，未含外壳/PCBA/测试）**：FT4232H + RP2040 + MAX3243E + THVD1426 + 隔离 USB/5V 电源 + 接口保护，约 **¥400–480（约 US$56–68）**；主要成本是 FT4232H。若降本改用 CP2108 方案，桥接 IC 可降至约 ¥26（但仅 FS/2Mbps，1.8V 需外加转换）。

### 主要风险

1. **FT4232H 成本/供货与通道浪费**：单片约 ¥283、1 片零售库存约 534；当前分工只用 C/D，A/B 若不做 MPSSE/扩展就是浪费。建议先确认是否需要 12Mbaud、A/B 扩展及 FTDI 驱动认证；否则考虑 CP2108/CH348 降本。**CH348 的 Linux/macOS 驱动和在 1.8V/5V 下的稳定性必须实测，不能只信“兼容”描述。**
2. **隔离 5V/500mA 的输入、热与认证**：500mA 目标负载需要约 0.65–0.9A 的 5V 输入，普通 USB 2.0 500mA 口不够；必须设计外部 5V/2A 或 USB-C 协商供电、限流和反接保护。SN6505B/变压器/LDO 的温升、EMI、隔离等级（2.5kVrms vs 5kVrms）和爬电距离是主要难点；不要默认“集成隔离电源”的 RS485/RS232 芯片能带 500mA。
3. **RS232 速率与隔离/电平转换的信号完整性**：MAX3243E 上限 500kbps，实验室 921.6kbps 以上需换 TRSF3243E/TRSF3232E；ADM3252E 仅 460kbps 且成本高。TX/RX/RTS/CTS 在隔离器 + 电缆 + TVS 下的边沿、自动方向 THVD1426 的 12Mbps 时序、以及目标未上电时的倒灌，都需要在首版 PCB 上实测。
4. **VIO 误用**：把 VIO 当 500mA 主电源、目标未上电时默认输出 5V、或 RTS/CTS 只隔离 TX/RX 都会造成隐患；VIO 应默认跟随目标 VTREF，且所有对外信号加串阻/保护。

## 9. 参考链接

- [FT4232H 数据手册（FTDI）](https://ftdichip.com/wp-content/uploads/2024/05/DS_FT4232H.pdf)，[FT4232H 产品页（含中文镜像）](http://ftdichip.cn/Products/ICs/FT4232H.htm)，[FTDI 驱动总览](https://ftdichip.com/drivers/)
- [CH348 数据手册（WCH）](https://www.wch.cn/downloads/CH348DS1_PDF.html)，[WCH CH348 产品页](https://www.wch.cn/products/CH348.html)
- [CP2108 数据手册（Silicon Labs）](https://www.silabs.com/documents/public/data-sheets/cp2108-datasheet.pdf)
- [RP2040 数据手册（Raspberry Pi）](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf)
- [STM32F723IE 产品页（ST）](https://www.st.com/en/microcontrollers-microprocessors/stm32f723ie.html)
- [SN74LVC1T45 数据手册（TI）](https://www.ti.com/lit/ds/symlink/sn74lvc1t45.pdf)，[TXS0108E 数据手册（TI）](https://www.ti.com/lit/ds/symlink/txs0108e.pdf)
- [MAX3243E 数据手册（TI）](https://www.ti.com/lit/ds/symlink/max3243e.pdf)，[TRSF3243E](https://www.ti.com/lit/ds/symlink/trsf3243e.pdf)，[TRSF3232E](https://www.ti.com/lit/ds/symlink/trsf3232e.pdf)
- [ADM3252E 数据手册（ADI）](https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3252E.pdf)，[ADM3251E](https://www.analog.com/media/en/technical-documentation/data-sheets/ADM3251E.pdf)
- [THVD1426 数据手册（TI）](https://www.ti.com/lit/ds/symlink/thvd1426.pdf)，[THVD1424](https://www.ti.com/lit/ds/symlink/thvd1424.pdf)，[THVD1450](https://www.ti.com/lit/ds/symlink/thvd1450.pdf)
- [ADM2582E/ADM2587E 数据手册（ADI）](https://www.analog.com/media/en/technical-documentation/data-sheets/adm2582e-2587e.pdf)，[ADI ADM2582E 产品页](https://www.analog.com/en/products/adm2582e.html)
- [ISO3082 数据手册（TI）](https://www.ti.com/lit/ds/symlink/iso3082.pdf)，[ISO7742 数据手册（TI）](https://www.ti.com/lit/ds/symlink/iso7742.pdf)
- [ISOUSB211 数据手册（TI）](https://www.ti.com/lit/ds/symlink/isousb211.pdf)，[ISOUSB111（仅 FS 对比）](https://www.ti.com/lit/ds/symlink/isousb111.pdf)
- [SN6505B 数据手册（TI）](https://www.ti.com/lit/ds/symlink/sn6505b.pdf)，[LTM2884 产品页（ADI）](https://www.analog.com/en/products/ltm2884.html)
- [Linux 主线 USB 串口驱动目录（核对 CH348/FTDI/CP210x 支持情况）](https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/tree/drivers/usb/serial)
- 价格来源（2026-12-30 快照）：[FT4232H LCSC](https://item.szlcsc.com/2769951.html)、[CH348Q LCSC](https://item.szlcsc.com/3395731.html)、[CP2108 LCSC](https://item.szlcsc.com/948131.html)、[RP2040 LCSC](https://item.szlcsc.com/2392.html)、[ISOUSB211DPR LCSC](https://item.szlcsc.com/6699824.html)、[ADM2582E LCSC](https://item.szlcsc.com/19232.html)、[ADM3252E LCSC](https://item.szlcsc.com/606976.html)

> 未核实/需实测项：CH348 在 Linux/macOS 的官方驱动与 1.8V/5V 应用；STM32F723 具体 UART 数量、价格与供货；MAX13487E 的具体速率/供货；USB2514B 与 ISO7742、THVD1426、MAX3243E 的实时价格和库存；整板隔离的安规认证与 500mA 下的热/EMI 性能。
