# UDB-1 交接文档

**交接日期**：2026-12-31（Asia/Shanghai）
**仓库**：https://github.com/doubleloves/full-featured-debug-console（`main`）
**交接基线**：`243d0cc`（`Finalize delivery audit snapshot`；本交接文档随后单独提交，仅文档变化）
**对照基线**：功能/UI v0.9、机械接口 v0.9.2、关键 BOM v0.9.2
**交接状态**：**阻塞中 / 可评审的中间里程碑**。不是完整交付，不得宣称已上板验证。

> **接手先读**：[DESIGN_REVIEW.md](DESIGN_REVIEW.md) 的 §1、§5–§9；[hardware/README.md](../hardware/README.md) 的“当前状态 / PCB 机械基础”；[firmware/README.md](../firmware/README.md) 的“Real vs mocked / Known limitations”。

## 0. 30 秒摘要

| 项目 | 状态 |
|---|---|
| 原理图 | 19 页中 **17 页已落图**（`TARGET_CTRL` 为部分实现）；`TARGET_POWER`、`EXT_POWER` 未开始 |
| 工程级 DRC | **7 条**：预期 6 条 + **1 条未定位** |
| 19 页最终门禁 | **未完成**：最终 sheet 健康、工程网表、`TARGET_CTRL` 二次 reload、`sch gate --strict` |
| PCB | 仅 180×120mm 板框、6 层叠层、4×M3；**未布局/布线/铺铜/导网** |
| 固件 | **188 tests OK**；Pico 构建 961 KB / 154 KB；ASan/UBSan 188 项通过 |
| 主机 `udbctl` | **235 tests OK**（218 主机 + 17 固件互操作） |
| 本地上板 | **无任何上板结果** |
| 当前阻塞 | **macOS 会话锁定，EasyEDA Pro 连接器无窗口**（`windows: []` / `NO_CONNECTOR`） |
| 下一步 | 解锁并打开工程 → 19 页验证与第 7 条 DRC → `TARGET_POWER`/`EXT_POWER` → PCB → 首板 bring-up |

## 1. 接手后 30 分钟检查

```bash
cd /Users/yp/Documents/console
git status --short --branch          # 期望：干净，main
git log --oneline -3                 # 期望：243d0cc 或其后
make test                            # 188 firmware + 235 udbctl + S0 0/0/2
make sanitize                        # 188 OK，无 ASan/UBSan 诊断
easyeda health                       # 当前：windows: []
easyeda sch pages --project UDB-1    # 当前：NO_CONNECTOR
```

- 若 `easyeda` 有窗口：进入 §2.3 的 P0 流程。
- 若没有：继续准备电源页设计与 bring-up 计划；**不要直接编辑 `.esch2`/`.eprj3`**。
- 新机器的环境搭建见 §5；本机路径（Pico SDK、Arm 工具链）可能不同。

## 2. 阻塞与硬件恢复

### 2.1 阻塞事实

- macOS 会话处于锁定状态；EasyEDA Pro 无注册窗口；`easyeda health` 的 `windows` 为空，`easyeda sch pages --project UDB-1` 返回 `NO_CONNECTOR`。
- 已连续多轮（含第 30/30 轮）复核，状态未变。仓库工作区干净，无未提交的代码/工程改动；当前 `main` 与远端一致。
- 影响：无法保存/复核 EasyEDA 页面、导出工程网表、定位 DRC、完成 19 页门禁或 PCB 布局；没有实体硬件可用于上板验证。
- 自动化推进阶段已结束（轮次用满）；接手需人工解锁环境后重新发起工作。

**需要项目方/接手人提供**

1. 解锁 macOS 会话，并打开 EasyEDA Pro 的 `hardware/UDB-1/UDB-1.eprj3` 工程窗口，保持连接器可用。
2. 首板与测试台（可限流电源、示波器、电子负载、USB-C PD 源/分析仪、RP2040 调试探针、2.0″ TFT 模块等），用于固件/硬件验收。
3. 对 §7 的 D1–D7 范围决策拍板（至少 D1 EVT 接口子集与 D3 PWR_EN/PWR_GOOD/VTREF_CTRL 范围）。

### 2.2 禁止 / 注意事项

