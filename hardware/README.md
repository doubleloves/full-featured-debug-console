# UDB-1 / Full-Featured Debug Console — 硬件工程

EasyEDA Pro 工程：[hardware/UDB-1/UDB-1.eprj3](UDB-1/UDB-1.eprj3)（git 友好的 `.eprj3` 文件夹格式）。

## 当前状态

- 工程：`UDB-1`，含 A4 原理图 19 页 + PCB1；PCB 已建立 180×120mm 板框、6 层叠层（Inner1/2/4=PLANE、Inner3=SIGNAL）和 4×M3 定位孔（310mil ≈ 7.87mm，由 8mm 目标取整）。
- S0 方案书：[.easyeda/s0-UDB-1.json](../.easyeda/s0-UDB-1.json)（`easyeda spec validate` 0 error）。
- 原理图页（逐页开发中；UI、三张串口页、USB_ISOLATION、INPUT_TELEMETRY、INPUT_GPIO_ISO、POWER_INPUT、POWER_ORING、INPUT_PRIORITY、POWER_5V、USB_HUB_BRIDGE、USB_BRIDGE、MCU、TARGET_IO（JTAG/SWD/AUX 子集）、TARGET_UART、TARGET_CTRL（J12/J14 部分）共 17 页已完成并通过检查，其余页待开发）：

| 页 | 功能 | 主要器件/模块 |
|---|---|---|
| POWER_INPUT（已完成 v0.1） | 双 USB-C PD 受电与输入保护 | J1/J2、U40/U44 CH224A×2、TVS40/41 SMBJ18A、R153/R155、C202–C207 |
| POWER_ORING（已完成 v0.1） | LTC4359 理想二极管 ORing 与 PD 路径负载开关 | U41/U45、Q40/Q41/Q42 AO4406、D40、F1 4A/30V PTC、R154/R156–R159、C208–C212/C221 |
| INPUT_PRIORITY（已完成 v0.1） | LM339 源阈值比较、迟滞与 PD 路径使能 | U42 LM339DR、U43 SN74LVC1G09、R160–R179、C213–C220 |
| POWER_5V（已完成 v0.1） | LM5176 4 开关同步升降压，VIN 5–15V → +5V/8A | U46 LM5176PWPT、Q43–Q46 CSD18540Q5B、L40 4.7µH/25.4A、R180 8mΩ/3W、C222–C245 |
| TARGET_POWER | 30W 隔离、3A eFuse、3A 选压、目标测量 | 30W 模块、TPS25947、TPS22975×3、LM66100、INA226 |
| EXT_POWER | 0–30V/5A 外供、自动量程、分流/保险/香蕉 | 高边开关、INA228×2、1Ω/10mΩ、BT1–BT5 |
| USB_ISOLATION（已完成 v0.1） | USB 2.0 HS 隔离、主机/目标电源边界 | U34 ISOUSB211 + C180–C191 |
| INPUT_TELEMETRY（已完成 v0.1） | 输入 V/I/P 监测、隔离 I²C、主机 3.3V LDO | U33 INA226、R148 10mΩ、U35 ISO1540、R149–R152、U37 AMS1117-3.3、C194/C196/C197/C200/C201 |
| INPUT_GPIO_ISO（已完成 v0.1） | C1–C4 输入源比较器四路隔离 | U36 ISO7740（4 正向通道）、C198/C199 |
| USB_HUB_BRIDGE（已完成 v0.1） | GL852G 四口 USB Hub + 2×隔离 USB-C DFP + TPS2553 电源开关 | U47 GL852G、U49 24C02、U51/U52 TPS2553、U53/U54 USBLC6、J3/J4、Y1、R192–R204/R206–R209、C246–C263 |
| USB_BRIDGE（已完成 v0.1） | FT4232HL 四通道 USB-UART/MPSSE 桥与配置 EEPROM | U48 FT4232HL、U50 93LC56BT、Y2、L41/L42、R210–R214、C267–C284 |
| MCU（已完成 v0.1） | RP2040（CMSIS-DAP v2 + UDB-CTL + 2×UART）与 QSPI Flash、MCP23017 | U55 RP2040、U56 W25Q16JV、U57 MCP23017、Y3 12MHz、SW6/SW7、J17、R215–R223、C285–C302 |
| SERIAL_RS232（已完成 v0.1） | RS232 全 9 线 DTE、CH C | U30 TRSF3243E、J10 DB9、C170–C175、R133/R134 |
| SERIAL_RS485（已完成 v0.1） | CH D 双收发器、半/全双工硬件模式选择 | U31 THVD1426、U32 ADM3491、JP10–JP15、R126–R128/R135、C176–C178 |
| SERIAL_BUS（已完成 v0.1） | RS485/RS422 5-pin 端子、保护/端接/偏置 | J11 5-pin 5.08 端子、TVS1/2 SM712、R120–R125/R129–R132、JP16/JP17 |
| TARGET_IO（已完成 v0.1：JTAG/SWD/AUX） | JTAG J5、SWD J6/J7 1.2–5.5V 电平转换/保护；AUX UART 头 | U58/U59 TXU0304PW、U60/U61 TXU0101DBVR、U62/U63 TPD4E1U06、Q50–Q52 BSS138、J5/J6/J7/J18、R224–R236/R239–R243、C303–C310 |
| TARGET_UART（已完成 v0.1） | 2×TTL UART（TX/RX）1.2–5.5V 电平转换；J8/J9；VIO 由目标 VIO_EXT 提供 | U64/U65 TXU0304PW、U66/U67 TPD4E1U06、R244–R247 33Ω、C311–C314、J8/J9 2×4 |
| TARGET_CTRL（已完成 v0.1：部分） | J12 目标控制（nRESET/BOOT0/BOOT1/PWR_EN/GPIO0–3 输出）；J14 GPIO0–3 输出 | U68 TXU0304PW、U69/U70 TXU0104PWR、Q53 BSS138、U71–U73 TPD4E1U06、J12/J14、R248–R260、C315–C320 |
| UI（已完成 v0.1） | 2.0″ TFT、5 键、蜂鸣器 | J16 1×8 显示座、SW1–SW5（MCP23017 内部上拉）、BZ1、Q21/D21、R146/R147、C160/C161 |

> 说明：原 `USB_HUB_BRIDGE` 页因 80+ 器件超出单页容量，拆为 `USB_HUB_BRIDGE`（Hub + DFP 电源/接口）与 `USB_BRIDGE`（FT4232H）两页。RP2040 + W25Q16JV + MCP23017 已作为第 17 页 `MCU` 落图；库内没有 v0.8 指定的 Solder Party RP2040 Stamp，改用裸 RP2040 的选型、引脚与固件改动见 [MCU_PLAN.md](MCU_PLAN.md)。
>
> `TARGET_IO` 页因总量过大只落 **JTAG/SWD/AUX** 子集；TTL UART 拆为第 18 页 `TARGET_UART`（2 线 TX/RX，VIO 仅 EXT 档；握手与板载 VIO 选择暂缓）；目标控制/扩展拆为第 19 页 `TARGET_CTRL`（J12 nRESET/BOOT0/BOOT1/PWR_EN/GPIO0–3 输出，J14 仅 GPIO0–3 输出；J12 PWR_GOOD、J14 SPI/I²C、J15 TRIG 与双向 GPIO 未实现）。仅剩 `TARGET_POWER`、`EXT_POWER` 待开发。

## 已完成页面

