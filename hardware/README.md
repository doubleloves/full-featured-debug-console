# UDB-1 / Full-Featured Debug Console — 硬件工程

EasyEDA Pro 工程：[hardware/UDB-1/UDB-1.eprj3](UDB-1/UDB-1.eprj3)（git 友好的 `.eprj3` 文件夹格式）。

## 当前状态

- 工程：`UDB-1`，含 A4 原理图 10 页 + PCB1；PCB 已建立 180×120mm 板框、6 层叠层（内层均为 SIGNAL，待分层策略）和 4×M3 定位孔（310mil ≈ 7.87mm，由 8mm 目标取整）。
- S0 方案书：[.easyeda/s0-UDB-1.json](../.easyeda/s0-UDB-1.json)（`easyeda spec validate` 0 error）。
- 原理图页（逐页开发中；UI 与三张串口页已完成并通过检查，其余页待开发）：

| 页 | 功能 | 主要器件/模块 |
|---|---|---|
| POWER_INPUT | 主机输入、PD 受电、LTC4359 优先、LM5176 5V/8A | J1/J2、CH224K×2、LTC4359×2、LM339、LM5176 |
| TARGET_POWER | 30W 隔离、3A eFuse、3A 选压、目标测量 | 30W 模块、TPS25947、TPS22975×3、LM66100、INA226 |
| EXT_POWER | 0–30V/5A 外供、自动量程、分流/保险/香蕉 | 高边开关、INA228×2、1Ω/10mΩ、BT1–BT5 |
| USB_ISOLATION | ISOUSB211、隔离遥测、主机/目标电源边界 | ISOUSB211、ISO1540、ISO7741、隔离模块 |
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

### 串口页自检记录
- 三页均通过 `sch check`（0 finding）、`sch bridge-check`（0 bridge）与 `sch gate`（非严格 PASS），`sch clusters` 为 0 重叠/0 出图纸/0 过近。
- 工程级 `sch drc` 目前共 **22 条 WARN，全部是 `SHOWDANDLING` 跨页单端网络**：UI 页 12 条 + CHC_* 8 条 + CHD_TXD/CHD_RXD 2 条。它们在 USB_HUB_BRIDGE 页接上 FT4232H 后消除；因此当前 `sch gate --strict` 仍会因这些工程级 DRC 告警失败，不能宣称严格 gate 已通过。
- 串口页连接清单：[serial-rs232-connect.json](../.easyeda/serial-rs232-connect.json)、[serial-rs485-connect.json](../.easyeda/serial-rs485-connect.json)、[serial-bus-connect.json](../.easyeda/serial-bus-connect.json)。
- **图签持久化**：CLI `sch titleblock` 写入只在当前会话生效，磁盘 `.esch2` 的字段原为空；现已直接把四个已完成页（UI 与三张串口页）的 `Name`/`Drawed`/`Description` 回填到各自图签 ATTR（每页 3 条，共 12 条；见 `git show` 中对应 `.esch2` 的 6 行 diff）。分区框、说明、网络与页面本身此前已落盘。**待 EasyEDA 窗口恢复后重开工程验证图签读取；如被平台覆盖，需重放 `sch titleblock`。** 当前 EasyEDA 连接窗口异常断开且桌面锁屏，重开后的 `sch check` 复核尚未完成。

## PCB 机械基础

- Board outline：`0,0 → 7086.6,4724.4 mil`（180×120mm），矩形，圆角待结构冻结。
- Stackup：6 层（Top / Inner1–4 / Bottom），内层暂全部 SIGNAL；主机/目标分裂地、电源层和隔离带规则见 [STACKUP.md](STACKUP.md)（提案，尚未应用到 PCB）。
- 4×M3：`pcb mount-holes --inset 315 --dia 126` 落位为 310mil（约 7.87mm，工具 10mil 网格取整；目标 8mm）；孔为 MULTI 层挖槽，`fill list --layer 12` 可见 4 个。
- PCB 尚未导入原理图器件/网络；待原理图完成后 `import-changes`。

## 设计/流程约定

- S0 决策见根 [README](../README.md) 的“已确认决策”；层数 6、手焊、单面布局、整板主机-目标隔离。
- 页序/电路说明/区框按 easyeda-agent 流程；每页过 `sch gate --doc <页>`（非严格）后再提交，并记录 `--strict` 剩余告警；跨页单端网络待 USB_HUB_BRIDGE 等页连接后消除。
- 开发中未完成页面不应当作已冻结交付；每次里程碑更新根 README / `CHANGELOG.md`。
- 原理图与 PCB 源文件是可读 JSON/文本；提交前运行 `easyeda sch save`，并用 `git status` 核对。

## 打开方式

EasyEDA Pro → 打开工程 → 选择 `hardware/UDB-1/UDB-1.eprj3`。easyeda-agent CLI（已装）可通过 `--project UDB-1` 操作当前窗口。
