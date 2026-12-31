# UDB-1 MCU 页规划（RP2040 + W25Q16JV + MCP23017）

状态：**已落图（2026-12-31，第 17 页 `MCU`）**。本文记录选型、引脚和固件改动；实现核对见文末“落图记录”。`TARGET_IO` JTAG/SWD/AUX、`TARGET_UART` 2×TTL UART 与 `TARGET_CTRL`（J12/J14 部分）已落图；`TARGET_CTRL` 还占用了 U57 的 GPA6/GPA7/GPB7 作为 BOOT0/BOOT1/PWR_EN 输出。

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

## 3. GPIO 映射（30/30 已用）

| GPIO | 引脚 | 信号/网络 | 说明 |
|---|---|---|---|
| 0/1 | 2/3 | RP_UART0_TX/RX | 经 TARGET_IO TXU 到目标 UART0 |
| 2/3 | 4/5 | RP_SWCLK/RP_SWDIO | CMSIS-DAP 目标 SWD（Pico debugprobe 约定） |
| 4/5 | 6/7 | ISO_I2C_SDA/SCL | I2C0，MCP23017 + 隔离遥测总线 |
| 6 | 8 | SWDIO_OE_FWD | TXU0101 前向 OE（高有效，10kΩ 下拉） |
| 7 | 9 | RP_nRESET | 目标复位，开漏驱动 |
| 8/9 | 11/12 | RP_UART1_TX/RX | 第二条 TTL UART |
| 10–15 | 13–18 | LCD_SCK/MOSI/BL/CS/DC/RST | SPI1 + 背光 PWM；若 RP2040 为 B0/B1 需按 E5 把 RST 改到 GPIO29 |
| 16 | 27 | BUZZER_CTRL | PWM0A；驱动 UI 页 Q21 |
| 17/18/19 | 28/29/30 | TARGET_EN/EXT_EN/EXT_RANGE_LOW | 高有效，复位弱下拉；电源级另加 10kΩ 下拉 |
| 20/21/22 | 31/32/34 | VTREF_SENSE/SOURCE_INT/SOURCE_EXT | 输入/检测，外部 10kΩ 下拉 |
| 23–26 | 35–38 | EXP_GPIO0–3 | J14 扩展，上电高阻 |
| 27/28 | 39/40 | MCP_INT_A/MCP_INT_B | MCP23017 中断，10kΩ 上拉 |
| 29 | 41 | SWDIO_OE_REV | TXU0101 反向 OE（高有效，10kΩ 下拉）；释放了原 SWO 占用的 GPIO6 |

目标侧网络（`SWDIO/SWCLK/SWO/nRESET/UART0_TX/RX/UART1_TX/RX`）与 RP2040 侧 `RP_*` 网络在 TARGET_IO 页经电平转换后分开，不能直接用同一网络名。SWO 按 v0.8 基线只进 FT4232H CH B RXD；RP2040 不再接 SWO，GPIO6 改作 SWDIO 前向 OE。

## 4. 固件/文档改动清单（已按本表完成）

`firmware/src/udb_pins.h` 现有占位值全部冲突，需改为：

- `SOURCE_INT 2→21`、`SOURCE_EXT 3→22`、`VTREF_SENSE 4→20`、`TARGET_EN 5→17`、`EXT_EN 6→18`、`EXT_RANGE_LOW 7→19`、`GPIO_EXP_BASE 8→23`。
- 新增 UART0(0/1)、TGT_SWCLK(2)/TGT_SWDIO(3)、I2C0(4/5)、SWDIO_OE_FWD(6)、TGT_nRESET(7)、UART1(8/9)、LCD(10–15)、BUZZER(16)、MCP_INT_A/B(27/28)、SWDIO_OE_REV(29) 宏。
- 板级配置：`ctrl_addr7=0x20`、`ctrl_port=UDB_MCP23017_PORT_B`；按键上拉/中断和 IN_C1–4 映射写进后续 I²C 后端；`hal_pico.c` 的使能/安全逻辑不变。
- 更新 `firmware/README.md` 中 MCP 地址/端口、IN_C 去向与 RP2040 引脚表；当前 firmware 的 CMSIS-DAP、UART、SPI/I²C 后端仍未上板实现，本页不改变这一事实。