### UI 页（2026-12-31，v0.1）
- 13 个器件、33 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate`（非严格）PASS。
- 本页产生 12 条跨页单端网络 DRC WARN（5 个 KEY、6 个 LCD 信号、1 个 BUZZER_CTRL），待其他页连上后自然消除。
- 5 键采用 MCP23017 内部上拉，按键对地（低有效）；本页未放外部 10k 上拉，未放 SPI 串阻（EVT 按信号完整性再定）。
- PAGE 设计编号：R140–R147、C160–C161、Q21、D21；其他页可使用独立编号段。
- 固件实现（2026-12-31）：`buzzer.beep` 在 GPIO16/PWM0A 输出 2–4kHz、50% 占空比方波，经 R146 驱动 Q21 低边开关使 BZ1 发声；D21 为续流二极管，R147 为栅极下拉。命令非阻塞，由核心定时关闭并恢复 GPIO16 低电平；`info.buzzer` 报告 `{active,hz,remaining_ms}`。默认 2700Hz、无静音设置、无硬件实测（音调/声压/驱动电流未验证）。
- 固件输入（2026-12-31）：`selftest` 通过 U57 GPA0–4 读取 5 键（低有效，结果位 1=按下）以及 GPA5/GPB4–6 的 `IN_C1–4` 原始电平，在 `keys` 项中以 `pressed_mask`/`in_c_mask` 返回；尚未接入显示 UI/按键事件，未上板验证。
- 固件 UI（2026-12-31）：`ui.c`/`ui.h`/`ui_font.h` 完成 320×240 文本模型、5×7 字体与 RGB565 行渲染（16 项 C UI 用例 + 2 项健全性通过）；`ui_st7789.c` 已接入 SPI1 40MHz（GPIO10 SCK/11 MOSI/13 CS/14 DC/15 RST）、横向 MADCTL 0x60、INVON、GPIO12 20kHz PWM 背光与 320×16 行带写 GRAM（无全屏 framebuffer）；`ui_app.c` 在主循环空闲时每 250ms 仅重绘变化行。当前为 Dashboard/Power/Measure/Keys/About/Settings 六页，五键每 50ms 轮询、两采样去抖、上升沿动作：MENU 切页并取消待确认，PWR/RST 需 3s 内二次按下确认，AUTO 量程模式切换（Settings 页循环背光 25/50/75/100%），BOOT 翻转 BOOT0；动作后 3s 屏上显示结果或失败错误码（E_STATE/E_SAFETY/E_HW），无撕裂控制；面板初始化/方向/反相/时序未上板验证。

### SERIAL_RS232（2026-12-31，v0.1）
- 10 个器件、55 个连接、26 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate` PASS。
- U30 TRSF3243E 作 3 发 5 收全 9 线 RS232 电平转换，逻辑侧 3.3V 接 FT4232H CH C；J10 为 DB9 公头 DTE。
- 驱动：TXD/RTS/DTR；接收：RXD/CTS/DSR/DCD/RI；GND 与屏蔽壳脚接 GND。引脚映射与 DTE 方向见页内说明。
- 电荷泵 C170–C173 为 4×100nF，C174/C175 为 VCC 100nF + 10µF；`FORCEON` 与 `FORCEOFF#` 接 +3V3，禁用自动掉电。
- 未用输出 `ROUT2B`（20）与 `INVALID#`（21）经 R133/R134 100k 下拉；平台无法持久化该符号的 NC 标记，因此没有留悬空脚。
- 未加外部 RS232 TVS/串阻：TRSF3243E 自身提供 ±15kV HBM；EVT 若需更高浪涌等级再在 DB9 侧加保护。

### SERIAL_RS485（2026-12-31，v0.1）
- 15 个器件、54 个连接、22 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate` PASS。
- 半双工：U31 THVD1426（12Mbps，自动方向），`SHDN#` 与 `RE#` 接 +3V3（auto-direction 模式），D 上加 R127 100k 下拉。
- 全双工：U32 ADM3491（10Mbps），`DE` 由 FT4232H CH D RTS/TXDEN 控制（R128 100k 下拉），`RE#` 常低；Y/Z 为发送对，A/B 为接收对。
- JP10–JP15 为 6 位 3-pin 跳线块：半双工全部置 1–2（接 THVD1426），全双工全部置 2–3（接 ADM3491）；**仅断电切换**。换模式时跳线同时隔离 CH D 与总线；未选 ADM 的 A/B 由 R129/R130 10k 停靠到 GND。
- U32 的 NC 脚 1/8 通过 R135 100k 与地相连（避免悬空；仅高阻偏置）。
- 该页不含连接器与保护，5-pin 端子/终端/偏置在 SERIAL_BUS 页，二者通过 BUS1–4 与 FD_A/B_PARK 网络连接。

