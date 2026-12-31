# 文件索引

- 许可证：[LICENSE](LICENSE)（MIT；第三方 datasheet 除外，见 [NOTICE.md](NOTICE.md)）。

> 当前机械接口为 **v0.9.2**；当前功能/UI 基线为 **v0.9**。v0.9.1 仅作历史。完整版本说明见 [CHANGELOG.md](CHANGELOG.md)。

## 当前发布

| 类型 | 文件 | 页数/行数 | 说明 |
|---|---|---|---|
| 功能/UI 基线 | [out/UDB-1_升级基线_v0.9.pdf](out/UDB-1_升级基线_v0.9.pdf) | 14 页 / 31 书签 | 2.0″ TFT、电源/1.2V/全双工升级 |
| 机械接口 | [out/UDB-1_机械接口_v0.9.2.pdf](out/UDB-1_机械接口_v0.9.2.pdf) | 5 页 / 10 书签 | 4×M3、3+2 香蕉、显示螺柱加高 |
| 关键 BOM | [out/UDB-1_关键BOM_v0.9.2.xlsx](out/UDB-1_关键BOM_v0.9.2.xlsx) · [CSV](out/UDB-1_关键BOM_v0.9.2.csv) | 34 行 | 含 4×M2.5 显示安装件 |
| UI 概念 | [out/figures/fig9a_ui_dashboard.png](out/figures/fig9a_ui_dashboard.png) · [SVG](out/figures/fig9a_ui_dashboard.svg) | — | 2.0″ TFT 仪表盘概念 |
| 机械图 | [out/figures/fig9b_mechanical_180x120.png](out/figures/fig9b_mechanical_180x120.png) | — | 4×M3、3+2 香蕉、2.0″ TFT |
| 显示侧视图 | [out/figures/fig9c_display_standoff_side.png](out/figures/fig9c_display_standoff_side.png) | — | 4×M2.5 铜柱、屏下限高/外壳顶面 |

## 源文件

| 内容 | 文件 |
|---|---|
| EasyEDA Pro 工程 | [hardware/UDB-1/UDB-1.eprj3](hardware/UDB-1/UDB-1.eprj3) |
| 硬件开发说明 | [hardware/README.md](hardware/README.md) |
| 整机设计评审与需求追溯（2026-12-31 快照） | [docs/DESIGN_REVIEW.md](docs/DESIGN_REVIEW.md) |
| 交接文档（2026-12-31） | [docs/HANDOFF.md](docs/HANDOFF.md) |
| PCB 叠层/隔离计划（提案） | [hardware/STACKUP.md](hardware/STACKUP.md) |
| 串口页连接清单 | [serial-rs232-connect.json](.easyeda/serial-rs232-connect.json) · [serial-rs485-connect.json](.easyeda/serial-rs485-connect.json) · [serial-bus-connect.json](.easyeda/serial-bus-connect.json) |
| USB/输入隔离连接清单 | [usb-isolation-connect.json](.easyeda/usb-isolation-connect.json) · [input-telemetry-connect.json](.easyeda/input-telemetry-connect.json) · [input-gpio-iso-connect.json](.easyeda/input-gpio-iso-connect.json) |
| 输入受电/ORing/优先级/5V 电源连接清单 | [power-input-connect.json](.easyeda/power-input-connect.json) · [power-oring-connect.json](.easyeda/power-oring-connect.json) · [input-priority-connect.json](.easyeda/input-priority-connect.json) · [power-5v-connect.json](.easyeda/power-5v-connect.json) |
| USB Hub/DFP 与 FT4232H 桥连接清单 | [usb-hub-bridge-connect.json](.easyeda/usb-hub-bridge-connect.json) · [usb-bridge-connect.json](.easyeda/usb-bridge-connect.json) |
| MCU 连接清单（RP2040/QSPI/MCP23017） | [mcu-connect.json](.easyeda/mcu-connect.json) |
| TARGET_IO 连接清单（JTAG/SWD/AUX） | [target-io-connect.json](.easyeda/target-io-connect.json) |
| TARGET_UART 连接清单（TTL UART0/1） | [target-uart-connect.json](.easyeda/target-uart-connect.json) |
| TARGET_CTRL 连接清单（J12/J14 部分） | [target-ctrl-connect.json](.easyeda/target-ctrl-connect.json) |
| MCU 选型、引脚与固件对齐说明 | [hardware/MCU_PLAN.md](hardware/MCU_PLAN.md) |
| RP2040 固件与宿主测试 | [firmware/](firmware/) · [README](firmware/README.md) |
| 主机 CLI / 模拟器 | [software/udbctl/](software/udbctl/) · [README](software/udbctl/README.md) |
| v0.9 报告源 | [docs/report_v0.9.html](docs/report_v0.9.html) |
| v0.9.2 机械接口源 | [docs/mechanical_v0.9.2.html](docs/mechanical_v0.9.2.html) |
| 样式 | [docs/report.css](docs/report.css) |
| v0.9.2 BOM 生成器 | [docs/gen_bom_v092.py](docs/gen_bom_v092.py) |
| v0.9.2 图生成器 | [docs/gen_figures_v092.py](docs/gen_figures_v092.py) |
| 构建说明 | [docs/BUILD.md](docs/BUILD.md) |

