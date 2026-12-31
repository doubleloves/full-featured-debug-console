# UDB-1 MCU 页规划（RP2040 + W25Q16JV + MCP23017）

状态：设计规划，**尚未落图**。计划作为第 17 页 `MCU`，与 `TARGET_IO` 一起闭合当前工程剩余的 26 条跨页单端告警。本文只记录选型、引脚和固件改动，避免下一轮重复调研。

## 1. 选型与偏离说明

- v0.8 指定的 **Solder Party RP2040 Stamp 不在 EasyEDA 器件库内**。改用裸 **RP2040 QFN-56**（C2961140，EasyEDA symbol `f6b633d74c7843fb89b94c5490d3ed60`）+ **W25Q16JVSSIQ**（SOIC-8 208-mil，C131025）+ 12MHz 晶体 + BOOTSEL/SWD/去耦。功能架构（CMSIS-DAP v2、UDB-CTL USB CDC、2×TTL UART、UI、I²C/GPIO）不变；代价是增加 QFN-56 贴装与约 15 个外围器件。
- 只保留 **一颗 MCP23017-E/SO**（C47023，symbol `a861a34517e64d05b243ebd8a513dc74`），7-bit 地址 `0x20`（A0–A2 接地）。v0.8 的 U8/U9 双片方案在库内不必须，且本页 GPIO 预算只能用一颗；按键在 GPA0–4，J12 ctrl GPIO0–3 在 GPB0–3，IN_C1–4 放到 MCP 的 GPA5/GPB4–6，以保留 RP2040 GPIO。
- 由此固件必须把 `ctrl_port` 改为 **PORT_B**（`0x20`）；`udb_board` 已参数化，代码逻辑不用改，只需改板级配置与 `udb_pins.h`。

## 2. 最小硬件要点

### 电源/去耦
- `+3V3`：IOVDD(1/10/22/33/42/49)、USB_VDD(48)、ADC_AVDD(43)、flash VCC(8)、MCP VDD(9)，各 100nF；VREG_IN(44) 1µF；另加 10µF 本地 bulk。
- `VREG_VOUT(45)` = 1.1V → DVDD(23/50)，1µF 紧靠 45，DVDD 各 100nF；**不能把 DVDD 接 3.3V**。
- EPAD(57) → GND + 散热过孔；TESTEN(19) → GND；RUN(26) 10kΩ 上拉 + 100nF + 复位按键。

### QSPI flash / BOOTSEL
- RP2040: QSPI_SS_N(56)→/CS(1)、SCLK(52)→CLK(6)、SD0(53)→DI(5)、SD1(55)→DO(2)、SD2(54)→/WP(3)、SD3(51)→/HOLD(7)。
- Flash VCC(8)=+3V3 + 100nF，GND(4)=GND；/CS 10kΩ 上拉；BOOTSEL：/CS 节点经 1kΩ 按键到 GND（复位时按住采样）。Quad 模式下 /WP、/HOLD 变 IO2/IO3，不得接 3.3V 或作普通 GPIO。

### 12MHz 晶体与 USB
- 推荐 ABM8-272-T3（C20625731，3225 4-pad，CL=10pF，ESR=50Ω，±30ppm）：XIN(20)—pin1；XOUT(21)—1kΩ—pin3，pin3 经 15pF 到 GND，pin1 经 15pF 到 GND，pin2/4 到 GND。1kΩ 串联在 XOUT 侧，不可省略；不要套用 8pF 晶体的负载电容。
- USB：USB_DP(47)—27Ω—`RP_USB_DP`；USB_DM(46)—27Ω—`RP_USB_DM`（接 GL852G P2）；90Ω 差分，串阻靠近 RP2040。**不加外部 1.5kΩ 上拉/5.1kΩ**（RP2040 内部已有 1.5kΩ 级别上拉；此处不是 USB-C 受电端）。
- 自身 SWD：SWDIO(25)、SWCLK(24)、GND 引出 3-pin 烧录座（与目标 SWD 的 GPIO2/3 无关）；RUN 按键用于复位。

### MCP23017
- 地址 `0x20`；SDA(13)→`ISO_I2C_SDA`、SCL(12)→`ISO_I2C_SCL`（INPUT_TELEMETRY 已有 2.2k 上拉，不再重复）；VDD(9)=+3V3 + 100nF，VSS(10)=GND；RESET#(18) 经 10kΩ 到 +3V3；A0/A1/A2(15/16/17) 接地；NC 11/14 悬空。
- GPA0–4 = `KEY_PWR/KEY_RST/KEY_MENU/KEY_BOOT/KEY_AUTO`（按键到 GND，固件开内部上拉，UI 页无外部上拉）；GPA5 = `IN_C1`；GPB0–3 = J12 ctrl GPIO0–3；GPB4–6 = `IN_C2–4`；GPA7/GPB7 仅输出，NC。
- INTA(20)→GPIO27、INTB(19)→GPIO28，各 10kΩ 上拉到 +3V3；固件初期可轮询，中断能力留待后续。

## 3. 计划 GPIO 映射（29/30 已用）