### SERIAL_BUS（2026-12-31，v0.1）
- 15 个器件、35 个连接、14 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate` PASS。
- J11 为 5.08mm 5-pin 插拔端子：pin1=TX+/A（半双工 A），pin2=TX−/B，pin3=RX+（仅全双工），pin4=RX−（仅全双工），pin5=GND。
- 每根总线 pin 先经 10Ω 脉冲电阻（R120–R123）再到内部 BUS 网络；连接器侧对地接 2× SM712（TVS1/TVS2）。
- 终端：JP16 + R124 120Ω 用于 A/B 对（半双工）或 TX 对（全双工）；JP17 + R125 120Ω 用于全双工 RX 对；**两个跳线默认均 OFF**，仅链路末端按需短接。
- 全双工 RX 对加 R131/R132 560Ω 失效安全偏置（RX+ 上拉至 +3V3，RX− 下拉至 GND）；半双工使用 THVD1426 内部 fail-safe。
- 模式跳线停靠电阻 R129/R130 10k 与 560Ω 偏置均在此页；BUS1–4 / FD_A/B_PARK 回连 SERIAL_RS485 页。

### USB_ISOLATION（2026-12-31，v0.1）
- 13 个器件、50 个连接；`sch check` 0、bridge 0、非严格 `sch gate` PASS。
- U34 ISOUSB211DPR：上游侧 `+5V/GND_HOST`（VBUS1/VCC1 同接 +5V），下游侧 `+5V_ISO/GND`（VBUS2/VCC2）；`V3P3V1/V3P3V2` 内部 LDO 各 0.1µF，`V1P8V1/V1P8V2` 各 2.2µF + 0.1µF + 10nF，VBUS 各 1µF；VCC 侧各 0.1µF。
- 信号：`USB_UP_DP/DM`（J1 上游 C 口数据）→ UD+/UD−；DD+/DD− → `USB_ISO_DP/DM`（去 USB_HUB_BRIDGE 的 GL852G 上游）。
- `EQ10/11` 接 GND_HOST、`EQ20/21` 接 GND（EQ=00）；`CDPENZ1/2` 接本地 V3P3 禁用 CDP；`V1OK/V2OK` 输出标记 NC（未用）；引脚 14/15 NC 按手册接 V3P3V1/V3P3V2。
- 120µF VBUS 大电容与 ESD/TVS 由电源/连接器页及 EVT 统一补足；本页为隔离器本地去耦。

### INPUT_TELEMETRY（2026-12-31，v0.1）
- 13 个器件、41 个连接；`sch check` 0、bridge 0、非严格 `sch gate` PASS。
- U33 INA226（地址 0x41：A1=GND_HOST、A0=+3V3_HOST）跨接 R148 10mΩ 输入分流：`VIN_OR` 为 LTC4359 公共输出侧、`VIN_SYS` 为 LM5176 输入侧；U33 的 IN+=VIN_OR、IN−/VBUS=VIN_SYS。
- U35 ISO1540 隔离 I²C：主机侧 `HOST_SDA/SCL`（+3V3_HOST）与目标侧 `ISO_I2C_SDA/SCL`（+3V3，去 RP2040 I²C0）；两侧各 2.2k 上拉（R149–R152）。
- U37 AMS1117-3.3 从 `+5V` 产生 `+3V3_HOST`，供 U33、ISO1540/ISO7740 主机侧与 I²C 上拉；主机地 `GND_HOST` 与目标地 `GND` 在本页严格分开。
- U36 ISO7740（4 正向通道）单独放在 INPUT_GPIO_ISO，避免数字隔离与电源/模拟测量互相挤压。

### INPUT_GPIO_ISO（2026-12-31，v0.1）
- 3 个器件、19 个连接；`sch check` 0、bridge 0、非严格 `sch gate` PASS。
- U36 ISO7740：主机侧输入 `INPUT_C1..C4`（来自 POWER_INPUT 的 LM339 比较器输出）对应目标侧输出 `IN_C1..C4`（去 RP2040），通道顺序 INA→OUTA、INB→OUTB、INC→OUTC、IND→OUTD。
- 主机侧 +3V3_HOST/GND_HOST，目标侧 +3V3/GND；EN2 接 +3V3；NC 脚 7 标 NC。
- 选择 ISO7740（4 路同向）而非基线文字中的 ISO7741（3 正 1 反），因为 C1–C4 四路都是主机→目标方向。

### POWER_INPUT（2026-12-31，v0.1）
- 14 个器件、13 个网络、66 个连接；`sch check` 0 finding、逐引脚网表核对 0 mismatch；非严格 `sch gate` PASS（仅 `missing-titleblock` 告警）。
- J1 为 DATA+PD、J2 为 PD POWER；VBUS 分别进入 `VBUS_DATA`/`VBUS_PD`。两路各接 10µF/35V + 100nF 与 TVS40/41 SMBJ18A（18V standoff / 29.2V clamp）。
- U40/U44 CH224A 采用单电阻配置：`CFG1 → 56k 1% → GND` 请求 15V（Table 5-1）；CFG2/CFG3 悬空并标 NC，VHV/VBUS 直连 VBUS，VHV 各 1µF 去耦。**选 CH224A 而非 CH224K**：CH224K 的 VBUS 引脚绝对最大仅 13.5V，无法安全请求 15V；CH224A 的 VHV/VBUS/CC 均 32V 耐压且引脚兼容。
- J1 DP1/DP2、DN1/DN2 并为 `USB_UP_DP/DM`（去 ISOUSB211），同时接 CH224A DP/DM 做 5V 回退；CC1/CC2 接 CH224A。J2 的 DP/DN 并给 U44、CC 给 U44。
- U40/U44 的 CFG2/CFG3/PG 与连接器 SBU 标 NC。本页采用 20 单位短桩 + 原生 net label，便于在 A4 内清晰排布。

### POWER_ORING（2026-12-31，v0.1）
- 18 个器件、13 个网络、62 个连接；`sch check` 0 finding、逐引脚网表核对 0 mismatch；非严格 `sch gate` PASS（仅 `missing-titleblock`）。
- DATA 路：U41 LTC4359 + Q40 AO4406 单 N-MOS 理想二极管；`nSHDN` 接 IN（常开）；IN/SOURCE 接 `VBUS_DATA`，OUT 接 `VIN_DIODE`。
- PD 路：U45 LTC4359 + Q41（理想二极管）/Q42（负载开关）背靠背 N-MOS；Q42 漏极接 `VBUS_PD`、源极与 Q41 源极共 `PD_MID`、Q41 漏极 `VIN_DIODE`；`nSHDN` 由 `PD_SHDN` 控制。
- 栅极网络：U45 GATE 与 Q41 栅极共 `PD_GATE`；R157 10Ω 串到 Q42 栅极（`PD_Q2G`）；D40 MMSZ5242B 12V 齐纳跨接 PD_MID→PD_GATE；R158 10k + C212 10nF 到 GND_HOST 提供软启/阻尼；R159 100k 将 `PD_SHDN` 上拉到 `VBUS_PD`（INPUT_PRIORITY 开漏 AND 冷启动高阻时确保 PD 路可先上电）。
- 输出：U41/U45 OUT 与 Q40/Q41 漏极共 `VIN_DIODE`；C208 1.5µF + C209 100nF + C210/C211 22µF/35V 到 GND_HOST；F1 SC30-400（4A hold/30V PTC）串到 `VIN_OR`，再由 INPUT_TELEMETRY 的 R148 10mΩ 到 `VIN_SYS`。
- U41/U45 VSS 各经 1k（R154/R156）接地；NC 脚 3/7 标 NC。

### INPUT_PRIORITY（2026-12-31，v0.1）
- 30 个器件、16 个网络、75 个连接；`sch check` 0 finding、逐引脚网表核对 0 mismatch；非严格 `sch gate` PASS（仅 `missing-titleblock`）。
- U42 LM339DR 四路比较器（SOIC-14 单符号全 14 脚），VCC=+5V，四路输出经 10k 上拉到 +3V3_HOST；Vref = 0.708V（+3V3_HOST 经 22.1k/2.21k 分压，100nF 去耦），另设 VREF_C1 供 C1 迟滞反馈。
- 阈值（1% 电阻，约值）：C1 DATA<8.5V（100k/3.65k）；C2 PD>4.3V（100k/7.5k）；C3 DATA>4.5V（100k/7.15k）；C4 PD>8.5V（100k/3.65k）。各输入加 100nF；2.2M 输出→输入正反馈提供约 0.1V 迟滞；15V 输入时最大脚电压约 1.05V（VCC=5V 共模范围内）。阈值 EVT 可调。
- U43 SN74LVC1G09 开漏双输入 AND：A=`INPUT_C1`、B=`INPUT_C2`、Y=`PD_SHDN`，VCC=+3V3_HOST；U43 在 VCC=0 时具 Ioff/高阻，冷启动期间 R159 将 PD_SHDN 拉高，使 U45 的 PD 路先建立；开漏 AND 替代基线 74LVC1G08，避免冷启动锁死。
- 所有 U42 引脚均使用，无 NC。C219 为 U42 +5V 去耦；C220 为 U43 去耦。页面采用 20 单位短桩 + 网络标签。

### POWER_5V（2026-12-31，v0.1）
- 45 个器件、26 个网络、140 个连接；逐引脚网表核对 0 mismatch；`sch check` 仅 `missing-titleblock`（0 电气/几何 finding）；非严格 `sch gate` PASS；分区规划 `fits=true`、0 冲突；`doc reload` 后 140 根连线与网表一致。
- 拓扑：U46 LM5176PWPT 四开关同步升降压（HTSSOP-28，EPAD→GND_HOST），`VIN_SYS` 5–15V → `+5V`/8A。Q43/Q44 为输入侧半桥（QH1/QL1），Q45/Q46 为输出侧半桥（QH2/QL2），全部 CSD18540Q5B（60V/205A/2.6mΩ，VSON 5×6）；L40 4.7µH/25.4A 一体成型电感跨接 `SW1`–`SW2`；R180 8mΩ/3W 2512 采样电阻位于 Q44/Q46 源极（`ISENSE`）与 GND_HOST 之间。
- 控制/保护：Fsw 300kHz（R187 27.4k）；MODE R188 93.1k（CCM + hiccup，128 周期后打嗝）；DITH 直接接地；SLOPE 220pF；SS 0.1µF（约 16ms）；COMP 由 R189 3.32kΩ + C233 82nF 串联、C234 2.2nF 并联（按数据手册公式针对 5V/8A、约 600µF 有效输出电容计算的初值，**EVT 需实测环路调整**）；UVLO R181 100k/R182 43.2k（开启约 4.25V、迟滞约 0.3V，允许 5V-only 输入启动）；VIN 引脚经 D43 BAT54WS + R184 10Ω + C227 0.1µF；VISNS 经 R183 2kΩ 接 VIN_SYS；FB 105k/20k → 5.0V；VOSNS 接 +5V；ISNS+/ISNS− 短接至 GND_HOST 禁用平均电流环，仅使用逐周期 PWM 限流（8mΩ → boost 峰值约 15A、buck 谷值约 10A）；PGOOD 未用，标 NC。
- 驱动/去耦：VCC 由内部 LDO 产生（典型 7.35V），C228 0.1µF + C229 1µF 去耦；D41/D42 BAT54WS 从 VCC 给 BOOT1/BOOT2 自举二极管，C236/C237 0.1µF 自举电容；BIAS 接 +5V，C230 0.1µF（5V 低于 8V 切换阈值，VCC 仍取电 VIN）；CS/CSG 经 R190/R191 100Ω 到 R180 两端（Kelvin），C235 47pF 差分滤波。
- 输入/输出电容：输入 C222–C225 4×10µF/35V 1206 + C226 100µF/25V 聚合物 + C227 0.1µF；输出 C238–C241 4×100µF/10V 1210 MLCC + C242/C243 2×220µF/6.3V 聚合物 + C244/C245 2×100nF（标称约 840µF）。
- 工程边界：5V-only 输入下 LM5176 可在 VIN≈VOUT 的 buck-boost 过渡区工作，UVLO 约 4.25V 可启动；8A/40W 满载按 PD 15V/3A 设计，5V-only 按输入能力由固件降载。MOSFET 为 VSON 5×6 底部散热焊盘封装，需回流/热风与散热过孔，不适合普通烙铁直接焊；L40 约 11.9×11mm，布局/热设计需重点复核。补偿、RSENSE 与 UVLO 阈值均需 EVT 实测微调。

### USB_BRIDGE（2026-12-31，v0.1）
- 28 个器件、34 个网络（含 NC 网络）、109 个连接；逐引脚网表核对 **0 mismatch**；`sch check` 仅 `missing-titleblock`；非严格 `sch gate` **PASS**；分区规划 `fits=true`、0 冲突；`doc reload` 后 28 器件 / 109 连线 / 0 mismatch（17 个 NC 标识引脚计入 floating 统计，check 为 0 floating）。连接清单：[usb-bridge-connect.json](../.easyeda/usb-bridge-connect.json)。
- 主器件与选型：U48 **FT4232HL** LQFP-64（C3230836，Tray 装，与 v0.8 的 LQFP-64 封装/引脚一致）。注意库内 C56742（FT4232HL-Reel，uuid `ff7e6df8522a41aa871499ee9d9587ec`）符号只有 23 个引脚、缺电源与 D 通道，不能用于完整原理图；改用同封装同型号的 C3230836（64 引脚完整符号）。U50 为 **93LC56BT/SN**（C2061207，标准 SOIC-8 引脚：1 CS / 2 CLK / 3 DI / 4 DO / 5 VSS / 6 ORG / 7 NC / 8 VCC）；库内 C1350786 符号把 VCC/CS/CLK 等脚号错位，已否决。
- USB 与时钟：GL852G P1（`FT_USB_DP/DM`）直连 U48 DP(8)/DM(7)，按 FTDI 参考设计不串 27Ω、不加外部 1.5kΩ 上拉（USB 2.0 HS 90Ω 差分布线）；Y2 为 12MHz NX3225GA（8pF），C267/C268 取 12pF（按 8pF 负载电容选值；FT4232H 数据手册 27pF 是通用晶体示例，不能直接套用 8pF 晶体）；OSCI(2)/OSCO(3)；REF(6) 经 R210 12kΩ 1% 到 GND；TEST(13) 接地；RESET#(14) 经 R214 10kΩ 上拉 + C283 0.1µF 到 GND。
- 通道映射：
  - CH A（MPSSE JTAG）：ADBUS0–5 = `JTAG_TCK`(16) / `JTAG_TDI`(17) / `JTAG_TDO`(18) / `JTAG_TMS`(19) / `JTAG_nTRST`(21) / `JTAG_nSRST`(22)；ADBUS6/7(23/24) NC。预留接 `TARGET_IO` 电平转换/保护后的 J5。
  - CH B（SWO/辅助 UART VCP）：BDBUS0/1 = `CHB_TXD`(26) / `CHB_RXD`(27)；BDBUS2–7(28–30/32–34) NC。预留接 `TARGET_IO`；SWO 从目标侧经电平转换进入 `CHB_RXD`。
  - CH C（RS232 全 9 线）：CDBUS0–7 = `CHC_TXD`(38) / `CHC_RXD`(39) / `CHC_RTS`(40) / `CHC_CTS`(41) / `CHC_DTR`(43) / `CHC_DSR`(44) / `CHC_DCD`(45) / `CHC_RI`(46)，与 SERIAL_RS232 页 U30 对接。
  - CH D（RS485/RS422）：DDBUS0/1/2 = `CHD_TXD`(48) / `CHD_RXD`(52) / `CHD_RTS`(53)，与 SERIAL_RS485/JP10–JP11/U32 对接；DDBUS3–7(54/55/57–59) NC。RS485 方向由 RTS 控制；FT4232H 的 pin 59 RI#/TXDEN 仅在 EEPROM 配置为 TXDEN 时可用，本轮未使用。
- EEPROM：EECS(63)→U50 CS(1)（R213 10kΩ 上拉到 +3V3）、EECLK(62)→CLK(2)、EEDATA(61)→DI(3) 且经 R211 2.2kΩ 到 DO(4)、DO(4) 经 R212 10kΩ 上拉；U50 VCC=+3V3 + C284 0.1µF，ORG/NC(6/7) 悬空。**FT4232H 出厂默认是四路 UART**；CH A 的 MPSSE JTAG 必须通过预烧录 EEPROM（或 FT_PROG 在线烧录）配置，空白 EEPROM 会回退到默认 VID/PID 0403:6011、无序列号的四串口模式。ATE/首板必须增加 EEPROM 烧录与 CH A MPSSE 验证步骤。
- 电源/去耦：VCCIO(20/31/42/56) 与 VREGIN(50) 接 `+3V3`（C269–C272 0.1µF、C273/C278 4.7µF、C279 0.1µF）；VREGOUT(49) 输出 `+1.8V` 到 `FT_VCORE`，连接 VCORE(12/37/64)，C280 3.3µF + C281/C282 0.1µF；VPHY(4) 经 600Ω 磁珠 L41、VPLL(9) 经 L42 从 +3V3 滤波，C274/C276 4.7µF + C275/C277 0.1µF；GND(1/5/11/15/25/35/47/51) 与 AGND(10) 接 GND；PWREN#(60)/SUSPEND#(36) 未用 NC。未用输入脚按 NC 处理（共 17 个 NC 引脚，check 0 floating），EVT 可评估是否按需加弱上拉/下拉。
- 工程边界：CH A/B 的 8 个信号已由 `TARGET_IO` 页闭合（JTAG 6 条经 U58，CHB_RXD 经 U59 SWO，CHB_TXD 引至 J18）；`RP_USB_DP/DM` 已由 MCU 页经 27Ω 闭合。LQFP-64 与 0.5mm 间距符号在 20 单位短桩下标签较密（电气/网表正确，check 0 geom-net mismatch），若需更易读可在后续把左侧短桩加长到 30–35 单位再出图。

### USB_HUB_BRIDGE（2026-12-31，v0.1）
- 44 个器件、33 个网络、163 个连接；逐引脚网表核对 **0 mismatch**；`sch check` 仅 `missing-titleblock`；非严格 `sch gate` **PASS**；分区规划 `fits=true`、0 冲突；`doc reload` 后 44 器件 / 163 连线 / 0 mismatch（5 个 NC 标识引脚）。连接清单：[usb-hub-bridge-connect.json](../.easyeda/usb-hub-bridge-connect.json)。
- 主器件：U47 **GL852G-HHY60**（SSOP-28，C7501405）、U49 **24C02**（SOP-8，C2984961）、U51/U52 **TPS2553DBVR**（SOT-23-6，C55266）、U53/U54 **USBLC6-2SC6**（SOT-23-6，C2687116）、J3/J4 **TYPE-C-16PIN**（C9900062935）、Y1 12MHz NX3225GA（8pF，C481407）+ C254/C255 12pF。
- 端口分配：上游 DP0(26)/DM0(25) ← `USB_ISO_DP/DM`（U34 ISOUSB211）；P1 = FT4232H：DP1(28)/DM1(27) → `FT_USB_DP/DM`；P2 = RP2040：DP2(3)/DM2(2) → `RP_USB_DP/DM`（已接 MCU 页 U55 经 27Ω）；P3 = J3：DP3(9)/DM3(8) → `J3_DP/DM`；P4 = J4：DP4(12)/DM4(11) → `J4_DP/DM`。
- Hub 配置/电源：RREF(4) 经 R192 680Ω 1% 到 GND；V5(23)=`+5V_ISO`（C247 10µF + C248 0.1µF）；V33(24) 为内部 5V→3.3V LDO 输出 `GL_V33`（C249 4.7µF + 4×0.1µF），供 AVDD(1/5/10)、DVDD(16)、24C02 VCC、SDA/SCL 上拉（R196/R197 2.2kΩ）及 PSELF/PGANG/OVCUR2# 上拉；RESET#(13) 经 R195 10kΩ 到 +5V_ISO 并 C246 1µF 到 GND；Y1 X1/X2(6/7)；PSELF(17) 经 R193 10kΩ 拉高（self-powered）；PGANG(18) 经 R194 100kΩ 拉高（**仅 gang 模式**，SSOP-28 不支持 individual 模式）；OVCUR2#(19) 经 R198 10kΩ 拉高（使能 P2）。
- EEPROM 与引脚复用：U49 24C02 的 SDA/SCL 接 GL852G 的 pin22（PWREN1#/SDA）与 pin14（TEST/SCL），A0–A2/WP 接地，VCC=`GL_V33` + C256 0.1µF。**使用 EEPROM 后 PWREN1# 输出不可用**（与 SDA 共用），PWREN2#(20) 未用 NC；因此两路 DFP VBUS 的使能由 RP2040 `DFP_PWR_EN` 控制（R204 100kΩ 上拉到 +5V_ISO，上电默认使能；RP2040 可拉低关断）。**24C02 必须在 PCBA/ATE 阶段预烧录**：将 P1（FT4232H）与 P2（RP2040）配置为非可移除，P3/P4 为可移除，并按需设置 VID/PID/端口使能；空白 EEPROM 的行为需在首板验证，不能假定等价于引脚 strap 默认值。
- 故障/保护：U51/U52 的 `/FAULT` 为开漏低有效，两路线与到 `DFP_FAULT_N`（R199 10kΩ 上拉到 +3V3）并接 GL852G `OVCUR1#`(21)，同时作为 MCU 的故障输入；`DFP_FAULT_N` 置低时 RP2040 可拉低 `DFP_PWR_EN` 锁存关断。ILIM 各经 49.9kΩ 1% 到 GND（R200/R202），TPS2553 典型限流 **520mA**（475–565mA @ −40~125°C），满足 USB-C DFP 5V/500mA。每路输入 C257/C261 0.1µF + 共用于 C258 10µF/35V；输出 C259/C262 100µF/10V + C260/C263 0.1µF + R201/R203 1kΩ 泄放。
- DFP 接口：J3/J4 CC1/CC2 各经 56kΩ Rp 到 `+3V3`（R206–R209，仅默认 USB 电流广播）；D+/D− 来自 P3/P4，同时经 U53/U54 USBLC6-2SC6 做 D+/D−/VBUS ESD 保护；VBUS 接 U51/U52 OUT 和四组 VBUS 引脚（2/7/10/15）；GND(1/8/9/16) 与 EH(17) 接 GND；SBU1/2(6/14) NC。
- 跨页闭合验证：工程网表确认 `USB_ISO_DP/DM` 度为 2（U34.21/22 + U47.26/25）、`FT_USB_DP/DM` 度为 2（U47.28/27 + U48.8/7）、`CHC_*` 8 条与 `CHD_TXD/RXD/RTS` 均与 U48 接通；`+5V_ISO` 共 14 脚（U34.24/28、C186/C191、U47.23、U51/U52.1、R195、R204、C247/C248、C257/C258、C261 等）；`+3V3` 已接 4 颗 CC Rp、R199 及原有串口/电平转换负载。
- 工程边界：`+5V_ISO` 与 `+3V3` 均由后续 `TARGET_POWER` 页产生/隔离，本页尚未闭环电源来源；`+3V3` 未建立前 DFP 的 CC Rp 与 FAULT 上拉不成立。TPS2553 的 100µF 输出在热插拔时有浪涌，需 EVT 检查 5V_ISO 跌落与故障重试；`DFP_PWR_EN` 默认上拉使能，RP2040 固件复位期间应避免误拉低，故障锁存策略需与固件联调。SSOP-28 仅 gang 模式，四口共享 OVCUR1#；PWREN1# 不可用，ports 的独立电源控制无法由 GL852G 完成。

