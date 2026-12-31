# UDB-1 / Full-Featured Debug Console — 硬件工程

EasyEDA Pro 工程：[hardware/UDB-1/UDB-1.eprj3](UDB-1/UDB-1.eprj3)（git 友好的 `.eprj3` 文件夹格式）。

## 当前状态

- 工程：`UDB-1`，含 A4 原理图 15 页 + PCB1；PCB 已建立 180×120mm 板框、6 层叠层（Inner1/2/4=PLANE、Inner3=SIGNAL）和 4×M3 定位孔（310mil ≈ 7.87mm，由 8mm 目标取整）。
- S0 方案书：[.easyeda/s0-UDB-1.json](../.easyeda/s0-UDB-1.json)（`easyeda spec validate` 0 error）。
- 原理图页（逐页开发中；UI、三张串口页、USB_ISOLATION、INPUT_TELEMETRY、INPUT_GPIO_ISO、POWER_INPUT、POWER_ORING、INPUT_PRIORITY、POWER_5V 共 11 页已完成并通过检查，其余页待开发）：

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
| USB_HUB_BRIDGE | GL852G、FT4232H、J3/J4、RP2040 Stamp | GL852G、FT4232H、RP2040、93LC56B |
| SERIAL_RS232（已完成 v0.1） | RS232 全 9 线 DTE、CH C | U30 TRSF3243E、J10 DB9、C170–C175、R133/R134 |
| SERIAL_RS485（已完成 v0.1） | CH D 双收发器、半/全双工硬件模式选择 | U31 THVD1426、U32 ADM3491、JP10–JP15、R126–R128/R135、C176–C178 |
| SERIAL_BUS（已完成 v0.1） | RS485/RS422 5-pin 端子、保护/端接/偏置 | J11 5-pin 5.08 端子、TVS1/2 SM712、R120–R125/R129–R132、JP16/JP17 |
| TARGET_IO | JTAG/SWD/TTL/目标控制/扩展、1.2V 电平 | TXU、TCA39306、连接器 J5–J9/J12/J14/J15 |
| UI（已完成 v0.1） | 2.0″ TFT、5 键、蜂鸣器 | J16 1×8 显示座、SW1–SW5（MCP23017 内部上拉）、BZ1、Q21/D21、R146/R147、C160/C161 |

## 已完成页面

