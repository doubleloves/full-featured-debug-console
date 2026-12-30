# 通用 USB 调试板系统架构调研备忘

2026-12-30。范围：主机侧、隔离、供电、BOM、可制造性。依据厂商数据手册/应用笔记；价格取自 TI/ADI 官网（1ku 或 1–99 档，未税，2026-12-30）。BOM 为 ±30–40% 量级估算；【待核实】表示未取得一手证据。

## 0. 推荐结论

1. **主机侧首选单 MCU：STM32H723/H743 USB HS 复合设备**（CMSIS-DAP v2、4×CDC、控制/测量接口）：单 USB-C、单 VID/PID，无 hub、无 FTDI 驱动依赖，BOM 最低且 HS 余量大；代价是复合 USB/CMSIS-DAP 固件。LPC55S69 的 USB 最高速率需按 NXP 手册核对，仅 FS 则不宜作 HS 主选。
2. **隔离选方案 A**：ISOUSB211 放在 USB-C 后，hub、主控、目标接口与目标供电/测量全在隔离侧。单屏障，JTAG/SWD 无需逐线隔离或双向 SWDIO 隔离，也无需 I²C 隔离；B 的隔离收发器/多路数字隔离器更贵、EMC 节点更多。
3. **目标供电默认 VTREF 检测 + 目标自供电**，限流供电选配。三路同时 500mA 合计 5.05W，在 USB 默认 500mA、5W 隔离模块下不可行，需 5V/3A 源 + ≥10W 隔离 DC-DC 或外置隔离 5V/3A。
4. **备选主机方案**：RP2040+FT4232H+TUSB2514B hub，复用 OpenOCD/FTDI 生态、固件风险低；代价是多两个枚举设备、驱动栈和约 US$8–12 物料。可作降级/快速方案，不作长期最优。

## 1. 主机侧比较

| 方案 | 枚举与驱动 | BOM/功耗 | 固件与风险 |
|---|---|---|---|
| 单 STM32H723/H743 HS 复合 | 单设备；CMSIS-DAP v2 为 WinUSB、v1 为 HID；CDC-ACM；Win10+ 用 usbser，WinUSB 需 INF/WCID；macOS/Linux 类驱动 | 最低；无 hub/FTDI；H723/H743 含 HS PHY；整机功耗待实测 | 工作量大：复合描述符、DAPLink/CMSIS-DAP、4 UART、RS485 DE、电源/电流控制、DFU；仅一套固件 |
| RP2040+FT4232H+TUSB2514B | 3 个设备（hub+2）；FT4232H 原生 VCP/D2XX 与 libusb/WinUSB，Windows/macOS 需 FTDI 或签名驱动；RP2040 仅 USB FS | 高约 US$8–12（FT4232H+hub+晶振/闪存）；功耗偏高 | 两套固件/驱动栈与 hub 枚举；JTAG 用 FTDI MPSSE 成熟、OpenOCD 生态好 |