### MCU（2026-12-31，v0.1）
- 34 个器件、67 个网络（含 NC 网络）、156 个连接；逐引脚网表核对 0 mismatch（TARGET_CTRL 落图前的 64 网络/153 连接版本经 `doc reload` 验证；随后将 U57 GPB7/GPA6/GPA7 接出至 `CTRL_PWR_EN/CTRL_BOOT0/CTRL_BOOT1`，连接数增至 156、NC 减至 2，保存成功且 `sch check` 通过，最终 reload 与工程网表复核因 EasyEDA 会话锁定待补）。`sch check` 仅 `missing-titleblock`；非严格 `sch gate` **PASS**（TARGET_CTRL 前的版本复跑）；分区规划 `fits=true`、0 冲突。连接清单：[mcu-connect.json](../.easyeda/mcu-connect.json)；选型与引脚依据：[MCU_PLAN.md](MCU_PLAN.md)。
- 主器件：U55 **RP2040** QFN-56（C2961140）、U56 **W25Q16JVSSIQ**（SOIC-8 208mil，C131025）、U57 **MCP23017-E/SO**（SOIC-28，C47023）、Y3 **ABM8-272-T3** 12MHz（CL=10pF，C20625731）、SW6 BOOTSEL / SW7 RUN（C9900014294）、J17 自用 3-pin SWD 排针（C9900010031）。**偏离 v0.8 说明**：库内没有 Solder Party RP2040 Stamp，改用裸 RP2040 + W25Q16JV + 晶振 + BOOTSEL/SWD/去耦；功能架构不变，增加 QFN-56 贴装与外围。
- 电源/去耦：`+3V3` 接 IOVDD(1/10/22/33/42/49)、USB_VDD(48)、ADC_AVDD(43)、VREG_IN(44)、U56 VCC(8)、U57 VDD(9) 与 C287/C289–C294/C297–C299/C300/C302；VREG_OUT(45) 输出 `RP_1V1` 到 DVDD(23/50)，C295/C296 各 0.1µF、C301 1µF；VREG_IN 有独立 C300 1µF；C302 为 10µF 本地 bulk；GND=EPAD(pin57)；TESTEN(19) 接地。总计 13×0.1µF、2×1µF、2×15pF、1×10µF。U55 顶部电源脚按网络分组：+3V3 组(1/10/22/33/42/43/44/48/49) 用一条水平母线、RP_1V1 组(23/45/50) 用另一条母线，各只放一个网络标签，避免 10 单位引脚间距下 12 个标签重叠。
- 时钟：Y3 跨接 RP2040 XIN(20)/XOUT(21) 回路；XIN 侧 C285 15pF，晶体 pin3 侧 C286 15pF + R220 1kΩ 串到 XOUT；Y3 pin2/4 接地。按 ABM8-272-T3 的 10pF 负载电容与 RP2040 硬件指南选取，EVT 需实际测频偏。
- QSPI/BOOTSEL：U55 QSPI_SS(56)/SCLK(52)/SD0(53)/SD1(55)/SD2(54)/SD3(51) 分别接 U56 /CS(1)/CLK(6)/DI(5)/DO(2)/IO2(3)/IO3(7)；U56 VCC(8)=+3V3+C287、GND(4)=GND；R217 10kΩ 上拉 /CS；BOOTSEL 由 R218 1kΩ 从 /CS 节点串到 SW6 再到 GND（复位期间按住 SW6 采样）；/WP、/HOLD 不接 3.3V、不复用为普通 GPIO。
- USB：U55 USB_DP(47)/USB_DM(46) 各经 R215/R216 27Ω 到 `RP_USB_DP/DM`，接 GL852G P2（U47.3/2）；不加外部 1.5kΩ 上拉或 5.1kΩ（RP2040 内部已集成 USB 上拉；本板 USB-C 受电在 POWER_INPUT）。USB 差分 90Ω，串阻靠近 U55。
- 自用调试/复位：U55 SWDIO(25)→`RP_DBG_SWDIO`→J17.1，SWCLK(24)→`RP_DBG_SWCLK`→J17.2，J17.3=GND；RUN(26) 经 R219 10kΩ 上拉到 +3V3、C288 0.1µF 到 GND，SW7 到 GND；注意 J17 是 RP2040 自身的烧录口，不是目标 SWD（目标 SWD 走 GPIO2/3）。
- MCP23017 U57（`0x20`）：A0/A1/A2(15/16/17) 接地；RESET#(18) 经 R221 10kΩ 到 +3V3；SCL(12)/SDA(13) 接现有 `ISO_I2C_SCL/SDA`（INPUT_TELEMETRY 的 2.2kΩ 上拉已足够，不重复加）；VDD(9)=+3V3+C299，VSS(10)=GND。GPA0–4 = `KEY_PWR/RST/MENU/BOOT/AUTO`；GPA5=`IN_C1`；GPA6=`CTRL_BOOT0`；GPA7=`CTRL_BOOT1`；GPB0–3=`CTRL_GPIO0–3`（J12 控制）；GPB4–6=`IN_C2–4`；GPB7=`CTRL_PWR_EN`；INTA(20)→`MCP_INT_A`→U55.39(GPIO27)，INTB(19)→`MCP_INT_B`→U55.40(GPIO28)，各经 R222/R223 10kΩ 上拉；仅 NC11/NC14 未用（GPA7/GPB7 为输出专用脚，正好用于 BOOT/PWR_EN 输出）。
- RP2040 GPIO 分配（与 `firmware/src/udb_pins.h` 一致）：GPIO0/1=`RP_UART0_TX/RX`、GPIO2/3=`RP_SWCLK/RP_SWDIO`、GPIO4/5=`ISO_I2C_SDA/SCL`、GPIO6=`SWDIO_OE_FWD`、GPIO7=`RP_nRESET`、GPIO8/9=`RP_UART1_TX/RX`、GPIO10–15=`LCD_SCK/MOSI/BL/CS/DC/RST`、GPIO16=`BUZZER_CTRL`、GPIO17/18/19=`TARGET_EN/EXT_EN/EXT_RANGE_LOW`、GPIO20/21/22=`VTREF_SENSE/SOURCE_INT/SOURCE_EXT`、GPIO23–26=`EXP_GPIO0–3`、GPIO27/28=`MCP_INT_A/B`、GPIO29=`SWDIO_OE_REV`。SWO 按 v0.8 基线只进 FT4232H CH B RXD（经 TARGET_IO 电平转换），RP2040 不接 SWO；原 GPIO6 的 `RP_SWO` 已移除，30/30 GPIO 全部分配。
- 跨页闭合：UI 的 6×LCD + BUZZER_CTRL、5×KEY、4×IN_C 及 `RP_USB_DP/DM` 均已接通；工程网表确认 KEY_PWR/RST/MENU/BOOT/AUTO 分别接 SW1/SW2/SW5/SW3/SW4 与 U57 GPA0–4，IN_C1–4 接 U57 GPA5/GPB4–6，ISO I²C 共 4 脚（U35、R151/R152、U55、U57）。`TARGET_IO` 页闭合了 RP_SWCLK/RP_SWDIO/RP_nRESET 及 SWDIO_OE_FWD/REV，`TARGET_UART` 页闭合了 RP_UART0/1，`TARGET_CTRL` 页闭合 CTRL_GPIO0–3、EXP_GPIO0–3 和 CTRL_BOOT0/BOOT1/PWR_EN；当前工程 DRC 7 条，预期剩余 6 条（TARGET_EN/EXT_EN/EXT_RANGE_LOW 3、VTREF/SOURCE 3）＋1 条待定位（详见下）。
- 固件对齐：`firmware/src/udb_pins.h` 已按本页更新（含 `SOURCE_INT` 21、`SOURCE_EXT` 22、`VTREF_SENSE` 20、`TARGET_EN` 17、`EXT_EN` 18、`EXT_RANGE_LOW` 19、`GPIO_EXP_BASE` 23、`SWDIO_OE_FWD` 6、`SWDIO_OE_REV` 29，以及 UART/SWD/I2C/UI/MCP_INT 宏）；`firmware/README.md` 更新了引脚表和 MCP23017 U57 0x20 / `ctrl_port=B` 说明。`make -C firmware test` 148 项通过，Pico SDK 固件重建成功；**仍未上板验证**。
- 工程边界/风险：U55 必须确认到货为 B2 步进（RP2040-E5 在本板 Hub 下游拓扑会触发；B0/B1 需 Pico SDK workaround 并把 LCD_RST 改到 GPIO29）；QFN-56 底部 EPAD 需回流/散热过孔；裸 RP2040 替代 Stamp 增加装配难度。30/30 GPIO 已用满，v0.8 的完整 UART 握手、扩展口 SPI、J12 BOOT/GOOD、TRIG 等约需额外 ~25 GPIO，首板建议冻结本页范围。固件目前只实现了 GPIO/USB CDC 路径，I²C 后端、UI、目标 SWD/UART、CMSIS-DAP 与电源级尚未接线。