## 历史发布（out/）

| 版本 | PDF | BOM | 图 |
|---|---|---|---|
| v0.9.1 机械 | [机械接口 v0.9.1](out/UDB-1_机械接口_v0.9.1.pdf) | [BOM v0.9.1](out/UDB-1_关键BOM_v0.9.1.xlsx) | [fig9b（旧）](out/figures/fig9b_mechanical_180x120.png) |
| v0.9 | [升级基线 v0.9](out/UDB-1_升级基线_v0.9.pdf) | [BOM v0.9](out/UDB-1_关键BOM_v0.9.xlsx) | [fig9a](out/figures/fig9a_ui_dashboard.png) |
| v0.8 | [升级基线 v0.8](out/UDB-1_升级基线_v0.8.pdf) | [BOM v0.8](out/UDB-1_关键BOM_v0.8.xlsx) | [fig7a](out/figures/fig7a_input_power_isolated.png) |
| v0.7 | [修正基线 v0.7](out/UDB-1_修正基线_v0.7.pdf) | [BOM v0.7](out/UDB-1_关键BOM_v0.7.xlsx) | [fig7a](out/figures/fig7a_input_power_isolated.png) |
| v0.6 | [修订基线 v0.6](out/UDB-1_修订基线_v0.6.pdf) | [BOM v0.6](out/UDB-1_关键BOM_v0.6.xlsx) | [fig6a](out/figures/fig6a_host_power.png) · [fig6b](out/figures/fig6b_floorplan_160x110.png) |
| v0.5 | [详细设计基线 v0.5](out/UDB-1_详细设计基线_v0.5.pdf) | [BOM v0.5](out/UDB-1_关键BOM_v0.5.xlsx) | [fig5a](out/figures/fig5a_floorplan.png) |
| v0.4 | [方案 v0.4](out/UDB-1_通用调试板方案_v0.4.pdf) | — | fig4a/4b |
| v0.3 | [方案 v0.3](out/UDB-1_通用调试板方案_v0.3.pdf) | — | fig3a/3b |
| v0.2 | [方案 v0.2](out/UDB-1_通用调试板方案_v0.2.pdf) | — | fig2a/2b |
| v0.1 | [方案 v0.1](out/UDB-1_通用调试板方案_v0.1.pdf) | — | fig1a/1b |

> 注：v0.9.1 的机械图文件 `fig9b` 已被 v0.9.2 更新覆盖；v0.9.1 PDF 内嵌的是旧版图。历史版本中的图链接仍可用，但以对应版本 PDF 为准。

