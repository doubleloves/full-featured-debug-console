# Full-Featured Debug Console (UDB-1) / 全功能调试台

**Full-Featured Debug Console (UDB-1)** — 单板、全 USB-C、整板隔离的 USB 调试 / 自动化 / 目标供电与测量板。

> GitHub: https://github.com/doubleloves/full-featured-debug-console
>
> [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **状态：硬件开发进行中。** 功能/UI 基线 [v0.9](out/UDB-1_升级基线_v0.9.pdf) 与机械接口 [v0.9.2](out/UDB-1_机械接口_v0.9.2.pdf) 已冻结；EasyEDA Pro 工程已建立，UI、三张串口页、USB 隔离/输入遥测/比较器隔离、输入受电/ORing/优先级控制、5V/8A 升降压电源、GL852G Hub/2×USB-C DFP、FT4232HL 桥、RP2040 MCU、TARGET_IO 的 JTAG/SWD、2×TTL UART 以及 TARGET_CTRL 的 J12/J14（部分）共十七页完成并通过自检，其余原理图页与 PCB 布线仍在开发。RP2040 固件骨架与主机 `udbctl` 模拟器已完成首个可测试里程碑（宿主机测试通过，**尚未上板验证**）。整机状态、需求追溯、风险与首板 bring-up 计划见 [docs/DESIGN_REVIEW.md](docs/DESIGN_REVIEW.md)（2026-12-31 快照）；接手步骤、阻塞恢复与检查清单见 [docs/HANDOFF.md](docs/HANDOFF.md)。

![UDB-1 2.0″ TFT 仪表盘 UI 概念](out/figures/fig9a_ui_dashboard.png)

## 当前发布

| 交付物 | 文件 | 说明 |
|---|---|---|
| 功能 / UI 基线 | [UDB-1_升级基线_v0.9.pdf](out/UDB-1_升级基线_v0.9.pdf) | 14 页，31 书签；2.0″ TFT、电源/1.2V/全双工升级 |
| 机械接口 | [UDB-1_机械接口_v0.9.2.pdf](out/UDB-1_机械接口_v0.9.2.pdf) | 5 页，10 书签；4×M3 孔位优先、5×香蕉 3+2、屏幕螺柱加高 |
| 关键 BOM | [UDB-1_关键BOM_v0.9.2.xlsx](out/UDB-1_关键BOM_v0.9.2.xlsx) · [CSV](out/UDB-1_关键BOM_v0.9.2.csv) | 34 行，含 4×M2.5 显示安装件 |
| 机械图 | [顶视图](out/figures/fig9b_mechanical_180x120.png) · [侧视图](out/figures/fig9c_display_standoff_side.png) | 4×M3、3+2 香蕉、屏幕 H=10mm 铜柱 |
| UI 概念图 | [fig9a_ui_dashboard.png](out/figures/fig9a_ui_dashboard.png) | 320×240 横向仪表盘概念 |
| 决策记录 | [README 决策节](#已确认决策) · [CHANGELOG](CHANGELOG.md) | 已确认产品取舍与版本历史 |
| 评审 / 追溯 | [docs/DESIGN_REVIEW.md](docs/DESIGN_REVIEW.md) | 2026-12-31 状态快照：19 页硬件、固件能力、测试证据、偏差/风险与首板 bring-up 计划 |
| 交接文档 | [docs/HANDOFF.md](docs/HANDOFF.md) | 接手状态、阻塞恢复步骤、已完成/未完成清单、下一步与检查清单 |
| 完整文件清单 | [FILES.md](FILES.md) | 当前文件、源码、历史版本、图索引 |

## 设计概要

- **主机接口**：4× USB-C 全 C；J1 DATA+PD、J2 PD POWER、J3/J4 2×隔离 USB-C DFP；无 USB-A。
- **USB / 隔离**：ISOUSB211（HS/FS/LS，5kVrms）+ GL852G 4 口 Hub + FT4232H + RP2040 Stamp；整板主机-目标隔离，不做每端口独立隔离。
- **调试接口**：JTAG 20、SWD 10/4、SWO（CH B）、2×TTL UART、RS232 DB9、RS485/RS422 5-pin、目标控制 2×6、扩展口 2×10、TRIG。
- **全双工**：半双工 THVD1426 12Mbps / 全双工 ADM3491 10Mbps，共用 CH D 与同一 5-pin 端子；硬件二选一，不能同时。
- **1.2V 电平**：JTAG/SWD、2×TTL UART、目标控制、扩展口支持 1.2–5.5V；约 15 颗 TXU + 2 颗 TCA39306（低/高 I²C 路径）+ SW10。
- **目标供电**：**2A 连续 / 3A 限流**；30W 5V/6A 隔离、LM5176 5V/8A、eFuse 3A、PTC 4A hold、TPS22975 6A；1.8/3.3/5V。
- **外供测量**：**0–30V / 5A**；5A 高边/保险/香蕉、10mΩ 高量程、1Ω/50mA 低量程、自动量程 30/20mA。
- **本地 UI**：**2.0″ 240×320 IPS TFT**（ST7789V/SPI，无触摸），5 按键、蜂鸣器、本地宏；4×M3 + 4×M2.5 显示铜柱。
- **机械**：**180×120mm**、6 层、1.6mm；4×M3 孔中心距边 8mm、孔距 164×104mm；右侧 5 个 4mm 香蕉 3+2 两排；顶面高度目标 <32mm。

![UDB-1 v0.9.2 机械接口](out/figures/fig9b_mechanical_180x120.png)

## 已确认决策

详见 [README 当前决策](#已确认决策) 与 [v0.9.2 机械接口](out/UDB-1_机械接口_v0.9.2.pdf)；关键决定如下：

- **目标 1.2V**：仅接口电平；不板载 1.2V 目标电源，1.2V 目标需外部供电或走外供。
- **全双工**：接受 10Mbps 上限；若必须 12Mbps 再换收发器。
- **5V-only**：无法满载；2A 连续 + 2×隔离 USB-C + 板卡的满载前提是 PD 15V/3A，5V-only 由固件降载。
- **显示**：2.0″ 240×320、无触摸、保留 5 键；2.4″ 仅作后续评估。
- **成本/尺寸**：约 US$240–370/套（1–10 套）；优先 180×120mm，必要时回退 190×130mm。
- **RS485 模式开关**：内部跳线/拨码，不做面板开孔，仅断电切换。
- **香蕉标注**：上行 IN+/IN−/GND，下行 OUT+/OUT−。
- **PWR_EN**：默认 TXU 推挽；预留 N-MOS 开漏 + 上拉焊盘。
- **机械**：4×M3 孔位优先；5×香蕉 3+2；2.0″ TFT 4×M2.5 铜柱 H=10mm 默认、屏下器件 ≤8mm、5 键在屏外。

## 硬件开发进展

- **EasyEDA Pro 工程**：`hardware/UDB-1/UDB-1.eprj3`（`hardware/` 目录，git 友好的 eprj3 格式）。
- **S0 方案书**：`.easyeda/s0-UDB-1.json`（`easyeda spec validate` 通过）；19 个 A4 原理图页已建立，按模块分页，开始逐页开发。
- 页面：POWER_INPUT / POWER_ORING / INPUT_PRIORITY / POWER_5V / TARGET_POWER / EXT_POWER / USB_ISOLATION / INPUT_TELEMETRY / INPUT_GPIO_ISO / USB_HUB_BRIDGE / USB_BRIDGE / MCU / SERIAL_RS232 / SERIAL_RS485 / SERIAL_BUS / TARGET_IO / TARGET_UART / TARGET_CTRL / UI。
- **已完成页面**：UI（13 器件/33 网络）；SERIAL_RS232（10/55）；SERIAL_RS485（15/54）；SERIAL_BUS（15/35）；USB_ISOLATION（ISOUSB211，13/50）；INPUT_TELEMETRY（INA226+ISO1540+LDO，13/41）；INPUT_GPIO_ISO（ISO7740，3/19）；POWER_INPUT（双 USB-C PD 受电 + CH224A 15V，14 器件/66 连接）；POWER_ORING（LTC4359 理想二极管 ORing + PD 背靠背开关，18/62）；INPUT_PRIORITY（LM339 阈值/迟滞 + 开漏 AND，30/75）；POWER_5V（LM5176 四开关升降压，VIN 5–15V → +5V/8A，45 器件/140 连接）；USB_HUB_BRIDGE（GL852G 四口 Hub + 2×USB-C DFP + TPS2553 + 24C02，44 器件/163 连接）；USB_BRIDGE（FT4232HL 四通道 MPSSE/UART + 93LC56BT，28 器件/109 连接）；MCU（RP2040 + W25Q16JV + MCP23017，12MHz 晶体，34 器件/153 连接，TARGET_CTRL 后连接数增至 156）；TARGET_IO（JTAG/SWD/AUX 子集：TXU0304/TXU0101 1.2–5.5V 电平转换、开漏复位、J5/J6/J7、39 器件/138 连接）；TARGET_UART（2×TTL UART TX/RX：TXU0304PW、VIO_EXT 参考、33Ω + TPD4E1U06、J8/J9，14 器件/52 连接）；TARGET_CTRL（J12 nRESET/BOOT/PWR_EN/GPIO0–3 + J14 GPIO0–3 输出；TXU0304/TXU0104、BSS138、TPD4E1U06，28 器件/118 连接）。十七页电气/几何自检 0 finding、非严格 `sch gate` PASS。
- **分页与选型说明**：原 `USB_HUB_BRIDGE` 页因 80+ 器件拆为 `USB_HUB_BRIDGE`（Hub/DFP）与 `USB_BRIDGE`（FT4232H）；RP2040 + W25Q16JV + MCP23017 已作为第 17 页 `MCU` 落图。库内没有 v0.8 的 Solder Party RP2040 Stamp，改用裸 RP2040；30/30 GPIO 映射与固件改动见 [hardware/MCU_PLAN.md](hardware/MCU_PLAN.md)。`TARGET_IO` 页落 JTAG/SWD/AUX；TTL UART 作为第 18 页 `TARGET_UART` 落图（2 线 TX/RX，VIO 由目标 VIO_EXT 提供）；`TARGET_CTRL` 作为第 19 页落图：J12 用 MCP23017 备用输出（GPA6/GPA7/GPB7 = BOOT0/BOOT1/PWR_EN）+ TXU0304/TXU0104 输出 + nRESET 开漏，J14 仅 GPIO0–3 输出；J12 PWR_GOOD、J14 SPI/I²C、J15 TRIG、GPIO 双向与板载 VIO 选择未实现。剩余仅 `TARGET_POWER`、`EXT_POWER`。FT4232HL 采用同封装 tray 料号 C3230836（C56742 库符号缺引脚）；GL852G 的 24C02 EEPROM 与 FT4232H 的 93LC56BT 均需在 ATE 预烧录（分别用于 P1/P2 非可移除端口配置、CH A MPSSE 模式）。
- **工程级 DRC**：由 14 条降至 **7 条**：TARGET_CTRL 闭合了 `CTRL_GPIO0–3` 4 条与 `EXP_GPIO0–3` 4 条，并用 MCP23017 备用脚新增/闭合 `CTRL_BOOT0/BOOT1/CTRL_PWR_EN` 3 条；预期剩余 6 条为 `TARGET_EN/EXT_EN/EXT_RANGE_LOW` 3 与 `VTREF_SENSE/SOURCE_INT/SOURCE_EXT` 3，另 1 条疑为 U57 高密度标签区的网归属/新增预留网，因 EasyEDA 会话锁定无法导出最终工程网表定位，留待下一轮恢复后复核。当前 `sch gate --strict` 仍需等这些网和图签完成。
- **EasyEDA 保存与验证状态**：此前 CLI 写图签损坏了 8 页的 `Drawing-Symbol_A4` sheet 引用并导致 “保存失败”；已修复，18 页在会话掉线前通过 sheet 健康检查。TARGET_CTRL 新建后 `sch gate` PASS、`saved:true`、页面 `doc reload` 0 mismatch；随后 EasyEDA 窗口连接器因 macOS 会话锁定而离线，19 页最终 sheet/工程网表复核与 `TARGET_CTRL` 二次 reload 未能执行，已列为下一轮首项。修复后 18 页图签字段为空（仅 SERIAL_RS485 保留旧值），`missing-titleblock` 为非阻塞告警；详情与操作禁忌见 [hardware/README.md](hardware/README.md)。
- **PCB 机械/叠层基础**：180×120mm 板框、6 层（Inner1/2/4=PLANE、Inner3=SIGNAL）、4×M3（310mil≈7.87mm，8mm 目标取整）；尚未铺铜/导入原理图网络。
- 硬件说明见 [hardware/README.md](hardware/README.md)。当前原理图仍在开发中，未冻结；每完成一页运行 `sch gate`（非严格）并记录 `--strict` 剩余告警，同时更新 CHANGELOG。

## 控制固件与主机工具（首个里程碑）

- **RP2040 固件骨架**：[firmware/README.md](firmware/README.md)。Pico SDK 2.3.1 工程可构建 `firmware.elf` / `firmware.uf2`；与主机测试共用同一份 UDB-CTL JSONL 核心（`udb_core.c`），并有 85 项协议/命令测试 + 83 项驱动/板级 + 16 项 UI C 用例及 4 项健全性检查（合计 188 项）。已实现 `info`、目标/外供电源控制、`measure.read`、GPIO、`boot.set`、`reset.pulse`、`buzzer.beep`、`selftest`、`fault.clear` 与遥测的核心状态机和安全互锁；**MCP23017 U57、U33 INA226 以及 target/外供 INA226/INA228 测量通道路由已直接接入 `hal_pico.c`**（J12 ctrl GPIO0–3、按键上拉、BOOT/PWR 安全低默认，5ms 超时与目标断电懒重试；PD 0x41/10mΩ、target 0x40/10mΩ、外供高量程 0x44/10mΩ、低量程 0x45/1Ω，AVG_16 + 40ms 首次转换等待；target/ext 地址与分流值在页面落图前为临时值），`boot.set` 经 U57 GPA6/GPA7 驱动 BOOT0/1、`reset.pulse` 经 GPIO7 驱动 J12/SWD 共用开漏 nRESET（无 VTREF_CTRL 检测、BOOT 默认低电平）、`buzzer.beep` 经 GPIO16 PWM0A 驱动本地蜂鸣器（非阻塞定时、默认 2700Hz、无静音设置），`selftest` 提供 quick/full 部分自检（MCP/GPIO、按键/IN_C、四路 INA、20ms 蜂鸣器；SPI/I²C 回环、eFuse/SWO 未实现），并提供 100ms 周期/采样触发的 target/ext 软件过流锁存与 `fault`/`fault.clear`（无物理 eFuse/PTC）；本地 UI 模型/5×7 字体/文本渲染及 ST7789/SPI 行刷新、主循环 250ms 仪表盘任务已接入（Dashboard/Power/Measure/Keys/About/Settings 六页；50ms 按键轮询：MENU 切页并取消待确认，PWR/RST 需 3s 内二次按下确认，AUTO 量程模式切换（Settings 页循环背光 25/50/75/100%），BOOT 翻转 BOOT0；背光 PWM 20kHz；动作后 3s 屏上显示结果或错误码，撕裂控制未实现），但**尚未上板验证**；`udb_board` 组合层、真实电源级、目标 SWD/UART、更多 UI 页面与 CMSIS-DAP 仍未接入。
- **主机 `udbctl`**：[software/udbctl/README.md](software/udbctl/README.md)。Python 包 + CLI、JSONL 客户端/串口/外部进程传输、内置设备模拟器、CSV 遥测记录和 YAML 配方运行器；235 项 `unittest` 通过（含 17 项直接驱动固件宿主核心的互操作测试）。已支持 `boot set` / `reset pulse` / `buzzer beep` CLI 与 YAML 对应步骤，以及 `selftest`、`fault clear` 与模拟器/固件支持。当前为宿主机/模拟器验证，未在 UDB-1 硬件上运行。
- **协议对齐**：主机 CLI/模拟器已按固件 `udb_core.c` 校准：`measure.read` 采样数、`pd` 遥测通道、cycle 默认时间、错误帧 `id`、未知参数忽略等；可通过 `udbctl --device process --process-cmd firmware/build-host/udb_host` 直接驱动固件宿主核心。`sim.set`、输入源模型等为模拟器扩展；`fault.clear` 为共享命令，但模拟器按负载模型执行更严格的清除检查；串口硬件链路仍未验证。
- **MCU/TARGET_IO/TARGET_UART/TARGET_CTRL/UI 落图后的固件对齐**：`firmware/src/udb_pins.h` 已按 MCU 页更新（`TARGET_EN` 17、`EXT_EN` 18、`EXT_RANGE_LOW` 19、`VTREF_SENSE` 20、`SOURCE_INT` 21、`SOURCE_EXT` 22、`GPIO_EXP_BASE` 23、`SWDIO_OE_FWD` 6、`SWDIO_OE_REV` 29，以及 UART/SWD/I2C/UI/MCP_INT 宏）；MCP23017 U57 为 0x20、J12 ctrl 走 `PORT_B`（GPB0–3），GPA6/GPA7/GPB7 现分配为 `CTRL_BOOT0/CTRL_BOOT1/CTRL_PWR_EN`。`hal_pico.c` 已通过 I2C0（GPIO4/5，100kHz）接入 MCP23017 U57：ctrl GPIO0–3 读写、按键 GPA0–4 上拉、GPB4–6 输入、BOOT0/BOOT1/PWR_EN 上电拉低均已实现；`boot.set` 改写 GPA6/GPA7，`reset.pulse` 驱动 GPIO7（Q52/Q53，J12 与 SWD nRESET 共用）并在脉冲期间继续处理遥测；`buzzer.beep` 以 GPIO16 PWM0A（8 位 wrap、50% 占空比、2–4kHz）驱动 Q21/BZ1，非阻塞定时关闭并由 `info.buzzer` 反映状态；并按 INPUT_TELEMETRY 页将 U33 INA226（0x41、10mΩ、5000mA 上限）接入 `PD` 测量，target（U11 INA226 0x40、10mΩ、3A）与外供（高量程 U12 INA228 0x44、10mΩ、5A；低量程 U13 INA228 0x45、1Ω、50mA）按临时基线身份接入并按核心请求量程选择，器件缺失/未上电时仍返回 `E_HW`。`make -C firmware test` 188 项通过，Pico SDK 固件重新编译链接成功（ELF 961KB、UF2 154KB）；部分 `selftest` 已实现（quick：MCP/GPIO、按键/IN_C；full：四路 INA + 20ms 蜂鸣器；SPI/I²C 回环、eFuse/SWO 未实现）；target/ext 软件过流保护已实现（100ms 周期 + 采样检查，目标 > `ilim_ma`、外供 ≥5A，锁存 `fault` 并可 `fault.clear`；目标 >3A/外供 >5A 时测量先失效而不会锁存；无物理 eFuse/PTC）；ST7789 显示传输与 Dashboard/Power/Measure/Keys/About/Settings 六页已接入，GPIO12 20kHz PWM 背光（Settings 页 AUTO 在 25/50/75/100% 间切换）；50ms 按键轮询（MENU 切页并取消待确认，PWR/RST 需 3s 内二次按下确认，AUTO 量程切换/背光亮度，BOOT 翻转 BOOT0；动作后 3s 屏上显示结果或错误码）；PWR_EN 控制命令与目标 UART 后端尚未实现；无 VTREF_CTRL 检测、BOOT 默认低电平、J12/SWD 共用复位与蜂鸣器无静音设置为已知偏差；仍无上板验证。

## 仓库结构

```text
.
├── README.md               # 项目入口、当前发布、已确认决策
├── CHANGELOG.md            # v0.1 → v0.9.2 版本记录
├── FILES.md                # 完整文件索引（当前/历史/源码/图）
├── NOTICE.md               # 第三方资料、商标与使用边界
├── hardware/               # EasyEDA Pro 工程 UDB-1（19 页原理图 + PCB1）
├── firmware/               # RP2040 固件（Pico SDK）+ 宿主测试核心 / mock HAL
├── software/udbctl/        # 主机 CLI、串口/JSONL 客户端、模拟器、YAML 配方
├── docs/                   # 报告源 HTML、BOM/图生成脚本、构建说明
│   ├── report_v0.9.html
│   ├── mechanical_v0.9.2.html
│   ├── report.css
│   ├── gen_bom_v092.py
│   ├── gen_figures_v092.py
│   └── BUILD.md
├── out/                    # 生成的 PDF、BOM、图（当前 + 历史）
│   ├── UDB-1_升级基线_v0.9.pdf
│   ├── UDB-1_机械接口_v0.9.2.pdf
│   ├── UDB-1_关键BOM_v0.9.2.xlsx
│   └── figures/
└── research/               # 前期技术调研与参考链接
    └── refs/               # 第三方 datasheet / 应用笔记（参考）
```

## 构建 / 复现

当前交付物由脚本和本地打印流程生成：

```bash
# 生成当前 BOM（xlsx/csv）
python3 docs/gen_bom_v092.py

# 生成当前机械图 / UI 图（SVG + PNG）
python3 docs/gen_figures_v092.py
```

PDF 由 HTML 用 Microsoft Edge headless 打印 A4，再用 PyMuPDF 加页眉/页脚/书签/metadata；详细命令与第 01–08 节书签结构见 [docs/BUILD.md](docs/BUILD.md)。依赖 Python 3 + PyMuPDF + openpyxl；在 macOS 上已验证。

固件与主机工具：

```bash
# 固件宿主测试（188 项，含 83 项 INA226/INA228/MCP23017 驱动/板级与 16 项 UI C 用例；无需 Pico SDK）
make -C firmware test

# RP2040 构建（需要 Pico SDK 2.3.1 + 带 newlib 的 Arm GNU Toolchain）
make -C firmware firmware \
    PICO_SDK_PATH=/Users/yp/pico-sdk \
    PICO_TOOLCHAIN_PATH=/Users/yp/tools/arm-gcc-expanded/Payload
# → firmware/build/firmware.elf, firmware/build/firmware.uf2

# 主机 udbctl 测试（235 项，含 17 项固件互操作）与模拟器演示
cd software/udbctl && python3 -m unittest discover -s tests
python3 -m udbctl demo
```

本机 Homebrew `arm-none-eabi-gcc` 缺少 newlib，无法链接；须使用完整 Arm GNU Toolchain。细节与当前模拟/真实范围见 [firmware/README.md](firmware/README.md)。

一键自检（宿主机）：

```bash
make test      # 固件 188 项测试 + udbctl 235 项测试（含固件互操作）+ S0 spec 校验
make sanitize  # 固件宿主 188 项测试的 ASan/UBSan 版本（Apple clang；macOS 关闭 leak detection）
make check     # 再跑一遍 git diff --check
```

`make spec` 需要本机可用的 `easyeda` CLI（S0 spec 校验本身不需要 EasyEDA 窗口）。当前 S0 方案书校验为 `0 error / 0 warn`。

## 路线图

0. **已完成**：工程与机械基础、UI 页、SERIAL_RS232 / SERIAL_RS485 / SERIAL_BUS 三张串口页、USB_ISOLATION / INPUT_TELEMETRY / INPUT_GPIO_ISO 三页、输入受电/ORing/优先级/5V 电源四页、USB_HUB_BRIDGE / USB_BRIDGE / MCU / TARGET_IO(JTAG/SWD) 四页、固件/主机首个可测试里程碑与协议对齐。
1. **器件冻结**：2.0″ TFT（带 4 安装孔）/ 30W 模块 / 5V/8A / TPS22975 / ADM3491 / TXU + TCA39306 / 内部模式开关。
2. **原理图与网表**：先恢复 EasyEDA 会话并复核 TARGET_CTRL/19 页 sheet 与工程网表、定位第 7 条 DRC；然后完成 TARGET_POWER、EXT_POWER，消除剩余跨页告警，进入 PCB 网表导入/布局/铺铜。
3. **PCB / 结构**：按 v0.9.2 机械接口布线/装配；验证 RP2040 引脚预算、屏下器件 ≤8mm、顶面 <32mm。
4. **固件/主机联调**：接入已实现的 INA226/INA228/MCP23017 驱动，补电源级/显示按键等真实 HAL 驱动与 CMSIS-DAP；串口/I²C 总线地址和引脚需以冻结原理图为准。
5. **EVT**：30W/5V/8A 热、目标 2A 连续/3A 限流、5A 外供、1.2V TXU 时序、全双工/半双工、显示/UI、4×M3 外壳装配。

## 版本与许可

- 完整版本记录：[CHANGELOG.md](CHANGELOG.md)
- 完整文件索引：[FILES.md](FILES.md)
- 当前功能/UI 基线为 v0.9，机械接口为 v0.9.2；v0.9.1 仅保留作历史。
- 本仓库原创代码、脚本与设计文档采用 **MIT License**，见 [LICENSE](LICENSE)。
- 第三方 datasheet 与 trademark 说明见 [NOTICE.md](NOTICE.md)；`research/refs/` 下的第三方资料版权属于各自厂商，**不在 MIT 许可覆盖范围内**，仅供内部参考。
- 设计基线不等同于已打样/已认证产品；所有器件、价格、封装、安规与性能需以实时询价、数据手册和 EVT 为准。
