# UDB-1 / Full-Featured Debug Console — 硬件工程

EasyEDA Pro 工程：[hardware/UDB-1/UDB-1.eprj3](UDB-1/UDB-1.eprj3)（git 友好的 `.eprj3` 文件夹格式）。

## 当前状态

- 工程：`UDB-1`，含 A4 原理图 8 页 + PCB1；PCB 已建立 180×120mm 板框、6 层叠层（内层均为 SIGNAL，待分层策略）和 4×M3 定位孔（310mil ≈ 7.87mm，由 8mm 目标取整）。
- S0 方案书：[.easyeda/s0-UDB-1.json](../.easyeda/s0-UDB-1.json)（`easyeda spec validate` 0 error）。
- 原理图页（逐页开发中；UI 页已完成并通过检查，其余页待开发）：

| 页 | 功能 | 主要器件/模块 |
|---|---|---|
| POWER_INPUT | 主机输入、PD 受电、LTC4359 优先、LM5176 5V/8A | J1/J2、CH224K×2、LTC4359×2、LM339、LM5176 |
| TARGET_POWER | 30W 隔离、3A eFuse、3A 选压、目标测量 | 30W 模块、TPS25947、TPS22975×3、LM66100、INA226 |
| EXT_POWER | 0–30V/5A 外供、自动量程、分流/保险/香蕉 | 高边开关、INA228×2、1Ω/10mΩ、BT1–BT5 |
| USB_ISOLATION | ISOUSB211、隔离遥测、主机/目标电源边界 | ISOUSB211、ISO1540、ISO7741、隔离模块 |
| USB_HUB_BRIDGE | GL852G、FT4232H、J3/J4、RP2040 Stamp | GL852G、FT4232H、RP2040、93LC56B |
| SERIAL | RS232、半/全双工 RS485/RS422、CH D 共用 | TRSF3243E、THVD1426、ADM3491、J10/J11 |
| TARGET_IO | JTAG/SWD/TTL/目标控制/扩展、1.2V 电平 | TXU、TCA39306、连接器 J5–J9/J12/J14/J15 |
| UI（已完成 v0.1） | 2.0″ TFT、5 键、蜂鸣器 | J16 1×8 显示座、SW1–SW5（MCP23017 内部上拉）、BZ1、Q21/D21、R146/R147、C160/C161 |

## 已完成页面

### UI 页（2026-12-31）
- 13 个器件、33 个网络；`sch check` 0 finding，`sch bridge-check` 0 bridge；`sch gate`（非严格）PASS。
- `sch gate --strict` 仅剩 12 条 DRC WARN：全部是本页跨页单端网络（5 个 KEY、6 个 LCD 信号、1 个 BUZZER_CTRL），待其他页连上后自然消除。
- 5 键采用 MCP23017 内部上拉，按键对地（低有效）；本页未放外部 10k 上拉，未放 SPI 串阻（EVT 按信号完整性再定）。
- PAGE 设计编号：R140–R147、C160–C161、Q21、D21；其他页可使用独立编号段。

## PCB 机械基础

- Board outline：`0,0 → 7086.6,4724.4 mil`（180×120mm），矩形，圆角待结构冻结。
- Stackup：6 层（Top / Inner1–4 / Bottom），内层暂全部 SIGNAL；v0.9.2 要求的主机/目标分裂地与电源层将在铺铜阶段按 S0 spec 处理。
- 4×M3：`pcb mount-holes --inset 315 --dia 126` 落位为 310mil（约 7.87mm，工具 10mil 网格取整；目标 8mm）；孔为 MULTI 层挖槽，`fill list --layer 12` 可见 4 个。
- PCB 尚未导入原理图器件/网络；待原理图完成后 `import-changes`。

## 设计/流程约定

- S0 决策见根 [README](../README.md) 的“已确认决策”；层数 6、手焊、单面布局、整板主机-目标隔离。
- 页序/电路说明/区框按 easyeda-agent 流程；每页过 `sch gate --strict --doc <页>` 后再提交。
- 开发中未完成页面不应当作已冻结交付；每次里程碑更新根 README / `CHANGELOG.md`。
- 原理图与 PCB 源文件是可读 JSON/文本；提交前运行 `easyeda sch save`，并用 `git status` 核对。

## 打开方式

EasyEDA Pro → 打开工程 → 选择 `hardware/UDB-1/UDB-1.eprj3`。easyeda-agent CLI（已装）可通过 `--project UDB-1` 操作当前窗口。