### TARGET_IO（2026-12-31，v0.1：JTAG/SWD/AUX 子集）
- 39 个器件、37 个网络、138 个连接；逐引脚网表核对 **0 mismatch**；`sch check` 仅 `missing-titleblock`；非严格 `sch gate` **PASS**；分区规划 `fits=true`、0 冲突；保存 `saved:true`，`doc reload` 后 39 器件 / 138 连接 / 0 mismatch（12 个 NC 标识引脚计入 floating 统计，check 为 0 floating）。连接清单：[target-io-connect.json](../.easyeda/target-io-connect.json)。
- 器件：J5 2×10 2.54mm IDC（C9900016201）、J6 2×5 1.27mm（C9900014843）、J7 2×2 2.54mm 排针（C5785090）、J18 1×3 辅助 UART 头（C9900010031）；U58/U59 **TXU0304PW**（TSSOP-14，C9900016922）、U60/U61 **TXU0101DBVR**（SOT-23-6，C9900096366）、U62/U63 **TPD4E1U06DBVR**（SOT-23-6 4 通道 ESD，C124691）、Q50–Q52 **BSS138**（SOT-23，C193019）；R224–R233 33Ω、R234–R236 10kΩ 上拉、R239–R243 10kΩ 下拉；C303–C310 0.1µF。R237/R238 的 100kΩ TMS/SWDIO 上拉在布局收敛时去掉。
- 1.2–5.5V 参考域：`VTREF_J` 仅来自 J5.1，供 U58 VCCB、R234/R235 上拉与 C304；`VTREF_S` 来自 J6.1/J7.1，供 U59 VCCB、U60.6、U61.1、R236 上拉与 C306/C308/C309。两路 VTREF 不互连，也不接 +3V3；TXU 的 VCCA=+3V3，VCCB=VTREF（1.1–5.5V），OE 接 +3V3；目标未上电时输出高阻/由 Ioff 保护。
- JTAG（U48 CH A → U58 → J5）：JTAG_TCK/TMS/TDI 进 U58 A1/A2/A3（pin2/3/4），B1Y/B2Y/B3Y（pin13/12/11）输出目标侧 TCK/TMS/TDI，再经 R224/R225/R226 33Ω 到 J5.9/J5.7/J5.5；J5.13 的 TDO 经 R227 33Ω 回 U58 B4（pin10），由 A4Y（pin5）输出 `JTAG_TDO` 到 U48.18。U62 的 4 通道接 J5_TCK/J5_TMS/J5_TDI/J5_TDO 做 ESD（pin2/5 接地）。
- JTAG 复位：`JTAG_nTRST`/`JTAG_nSRST` 由 U48.21/22 驱动 Q50/Q51 栅极（R241/R242 10kΩ 下拉保证 FT4232H 未配置时关断）；Q50/Q51 漏极经 R228/R229 33Ω 到 J5.3/J5.15，R234/R235 10kΩ 上拉到 VTREF_J；开漏结构允许目标侧拉低。J5.19（5V-Supply）不输出、pin2/11/17 NC；J5 偶数脚接地。
- SWD（RP2040 → U59/U60/U61 → J6/J7）：`RP_SWCLK`(GPIO2)→U59 A1，B1Y 经 R230 33Ω 到 J6.4/J7.3；`RP_SWDIO`(GPIO3) 经 U60（3.3V→VTREF_S）→`SWDIO_TGT`→R231 33Ω→J6.2/J7.2，同时 U61（VTREF_S→3.3V）把 `SWDIO_TGT` 回送 `RP_SWDIO`。U60 的 OE=`SWDIO_OE_FWD`(GPIO6)，U61 的 OE=`SWDIO_OE_REV`(GPIO29)，各经 R239/R240 10kΩ 下拉，复位时两路输出高阻；固件必须互斥切换方向。J6.1/J7.1=`VTREF_S`，J6.3/5/9 与 J7.4 接地。
- SWD SWO/复位：J6.6 的 `J6_SWO` 经 R232 33Ω→`SWO_TGT`→U59 B4，由 A4Y 输出 3.3V 的 `CHB_RXD` 到 U48.27；`RP_nRESET`(GPIO7) 驱动 Q52 栅极（R243 10kΩ 下拉），漏极经 R233 33Ω 到 J6.10，R236 10kΩ 上拉到 VTREF_S；J6.7（KEY）/J6.8 NC。U63 保护 J6_SWDIO/J6_SWCLK/J6_SWO/J6_nRESET。
- AUX UART 头 J18：pin1=`CHB_TXD`（U48.26，3.3V）、pin2=GND、pin3=+3V3；用于把 FT4232H CH B 的 TXD 引出，CH B 的 RXD 已用于 SWO，因此 J18 不是完整双工 UART 口，仅作辅助调试/监测。U59 未用通道 A2/A3 接地（pin3/4），B2Y/B3Y（pin12/11）NC；U58/U59 的 pin6/9 NC。
- 跨页验证：工程网表确认 `JTAG_*` 6 条均与 U48 接通、J5_TCK/TMS/TDI/TDO 与 U62/R224–R227 接通；`CHB_TXD` 接 J18.1、`CHB_RXD` 接 U59.5；`RP_SWCLK`(U55.4/U59.2)、`RP_SWDIO`(U55.5/U60.3/U61.4)、`RP_nRESET`(U55.9/Q52.1/R243.1)、`SWDIO_OE_FWD/REV` 均已闭合；`VTREF_J` 5 脚、`VTREF_S` 9 脚。工程 DRC 由 31 降至 **18 条**（后续 TARGET_UART 再降至 14，详见下）。
- 工程边界：本页只完成 JTAG/SWD/AUX。**TTL UART0/1** 已在 `TARGET_UART` 页完成 2 线 TX/RX；**目标控制/扩展** 已在 `TARGET_CTRL` 页完成 J12（部分）与 J14 GPIO0–3 输出（J12 PWR_GOOD、J14 SPI/I²C、J15 TRIG、双向 GPIO 未实现）。当前 7 条 DRC 告警预期为 TARGET_EN/EXT_EN/EXT_RANGE_LOW 3 条、VTREF/SOURCE 3 条，另 1 条待 EasyEDA 会话恢复后定位；剩余仍等待 TARGET_POWER 页。固件尚未实现目标 SWD 时序（含 SWDIO 方向切换/死区）、CMSIS-DAP、UART 与 UI/电源后端；`udb_pins.h` 已包含 `SWDIO_OE_FWD/REV` 宏。
- 风险/待验证：1.2V 下 JTAG/SWD 速率需降额（目标 1–5MHz SWD、SWO 1–2Mbaud 为 EVT 目标）；SWDIO 双向切换的 turnaround/死区、OE 极性与上电默认态需首板用示波器验证；nTRST/nSRST 未单独加 ESD 阵列（仅 33Ω + 10k 上拉，v0.5 JTAG 表也未要求这两线 ESD）；J5/J6/J7 不可同时接不同目标，VTREF_J/S 独立；J6/J7 共用 SWD 网络，J7 无 nRESET/SWO。

