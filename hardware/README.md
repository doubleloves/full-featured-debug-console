# UDB-1 / Full-Featured Debug Console — 硬件工程

EasyEDA Pro 工程：[hardware/UDB-1/UDB-1.eprj3](UDB-1/UDB-1.eprj3)（git 友好的 `.eprj3` 文件夹格式）。

## 当前状态

- 工程：`UDB-1`，含 A4 原理图 12 页 + PCB1；PCB 已建立 180×120mm 板框、6 层叠层（Inner1/2/4=PLANE、Inner3=SIGNAL）和 4×M3 定位孔（310mil ≈ 7.87mm，由 8mm 目标取整）。
- S0 方案书：[.easyeda/s0-UDB-1.json](../.easyeda/s0-UDB-1.json)（`easyeda spec validate` 0 error）。
- 原理图页（逐页开发中；UI、三张串口页、USB_ISOLATION、INPUT_TELEMETRY、INPUT_GPIO_ISO 已完成并通过检查，其余页待开发）：

| 页 | 功能 | 主要器件/模块 |
|---|---|---|
| POWER_INPUT | 主机输入、PD 受电、LTC4359 优先、LM5176 5V/8A | J1/J2、CH224K×2、LTC4359×2、LM339、LM5176 |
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

### 串口页自检记录
- 三页均通过 `sch check`（0 finding）、`sch bridge-check`（0 bridge）与 `sch gate`（非严格 PASS），`sch clusters` 为 0 重叠/0 出图纸/0 过近。
- 工程级 `sch drc` 目前共 **34 条 WARN，全部是 `SHOWDANDLING` 跨页单端网络**：UI 页 12 条 + CHC_* 8 条 + CHD_TXD/CHD_RXD 2 条 + USB_UP/ISO 4 条 + INPUT_C1–C4/IN_C1–C4 8 条。它们将分别在 USB_HUB_BRIDGE（FT4232H、GL852G、RP2040）和 POWER_INPUT（J1/比较器）完成后消除；当前 `sch gate --strict` 仍会因工程级 DRC 告警失败，不能宣称严格 gate 已通过。
- 串口页连接清单：[serial-rs232-connect.json](../.easyeda/serial-rs232-connect.json)、[serial-rs485-connect.json](../.easyeda/serial-rs485-connect.json)、[serial-bus-connect.json](../.easyeda/serial-bus-connect.json)。
- 新页连接清单：[usb-isolation-connect.json](../.easyeda/usb-isolation-connect.json)、[input-telemetry-connect.json](../.easyeda/input-telemetry-connect.json)、[input-gpio-iso-connect.json](../.easyeda/input-gpio-iso-connect.json)。
- **保存与图签 caveat（已核实）**：本工程为本地 `.eprj3`，EasyEDA 的 `sch save` 返回 `saved:false`，日志伴随 `SQLITE_CANTOPEN`（`branches//thumbs`，本地 branch 为空）及打开时的 “Auto-repaired invalid device/footprint references” 提示；但这**不代表页面未落盘**——新页 `.esch2` 文件的时间戳与内容均已更新。重开后确认：CLI `sch titleblock` 的 `Name`/`Drawed`/`Description` 只保存在当前会话，不写入 `.esch2`；先前直接改图签 ATTR 会破坏图签结构，已回退并从 `d37b798` 恢复四页有效结构。当前 JSON 页文件保留电气内容/分区框/说明；图签字段需要在最终评审会话中用 `sch titleblock` 重新应用（重开后 `sch check` 会报 `missing-titleblock`）。工程元数据重建（消除 `SQLITE_CANTOPEN`）待最终清理。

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
