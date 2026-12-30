# Full-Featured Debug Console (UDB-1) / 全功能调试台

**Full-Featured Debug Console (UDB-1)** — 单板、全 USB-C、整板隔离的 USB 调试 / 自动化 / 目标供电与测量板。

> GitHub: https://github.com/doubleloves/full-featured-debug-console
>
> [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

> **状态：设计基线阶段。** 功能/UI 基线 [v0.9](out/UDB-1_升级基线_v0.9.pdf) 与机械接口 [v0.9.2](out/UDB-1_机械接口_v0.9.2.pdf) 已冻结；尚未完成关键器件终选、原理图、PCB 和 EVT。当前文件可直接用于结构建模与下一步原理图输入。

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
- **S0 方案书**：`.easyeda/s0-UDB-1.json`（`easyeda spec validate` 通过）；8 个 A4 原理图页已建立，按模块分页，开始逐页开发。
- 页面：POWER_INPUT / TARGET_POWER / EXT_POWER / USB_ISOLATION / USB_HUB_BRIDGE / SERIAL / TARGET_IO / UI。
- **已完成页面：UI 页**（13 个器件、33 网络；`sch check` 0 finding、bridge 0；严格 gate 仅剩 12 条跨页单端网络 DRC WARN，待后续页连接）。
- **PCB 机械基础**：180×120mm 板框、6 层、4×M3（310mil≈7.87mm，8mm 目标取整）；原理图网络尚未导入。
- 硬件说明见 [hardware/README.md](hardware/README.md)。当前原理图仍在开发中，未冻结；每次完成一页会运行 `sch gate --strict` 并更新 CHANGELOG。

## 仓库结构

```text
.
├── README.md               # 项目入口、当前发布、已确认决策
├── CHANGELOG.md            # v0.1 → v0.9.2 版本记录
├── FILES.md                # 完整文件索引（当前/历史/源码/图）
├── NOTICE.md               # 第三方资料、商标与使用边界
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

## 路线图

1. **器件冻结**：2.0″ TFT（带 4 安装孔）/ 30W 模块 / 5V/8A / TPS22975 / ADM3491 / TXU + TCA39306 / 内部模式开关。
2. **原理图与网表**：输入/隔离电源、目标供电、外供 0–30V/5A、1.2V 电平转换、RS485/RS422、2.0″ TFT/背光；按 [docs/BUILD.md](docs/BUILD.md) 与现有基线更新。
3. **PCB / 结构**：按 v0.9.2 机械接口布线/装配；验证 RP2040 引脚预算、屏下器件 ≤8mm、顶面 <32mm。
4. **EVT**：30W/5V/8A 热、目标 2A 连续/3A 限流、5A 外供、1.2V TXU 时序、全双工/半双工、显示/UI、4×M3 外壳装配。

## 版本与许可

- 完整版本记录：[CHANGELOG.md](CHANGELOG.md)
- 完整文件索引：[FILES.md](FILES.md)
- 当前功能/UI 基线为 v0.9，机械接口为 v0.9.2；v0.9.1 仅保留作历史。
- 本仓库原创代码、脚本与设计文档采用 **MIT License**，见 [LICENSE](LICENSE)。
- 第三方 datasheet 与 trademark 说明见 [NOTICE.md](NOTICE.md)；`research/refs/` 下的第三方资料版权属于各自厂商，**不在 MIT 许可覆盖范围内**，仅供内部参考。
- 设计基线不等同于已打样/已认证产品；所有器件、价格、封装、安规与性能需以实时询价、数据手册和 EVT 为准。