| GPIO | 引脚 | 信号/网络 | 说明 |
|---|---|---|---|
| 0/1 | 2/3 | RP_UART0_TX/RX | 经 TARGET_IO TXU 到目标 UART0 |
| 2/3 | 4/5 | RP_SWCLK/RP_SWDIO | CMSIS-DAP 目标 SWD（Pico debugprobe 约定） |
| 4/5 | 6/7 | ISO_I2C_SDA/SCL | I2C0，MCP23017 + 隔离遥测总线 |
| 6 | 8 | RP_SWO | 目标 SWO 输入 |
| 7 | 9 | RP_nRESET | 目标复位，开漏驱动 |
| 8/9 | 11/12 | RP_UART1_TX/RX | 第二条 TTL UART |
| 10–15 | 13–18 | LCD_SCK/MOSI/BL/CS/DC/RST | SPI1 + 背光 PWM；若 RP2040 为 B0/B1 需按 E5 把 RST 改到 GPIO29 |
| 16 | 27 | BUZZER_CTRL | PWM0A；驱动 UI 页 Q21 |
| 17/18/19 | 28/29/30 | TARGET_EN/EXT_EN/EXT_RANGE_LOW | 高有效，复位弱下拉；电源级另加 10kΩ 下拉 |
| 20/21/22 | 31/32/34 | VTREF_SENSE/SOURCE_INT/SOURCE_EXT | 输入/检测，外部 10kΩ 下拉 |
| 23–26 | 35–38 | EXP_GPIO0–3 | J14 扩展，上电高阻 |
| 27/28 | 39/40 | MCP_INT_A/MCP_INT_B | MCP23017 中断，10kΩ 上拉 |
| 29 | 41 | SPARE | ADC3/PWM6B，保留给 TRIG/TGT_PWR_CTL/VBUS_DET 之一 |

目标侧网络（`SWDIO/SWCLK/SWO/nRESET/UART0_TX/RX/UART1_TX/RX`）与 RP2040 侧 `RP_*` 网络在 TARGET_IO 页经电平转换后分开，不能直接用同一网络名。

## 4. 固件/文档改动清单（实现 MCU 页时同步做）

`firmware/src/udb_pins.h` 现有占位值全部冲突，需改为：

- `SOURCE_INT 2→21`、`SOURCE_EXT 3→22`、`VTREF_SENSE 4→20`、`TARGET_EN 5→17`、`EXT_EN 6→18`、`EXT_RANGE_LOW 7→19`、`GPIO_EXP_BASE 8→23`。
- 新增 UART0(0/1)、TGT_SWCLK(2)/TGT_SWDIO(3)、I2C0(4/5)、TGT_SWO(6)、TGT_nRESET(7)、UART1(8/9)、LCD(10–15)、BUZZER(16)、MCP_INT_A/B(27/28) 宏。
- 板级配置：`ctrl_addr7=0x20`、`ctrl_port=UDB_MCP23017_PORT_B`；按键上拉/中断和 IN_C1–4 映射写进后续 I²C 后端；`hal_pico.c` 的使能/安全逻辑不变。
- 更新 `firmware/README.md` 中 MCP 地址/端口、IN_C 去向与 RP2040 引脚表；当前 firmware 的 CMSIS-DAP、UART、SPI/I²C 后端仍未上板实现，本页不改变这一事实。

## 5. 范围冻结与风险

- 本映射用满 29/30 GPIO。v0.8 的完整 UART 握手（RTS/CTS/DTR/DSR）、6 路 TXU 方向/OE、J14 SPI、J12 BOOT0/1/GOOD、TRIG 等约需再增加 25 个 GPIO，**一颗 MCP23017 不足以补齐**；首板建议冻结为“SWD + SWO + 2×TX/RX + UI + I²C + ctrl GPIO + IN_C1–4 + EXP GPIO”，其余功能在后续版本或改前端方案。
- **RP2040-E5**：B0/B1 在繁忙 Hub 下 USB 设备枚举可能失败；必须确认 C2961140 到货是 B2（或按 Pico SDK workaround 并把 LCD_RST 移到 GPIO29）。本板 RP2040 正接在 GL852G P2，属 E5 触发拓扑，首板前必须核对批次。
- W25Q16JV 只有 2MB；若后续 UI 资源需要 8MB，可换同封装 W25Q64JVSSIQ（C179171，仍需确认 EasyEDA 库）。
- 裸 RP2040 为 QFN-56，需回流/热风与底部散热焊盘；装配难度高于 Stamp，应在 EVT 说明中标注。

## 6. 库与证据

- 已核实库内器件：RP2040 C2961140；MCP23017-E/SO C47023；W25Q16JVSSIQ C131025；ABM8-272-T3 C20625731；BOOTSEL/RUN 可用 UI 页同款轻触开关。
- 依据：RP2040 Datasheet（§1.4.1、§2.9–2.10、§2.16.1.1、§5.1、Tables 636–647、App. B.5）、Hardware Design with RP2040（§2.1–2.6）、W25Q16JV Rev.H、MCP23017 DS20001952D。详细核对记录来自 2026-12-31 的 RP2040 调研（RP2040 QFN 引脚、QSPI/USB/晶振/MCP 接线与 E5 说明）。