## 5. 范围冻结与风险

- 本映射用满 30/30 GPIO。v0.8 的完整 UART 握手（RTS/CTS/DTR/DSR）、扩展口 SPI、J12 BOOT0/1/GOOD、TRIG 等约需再增加 25 个 GPIO，**一颗 MCP23017 不足以补齐**；首板建议冻结为“SWD（含 SWO→CHB RXD）+ 2×TX/RX + UI + I²C + ctrl GPIO + IN_C1–4 + EXP GPIO”，其余功能在后续版本或改前端方案。
- **RP2040-E5**：B0/B1 在繁忙 Hub 下 USB 设备枚举可能失败；必须确认 C2961140 到货是 B2（或按 Pico SDK workaround 并把 LCD_RST 移到 GPIO29）。本板 RP2040 正接在 GL852G P2，属 E5 触发拓扑，首板前必须核对批次。
- W25Q16JV 只有 2MB；若后续 UI 资源需要 8MB，可换同封装 W25Q64JVSSIQ（C179171，仍需确认 EasyEDA 库）。
- 裸 RP2040 为 QFN-56，需回流/热风与底部散热焊盘；装配难度高于 Stamp，应在 EVT 说明中标注。

## 6. 库与证据

- 已核实库内器件：RP2040 C2961140；MCP23017-E/SO C47023；W25Q16JVSSIQ C131025；ABM8-272-T3 C20625731；BOOTSEL/RUN 可用 UI 页同款轻触开关。
- 依据：RP2040 Datasheet（§1.4.1、§2.9–2.10、§2.16.1.1、§5.1、Tables 636–647、App. B.5）、Hardware Design with RP2040（§2.1–2.6）、W25Q16JV Rev.H、MCP23017 DS20001952D。详细核对记录来自 2026-12-31 的 RP2040 调研（RP2040 QFN 引脚、QSPI/USB/晶振/MCP 接线与 E5 说明）。

## 7. 落图记录（2026-12-31）