- **不要直接编辑** `.esch2`、`.eprj3` 等 EasyEDA 源文件；使用 EasyEDA Pro / easyeda CLI 操作。
- **不要使用 `sch titleblock --data`**：此前导致 8 页 sheet 引用损坏与保存失败；已修复，图签需按稳妥流程补齐。
- 旧会话的 `/tmp` 画页辅助脚本（如 `wire_robust.py`、`place_parts.py`）**未入库、可能已失效**；以仓库内 `.easyeda/*-connect.json`、`hardware/README.md`、`hardware/MCU_PLAN.md` 为准。
- `.easyeda/artifacts` 不应提交；导出工程网表后清理。
- 未完成页面和未通过门禁的工程不得当作冻结交付。

### 2.3 解锁后的 P0 顺序（硬件收尾）

1. 打开 `hardware/UDB-1/UDB-1.eprj3`，确认 `easyeda health` 有窗口、`easyeda sch pages --project UDB-1` 正常。
2. 做 19 页最终 sheet 健康检查；导出工程网表；复核 `TARGET_CTRL` 二次 `doc reload`（该页单独保存/reload 曾通过，19 页合并后未验证）。
3. 定位第 7 条 DRC。6 条预期跨页告警为：`TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3 条，`VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3 条；补完两页电源后应闭合。
4. 补齐图签字段（此前多数页为空，`SERIAL_RS485` 保留旧值）；运行 `sch gate --strict` 直到通过。
5. 完成 `TARGET_POWER`、`EXT_POWER`（0 器件空白页），保存 `*-connect.json`，更新 `hardware/README.md` 与 S0 `parts`。
6. 按落图结果核对/更新 target/ext INA 地址和分流。当前 `firmware/src/udb_pins.h` 临时值为：target U11 INA226 `0x40`/10mΩ/3000mA；ext high U12 INA228 `0x44`/10mΩ/5000mA；ext low U13 INA228 `0x45`/1Ω/50mA；PD U33 `0x41`/10mΩ 已由 INPUT_TELEMETRY 固定。
7. 导出最终工程网表，清理 artifacts；重跑 `make test`、`make sanitize`、Pico 构建；更新文档并提交。
8. 复核工程边界文档与芯片选型（`hardware/README.md`、`hardware/MCU_PLAN.md`），必要时记录新的偏差。

**EDA 流程提醒**：以 `easyeda --help` / 当前工程约定为准；常用步骤包括 `easyeda doc open <page> --project UDB-1`、`easyeda sch ...`、`zone-plan --json`、`zone-draw`、`sch gate`、`sch save`、`doc reload`。导出工程网表后删除 `.easyeda/artifacts`。

### 2.4 两页未完成电源页的设计输入

- **TARGET_POWER**（v0.9 §2.1）：30W 隔离 5V→5V/6A 模块；TPS25947 3A eFuse；3× TPS22975 负载开关 + LM66100 做 1.8/3.3/5V 选压/防倒灌；3.3V/3A、1.8V/3A 稳压；1.8V_AUX；PTC 4A hold；INA226 + 10mΩ；J13 2-pin 5.08mm；目标 2A 连续 / 3A 限流。器件型号/尺寸/供货需冻结。
- **EXT_POWER**（v0.9 §2.3）：0–30V/5A 高边开关、5A 保险、10mΩ 高量程 + INA228、1Ω/50mA 低量程 + INA228、旁路 MOSFET/比较器（30/20mA 迟滞）、香蕉座 BT1–BT5；需保证旁路失效安全与 30V 间距。
- 细节与已知偏差以 [hardware/README.md](../hardware/README.md) 和 [v0.9 基线](../out/UDB-1_升级基线_v0.9.pdf) 为准。

## 3. 已完成 / 未完成清单

### 3.1 硬件

- **已落图 17 页**：POWER_INPUT、POWER_ORING、INPUT_PRIORITY、POWER_5V、USB_ISOLATION、INPUT_TELEMETRY、INPUT_GPIO_ISO、USB_HUB_BRIDGE、USB_BRIDGE、MCU、SERIAL_RS232、SERIAL_RS485、SERIAL_BUS、TARGET_IO（子集）、TARGET_UART（子集）、TARGET_CTRL（部分）、UI。
- **待完成**：`TARGET_POWER`、`EXT_POWER`；PCB 布局/布线/铺铜/导网。
- **关键偏差**：
  - 30/30 GPIO 已用满；无 J14 SPI/I²C、J15 TRIG、J12 PWR_GOOD、UART 握手、板载 VIO 6 选 1、TCA39306 I²C LOW/HIGH 路径、1.2/2.5V VIO LDO；不满足完整 v0.9 “1.2V 全接口”。
  - TARGET_CTRL：J12/J14 GPIO 仅输出；BOOT0/1、PWR_EN 经 MCP23017 GPA6/GPA7/GPB7 输出；无 VTREF_CTRL 检测；BOOT0/1 默认低而非高阻；J12 与 SWD 共用 nRESET；PWR_EN 无协议命令；PWR_GOOD 未连接（J12.7 NC）。
  - MCU 使用裸 RP2040 + W25Q16JV + 晶振（库内无 Stamp）；QFN-56；**到货必须确认 B2 步进**（B0/B1 需 Pico SDK workaround 并把 LCD_RST 改到 GPIO29）。
  - PCB 仅板框/叠层/孔位；多数页图签字段为空；`sch gate --strict` 未通过。