FT4232H 为 HS/FS 兼容，四 UART，通道 A/B 可配 MPSSE（JTAG/SPI/I²C），UART 最高 12Mbaud，VCCIO 3.3V、I/O 5V 容忍，内置 1.8V LDO（[FT4232H DS](https://ftdichip.com/wp-content/uploads/2024/05/DS_FT4232H.pdf)、[FTDI 产品页](http://ftdichip.cn/Products/ICs/FT4232H.htm)）。RP2040 仅 USB 1.1 全速（[RP2040 DS](https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf)）。TUSB2514B 为四口 HS hub，上游支持 HS/FS，pin-strap 配置无需 EEPROM，单 3.3V、24MHz 晶振，USB2514B 为同类可替代料（[TI TUSB2514B](https://www.ti.com/product/TUSB2514B)、[Microchip USB251xB DS](https://ww1.microchip.com/downloads/en/DeviceDoc/00001692C.pdf)）。**建议先做单 MCU 原型；若 4 周内 CMSIS-DAP/复合描述符不稳定，再切 FT4232H 备选。**

## 2. 隔离：A（USB 隔离）vs B（逐接口隔离）

**A 推荐。** ISOUSB211 支持 HS/FS/LS、无需晶振、集成 3.3V/1.8V LDO，5700Vrms，CISPR 32 Class B，28-SSOP（[DS](https://www.ti.com/lit/ds/symlink/isousb211.pdf)）。本板：Side 1 朝 PC、由 USB VBUS 供电；Side 2 朝隔离侧 hub/MCU，需隔离 3.3V，VBUS2/V3P3V2 接隔离 3.3V、VCC2 由 3.3V 供内部 1.8V LDO。隔离偏置推荐 UCC33420（1.5W、3kVRMS、5V/300mA、低浪涌、CISPR 32 B，US$2.905@1–99）或 UCC33421（5kVrms/1.5W）；5W 级用 SN6505B+认证变压器或医疗级 5–6W 模块【具体模块的 2.5kV 加强绝缘认证待核实】。ISOUSB211 手册给 hub/主机方案用 SN6505B，EVM 含完整原理图/BOM（[UG](https://www.ti.com/lit/pdf/SBOU261)、[SDAA460](https://www.ti.com/lit/pdf/SDAA460)、[SLLA580](https://www.ti.com/lit/pdf/SLLA580)）。作为外设，VBUS 总电容须 ≤10µF（含隔离变换器反射电容），需软启动/限浪涌。

热/功耗是 A 的主要代价：HS 每侧约 13.5mA@5V + 96mA@1.8V，整片约 0.46W；内部 LDO 全用时片内耗散约 0.96W，外供 1.8V 可降至约 0.48W；隔离侧应外供 3.3V/1.8V 并散热。

FT4232H 在 FS 隔离后：手册明确 HS/FS 兼容、PHY 支持 FS Only；TUSB2514B 也支持 FS 上游，故协议上可置于 ADuM3160（仅 FS，2.5kVrms，US$5.09@1ku，[ADI](https://www.analog.com/en/products/adum3160.html)）之后，但整链降至 12Mbps，须验证 FS 配置/枚举；需 HS 则必须 ISOUSB211。ADuM3160 仅建议低成本 FS 版。

B 的代价：USB 侧非隔离，JTAG/SWD（含双向 SWDIO）、2×UART、RS232、RS485 逐路数字隔离器（ISO7741 2.25–5.5V、US$3.718@1–99/[DS](https://www.ti.com/lit/ds/symlink/iso7741.pdf)；ADuM1401 2.5kV、US$3.29@1k）加隔离 DC-DC；1.65–5.5V 目标在隔离 3.3V 后电平转换。RS232+RTS/CTS 用 ADM3252E（2Tx/2Rx、460kbps、2.5kV、isoPower，US$12.64@1k，[ADI](https://www.analog.com/en/products/adm3252e.html)）；RS485 用 ADM2582E（2.5kV、16Mbps、±15kV ESD、isoPower，US$9.26@1k，[ADI](https://www.analog.com/en/products/adm2582e.html)）。隔离 BOM 比 A 多约 US$15–25/套，目标供电/采样也需隔离；仅“各接口需独立地”或 USB 侧必须非隔离时选 B。

接地/ESD/EMC：A 仅一道屏障，USB 地与目标地在 ISOUSB211 下分开，目标地单点参考；目标供电不可来自非隔离侧。2.5kV 是器件耐压非系统认证：隔离带 ≥8mm、无铜、开槽；两侧连接器就近放 ESD/TVS（RS232/RS485 用 ±15kV TVS+共模扼流圈）；屏蔽壳经 RC 接 USB 侧地，目标侧接隔离地，Y 电容仅在 EMC 实测后加且须 2.5kV 额定。参考：ISOUSB211 EVM、ADI EVAL-ADuM4160EBZ（[UG-043](https://www.analog.com/media/en/technical-documentation/user-guides/EVAL-ADuM4160EBZ-UG-043.pdf)）、ST-LINK/V2-ISOL（2.5kV，[产品页参数待核实]）；RS232/485 参考 ADI 手册。

## 3. 供电树与目标供电

USB-C 仅作 5V sink：CC1/CC2 各 5.1kΩ Rd；VBUS/D+/D-/CC 加 ESD/TVS；入口用 TPS2596 eFuse（2.7–19V、0.125–2A、过压/电流监测，[DS](https://www.ti.com/lit/ds/symlink/tps2596.pdf)）或 PTC+TVS。USB-C 默认 USB2.0 500mA/USB3.0 900mA；1.5A/3A 需 CC 广播并由 UFP 检测，3A 还需 e-marked 线缆（[AN1953](https://ww1.microchip.com/downloads/en/Appnotes/00001953A.pdf)），不能假定任意口给 3A。

隔离侧：认证隔离 5V（SN6505B/变压器、UCC33420/21 或 5W 模块）→3.3V/1.8V buck，供 ISOUSB211 Side 2、hub、MCU、FT4232H/RP2040 与目标桥路。**5W 模块评估**：满载（5V/1A）按 80–88% 效率需输入约 1.14–1.26A@5V，加 Side 1 ISOUSB211 约 0.24W，超默认 500mA，需 1.5A/3A 源；仅板卡电子（估算 1.3–1.8W）实际输入约 0.3–0.45A，可用 500mA 口；加目标 5V/500mA 约 4W→约 0.95A；三路 500mA 合计约 1.5–1.65A，需 3A 源与 ≥10W 隔离电源。**5W 模块可支撑“板卡+单路/小电流目标”，不能支撑三路 500mA。**

**目标供电（选配）**：默认 VTREF 分压→ADC、目标自供电；仅确认 VTREF≈0（或显式许可）才开目标电源，硬件互锁优先。5V 轨用 TPS2553（2.5–6.5V、75mA–1.7A、反向 I/O 保护、软启动，US$1.062@1–99/[DS](https://www.ti.com/lit/ds/symlink/tps2553.pdf)）+ LM66100 理想二极管（5.5V/1.5A，[DS](https://www.ti.com/lit/ds/symlink/lm66100.pdf)）防倒灌；3.3V/1.8V 用 buck + TPS22916 负载开关（1–5.5V/2A，[DS](https://www.ti.com/lit/ds/symlink/tps22916.pdf)）+理想二极管；500mA 不用 LDO；每轨用 INA226（36V、16-bit、I²C、16 地址、Alert，US$2.273@1–99/[DS](https://www.ti.com/lit/ds/symlink/ina226.pdf)）监测，成本敏感用 INA219/INA180；eFuse/限流开关+TVS 承担反接/过流，热关断+故障上报。**默认不供电；全配版配 5V/3A 辅助输入与 ≥10W 隔离变换后才开放三路 500mA；外接适配器须经隔离变换或本身为认证隔离源。**

热：5V→3.3V/500mA 的 LDO 耗散 0.85W，5V→1.8V/500mA 耗散 1.6W，须 buck；ISOUSB211 自身 0.5–0.96W，整板无目标约 2–3W，密闭小壳须散热评估。JTAG 1.65–5.5V 在 A 中由隔离侧 3.3V 经 VTREF 电平转换器（如 SN74LVC8T245，1.65–5.5V）；SWDIO 需方向控制，JTAG 不宜用弱驱动自动方向转换。

## 4. BOM、PCB、可测试性与合规

| 版本（不含外壳/线缆/组装测试/认证/NRE，USD） | 1 套 | 10 套 | 100 套 |
|---|---:|---:|---:|
| 基础版（非隔离、单 MCU、含接口收发器与保护、无目标供电） | 45–65 | 38–50 | 28–40 |
| 隔离版（方案 A：ISOUSB211 + 2.5kV 隔离 5W 级电源，无目标供电） | 75–105 | 62–85 | 48–68 |
| 全配版（A + 三路限流/理想二极管/INA226×3 + 3A 辅助输入 + ≥10W 隔离） | 130–190 | 105–150 | 85–120 |

按单 MCU 主机侧估算；FT4232H+RP2040+hub 再加约 US$8–12（100 套）。隔离 A 增量约 US$25–35（1 套）、B 约 US$40–55；200 套以上建议年度议价。若 10W 医疗级隔离模块价格高，全配版上探 +US$15–30。以上为量级，不是报价。

**PCB**：建议 6 层（4 层仅建议 FS 低成本版）；USB HS 90Ω 差分、等长、少过孔；USB-C 与目标连接器分置两侧，隔离带 ≥8mm、无铜、开槽，ISOUSB211/隔离电源跨接在屏障上；隔离 DC-DC 输入/输出 π 滤波；目标连接器（20-pin JTAG、2×UART、DB9、RS485 端子）集中在一侧，ESD 器件贴连接器；4×M3 安装孔、连接器避开孔位；尺寸约 100×140mm、高 <25mm（含 USB-C 沉板与插拔空间）。**测试/制造**：VBUS、5V、3.3V、1.8V、三路目标电压、VTREF、ISO_GND/USB_GND、各 UART/RS485/RS232、JTAG/SWD、BOOT、电流采样输出均留测试点；自检包括 USB 枚举、UART/RS485/RS232 回环、目标电压 ADC 与 INA226 零点/量程校准、过流/反接模拟、固件 CRC；DFU：单 MCU 保留 STM32 ROM DFU/BOOT 按键+USB DFU，FT4232H 方案保留 RP2040 BOOTSEL 与 EEPROM 烧录；丝印标清电压范围、隔离符号、引脚 1、版本/序列号，故障与电源 LED。**合规**：CE 需 EMC 指令 2014/30/EU 与 RoHS 2011/65/EU 自声明，FCC 走 Part 15 Subpart B 无意辐射体（SDoC/测试）；USB-C/Type-C 若申请 USB-IF 标志需 USB-IF 测试；5V 供电不触发 LVD，但外接适配器需自身认证；2.5kV 组件隔离不是整机安规认证，若目标可能接市电需另行做绝缘配合评估。

## 5. 三大风险与待确认

1. **供电预算/5W 模块**：5W 模块满载即 1.2A@5V，且三路 500mA+板卡超过 5W；存在主机口限流/掉电、USB 合规与热风险。对策：默认自供电、辅助 5V/3A、3A eFuse/PD 检测、10W+ 隔离或外置隔离源。
2. **HS USB 隔离 + EMC/热**：480Mbps 过隔离、5W 隔离 DC-DC 的共模噪声、ISOUSB211 0.5–0.96W 自热；可能需多次改板/预兼容测试。对策：ISOUSB211 官方 EVM 布局、低 EMI 电源（UCC33420/SN6505B+认证变压器）、外供 1.8V、隔离带开槽与 EMC 预扫。
3. **固件/驱动与调试兼容性**：单 MCU 复合设备的 WinUSB INF、多 CDC 端口、CMSIS-DAP/JTAG 时序及 1.65–5.5V 电平转换；FT4232H 方案的两套驱动/三设备枚举。对策：尽早做单 MCU 复合枚举与 CMSIS-DAP 样机；保留 FT4232H+hub 备选；Windows/macOS/Linux 三平台验证；FS 隔离兼容性样机确认。
4. **待确认**：是否需要 USB HS / JTAG >10–15MHz？三路目标供电是否同时、是否需 500mA？TTL UART 是否需要 RTS/CTS？隔离要求是器件级 2.5kVrms 功能隔离还是系统安规（工作电压、污染等级、外壳）？目标侧是否需要 SPI/I2C/GPIO 扩展及多少路？CE/FCC 目标市场、是否打 USB-IF 标志、年产量与固件团队排期。

## 参考链接

1. TI, ISOUSB211 datasheet: <https://www.ti.com/lit/ds/symlink/isousb211.pdf>
2. TI, ISOUSB211DPEVM user guide (SBOU261): <https://www.ti.com/lit/pdf/SBOU261>
3. TI, Powering the ISOUSB211 (SDAA460): <https://www.ti.com/lit/pdf/SDAA460>
4. TI, Protect your Designs with Low-Emissions USB 2.0 Isolators (SLLA580): <https://www.ti.com/lit/pdf/SLLA580>
5. TI, ISOUSB211 product/price: <https://www.ti.com/product/ISOUSB211>
6. TI, UCC33420 datasheet: <https://www.ti.com/lit/ds/symlink/ucc33420.pdf>；UCC33421: <https://www.ti.com/product/UCC33421>
7. TI, ISO7741 datasheet: <https://www.ti.com/lit/ds/symlink/iso7741.pdf>
8. TI, TUSB2514B: <https://www.ti.com/product/TUSB2514B>
9. Microchip, USB251xB/xBi datasheet: <https://ww1.microchip.com/downloads/en/DeviceDoc/00001692C.pdf>
10. FTDI, FT4232H datasheet: <https://ftdichip.com/wp-content/uploads/2024/05/DS_FT4232H.pdf>；产品页: <http://ftdichip.cn/Products/ICs/FT4232H.htm>
11. Raspberry Pi, RP2040 datasheet: <https://datasheets.raspberrypi.com/rp2040/rp2040-datasheet.pdf>
12. ST, STM32H723/733: <https://www.st.com/en/microcontrollers-microprocessors/stm32h723-733.html>；STM32H723ZG datasheet: <https://www.st.com/resource/en/datasheet/stm32h723zg.pdf>
13. ADI, ADuM3160: <https://www.analog.com/en/products/adum3160.html>；EVAL-ADuM4160EBZ UG-043: <https://www.analog.com/media/en/technical-documentation/user-guides/EVAL-ADuM4160EBZ-UG-043.pdf>
14. ADI, ADM3252E: <https://www.analog.com/en/products/adm3252e.html>；ADM2582E: <https://www.analog.com/en/products/adm2582e.html>；ADM3251E: <https://www.analog.com/en/products/adm3251e.html>；ADuM1401: <https://www.analog.com/en/products/adum1401.html>
15. TI, TPS2553: <https://www.ti.com/lit/ds/symlink/tps2553.pdf>；TPS2596: <https://www.ti.com/lit/ds/symlink/tps2596.pdf>；LM66100: <https://www.ti.com/lit/ds/symlink/lm66100.pdf>；TPS22916: <https://www.ti.com/lit/ds/symlink/tps22916.pdf>
16. TI, INA226: <https://www.ti.com/lit/ds/symlink/ina226.pdf>；INA219: <https://www.ti.com/lit/ds/symlink/ina219.pdf>；INA180: <https://www.ti.com/lit/ds/symlink/ina180.pdf>
17. Microchip, AN1953 Introduction to USB Type-C: <https://ww1.microchip.com/downloads/en/Appnotes/00001953A.pdf>
18. USB-IF, USB Type-C Cable and Connector Specification: <https://www.usb.org/document-library/usb-type-cr-cable-and-connector-specification-release-21>；USB 2.0 Specification: <https://www.usb.org/document-library/usb-20-specification>
19. FCC Part 15 Subpart B: <https://www.ecfr.gov/current/title-47/chapter-I/subchapter-A/part-15/subpart-B>；EMC Directive 2014/30/EU: <https://eur-lex.europa.eu/eli/dir/2014/30/oj>