### TARGET_UART（2026-12-31，v0.1：2×TTL UART TX/RX）
- 14 个器件、16 个网络、52 个连接；逐引脚网表核对 **0 mismatch**；`sch check` 仅 `missing-titleblock`；非严格 `sch gate` **PASS**；分区规划 `fits=true`、0 冲突；保存 `saved:true`，`doc reload` 后 14 器件 / 52 连接 / 0 mismatch（20 个 NC 标识引脚计入 floating 统计，check 为 0 floating）。连接清单：[target-uart-connect.json](../.easyeda/target-uart-connect.json)。
- 器件：J8/J9 **2×4 2.54mm 排针**（C9900194279）；U64/U65 **TXU0304PW**（3 前向 + 1 反向，VCCA=+3V3，VCCB=`VIO_UART0/1`）；U66/U67 **TPD4E1U06DBVR**（TX/RX ESD）；R244–R247 33Ω；C311–C314 0.1µF（VIO 与 +3V3 去耦）。
- 信号路径（以 UART0/J8 为例，UART1/J9 同构）：`RP_UART0_TX`(U55.2)→U64 A1(pin2)，B1Y(pin13)→`UART0_TX_TGT`→R244 33Ω→`J8_TX`→J8.2；J8.3 的 `J8_RX`→R245 33Ω→`UART0_RX_TGT`→U64 B4(pin10)，A4Y(pin5)→`RP_UART0_RX`(U55.3)。U64 A2/A3(pin3/4) 接地，B2Y/B3Y(pin12/11)、NC pin6/9 标 NC；OE(pin8) 接 +3V3。J8 引脚：1=GND、2=TX、3=RX、8=`VIO_UART0`；4–7（RTS/CTS/DTR/DSR）NC。U66 保护 J8_TX/J8_RX。U65/U67/R246/R247/C313/C314 对应 UART1/J9；R244/R245 在 J8 侧，R246/R247 在 J9 侧。
- VIO/电平：`VIO_UART0`=J8.8、U64.14、C311；`VIO_UART1`=J9.8、U65.14、C313。**VCCB 完全由目标连接器的 VIO_EXT 提供（1.2–5.5V）**，默认/当前仅实现 EXT 档；目标未上电或未提供 VIO_EXT 时 TXU 输出高阻、UART 不工作。TXU 输出经 33Ω 串阻，外设电平仍以 VIO_EXT 为准。
- 工程边界/偏离：本页只实现 **2 线 TX/RX**；v0.8 的 RTS/CTS/DTR/DSR 握手、板载 VIO 6 选 1（1.2/1.8/2.5/3.3/5V/EXT）及 1.2V/2.5V VIO LDO 未实现，J8/J9 pin4–7 保留为 NC。此偏离与 MCU 30/30 GPIO 预算冻结一致（RP2040 只有 UART TX/RX）。需完整握手/板载 VIO 时需 TARGET_POWER/额外 GPIO 与 VIO 选择页。固件尚未实现真实 UART 后端；引脚映射已包含 UART0/1，但 `hal_pico.c` 目前只驱动 GPIO/USB-CDC。
- 跨页验证：工程网表确认 `RP_UART0_TX/RX` 接 U55.2/U55.3+U64、`RP_UART1_TX/RX` 接 U55.11/U55.12+U65；`J8_TX`/`J8_RX`/`J9_TX`/`J9_RX` 各 3 脚（连接器、ESD、串阻），`VIO_UART0/1` 各 3 脚。工程 DRC 由 18 降至 **14 条**（`RP_UART0/1_TX/RX` 4 条已闭合）。
- 风险：目标 VIO_EXT 必须与目标 I/O 电平一致且先于信号上电；1.2V 下 UART 速率需降额（EVT 目标 ≤1Mbaud）；J8/J9 与目标共地由 GND pin1 保证；ESD 只装在 TX/RX 两线上；无握手信号，自动下载（DTR/RTS）不适用于本版 TTL UART。