## 历史源文件

- 报告源：`docs/report.html`、`docs/report_v0.2.html` … `docs/report_v0.9.html`
- BOM 生成器：`docs/gen_bom_v05.py` … `docs/gen_bom_v092.py`
- 图生成器：`docs/gen_figures*.py`
- 机械源：`docs/mechanical_v0.9.1.html`、`docs/mechanical_v0.9.2.html`
- 全部图在 `out/figures/`（PNG + SVG）。

## 调研与参考

- 调研笔记：[research/system.md](research/system.md)、[research/probe.md](research/probe.md)、[research/serial.md](research/serial.md)。
- 第三方 datasheet / 应用笔记随仓库归档在 `research/refs/`：ISOUSB211、TI SDAA460 应用笔记、Microchip USB2517；来源链接见 [research/refs/README.md](research/refs/README.md)。版权属于各自厂商，仅供内部参考。
- 第三方名称/商标与再分发限制见 [NOTICE.md](NOTICE.md)。

## 固件与软件（2026-12-31 首个里程碑）

| 内容 | 位置 | 自检 |
|---|---|---|
| 固件公共核心 / JSON / HAL 接口 | [firmware/src/](firmware/src/) | 与宿主测试共用同一份 `udb_core.c`、`udb_json.c` |
| RP2040 HAL / USB-CDC 入口 | [firmware/src/hal_pico.c](firmware/src/hal_pico.c)、[firmware/src/main.c](firmware/src/main.c) | `firmware/build/firmware.elf`、`firmware.uf2`（未上板） |
| 本地 UI（模型/字体/ST7789） | [firmware/src/ui.h](firmware/src/ui.h)、[firmware/src/ui.c](firmware/src/ui.c)、[firmware/src/ui_font.h](firmware/src/ui_font.h)、[firmware/src/ui_st7789.c](firmware/src/ui_st7789.c)、[firmware/src/ui_app.c](firmware/src/ui_app.c) | 16 项 C UI 用例 + 2 项健全性；状态/六页格式化、5×7 字体、RGB565 文本、SPI1 行带写 GRAM、GPIO12 PWM 背光、250ms 刷新、五键本地动作、PWR/RST 二次确认与结果/错误码提示；面板未上板验证 |
| 宿主 mock HAL / 测试 | [firmware/host/](firmware/host/)、[firmware/tests/](firmware/tests/) | 188 tests OK（63 协议 + 4 目标控制 + 4 蜂鸣器 + 5 自检 + 5 故障 + 4 UI 动作 + 83 驱动/板级 + 2 驱动健全性 + 16 UI + 2 UI 健全性）；`selftest` 含按键/IN_C 掩码，target/ext 软件过流锁存与 `fault.clear` 通过；`make sanitize` 以 ASan/UBSan 重跑 188 项通过 |
| 主机 CLI / 客户端 / 服务器 | [software/udbctl/udbctl/](software/udbctl/udbctl/) | 235 tests OK（含 17 项固件互操作）；`boot set`/`reset pulse`/`buzzer beep` 与 YAML 对应步骤、`selftest`、`fault clear`、`python3 -m udbctl demo` 15 步通过 |
| 示例配方 | [software/udbctl/examples/](software/udbctl/examples/) | `sequence validate` / 模拟器运行 |

> 尚未在 UDB-1 硬件上验证；主机工具已按固件核心对齐共享协议，模拟器扩展与真实/模拟范围见各自 README。

## 命名约定

- `v0.X`：方案/架构基线；`v0.X.Y`：机械/补充修订。
- `out/` 为生成物；`docs/` 为源；`research/` 为调研。
- 当前机械接口：`UDB-1_机械接口_v0.9.2.pdf`；当前功能/UI：`UDB-1_升级基线_v0.9.pdf`；当前 BOM：`v0.9.2`（34 行）。