- 逐页矩阵、DRC 细节和风险见 [DESIGN_REVIEW.md](DESIGN_REVIEW.md) §3/§6/§7。

### 3.2 固件与本地 UI

- **已实现（宿主测试）**：UDB-CTL 核心（`info`、`power.target.*`、`power.ext.*`、`measure.read`、`gpio.*`、`telemetry.*`、`boot.set`、`reset.pulse`、`buzzer.beep`、`selftest` 部分、`fault.clear`）；SOURCE/VTREF/故障互锁；target/ext 软件过流锁存与清除；遥测/自动量程；boot/reset/GPIO；本地 UI。
- **本地 UI**：六页（Dashboard / Power / Measure / Keys / About / Settings）；五键 MENU/PWR/RST/AUTO/BOOT；PWR/RST 两段确认（3s 窗口，AUTO/BOOT/MENU 取消）；动作后 3s 结果或失败错误码提示；GPIO12 20kHz PWM 背光（Settings 页 AUTO 25/50/75/100%）；50ms 轮询、2 采样去抖、250ms 行刷新；16 项 C UI 测试（含真实 `ui_app` 在 mock HAL + 假显示上的流程）。
- **未实现/未接线**：CMSIS-DAP/SWD、目标 UART/SWO 数据通路；`spi.*`、`i2c.*`、`trigger.*`、`macro.*`（返回 `E_UNKNOWN`）；PWR_EN 协议命令、PWR_GOOD、VTREF_CTRL 检测；PD/DFP 功率预算/5V-only 降载；物理 eFuse/PTC；`selftest` 的 SPI/I²C 回环、eFuse/选压、SWO、宏检查。
- **关键占位**：`hal_pico.c` 的 `target_set()` 仅保存 mv/ilim，不驱动选压/限流硬件；`udb_board` 仅宿主测试、未接入 HAL；U11/U12/U13 地址/分流为临时值。
- **UI 限制**：无趋势/日志/图标；无 DMA/撕裂控制（40MHz 阻塞行带写）；设置不持久化；蜂鸣器无静音；面板/按键/背光/时序均未上板验证。
- 详情/Real vs mocked 表见 [firmware/README.md](../firmware/README.md)。

### 3.3 主机工具与文档

- `udbctl`：**235 tests**（218 主机 + 17 固件互操作）；CLI、JSONL 客户端、模拟器、YAML 配方、CSV 遥测；主机侧宏已实现，固件本地宏未实现；未连接真实硬件。
- 文档：[README.md](../README.md)、[FILES.md](../FILES.md)、[hardware/README.md](../hardware/README.md)、[hardware/MCU_PLAN.md](../hardware/MCU_PLAN.md)、[software/udbctl/README.md](../software/udbctl/README.md)、[DESIGN_REVIEW.md](DESIGN_REVIEW.md)、[CHANGELOG.md](../CHANGELOG.md)。

## 4. 代码与工程入口