- `MCU` 页已建立并随后按 TARGET_IO/TARGET_CTRL 需求调整：现为 **34 器件 / 156 连接 / 67 网络 / 2 NC**，页面网表、check 与保存均通过；TARGET_CTRL 前（64 网络/153 连接/5 NC）版本经完整 gate 与 `doc reload` 验证，新增 U57 GPB7/GPA6/GPA7 三个网后最终 reload/工程网表复核因 EasyEDA 会话锁定待下一轮补验。
- 器件：U55 RP2040 QFN-56、U56 W25Q16JVSSIQ、U57 MCP23017-E/SO、Y3 ABM8-272-T3、SW6（BOOTSEL）、SW7（RUN）、J17（自用 SWD 3-pin）、R215/R216 27Ω USB、R217/R219/R221/R222/R223 10k、R218/R220 1k、C285/C286 15pF、C287–C302 去耦/1µF/10µF。U55 底部 GND 采用 10 单位短桩；顶部电源脚按网络用两条水平母线归并（+3V3 组 1/10/22/33/42/43/44/48/49，RP_1V1 组 23/45/50），各一个标签，避免 10 单位间距标签重叠。
- 未用引脚现仅剩 U57 NC11/NC14 两个（NC 数 5→2）；U57 GPB7（pin8）=`CTRL_PWR_EN`、GPA6（pin27）=`CTRL_BOOT0`、GPA7（pin28）=`CTRL_BOOT1`（GPA7/GPB7 为输出专用脚，正好用于 BOOT/PWR_EN 输出）。U55 GPIO29=`SWDIO_OE_REV`；J17.1=`RP_DBG_SWDIO`、J17.2=`RP_DBG_SWCLK`、J17.3=GND。网络数由 64 变为 67，连接数由 153 变为 156。MCU 页另用 GPA6/GPA7/GPB7 驱动 `TARGET_CTRL` 的 U68 TXU0304PW。
- 跨页闭合：UI 6×LCD + BUZZER_CTRL（共 7）、5×KEY、4×IN_C、`RP_USB_DP/DM` 已闭合；`TARGET_IO` 闭合 `JTAG_*` 6、`CHB_TXD/RXD` 2、`RP_SWCLK/RP_SWDIO/RP_nRESET` 3、`SWDIO_OE_FWD/REV` 2；`TARGET_UART` 闭合 `RP_UART0/1_TX/RX` 4；`TARGET_CTRL` 闭合 `CTRL_GPIO0–3` 4、`EXP_GPIO0–3` 4 及新接出的 `CTRL_BOOT0/BOOT1/PWR_EN` 3。工程 DRC：30→31（GPIO6/29 改 OE）→18（TARGET_IO）→14（TARGET_UART）→**7**（TARGET_CTRL）；预期剩余 6 条为 TARGET_EN/EXT_EN/EXT_RANGE_LOW ×3、VTREF/SOURCE ×3，另 1 条待 EasyEDA 会话恢复后定位。
- 固件已同步：`firmware/src/udb_pins.h` 改为本表 GPIO 映射（`TARGET_EN` 17、`EXT_EN` 18、`EXT_RANGE_LOW` 19、`VTREF_SENSE` 20、`SOURCE_INT` 21、`SOURCE_EXT` 22、`GPIO_EXP_BASE` 23、`SWDIO_OE_FWD` 6、`SWDIO_OE_REV` 29，并补充 UART/SWD/I2C/UI/MCP_INT 宏）；**`hal_pico.c` 已接入 I2C0（GPIO4/5，100kHz）与 MCP23017 U57**：ctrl GPIO0–3 经 GPB0–3 读写，按键 GPA0–4 上拉、GPB4–6 输入、GPA6/GPA7/GPB7（BOOT0/BOOT1/PWR_EN）上电拉低；5ms 事务超时与目标断电懒重试。`boot.set` 已实现（GPA6/GPA7 读改写锁存，默认低电平），`reset.pulse` 已实现（GPIO7 驱动 Q52/Q53 共用 nRESET；本页无 VTREF_CTRL 检测），`buzzer.beep` 已实现（GPIO16/PWM0A → R146 → Q21 → BZ1，非阻塞定时，默认 2700Hz、无静音设置），`selftest` 已实现（quick：MCP/GPIO、按键/IN_C 掩码；full：四路 INA + 20ms 蜂鸣器；SPI/I²C 回环等未实现），target/ext 软件过流锁存与 `fault.clear` 已实现（无物理 eFuse/PTC），UI 文本模型/5×7 字体/行渲染（`ui.c`/`ui_font.h`）以及 ST7789/SPI 传输、Dashboard/Power/Measure/Keys/About/Settings 六页、五键本地动作与 GPIO12 PWM 背光（`ui_st7789.c`/`ui_app.c`/`udb_core.c`；MENU 切页并取消待确认，PWR/RST 需 3s 内二次按下确认，AUTO 量程切换（Settings 页循环背光），BOOT 翻转 BOOT0；动作后 3s 屏上显示结果或失败错误码）已接入；同一 I2C0 上另接入 U33 INA226（0x41、10mΩ、AVG_16）作为 `PD` 输入测量，首个转换等待 40ms，负电流/超 5000mA 拒绝；target（U11 INA226 0x40、10mΩ/3A）与外供（U12 INA228 0x44、10mΩ/5A；U13 INA228 0x45、1Ω/50mA）也已按临时基线接入并按请求量程选择，待 TARGET_POWER/EXT_POWER 落图后对齐。`firmware/README.md` 更新 MCU 引脚表、MCP23017 U57 0x20 / ctrl port B、boot/reset/buzzer/selftest 命令与偏差说明。`make -C firmware test`（188 tests OK）与 Pico SDK 固件构建均通过（新增 `hardware_i2c`、`hardware_pwm`、`hardware_spi` 链接）；仍无上板验证，`udb_board`、PWR_EN 命令、更多 UI 页面与目标 SWD/UART 未接入。
- 风险不变：需确认 U55 到货为 B2 步进（RP2040-E5）；27Ω/15pF 与实际晶体/布局需首板复核；`TARGET_CTRL` 已闭合 CTRL/EXP 与 BOOT/PWR，但 TARGET_EN/EXT_EN/EXT_RANGE_LOW、VTREF/SOURCE 6 条仍为单端预留网，等待 `TARGET_POWER` 页；第 7 条与 19 页最终复核因 EasyEDA 会话锁定留待下一轮。
