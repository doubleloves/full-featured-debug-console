# UDB-1 设计评审与需求追溯

**状态快照**：2026-12-31（功能/测试基线 `df0ffe7`；`make sanitize` 与文档一致性修正 `92fe41a`；最终交付审计随本文件提交）
**对照基线**：功能/UI [v0.9](../out/UDB-1_升级基线_v0.9.pdf)、机械接口 [v0.9.2](../out/UDB-1_机械接口_v0.9.2.pdf)、关键 BOM [v0.9.2](../out/UDB-1_关键BOM_v0.9.2.xlsx)
**评审对象**：19 页原理图 + PCB 基础、RP2040 固件与本地 UI、主机 `udbctl`
**配套文档**：[根 README](../README.md) · [硬件说明](../hardware/README.md) · [固件说明](../firmware/README.md) · [udbctl 说明](../software/udbctl/README.md) · [CHANGELOG](../CHANGELOG.md)

> **评审结论**：尚未达到完整交付，当前状态适合评审“已完成的 17 页原理图 + 固件宿主实现 + 主机工具”，**不适合冻结整机 BOM/投板或宣称上板验证**。硬件侧仍缺 `TARGET_POWER`、`EXT_POWER` 两页，工程级 7 条 DRC 中有 1 条未定位，PCB 仅有板框/叠层/孔位；固件侧仍有目标接口、CMSIS-DAP/SWD、本地宏、TRIG、SPI/I²C 透传和部分自检未实现。全部固件/主机测试均在宿主机完成。

## 1. 状态摘要