### TARGET_CTRL（2026-12-31，v0.1：J12/J14 部分）
- 28 个器件、40 个网络、118 个连接；页面逐引脚网表核对 **0 mismatch**；`sch check` 0 电气/几何 finding（仅 `missing-titleblock`）；非严格 `sch gate` **PASS**；分区规划 `fits=true`、0 冲突；保存 `saved:true`；页面 `doc reload` 后 28 器件 / 118 连接 / 0 mismatch（15 个 NC 标识引脚计入 floating 统计，check 为 0 floating）。连接清单：[target-ctrl-connect.json](../.easyeda/target-ctrl-connect.json)。
- 器件：J12 **2×6 2.54mm 排针**（C9900165112）、J14 **2×10 2.54mm IDC**（C9900016201）；U68 **TXU0304PW**、U69/U70 **TXU0104PWR**（C2938871）、Q53 **BSS138**、U71–U73 **TPD4E1U06DBVR**；R248–R259 33Ω 串阻、R260 10kΩ 上拉；C315–C320 0.1µF（VCCA/VCCB 去耦）。
- J12 引脚：1=GND、2=`VTREF_CTRL`、3=`J12_nRESET`、4=`J12_BOOT0`、5=`J12_BOOT1`、6=`J12_PWR_EN`、7=NC（PWR_GOOD 未实现）、8–11=`J12_GPIO0–3`、12=GND。
- J12 复位/控制：`RP_nRESET` 同时驱动 Q52（SWD）和 Q53（J12）栅极；Q53 漏极经 R248 33Ω 到 J12.3，R260 10kΩ 上拉到 `VTREF_CTRL`；U71 保护 J12_nRESET/BOOT0/BOOT1/PWR_EN。`CTRL_BOOT0/CTRL_BOOT1/CTRL_PWR_EN` 来自 MCU 页 MCP23017 U57 的 GPA6/GPA7/GPB7，进 U68 A1/A2/A3；U68 B1Y/B2Y/B3Y 输出 `CTRL_BOOT0_TGT/CTRL_BOOT1_TGT/CTRL_PWR_EN_TGT`，经 R249/R250/R251 33Ω 到 J12.4/5/6。U68 VCCA=+3V3、VCCB=`VTREF_CTRL`、OE=+3V3；A4Y 未用、B4 接地、NC 5/6/9。
- J12 目标控制 GPIO：U57 GPB0–3（`CTRL_GPIO0–3`）进 U69 A1–A4，B1Y–B4Y 经 R252–R255 33Ω 到 J12.8–11；U72 ESD；U69 VCCA=+3V3、VCCB=`VTREF_CTRL`、OE=+3V3。**本版为单向输出**（3.3V/MCP→目标），不支持目标→RP2040 读取。
- J14 扩展：只落 GPIO0–3 输出。U55 GPIO23–26（`EXP_GPIO0–3`）进 U70 A1–A4，B1Y–B4Y 经 R256–R259 33Ω 到 J14.15–18；U73 ESD；U70 VCCA=+3V3、VCCB=`VIO_EXP`（J14.19 输入参考）、OE=+3V3。J14 的 GND=2/4/6/8/10/12/14/20；SPI（pin1/3/5/7/9）与 I²C（pin11/13）NC；pin19=VIO_EXP。
- 参考/去耦：J12 的 `VTREF_CTRL` 只来自 J12.2，供 U68.14/U69.14、R260、C316/C318；J14 的 `VIO_EXP` 只来自 J14.19，供 U70.14/C320；两者不互连、不接 +3V3。C315/C317/C319 为 +3V3 去耦。1.2–5.5V 目标由 TXU 支持；目标未上电时输出高阻。
- 跨页/DRC：TARGET_CTRL 使 MCU 页 U57 GPB7/GPA6/GPA7 从 NC 变为 `CTRL_PWR_EN/CTRL_BOOT0/CTRL_BOOT1`（MCU 连接数 153→156、网络 64→67、NC 5→2；保存成功、`sch check` 通过，最终 reload/网表复核待 EasyEDA 会话恢复）。工程 DRC 由 14 降至 **7 条**：本页闭合 `CTRL_GPIO0–3` 4 条与 `EXP_GPIO0–3` 4 条；预期剩余 6 条为 `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3 与 `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3，另 1 条待连接器恢复后定位（可能为 U57 高密度标签区归属或新增预留网）。
- 范围偏离：**J12 PWR_GOOD 未实现（pin7 NC）；J14 SPI/I²C 未实现（pin1/3/5/7/9/11/13 NC）；J15 TRIG 未落图；J12/J14 GPIO 仅输出、不支持输入；J12 BOOT0/BOOT1/PWR_EN 经 MCP23017 I²C 输出而非 RP2040 直驱（自动下载时序需 EVT 实测）；J12/VIO 无板载 1.2/1.8/2.5/3.3/5V 选择，全部由目标参考供电**。这些是与 30/30 GPIO 冻结和单颗 MCP23017 方案对应的部分实现，完整 J14/J12 需增加 GPIO 或第二颗 MCP/前端重排。
- 固件实现与偏差：`boot.set` 已通过 U57 GPA6/GPA7→U68 驱动 `J12_BOOT0/BOOT1`（读改写锁存）；`reset.pulse` 已通过 GPIO7 驱动 Q52/Q53 共用开漏 nRESET。**本页没有 VTREF_CTRL 检测**，协议要求的 VTREF 缺失 `E_STATE` 门控无法实现（U68/Q52/Q53 掉电隔离，仍可安全驱动）；BOOT0/BOOT1 上电默认低电平而非高阻（U68 OE 接 +3V3）；**J12 与 SWD 的 nRESET 共用 `RP_nRESET`，脉冲会同时复位两路**；J12 PWR_EN 仅上电拉低，尚无协议命令；PWR_GOOD 未连接、GPIO 仅输出。无板级验证。
- 验证边界：本页保存后 EasyEDA 窗口连接器因 macOS 会话锁定离线，工程级最终网表、19 页 sheet 健康检查、`TARGET_CTRL` 二次 reload 与第 7 条 DRC 定位未完成；下一轮恢复后第一项补验。固件随后已在 `hal_pico.c` 接入 MCP23017 U57 的 I2C0 后端与 ctrl GPIO0–3 读写，并按 INPUT_TELEMETRY 页接入 U33 INA226（0x41、10mΩ）的 `PD` 测量；target（U11 INA226 0x40）与外供（U12/U13 INA228 0x44/0x45）测量也已按临时基线接入，待 TARGET_POWER/EXT_POWER 落图后对齐；`boot.set`/`reset.pulse`、UI 蜂鸣器 `buzzer.beep`、部分 `selftest`（含按键/IN_C 读取）、target/ext 软件过流锁存与 `fault.clear`（无物理 eFuse/PTC）以及 UI 文本模型/5×7 字体/ST7789 SPI 传输、Dashboard/Power/Measure/Keys/About/Settings 六页、五键本地动作、GPIO12 PWM 背光与二次确认/结果提示已实现（188 测试通过、Pico SDK 构建成功；见 firmware README）；更多 UI 页面尚未实现；PWR_EN 控制命令、PWR_GOOD 读取与 GPIO 输入路径仍未实现，且无上板验证。