| 路径 | 内容 |
|---|---|
| `firmware/src/udb_core.{h,c}` | 共享 UDB-CTL 核心/协议/安全规则；修改需同步协议测试 |
| `firmware/src/udb_hal.h`、`hal_pico.c` | HAL 边界与 RP2040 实现（I²C0、INA、MCP23017、UI、boot/reset/buzzer 等） |
| `firmware/src/udb_pins.h` | MCU/TARGET/UART/UI 引脚及 `UDB_BOARD_INA_*` 地址/分流常量 |
| `firmware/src/udb_board.{h,c}`、`udb_i2c.*`、`udb_ina226.*`、`udb_ina228.*`、`udb_mcp23017.*` | 驱动与宿主测试用组合层；`udb_board` 未接入 HAL |
| `firmware/src/ui*.{h,c}` | UI 模型/字体/ST7789 传输/`ui_app` 主循环 |
| `firmware/host/main.c`、`hal_mock.c` | 宿主 JSONL harness 与确定性 mock HAL（`@source/@vtref/@load/@uiaction/@advance` 等） |
| `firmware/tests/` | C 驱动/UI 测试与 Python 协议/互操作测试 |
| `software/udbctl/` | 主机 CLI/模拟器/YAML 配方/客户端 |
| `hardware/UDB-1/UDB-1.eprj3` | EasyEDA Pro 工程（19 页原理图 + PCB1） |
| `.easyeda/s0-UDB-1.json`、`.easyeda/*-connect.json` | S0 方案书与已完成页连接清单 |
| `docs/DESIGN_REVIEW.md` | 评审/追溯/风险/首板 bring-up 详细内容 |
| `docs/HANDOFF.md` | 本交接文档 |
| `out/` | v0.9/v0.9.2 基线 PDF、BOM、图 |

## 5. 验证与构建环境

当前本机：macOS；Apple clang 21.0.0；Python 3.13.7；Pico SDK 2.3.1（`/Users/yp/pico-sdk`）；Arm GNU Toolchain 15.3.Rel2（`/Users/yp/tools/arm-gcc-expanded/Payload`）。换机时按 [firmware/README.md](../firmware/README.md) 与 [docs/BUILD.md](BUILD.md) 配置路径。

```bash
cd /Users/yp/Documents/console
make test
make sanitize
make -C firmware firmware \
  PICO_SDK_PATH=/Users/yp/pico-sdk \
  PICO_TOOLCHAIN_PATH=/Users/yp/tools/arm-gcc-expanded/Payload
make -C firmware ui-test
```

交接基线验证结果：

- 固件 **188 tests OK**；`udbctl` **235 tests OK**；S0 **0 error / 0 warn / 2 info**。
- `make sanitize`（ASan/UBSan）：**188 tests OK**，无诊断；macOS 需 `detect_leaks=0`。
- Pico 构建无告警：ELF **984,012 bytes / 961 KB**（text 83836 / data 0 / bss 24216）；UF2 **157,696 bytes / 154 KB / 308 blocks**。
- 仓库**没有 CI workflow**，上述均为本地执行。`firmware/build*` 为 git-ignored 的构建产物，不要提交。
- 系统 Homebrew `arm-none-eabi-gcc` 缺 newlib；必须使用完整 Arm GNU Toolchain。
- **没有上板结果**。首板 bring-up 按 [DESIGN_REVIEW.md](DESIGN_REVIEW.md) §8 的 B0–B9 执行，并按 v0.9 §6.2 的 10 项验收矩阵逐项记录证据。

## 6. 下一步优先级（建议）

- **P0（当前阻塞）**：解锁 EasyEDA → 19 页最终 sheet/网表/DRC/图签 → `TARGET_POWER`/`EXT_POWER` → `sch gate --strict` → 对齐 INA 地址/分流/S0/BOM。
- **P1**：PCB 布局/布线/铺铜/DRC；确认 30W 模块与关键器件尺寸/供货；确认 U55 B2 步进与 QFN-56 装配/返修方案。
- **P2（等待硬件期间可推进）**：
  1. `target_set()` 真实选压/限流 HAL（依赖 TARGET_POWER 方案）；
  2. 决定并（如批准）实现 PWR_EN、PWR_GOOD、VTREF_CTRL 检测；
  3. CMSIS-DAP/SWD、UART/SWO 数据通路（建议优先于 TRIG/宏/SPI/I²C 透传）；
  4. `selftest` 扩展（SPI/I²C 回环、eFuse/选压、SWO、宏检查）；
  5. 本地宏（需先冻结定义/存储规范）、TRIG（需引脚扩展）、SPI/I²C 透传；
  6. UI 硬件验证、趋势/日志/图标、DMA/撕裂控制（取决于 EVT 范围）。
- **P3**：首板验收（v0.9 §6.2 + DESIGN_REVIEW §8）；补齐 CI（`make test`、`make sanitize`、Pico 构建、diff check）；每次提交同步文档/测试计数。

## 7. 待确认决策