| 维度 | 状态 | 关键证据 |
|---|---|---|
| 原理图 | **17/19 页已落图**；`TARGET_CTRL` 为部分实现；`TARGET_POWER`、`EXT_POWER` 未开始 | S0 共 19 模块、376 器件；两页 0 器件；逐页记录见 [hardware/README.md](../hardware/README.md) |
| 工程级 DRC | **7 条**：预期 6 条（`TARGET_EN/EXT_EN/EXT_RANGE_LOW`、`VTREF_SENSE/SOURCE_INT/SOURCE_EXT`）+ **1 条待定位** | `sch` 最后已知结果；EasyEDA 离线后未复核 |
| 工程级网表/门禁 | **未最终关闭**：19 页 sheet 健康、最终工程网表、`TARGET_CTRL` 二次 reload、`sch gate --strict` 均待补 | 会话掉线前 18 页 sheet 检查通过；`TARGET_CTRL` 单独保存/`doc reload` 通过；多数页图签字段为空 |
| PCB | **仅有机械基础**：180×120mm 板框、6 层叠层、4×M3 孔位；未布局/布线/铺铜/导入网络 | [hardware/README.md](../hardware/README.md#pcb-机械基础)、[STACKUP.md](../hardware/STACKUP.md) |
| 固件 | 可构建；**188 项测试通过**；无上板验证 | `make -C firmware test`；Pico SDK 镜像见第 2 节 |
| 主机工具 | **235 项测试通过**（218 主机 + 17 固件互操作） | `software/udbctl`；未连接真实硬件 |
| 本地 UI | 六页、五键、20kHz PWM 背光、二次确认与结果/错误提示；**16 项 C UI 测试** | 含真实 `ui_app.c` 在 mock HAL + 假显示上的行为测试；面板未上板 |
| S0 方案书 | `easyeda spec validate`：**0 error / 0 warn / 2 info** | 2 info 为 `TARGET_POWER`/`EXT_POWER` 无 parts/block；仅方案书校验，不等于电气/网表已通过 |
| EasyEDA | **不可用**：macOS 会话锁定，`windows: []`，`sch` 返回 `NO_CONNECTOR` | 本轮开始与结束均复核 |

**可用于评审的部分**

- v0.9/v0.9.2 基线与已确认决策、已完成页面的选型/引脚/跨页闭合记录。
- 固件 UDB-CTL 核心状态机、安全互锁、遥测、故障锁存、目标控制、GPIO、蜂鸣器/自检、本地 UI 模型与 `ui_app` 交互流程的宿主测试。
- 主机 `udbctl` 的协议客户端、模拟器、YAML 配方与固件互操作测试。

**不可用于放行/冻结的部分**

- 整机原理图/BOM 冻结、PCB 投板、电气安全与热签核、上板功能/精度/时序声明。
- `TARGET_POWER`/`EXT_POWER` 涉及的 30W 隔离、3A eFuse、1.8/3.3/5V 选压、0–30V/5A 高边与量程开关、目标/外供 INA 最终地址与分流值。

## 2. 验证证据快照

### 2.1 一键验证

```bash
cd /Users/yp/Documents/console
make test
```

最近一次结果（`df0ffe7`）：

| 检查 | 结果 |
|---|---|
| 固件宿主测试 | **188 tests OK** |
| Sanitizer（ASan/UBSan） | **188 tests OK**，无 ASan/UBSan 诊断（Apple clang 21.0.0；macOS 关闭 leak detection） |
| `udbctl` | **235 tests OK**（218 主机 + 17 固件互操作） |
| S0 方案书 | **0 error / 0 warn / 2 info** |

固件 188 项构成：

| 类别 | 数量 | 覆盖内容 |
|---|---:|---|
| 协议/命令 | 85 | 63 协议 + 4 目标控制 + 4 蜂鸣器 + 5 自检 + 5 故障 + 4 UI 动作 |
| 驱动/板级 | 83 | I²C、INA226/INA228、MCP23017、`udb_board` |
| 驱动健全性 | 2 | 驱动测试二进制/用例发现 |
| C UI | 16 | 六页格式化、字体/渲染、确认状态机、提示文本、`ui_app` 按键/超时/菜单/背光流程 |
| UI 健全性 | 2 | UI 测试二进制/用例发现 |
| **合计** | **188** | `make -C firmware test` |

### 2.2 RP2040 构建

```bash
make -C firmware firmware \
  PICO_SDK_PATH=/Users/yp/pico-sdk \
  PICO_TOOLCHAIN_PATH=/Users/yp/tools/arm-gcc-expanded/Payload
```

| 项 | 结果 |
|---|---|
| 工具链 | Pico SDK 2.3.1；Arm GNU Toolchain 15.3.Rel2（15.3.1 20260627） |
| 告警 | 无编译告警 |
| `firmware.elf` | 984,012 bytes ≈ **961 KB**；`text=83836, data=0, bss=24216` |
| `firmware.uf2` | 157,696 bytes = **154 KB**；**308 blocks** |
| 栈 | Core 0 栈 3 KiB（`PICO_STACK_SIZE=0xC00`） |
| 运行 | **未上板**；尺寸、帧缓冲/静态内存与链接结果均来自交叉编译 |

### 2.3 当前无法执行的检查

- EasyEDA 页面读取/保存/网表导出、工程级 DRC、19 页 sheet 健康检查、`sch gate --strict`。
- 上板测试：电源/保护/测量/温升、ST7789 面板时序、5 键与蜂鸣器、目标 SWD/UART、USB/FT4232 数据通路。
- 仓库当前**没有 CI workflow**；以上结果均在本机执行，复现命令见第 10 节。

### 2.4 最终交付审计（2026-12-31）

- 本地/远端：`main` 工作区干净，远端 `main` 与本地一致；本机构建目录 `firmware/build`、`firmware/build-host`、`firmware/build-host-sanitize` 均被 git 忽略；无 `.easyeda/artifacts`。
- 测试：`make test` → 188 固件 + 235 `udbctl` + S0 0 error / 0 warn / 2 info；`make sanitize` → 188 项通过、无 ASan/UBSan 诊断；Pico 重建无告警、尺寸不变。
- EasyEDA 最终复核仍为 `windows: []` / `NO_CONNECTOR`。`TARGET_POWER`、`EXT_POWER`、第 7 条 DRC、19 页最终 sheet/网表/`TARGET_CTRL` 二次 reload、`sch gate --strict` 与 PCB 布局均未完成；固件侧未实现项见第 4.2 节。
- **结论**：当前是一个可评审、可复现的中间里程碑，不是完整交付；整机目标仍被 EasyEDA 会话锁定及未完成的电源页/PCB 阻塞，且没有任何上板验证。

## 3. 硬件状态

### 3.1 19 页原理图矩阵

状态以 `hardware/README.md` 的逐页记录为准；“已完成”仅表示该页非严格 `sch gate`/页内检查通过，**不代表整机或上板验证**。

| 页 | 功能 | 状态 | 评审要点 / 缺口 |
|---|---|---|---|
| POWER_INPUT | 双 USB-C PD 受电与输入保护 | 已完成 | CH224A×2、SMBJ18A；无上板验证 |
| POWER_ORING | LTC4359 理想二极管 ORing 与 PD 路径开关 | 已完成 | — |
| INPUT_PRIORITY | LM339 源阈值比较、迟滞与使能 | 已完成 | 上电默认/时序需 EVT 核对 |
| POWER_5V | LM5176 5V/8A 同步升降压 | 已完成 | 满载热/EMI/电感与 MOSFET 需实测 |
| **TARGET_POWER** | 30W 隔离、3A eFuse、1.8/3.3/5V 选压、目标 INA226 | **未开始**（0 器件） | 目标供电路径未闭环；eFuse/负载开关/稳压器未落图；目标 INA 地址/分流为临时值 |
| **EXT_POWER** | 0–30V/5A 外供、高边、双量程分流、保险/香蕉 | **未开始**（0 器件） | 外供路径未闭环；自动量程硬件旁路未落图；外供 INA 地址/分流为临时值 |
| USB_ISOLATION | ISOUSB211 USB 2.0 HS 隔离 | 已完成 | 隔离耐压/信号完整性待测 |
| INPUT_TELEMETRY | U33 INA226 + ISO1540 + 3.3V LDO | 已完成 | 固件 PD 通道已按 U33 0x41/10mΩ 接入 |
| INPUT_GPIO_ISO | ISO7740 四路输入比较器隔离 | 已完成 | — |
| USB_HUB_BRIDGE | GL852G Hub + 2×隔离 USB-C DFP + TPS2553 | 已完成 | DFP 限流/使能/故障未纳入固件功率预算；5V-only 降载未实现 |
| USB_BRIDGE | FT4232HL + 配置 EEPROM | 已完成 | CH A/B/C/D 分工见硬件页；固件不实现 SWD/CMSIS-DAP 桥 |
| MCU | RP2040 + W25Q16JV + MCP23017 | 已完成 | 裸 RP2040（非 Stamp）；QFN-56；30/30 GPIO；要求 B2 步进 |
| SERIAL_RS232 | CH C 全 9 线 DTE | 已完成 | 无上板验证 |
| SERIAL_RS485 | CH D 半/全双工双收发器 | 已完成 | 仅断电跳线切换；SWO 仍在 CH B；无上板验证 |
| SERIAL_BUS | RS485/RS422 5-pin 端子、保护/端接 | 已完成 | — |
| TARGET_IO | JTAG/SWD/AUX（子集） | 已完成（子集） | 无 TRIG、无完整 UART 握手；固件无 CMSIS-DAP/SWD/SWO 后端；SWDIO 方向死区待测 |
| TARGET_UART | 2×TTL UART TX/RX | 已完成（子集） | 仅 2 线 TX/RX；无 RTS/CTS/DTR/DSR；VIO 仅目标侧 EXT，无板载 6 选 1；无固件 UART 后端 |
| TARGET_CTRL | J12/J14 部分 | **部分** | `PWR_GOOD` NC；J14 SPI/I²C NC；J15 TRIG 未落图；J12/J14 GPIO 仅输出；BOOT0/1/PWR_EN 经 MCP23017 I²C；无 VTREF_CTRL 检测；J12/SWD 共用 nRESET；最终 reload 待补 |
| UI | 2.0″ TFT、5 键、蜂鸣器 | 已完成 | ST7789V/SPI；面板初始化/方向/反相/40MHz 时序/背光 PWM 未上板验证 |

合计：**19 页中 17 页有器件并落图**（含 1 页部分实现），**2 页未开始**；S0 共 **376 个器件**。

### 3.2 PCB、机械与图签

- 板框 180×120mm、6 层（Inner1/2/4=PLANE，Inner3=SIGNAL）、4×M3（约 7.87mm，目标 8mm）已建立；**未布局、未铺铜、未分割主机-目标地、未导入原理图网络**。
- 机械基线 v0.9.2 已冻结 4×M3、3+2 香蕉、2.0″ TFT 铜柱 H=10mm 等接口决策；香蕉/铜柱/开窗位置尚未在 PCB 中验证。
- 图签：此前 CLI 写图签导致的 sheet 引用损坏已修复；多数页图签字段仍为空（`SERIAL_RS485` 保留旧值），`missing-titleblock` 为非阻塞告警；**`sch gate --strict` 未通过**。
- EasyEDA 在 `TARGET_CTRL` 保存后因 macOS 会话锁定掉线；会话解锁后必须先补 19 页 sheet/工程网表/TARGET_CTRL 二次 reload、定位第 7 条 DRC。

## 4. 固件与主机工具状态

### 4.1 已实现并经宿主测试的能力

| 能力组 | 状态 | 说明 / 证据 |
|---|---|---|
| UDB-CTL 核心 | 已实现 | `info`、电源状态机/互锁、遥测、测量、GPIO、boot/reset/buzzer、fault、selftest 等；与主机测试共用同一份 `udb_core.c` |
| 目标/外供控制 | 宿主测试通过 | `power.target.set/on/off/cycle`、`power.ext.on/off/cycle/range.set`、SOURCE/VTREF/故障互锁、cycle 时序 |
| 测量与遥测 | 宿主测试通过 | `measure.read`（target/ext/pd）、`telemetry.start/stop`、三通道 INA 数据与自动量程迟滞 |
| 目标控制 | 宿主测试通过，有硬件偏差 | `boot.set`、`reset.pulse`、`gpio.config/write/read`；无 VTREF_CTRL 门控；J12/J14 GPIO 硬件仅输出 |
| 本地 UI | 宿主/模型测试通过 | 六页、五键动作、两段确认、3s 结果/错误提示、20kHz PWM 背光、50ms 轮询/2 采样去抖、250ms 行刷新 |
| 安全/故障 | 部分 | 每 100ms 及采样触发的 target/ext 软件过流锁存与 `fault.clear`；**目标/外供侧无物理 eFuse/PTC，PD/DFP 故障未处理** |
| 自检 | 部分 | quick：MCP/GPIO/按键/IN_C；full：四路 INA + 20ms 蜂鸣器；无 SPI/I²C 回环、eFuse/选压、SWO、宏检查 |
| 主机工具 | 已实现 | `udbctl` CLI、JSONL 客户端、模拟器、YAML 配方、CSV 遥测；235 项测试 |

### 4.2 明确未实现/未接线的能力

- **协议**：`spi.*`、`i2c.*`、`trigger.*`、`macro.*` 在固件中返回 `E_UNKNOWN`；`trigger.captured`、`macro.state` 事件不存在。
- **目标接口**：CMSIS-DAP/SWD 时序、SWDIO 方向切换、目标 UART/SWO 数据通路均未实现；FT4232H 只提供硬件通路，RP2040 固件不管理串口数据。
- **目标/外供电源级**：`hal_pico.c` 的 `target_set()` 目前只保存配置，不驱动选压/限流硬件；`TARGET_POWER`/`EXT_POWER` 未落图；目标/外供 INA 的地址与分流为临时基线（target 0x40/10mΩ；ext 高 0x44/10mΩ、低 0x45/1Ω）。
- **PWR_EN/PWR_GOOD/VTREF_CTRL**：PWR_EN 仅上电拉低，无协议命令；PWR_GOOD 未连接；TARGET_CTRL 无 VTREF_CTRL 检测；BOOT0/1 默认低电平而非高阻；J12 与 SWD 共用 nRESET。
- **PD/功率预算**：仅测量 PD 通路 V/A/W；未解析 PD 合约/输入能力，未实现 5V-only 降载、DFP 两路限流/功率预算。
- **本地宏**：`udbctl` 的 YAML 配方是主机侧执行；RP2040 Flash 宏、`macro.list/run/stop`、宏步骤与 `macro.state` 未实现；v0.5 也未给出宏定义/上传命令，需先补充存储与定义规范。
- **UI 缺口**：仅 5×7 文本/六页；无趋势/日志/图标；无 DMA/撕裂控制，40MHz 阻塞行带写会在整屏重绘时占用主循环；面板与按键尚未上板验证。
- **设置**：蜂鸣器无静音项；背光/设置不持久化。

> 详细命令、参数、事件与“Real vs mocked”对照见 [firmware/README.md](../firmware/README.md)。

## 5. 需求追溯

### 5.1 v0.9/v0.9.2 必测项（对照 v0.9 报告 §6.2）

| # | 基线要求 | 硬件现状 | 固件/工具现状 | 结论 |
|---|---|---|---|---|
| 1 | 目标 2A 连续 / 3A 限流，1.8/3.3/5V，eFuse/负载开关/PTC/端子热合格 | `TARGET_POWER` 未开始；目标 INA 地址/分流临时 | `power.target.*` 状态机/互锁/ilim 500–3000mA/软件过流已实现；`target_set` 仅存配置，未驱动选压/限流 | **未满足**（硬件未落图、HAL 占位、无上板） |
| 2 | 5V-only 与 PD 满载：PD 15V/3A、2A + 2×隔离 USB-C、按遥测降载、输入优先/隔离遥测 | 输入受电/ORing/优先级/5V/USB Hub 页已完成 | 仅 PD V/A/W 测量；无 PDO/5V-only 降载/DFP 功率预算逻辑 | **未满足**（功率策略未实现） |
| 3 | 外供 0–30V/5A：高边/保险/10mΩ/香蕉热、0–40mA/0–5A 自动量程、30/20mA 迟滞、旁路失效安全 | `EXT_POWER` 未开始；`EXT_EN`/`EXT_RANGE_LOW` 已由 MCU 引出 | `power.ext.*`、自动量程迟滞、≥5A 软件锁存已实现；外供 INA 临时；无硬件旁路/保险 | **未满足**（硬件未落图） |
| 4 | 1.2V 全接口：JTAG/SWD、2×TTL、目标控制、扩展口；I²C LOW/HIGH；1.2V 速率达标、无倒灌、默认高阻 | TARGET_IO/TARGET_UART/TARGET_CTRL 仅 TXU 部分；**无板载 VIO 6 选 1、无 TCA39306 I²C 双路径/SW10、无 1.2/2.5V VIO LDO**；UART 仅 TX/RX；J14 I²C/SPI NC | SWD/UART/SWO 后端未实现；`SWDIO_OE_FWD/REV` 仅宏定义 | **未满足** |
| 5 | 目标控制/扩展：PWR_EN、nRESET、BOOT0/1、PWR_GOOD、GPIO 方向/OE；MCP/RP2040 时序 | J12/J14 部分；PWR_GOOD NC、TRIG 未落图、GPIO 仅输出、BOOT/PWR_EN 经 MCP、无 VTREF_CTRL 检测、nRESET 共用 | `boot.set`/`reset.pulse`/`gpio.*` 已实现；无 PWR_EN 命令、PWR_GOOD 读取、VTREF 门控、TRIG | **部分**（多处偏离） |
| 6 | RS485/RS422 共用 5-pin；半双工 12Mbps/全双工 10Mbps；硬件模式开关互锁；CH B SWO 正常 | SERIAL_RS232/RS485/BUS 页已完成；跳线切换 | 由 FT4232 CH D 承担，固件无需额外实现；无上板验证 | **硬件完成、未验证** |
| 7 | 整板隔离与 30W/5A 安规：ISOUSB211、ISO1540/7741（硬件使用 ISO7740）、30W 隔离耐压、5A 爬电/间距/TVS | USB_ISOLATION 与输入页完成；30W 模块在 `TARGET_POWER`，5A 通路在 `EXT_POWER`，均未落图 | 仅软件过流锁存；目标/外供侧无物理 eFuse/PTC（输入侧 F1 PTC 4A 已落图，不属目标/外供保护）；无 PD/DFP 故障处理 | **未满足**（安全/热未验证） |
| 8 | 180×120mm、散热、可装配：30W/5V8A/5A/连接器可布；满载温升；QFN 可贴装 | PCB 仅板框/叠层/孔位；无布局/铺铜/网络导入；裸 RP2040 QFN-56 | — | **未满足**（PCB 未开发） |
| 9 | 2.0″ TFT/UI：320×240、颜色/字体/5 键/背光 PWM、局部刷新无明显撕裂、数据一致、功耗余量 | UI 页已完成；ST7789V、5 键、蜂鸣器 | 六页、五键、20kHz PWM 背光、两段确认/提示、250ms 行刷新；无趋势/日志/图标/撕裂控制；无上板 | **部分**（仅宿主/模型验证） |
| 10 | 机械接口：4×M3/禁布圈/连接器伸出量、2.0″ 开窗、5 键/蜂鸣器开孔、限高 <32mm | v0.9.2 机械报告已冻结；PCB 4×M3 已落位；香蕉/铜柱/开窗未在 PCB 布局验证 | — | **部分** |

### 5.2 固件/协议能力（v0.5→v0.9 延伸项）

| 能力 | 状态 | 证据 / 缺口 |
|---|---|---|
| JSONL 控制、遥测、目标/外供控制、GPIO、boot/reset/buzzer、fault | 已实现（宿主测试） | 188 项固件测试；协议/状态机与主机互操作 17 项 |
| 本地 UI 六页、五键、PWM 背光、确认/提示 | 已实现（宿主测试） | 16 项 C UI 测试，含 `ui_app` 真实按键/超时/渲染流程；面板未验证 |
| 软件过流保护 + `fault.clear` | 已实现（宿主测试） | 每 100ms/采样触发；target >ilim、ext ≥5A 切断并锁存；**目标/外供侧无物理 eFuse/PTC** |
| 部分 `selftest` | 已实现（宿主测试） | quick/full；缺 SPI/I²C 回环、eFuse/选压、SWO、宏检查 |
| 本地宏 `macro.list/run/stop`、`macro.state` | **未实现** | 主机 YAML 配方已实现；固件无宏存储/定义/执行；需先冻结规范 |
| TRIG `trigger.pulse/arm`、`trigger.captured` | **未实现** | J15 TRIG 未落图；30/30 GPIO 已用满 |
| 目标 SPI/I²C 透传 `spi.*`/`i2c.*` | **未实现** | J14 SPI/I²C NC；固件返回 `E_UNKNOWN` |
| SWD/CMSIS-DAP、目标 UART/SWO 数据通路 | **未实现** | 硬件有 FT4232H/TXU 通路；固件无 USB 复合设备、SWD 时序/UART 后端 |
| PD/DFP 电源策略、5V-only 降载、功率预算 | **未实现** | 仅 PD 测量；DFP 使能/限流未由固件管理 |
| PWR_EN 控制、PWR_GOOD 读取、VTREF_CTRL 门控 | **未实现** | PWR_EN 仅上电拉低；PWR_GOOD NC；无检测引脚 |
| 主机 CLI/模拟器/YAML、固件互操作 | 已实现 | 235 项 `udbctl` 测试；YAML 宏为主机侧；串口硬件链路未验证 |

## 6. 关键偏差与限制

**以下偏差是设计取舍或尚未补齐项，评审时需显式接受、修订或排期。**

- **接口冻结于 30/30 GPIO**：J12 `PWR_GOOD`、J14 SPI/I²C、J15 TRIG、UART 握手、板载 VIO 6 选 1、I²C LOW/HIGH 路径都未落图；完整 v0.9 1.2V 接口需要额外 GPIO/器件或第二次改版。当前硬件文档把 `TARGET_IO`/`TARGET_UART`/`TARGET_CTRL` 标注为子集/部分实现，**不能按“完整 v0.9 基线”签核**。
- **目标/外供功率级未闭环**：`TARGET_POWER`/`EXT_POWER` 0 器件；target 选压/限流、eFuse/负载开关、外供高边/旁路、保险/分流/端子均在待画页；固件中的 target/ext INA 地址与分流为临时基线。
- **目标控制偏差**：BOOT0/1 默认低而非高阻；无 VTREF_CTRL 检测；J12/SWD 共用 nRESET；PWR_EN 仅上电拉低、无命令；PWR_GOOD 无；GPIO 仅输出；目标 SWD/UART 后端未实现。
- **保护与安全**：当前只有软件过流锁存（100ms 周期 + 采样触发），目标/外供侧无物理 eFuse/PTC；PD/DFP 故障与功率预算未处理；`selftest` 未覆盖功率级/保护/电压选择。
- **本地宏/TRIG/SPI/I²C/桥接**：固件 `macro.*`、`trigger.*`、`spi.*`、`i2c.*`、CMSIS-DAP/SWD、UART/SWO 数据通路均未实现；本地宏缺少定义/存储规范，TRIG 无落图引脚。
- **UI 限制**：仅 5×7 文本六页，无趋势/日志/图标；无 DMA/撕裂控制；40MHz 阻塞行带写可增加主循环延迟；背光/设置不持久化；蜂鸣器无静音；面板、按键、背光、颜色与反馈行未在真实硬件验证。
- **工程交付状态**：第 7 条 DRC 未定位；19 页最终 sheet/网表/`TARGET_CTRL` 二次 reload 未完成；多数页图签字段为空；`sch gate --strict` 未通过；PCB 未布局；无 CI。
- **供应/装配风险**：RP2040 必须确认 B2 步进（B0/B1 需 SDK workaround 并把 LCD_RST 改到 GPIO29）；裸 RP2040 QFN-56 + 底部 EPAD 的回流/散热/返修需 EVT 验证；30W 模块/TPS22975/3A 稳压器等选型与尺寸未最终冻结。

## 7. 风险登记

| ID | 风险 | 影响 | 缓解 / 下一步 |
|---|---|---|---|
| R1 | EasyEDA 会话长期锁定，连接器无窗口 | 无法保存/复核 19 页工程与 DRC，硬件进度停滞 | 保持本地工程与连接清单完整；禁止直接改 `.esch2`/`.eprj3`；会话解锁后按 P0 清单一次补齐验证 |
| R2 | `TARGET_POWER`/`EXT_POWER` 未落图 | 目标/外供无硬件功率与保护，整机无法投板/上电验证 | 列为解锁后唯一 P0；先冻结 30W 模块、eFuse/负载开关、稳压器、分流/保险、端子选型 |
| R3 | 第 7 条 DRC 未定位；图签多为空；严格门禁未过 | 工程网表不可信，投板/评审被阻断 | 导出工程网表逐网比对；修 DRC；补图签；以 `sch gate --strict` 通过为硬件冻结门槛 |
| R4 | 30/30 GPIO 冻结导致 v0.9 1.2V/目标控制/UART 握手/I²C 路径不完整 | 与基线承诺不符，评审/使用方预期偏差 | 明确 EVT 子集与 Rev B 范围；评审决定是否增加 GPIO 扩展/第二 MCP/前端重排；同步修订需求/文档 |
| R5 | 目标/外供 INA 地址/分流为临时值，且无上板标定 | 测量误差、地址冲突、量程保护失效 | 页面落图后核对地址/分流/量程；首板用已知负载逐通道标定；软件故障阈值与硬件保护联调 |
| R6 | `target_set` 仍为占位，PWR_EN/PWR_GOOD/VTREF_CTRL 缺失 | 目标电压/限流不可控；自动下载/安全门控不完整 | 完成 `TARGET_POWER` 后实现真实选压/限流 HAL；评审决定是否补 PWR_EN/PWR_GOOD/VTREF_CTRL 与对应协议 |
| R7 | 上板未验证：ST7789 时序/方向/反相、40MHz 刷新、按键去抖、确认/提示、背光 PWM、SWDIO 方向、目标/外供热与保护 | 首板回归不可预期 | 按第 8 节 bring-up 顺序，先低压限流/空载，再逐级加载；记录示波器/温升/读数证据 |
| R8 | 裸 RP2040 到货步进/B2、QFN 装配与返修 | RP2040-E5 在 Hub 下游拓扑触发，首板失败 | 采购/来料确认 B2；准备 B0/B1 workaround；评估 EPAD 钢网/回流与返修路径 |
| R9 | 本地宏/TRIG/SPI/I²C/CMSIS-DAP/UART 等固件大项未实现，工作量与时间不确定 | 不能按完整功能宣传；后续排期风险 | 硬件冻结后按“目标接口 > CMSIS-DAP/SWD > UART > selftest > 宏/TRIG/SPI/I²C”排序；先补宏定义与 TRIG 引脚规范 |
| R10 | 无 CI、以本地测试/文档计数字段为准 | 回归/文档漂移未被自动拦截 | 增加最小 CI（`make test`、`make sanitize`、构建、`git diff --check`）；沿用本轮文档计数审计；每次提交前跑全量验证 |

## 8. 首板 bring-up 与验收计划

**前置条件**：`TARGET_POWER`/`EXT_POWER` 完成并合入 19 页工程；工程网表与 `sch gate --strict` 关闭；BOM/PCB 完成；确认 RP2040 为 B2 步进；首板仅装必要电源/接口后逐级上电。**在两页未落图、未完成网络/DRC 复核前，不要给首板目标/外供功率级上电。**

建议器材：限流台式电源、DMM、示波器（至少 2 通道）、电子负载、USB-C PD 分析仪/15V 源、已知分流/负载、RP2040 调试探针（J17）、FT4232H 驱动、ST7789 模块与排线。所有功率测试从空载、低压、限流开始。

| 阶段 | 操作 | 通过标准 / 证据 | 备注 |
|---|---|---|---|
| B0 目检/短路 | 检查焊接、极性、隔离带、PD 输入/5V/3V3 对地阻值；确认主机地与目标地分隔 | 无短路；隔离带无跨接；记录阻值 | 不装目标/外供负载 |
| B1 固件/USB | 经 J17 烧录或 UF2；连接控制 USB-C；运行 `info`、`selftest quick` | 设备枚举；`info` 版本/序列号正确；selftest 项在预期子集通过 | 先 `SOURCE=OFF`，目标/外供关闭 |
| B2 I²C/基础 IO | 读 U57 ctrl/exp GPIO、按键/IN_C 掩码、boot 测试；检查 J12/J14 输出与默认电平 | `selftest`、`gpio.*` 与硬件一致；BOOT/PWR_EN 默认低记录在案 | 无 1.2V I²C/SWD 后端，按子集记录 |
| B3 输入/PD/5V | PD 15V/3A 与 5V-only 两种源；检查 30W 隔离模块输入/输出、5V/8A 轨、ORing/优先级、3.3V/3.3V_AUX、USB Hub/DFP | 电压/纹波/上电时序合格；5V-only 行为需记录（固件暂无降载） | 先空载，再逐级加载；关注热与浪涌 |
| B4 目标路径 | `TARGET_POWER` 装好后：`SOURCE=INT`，`power.target.set` 1.8/3.3/5V、500–3000mA；on/off/cycle；空载/负载；3A 限流/eFuse/PTC；目标 INA 标定 | 三档电压/限流/时序/温升合格；eFuse/负载开关动作正确；读数在容差内；软件过流锁存可 `fault.clear` | 当前 `target_set` 为占位，需先实现真实 HAL；监测 VTREF 与倒灌 |
| B5 外供路径 | `EXT_POWER` 装好后：`SOURCE=EXT`，0–30V 分段，空载/轻载/重载；`range auto/high`；30/20mA 迟滞；5A 与软件锁存；香蕉/端子/保险温升 | 0–5A 量程与自动切换正确；5A 限流/保护/温升合格；外供 INA 标定 | 外供仅给被测板，不给 UDB-1 供电；注意 30V 安全 |
| B6 接口/控制 | J12/J14 输出、BOOT0/1、nRESET（含 SWD 共用影响）、PWR_EN/PWR_GOOD 现状；FT4232H UART0/1→RS232/RS485 环回；JTAG/SWD（待 CMSIS-DAP/SWD 固件） | 电平/方向/时序正确；串口/RS485 半/全双工模式跳线互锁正确；已知缺失项清晰记录 | SWDIO OE/死区、1.2V 速率需示波器专项；J6/J7 与 J5 不同目标 |
| B7 UI/蜂鸣器 | 面板初始化、方向/颜色/反相；六页与 MENU；五键去抖；PWR/RST 两段确认/超时/取消；结果/失败提示；AUTO 背光 25/50/75/100%；蜂鸣器 2–4kHz；按键/IN_C | 无错位/撕裂在可接受范围；按键不误触发；确认/提示/错误码正确；背光/声音/温升可接受 | 记录面板 SPI 40MHz 波形、背光电流、整屏刷新时的主循环延迟 |
| B8 故障/热/恢复 | SOURCE 切换时输出互锁；VTREF 注入；软件过流与 `fault.clear`；电源跌落/重启；满载热平衡 | 安全关断、锁存、事件、UI/遥测一致；热在限值内；重启无倒灌 | 目标/外供侧物理 eFuse/PTC 与 PD/DFP 故障处理完成前，不签核对应项 |
| B9 验收记录 | 按 v0.9 §6.2 第 1–10 项逐项记录 Pass/Fail/证据（电压/电流/纹波/温升/示波器/日志）；映射：1→B4、2→B3、3→B5、4→B6、5→B6、6→B6、7→B3/B5、8→B8、9→B7、10→机械/装配检查 | 每项有数据与结论；Fail 项挂责任人与整改 | 建议形成独立上板验收报告；未测项不得写通过 |

## 9. 待评审确认的决策

| 编号 | 决策点 | 选项 / 建议 |
|---|---|---|
| D1 | EVT 是否接受“30/30 GPIO 子集”范围 | **建议**：首板接受已记录子集（无 J14 SPI/I²C、TRIG、UART 握手、PWR_GOOD、板载 VIO/I²C 选择），并在 Rev B 评估增加 GPIO/前端；若必须完整 v0.9 1.2V 接口，则首板前重排。 |
| D2 | 目标/外供保护架构与器件冻结 | 先冻结 TARGET_POWER 的 30W 模块、TPS25947 eFuse、TPS22975/LM66100、3.3V/1.8V 稳压器及 EXT_POWER 的高边/保险/分流，再画页；软件过流仅作补充保护。 |
| D3 | PWR_EN/PWR_GOOD/VTREF_CTRL 是否在 EVT 补齐 | 硬件已定型为 MCP23017 驱动 BOOT/PWR_EN、PWR_GOOD 未连接、无 VTREF_CTRL 检测；建议明确记录为 EVT 偏差，PWR_EN 可加命令，PWR_GOOD/VTREF_CTRL 留待改版。 |
| D4 | CMSIS-DAP/SWD/UART 的实现优先级 | FT4232H 已覆盖 JTAG/RS232/RS485/SWO 硬件通路；RP2040 的 CMSIS-DAP/SWD 与 UART 后端是最大固件缺口，建议硬件冻结后优先于 TRIG/宏/SPI/I²C 透传。 |
| D5 | 本地宏、TRIG、SPI/I²C 透传的产品要求 | 本地宏缺定义/存储规范，TRIG 无落图引脚；建议明确 EVT 不承诺，后续版本定义宏上传格式与 GPIO 扩展方案。 |
| D6 | UI 范围：六页文本是否足够 EVT | v0.9 提到趋势/日志/彩色仪表盘；当前六页无趋势/日志/图标/撕裂控制。建议 EVT 接受文本六页并验证时序，趋势/日志列入后续 UI 迭代。 |
| D7 | 验证基础设施 | 建议加入最小 CI（`make test`、固件构建、diff check），并建立上板验收报告模板；当前结果均为本机执行。 |

## 10. 复现与交付检查清单

```bash
# 1) 全量宿主验证（固件 188 + udbctl 235 + S0 方案书）
cd /Users/yp/Documents/console
make test

# 1b) ASan/UBSan 审计（固件宿主 188 项测试，额外构建目录）
make sanitize

# 2) 固件宿主 C/UI 测试单独运行
make -C firmware ui-test

# 3) RP2040 交叉构建
make -C firmware firmware \
  PICO_SDK_PATH=/Users/yp/pico-sdk \
  PICO_TOOLCHAIN_PATH=/Users/yp/tools/arm-gcc-expanded/Payload

# 4) 文档/提交检查
git diff --check
git status --short --branch
```

交付/评审前检查项：

- [ ] 19/19 页落图并保存；工程网表导出；`TARGET_CTRL` 二次 reload；第 7 条 DRC 定位并关闭。
- [ ] `sch gate --strict` 通过；图签字段补齐；`.easyeda/artifacts` 清理。
- [ ] `TARGET_POWER`/`EXT_POWER` 落图后，目标/外供 INA 地址、分流、量程与固件对齐。
- [ ] BOM/PCB 冻结；30W 模块与关键器件供货/尺寸确认；U55 确认 B2 步进。
- [ ] 固件 `make test` 188 项、`udbctl` 235 项、Pico 构建保持通过（或按新增功能更新证据）。
- [ ] 上板验收报告按 v0.9 §6.2 第 1–10 项逐项签核，未测项明确标注。
- [ ] CI 建立后以 CI 结果作为合并门槛。

## 11. 参考文件

- [README.md](../README.md)：当前发布、设计概要、已确认决策、仓库结构
- [hardware/README.md](../hardware/README.md)：逐页原理图状态、偏差、PCB 机械基础
- [hardware/MCU_PLAN.md](../hardware/MCU_PLAN.md)：30/30 GPIO 映射、RP2040 选型/固件对齐
- [firmware/README.md](../firmware/README.md)：协议、HAL、Real vs mocked、测试覆盖、限制
- [software/udbctl/README.md](../software/udbctl/README.md)：CLI、模拟器、YAML 配方与未实现项
- [CHANGELOG.md](../CHANGELOG.md)：逐里程碑提交与验证记录
- [FILES.md](../FILES.md)：文件索引
- [HANDOFF.md](HANDOFF.md)：交接状态、阻塞恢复步骤、下一步优先级与接手检查清单
- [docs/BUILD.md](BUILD.md)：报告/BOM/图的构建与复现
- v0.9 基线：[UDB-1_升级基线_v0.9.pdf](../out/UDB-1_升级基线_v0.9.pdf)；机械 v0.9.2：[UDB-1_机械接口_v0.9.2.pdf](../out/UDB-1_机械接口_v0.9.2.pdf)

---

**修订记录**

- v1（2026-12-31）— 首次整机状态/需求追溯/风险/首板 bring-up 评审快照，基于提交 `df0ffe7` 的代码与测试结果。
- v1.1（2026-12-31）— 增补 `make sanitize`（ASan/UBSan，188 项通过）证据与最终交付审计；记录文档一致性修正与构建/注释变更（`92fe41a`），功能/测试基线仍为 `df0ffe7`。

下次更新触发条件：EasyEDA 恢复并完成剩余两页/工程级验证、PCB 冻结、或首板上电测试。