### 串口页自检记录
- 三页均通过 `sch check`（0 finding）、`sch bridge-check`（0 bridge）与 `sch gate`（非严格 PASS），`sch clusters` 为 0 重叠/0 出图纸/0 过近。
- 工程级 `sch drc` 在 TARGET_CTRL 保存后为 **7 条 WARN，全部预期为 `SHOWDANDLING` 跨页单端网络**：TARGET_CTRL 闭合 `CTRL_GPIO0–3` 4 条、`EXP_GPIO0–3` 4 条，并通过 MCP23017 备用脚承接 `CTRL_BOOT0/BOOT1/CTRL_PWR_EN` 3 条（新增于 MCU、在 TARGET_CTRL 闭合）。预期剩余 6 条为 `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3 条与 `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3 条；第 7 条疑为 U57 高密度标签区的网归属或新增预留网，因 EasyEDA 会话锁定无法导出最终工程网表定位，下一轮恢复后复核。变化过程：MCU 页闭合 UI 12、IN_C 4、`RP_USB_DP/DM` 2（共 18）后 26→30；TARGET_IO 页把 GPIO6/29 改为 SWDIO_OE_FWD/REV（净 +1）后 31；TARGET_IO 闭合 13 条后 18；TARGET_UART 闭合 RP_UART0/1 4 条后 14；TARGET_CTRL 后 **7**。当前 `sch gate --strict` 仍会因这些告警和空白图签失败，不能宣称严格 gate 已通过。POWER_5V 的跨页供电已在工程网表中复核：`+5V` 共 24 脚（含 U46、Q45、R185、C230、C238–C245 及 U34/U37/U42 等），`VIN_SYS` 共 15 脚（含 Q43–Q46、D43、R181/R183、C222–C226 及 R148/U33 等）。
- 串口页连接清单：[serial-rs232-connect.json](../.easyeda/serial-rs232-connect.json)、[serial-rs485-connect.json](../.easyeda/serial-rs485-connect.json)、[serial-bus-connect.json](../.easyeda/serial-bus-connect.json)。
- 新页连接清单：[usb-isolation-connect.json](../.easyeda/usb-isolation-connect.json)、[input-telemetry-connect.json](../.easyeda/input-telemetry-connect.json)、[input-gpio-iso-connect.json](../.easyeda/input-gpio-iso-connect.json)、[power-input-connect.json](../.easyeda/power-input-connect.json)、[power-oring-connect.json](../.easyeda/power-oring-connect.json)、[input-priority-connect.json](../.easyeda/input-priority-connect.json)、[power-5v-connect.json](../.easyeda/power-5v-connect.json)。
- **保存、图签与 sheet 元数据修复（2026-12-31）**：
  - 起初 `sch save` 返回 `saved:false`，并伴随 `SQLITE_CANTOPEN`（`branches//thumbs`）；本地 `.eprj3` 未注册进 `~/Documents/LCEDA-Pro/database/web.db` 的 projects/branches 表。但真正的保存阻塞来自另一处：CLI `sch titleblock --data` 写图签损坏了 8 页的 `Drawing-Symbol_A4` sheet 引用（component/symbol 只剩 `{"uuid":"Drawing-Symbol_A4"}`，缺 libraryUuid/device 引用），界面日志持续报 `$10I1/$13I1/$14I1` “器件/符号 属性有误”“保存失败”，09:48 之后的修改只留在内存。
  - 已逐页用 `sch prim-delete --allow-sheet` 删除损坏 sheet，并在 (0,0) 重放 `Drawing-Symbol_A4`（lib `0819f05c4eef4c71ace90d822a990e87` / device `bc676184ec9748d7b372ad543982403a`）修复 8 页。在会话掉线前 **18 页** sheet 引用均健康（逐页回读 comp/sym 均含 libraryUuid/name）；保存恢复：`POWER_INPUT` 重建、`POWER_5V`/`USB_BRIDGE`/`USB_HUB_BRIDGE`/`MCU` 新建，及 `TARGET_IO`、`TARGET_UART` 落图后 `sch save` 均返回 `saved:true`，`doc reload` 后网表与连线一致。随后新建 `TARGET_CTRL` 页（页面 gate PASS、保存 `saved:true`、`doc reload` 0 mismatch），但 EasyEDA 连接器因 macOS 会话锁定而离线，未能复核 19 页最终 sheet 健康与工程网表——列为下一轮首项。
  - `branches//thumbs` 的 `SQLITE_CANTOPEN` 仍可能出现，但不再阻塞本地 `.esch2` 写入（文件时间/内容已核对）。
  - **图签字段**：18 页 `Name/Drawed/Description` 现为空（19 页中仅 SERIAL_RS485 保留旧值）；`sch check` 报 `missing-titleblock`（非阻塞），`sch gate` 非严格 PASS（`check` 1 warn、`bridge-check` 各页 52–163 orphan-stub、`drc` 7 warn），严格 gate 待图签补全与剩余页完成。工具文档明确 `sch titleblock --data` 当前会破坏 sheet 引用，**不要再次使用**；若需图签，应在平台修复后或通过 GUI 填写，并验证 sheet 完整性与重载。
  - 新页使用 20 单位短桩 + 原生 net label（MCU 页 U55 底部引脚用 10 单位短桩压缩高度、顶部电源引脚用水平母线归并）；`bridge-check` 未把 net label 识别为终止符，因此把每个标签短桩计为 `orphan-stub`（POWER_INPUT 66、POWER_ORING 62、INPUT_PRIORITY 75、POWER_5V 140、USB_BRIDGE 109、USB_HUB_BRIDGE 163、MCU 141、TARGET_IO 138、TARGET_UART 52、TARGET_CTRL 116 条；已知工具告警，不阻塞）；`sch check` 电气 finding 为 0。

## PCB 机械基础

- Board outline：`0,0 → 7086.6,4724.4 mil`（180×120mm），矩形，圆角待结构冻结。
- Stackup：6 层（Top / Inner1–4 / Bottom）；**已设 Inner1/2/4=PLANE、Inner3=SIGNAL**（`pcb layers` 复核）。尚未铺铜/分割主机-目标地/电源或导入网络；规则见 [STACKUP.md](STACKUP.md)（部分应用）。
- 4×M3：`pcb mount-holes --inset 315 --dia 126` 落位为 310mil（约 7.87mm，工具 10mil 网格取整；目标 8mm）；孔为 MULTI 层挖槽，`fill list --layer 12` 可见 4 个。
- PCB 尚未导入原理图器件/网络；待原理图完成后 `import-changes`。

## 设计/流程约定

- S0 决策见根 [README](../README.md) 的“已确认决策”；层数 6、手焊、单面布局、整板主机-目标隔离。
- 页序/电路说明/区框按 easyeda-agent 流程；每页过 `sch gate --doc <页>`（非严格）后再提交，并记录 `--strict` 剩余告警；跨页单端网络待 MCU/TARGET_IO 等页连接后消除。
- 开发中未完成页面不应当作已冻结交付；每次里程碑更新根 README / `CHANGELOG.md`。
- 原理图与 PCB 源文件是可读 JSON/文本；提交前运行 `easyeda sch save`，并用 `git status` 核对。

## 打开方式

EasyEDA Pro → 打开工程 → 选择 `hardware/UDB-1/UDB-1.eprj3`。easyeda-agent CLI（已装）可通过 `--project UDB-1` 操作当前窗口。