| 编号 | 决策点 | 说明 / 建议 |
|---|---|---|
| D1 | EVT 是否接受 30/30 GPIO 子集 | 无 J14 SPI/I²C、TRIG、UART 握手、PWR_GOOD、板载 VIO/I²C 选择；若必须完整 v0.9 1.2V 接口，需首板前重排/扩展 GPIO |
| D2 | 目标/外供保护与器件冻结 | 30W 模块、TPS25947、TPS22975/LM66100、稳压器、外供高边/保险/分流需冻结后再画页 |
| D3 | PWR_EN / PWR_GOOD / VTREF_CTRL 是否补齐 | 硬件已定型为 MCP23017 驱动 BOOT/PWR_EN、PWR_GOOD 未连接、无 VTREF_CTRL 检测；可明确为 EVT 偏差或改版补齐 |
| D4 | CMSIS-DAP/SWD/UART 后端优先级 | FT4232H 已覆盖 JTAG/RS232/RS485/SWO 硬件通路；RP2040 侧后端是最大固件缺口 |
| D5 | 本地宏/TRIG/SPI/I²C 透传是否在 EVT 承诺 | 宏缺定义/存储规范；TRIG 无落图引脚；建议明确 EVT 不承诺、后续版本补齐 |
| D6 | UI 范围 | v0.9 提到趋势/日志/彩色仪表盘；当前为六页文本 + 确认/提示；建议 EVT 先验证时序，趋势/日志后续迭代 |
| D7 | 验证基础设施 | 加入最小 CI 与上板验收报告模板 |

完整上下文见 [DESIGN_REVIEW.md](DESIGN_REVIEW.md) §9。

## 8. 风险速览

- **R1** EasyEDA 会话锁定导致硬件停滞（当前阻塞）。
- **R2** `TARGET_POWER`/`EXT_POWER` 未落图 → 目标/外供无功率、保护、最终测量地址；整机不能投板/上电验证。
- **R3** 第 7 条 DRC 未定位、图签多为空、严格门禁未过 → 工程网表不可信。
- **R4** 30/30 GPIO 冻结 → 与 v0.9 完整 1.2V/控制接口不符。
- **R5** target/ext INA 地址/分流临时且无上板标定；`target_set` 仅占位。
- **R6** 无物理 eFuse/PTC（目标/外供侧）、无 PD/DFP 故障/功率预算、无上板验证。
- **R7** RP2040 步进（需 B2）/QFN-56 装配与 EPAD 回流风险。
- **R8** 固件大项（CMSIS-DAP/SWD、UART/SWO、宏、TRIG、SPI/I²C）未实现，工作量大。
- **R9** 无 CI；以本地测试/文档计数为准，需持续人工审计。

完整风险表（R1–R10）与缓解措施见 [DESIGN_REVIEW.md](DESIGN_REVIEW.md) §7。

## 9. 提交与交接物

- 交接基线：`243d0cc`；本交接文档及其索引更新为其后一笔**仅文档**提交。
- 近期里程碑提交（完整历史见 [CHANGELOG.md](../CHANGELOG.md)）：
  - `243d0cc` 最终交付审计快照
  - `92fe41a` `make sanitize` 目标与陈旧文档修正
  - `484712e` 设计评审与需求追溯
  - `df0ffe7` 本地 UI 二次确认与结果/错误提示
  - `c509ea9` Settings 页与 20kHz PWM 背光
  - `b47fd79` Power/Measure UI 页
  - `94ef208` 五键本地动作
  - `3e9f461` Dashboard/Keys/About 三页与 MENU
  - `487e840` ST7789/SPI 与 UI 任务
  - `d53b95e` UI 模型与 5×7 字体
  - `29f5e08` 软件过流锁存与 `fault.clear`
  - `e9bff28`、`578c3b7` 部分 `selftest`
  - `9cdb2a4` `buzzer.beep`
  - `b2ebc95` `boot.set`/`reset.pulse`
- 文件索引：[FILES.md](../FILES.md)；完整状态/追溯/验收：[DESIGN_REVIEW.md](DESIGN_REVIEW.md)。

## 10. 交接检查清单

- [ ] 已读 `DESIGN_REVIEW.md` §1/§5–§8 与硬件/固件 README。
- [ ] `git status` 干净；`make test`（188/235/S0）与 `make sanitize`（188）通过。
- [ ] 找到 EasyEDA 窗口并确认 19 页工程可操作；解锁后完成 P0 第 1–4 项。
- [ ] 未直接编辑 `.esch2`/`.eprj3`，未使用 `sch titleblock --data`。
- [ ] 已确认 30/30 GPIO 子集及 D1–D7 决策，或已修订基线范围。
- [ ] 上板前有 `TARGET_POWER`/`EXT_POWER` 的设计/BOM、PCB、保护与测试计划；上板验收按 v0.9 §6.2 逐项记录。