### UI 页（2026-12-31，v0.1）
- 13 个器件、33 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate`（非严格）PASS。
- 本页产生 12 条跨页单端网络 DRC WARN（5 个 KEY、6 个 LCD 信号、1 个 BUZZER_CTRL），待其他页连上后自然消除。
- 5 键采用 MCP23017 内部上拉，按键对地（低有效）；本页未放外部 10k 上拉，未放 SPI 串阻（EVT 按信号完整性再定）。
- PAGE 设计编号：R140–R147、C160–C161、Q21、D21；其他页可使用独立编号段。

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

### 串口页自检记录
- 三页均通过 `sch check`（0 finding）、`sch bridge-check`（0 bridge）与 `sch gate`（非严格 PASS），`sch clusters` 为 0 重叠/0 出图纸/0 过近。
- 工程级 `sch drc` 目前共 **28 条 WARN，全部是 `SHOWDANDLING` 跨页单端网络**：UI 页 12 条 + SERIAL_RS232 8 条 + SERIAL_RS485 2 条 + INPUT_GPIO_ISO 4 条 + USB_ISOLATION 2 条；全部待在 USB_HUB_BRIDGE（FT4232H、GL852G、RP2040）完成连接后消除。POWER_5V 已完成并补齐 `+5V` 与 `VIN_SYS`：导出的工程网表核对 `+5V` 共 24 脚（含 POWER_5V 的 U46.12/U46.24/Q45.5–8/R185.1/C230.1/C238–C245.1，以及 USB_ISOLATION U34.1/U34.5、INPUT_TELEMETRY U37.3、INPUT_PRIORITY U42.3 等），`VIN_SYS` 共 15 脚（含 POWER_5V 的 Q43.5–8/D43.2/R181.1/R183.1/C222–C226.1，以及 INPUT_TELEMETRY R148.2/U33.8/U33.9）。当前 `sch gate --strict` 仍会因这些跨页告警和空白图签失败，不能宣称严格 gate 已通过。
- 串口页连接清单：[serial-rs232-connect.json](../.easyeda/serial-rs232-connect.json)、[serial-rs485-connect.json](../.easyeda/serial-rs485-connect.json)、[serial-bus-connect.json](../.easyeda/serial-bus-connect.json)。
- 新页连接清单：[usb-isolation-connect.json](../.easyeda/usb-isolation-connect.json)、[input-telemetry-connect.json](../.easyeda/input-telemetry-connect.json)、[input-gpio-iso-connect.json](../.easyeda/input-gpio-iso-connect.json)、[power-input-connect.json](../.easyeda/power-input-connect.json)、[power-oring-connect.json](../.easyeda/power-oring-connect.json)、[input-priority-connect.json](../.easyeda/input-priority-connect.json)、[power-5v-connect.json](../.easyeda/power-5v-connect.json)。
- **保存、图签与 sheet 元数据修复（2026-12-31）**：
  - 起初 `sch save` 返回 `saved:false`，并伴随 `SQLITE_CANTOPEN`（`branches//thumbs`）；本地 `.eprj3` 未注册进 `~/Documents/LCEDA-Pro/database/web.db` 的 projects/branches 表。但真正的保存阻塞来自另一处：CLI `sch titleblock --data` 写图签损坏了 8 页的 `Drawing-Symbol_A4` sheet 引用（component/symbol 只剩 `{"uuid":"Drawing-Symbol_A4"}`，缺 libraryUuid/device 引用），界面日志持续报 `$10I1/$13I1/$14I1` “器件/符号 属性有误”“保存失败”，09:48 之后的修改只留在内存。
  - 已逐页用 `sch prim-delete --allow-sheet` 删除损坏 sheet，并在 (0,0) 重放 `Drawing-Symbol_A4`（lib `0819f05c4eef4c71ace90d822a990e87` / device `bc676184ec9748d7b372ad543982403a`）修复 8 页。全工程 15 页 sheet 引用现均健康（逐页回读 comp/sym 均含 libraryUuid/name）；保存恢复：`POWER_INPUT` 重建与 `POWER_5V` 新建后 `sch save` 均返回 `saved:true`，`doc reload` 后网表与连线一致。
  - `branches//thumbs` 的 `SQLITE_CANTOPEN` 仍可能出现，但不再阻塞本地 `.esch2` 写入（文件时间/内容已核对）。
  - **图签字段**：14 页 `Name/Drawed/Description` 现为空，仅 SERIAL_RS485 保留旧值；`sch check` 报 `missing-titleblock`（非阻塞），`sch gate` 非严格 PASS（`check` 1 warn、`bridge-check` 66/62/75/140 orphan-stub、`drc` 28 warn），严格 gate 待图签补全与剩余页完成。工具文档明确 `sch titleblock --data` 当前会破坏 sheet 引用，**不要再次使用**；若需图签，应在平台修复后或通过 GUI 填写，并验证 sheet 完整性与重载。
  - 新页使用 20 单位短桩 + 原生 net label；`bridge-check` 未把 net label 识别为终止符，因此把每个标签短桩计为 `orphan-stub`（POWER_INPUT 66、POWER_ORING 62、INPUT_PRIORITY 75、POWER_5V 140 条；已知工具告警，不阻塞）；`sch check` 电气 finding 为 0。

## PCB 机械基础

- Board outline：`0,0 → 7086.6,4724.4 mil`（180×120mm），矩形，圆角待结构冻结。
- Stackup：6 层（Top / Inner1–4 / Bottom）；**已设 Inner1/2/4=PLANE、Inner3=SIGNAL**（`pcb layers` 复核）。尚未铺铜/分割主机-目标地/电源或导入网络；规则见 [STACKUP.md](STACKUP.md)（部分应用）。
- 4×M3：`pcb mount-holes --inset 315 --dia 126` 落位为 310mil（约 7.87mm，工具 10mil 网格取整；目标 8mm）；孔为 MULTI 层挖槽，`fill list --layer 12` 可见 4 个。
- PCB 尚未导入原理图器件/网络；待原理图完成后 `import-changes`。

## 设计/流程约定

- S0 决策见根 [README](../README.md) 的“已确认决策”；层数 6、手焊、单面布局、整板主机-目标隔离。
- 页序/电路说明/区框按 easyeda-agent 流程；每页过 `sch gate --doc <页>`（非严格）后再提交，并记录 `--strict` 剩余告警；跨页单端网络待 USB_HUB_BRIDGE 等页连接后消除。
- 开发中未完成页面不应当作已冻结交付；每次里程碑更新根 README / `CHANGELOG.md`。
- 原理图与 PCB 源文件是可读 JSON/文本；提交前运行 `easyeda sch save`，并用 `git status` 核对。

## 打开方式

EasyEDA Pro → 打开工程 → 选择 `hardware/UDB-1/UDB-1.eprj3`。easyeda-agent CLI（已装）可通过 `--project UDB-1` 操作当前窗口。
