from pathlib import Path
import csv
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
OUT=Path('out'); OUT.mkdir(exist_ok=True)
rows=[
('隔离核心','U6','ISOUSB211DPR','ISOUSB211DPR',1,'28-SSOP','HS/FS/LS 480Mbps；5kVrms；隔离侧优先外供 3.3V/1.8V 降自热','TI 单源，需提前备货','高'),
('USB Hub','U1','GL852G-60 4 口 HS Hub','GL852G-60（SSOP-28，12MHz）',1,'SSOP-28（209mil）','4 口 HS/FS/LS，MTT；内置 5V→3.3V 与 3.3V→1.8V LDO；默认 mask ROM，无需 EEPROM；P1–P4 全部使用','FE1.1s 等 SSOP-28 HS Hub（需重新验证/改板）','高'),
('USB 桥','U2','FT4232H（LQFP-64）','FT4232H LQFP-64（优先大封装）',1,'LQFP-64','CH A MPSSE→JTAG；CH B UART→SWO/辅助 UART；CH C→RS232；CH D→RS485；需 93LC56B 配置','无 pin-to-pin 二供；需提前打样','高'),
('配置 EEPROM','U3','93LC56B','93LC56B',1,'SOIC-8 / TSSOP-8','保存 FT4232H 通道模式/描述符配置','Microchip 同族；需核对时序','中'),
('探针 MCU 模块','U4','RP2040 Stamp 预焊模块','RP2040 Stamp（Solder Party，1×1 inch）',1,'25.4×25.4mm 半孔模块','预焊 RP2040 + 8MB Flash + 12MHz + 3.3V LDO；USB 引出；所有 GPIO 引出；按 2mm 半孔/排针焊接到载板','可选其他引出 USB/GPIO 的 RP2040 半孔模块（需核对引脚）','高'),
('GPIO 扩展','U8,U9','MCP23017 ×2','MCP23017-E/SS（SOIC-28 优先）',2,'SOIC-28','按键/LED/蜂鸣器、电源使能、自动量程旁路、慢速目标控制 I/O','MCP23017 同族','中'),
('PD 受电','U14,U15','CH224K ×2','CH224K（候选，SOP/ESSOP 大封装；封装/后缀待核实）',2,'SOP-8 / ESSOP-10（待确认）','J1 DATA+PD 与 J2 PD POWER 各一路；CC 协商 PD，优先请求 15V/3A；D+/D− 不参与','如 9/12V 回退不足，需评估带 I²C 的 PD sink（会增 QFN 风险）','高'),
('输入优先/理想二极管','U34,U35,Q4–Q6,U36,U38','LTC4359 ×2 + 3× N-MOS + LM339 + SN74LVC1G08','LTC4359（MSOP-8/SO-8）；30V N-MOS（SO-8/DPAK）；LM339（SOIC-14）；SN74LVC1G08（SOT-23-5）',1,'MSOP/SO-8 + SOIC-14 + SOT-23','DATA 路 LTC4359 单 N-MOS 常开；PD POWER 路背靠背 N-MOS 由 LM339 比较器（DATA<8.5V、PD>4.5V）经 AND 控制 SHDN；上电默认使能 PD 路；无 LTC4417 的 256ms 窗口','LTC4417 方案已废弃；P-MOS 方案需重新验证','高'),
('5V/8A 升降压','U37,Q7–Q10,L2','LM5176 + 4× N-MOS + 8A 电感','LM5176（HTSSOP-28 优先）+ 40V N-MOS（SO-8/DPAK）+ 8A 级电感',1,'HTSSOP-28 + SO-8/DPAK + 电感','5–15V 输入 → 5V/8A（40W）；为 30W 隔离模块预留输入裕量；输入/输出电流限、UVLO/软启按手册；5V-only 源不能满载','TPS55288（QFN，仅当接受更小封装）','高'),
('目标/逻辑电源','U16–U18','3.3V/3A、1.8V/3A、1.8V_AUX','3A/4A SO-8/HTSSOP 候选 ×2；1.8V LDO 大封装候选',1,'SO-8/HTSSOP ×2 + SOT-223/其他','3.3V/1.8V 目标档支持 2A 连续/3A 限流；1.8V_AUX 供 ISOUSB211/TTL 参考；热按 30W 预算','3A/4A 同族；LDO 可选 TPS7A 系列','中'),
('目标 eFuse','U10','TPS25947','TPS25947（3A 限流设定）',1,'QFN（需核对）','5V 输入侧 2.7–23V；反接/反向阻断；3A 限流；1.8V 输出不直接串 eFuse；eFuse 为小封装例外','TPS25947 同族；如需全大封装可改分立 P-MOS+PTC（需重新验证限流）','中'),
('目标电流监测','U11','INA226','INA226AIDGSR',1,'VSSOP-10','目标输出 10mΩ；I²C 0x40；2A 连续/3A 限流；与 INA226 81.92mV 量程匹配','INA226 同族','中'),
('输入电流监测','U33','INA226','INA226AIDGSR',1,'VSSOP-10','LTC4359 公共输出（5–15V）总输入 V/I/P；10mΩ；I²C 0x41；经 ISO1540 隔离到 RP2040；配合 C1–C4 识别当前源','INA226 同族','中'),
('隔离遥测/主机电源','U39–U41','ISO1540 + ISO7741 + 主机侧 3.3V LDO','ISO1540（SOIC-8）；ISO7741（SOIC-16）；3.3V LDO（SOT-23/SOT-223）',1,'SOIC + SOT','U33 I²C 经 ISO1540 到 RP2040 I2C0；LM339 C1–C4 经 ISO7741 到 RP2040 GPIO；主机 3.3V LDO 由 5V 母线供电；隔离侧 3.3V 供 RP2040/ISO 侧2','TI ISO1540/ISO7741；LDO 可选 TPS7A 系列','高'),
('外供电流监测','U12,U13','INA228 ×2','INA228AIDGSR',2,'VSSOP-10','高量程 0–5A（10mΩ）与低量程 0–40mA（1Ω）各一颗；85V；20-bit','无 pin-to-pin 二供','高'),
('隔离 USB-C 限流','U21,U22','TPS2553 ×2','TPS2553DBVR',2,'SOT-23-6','2× 隔离 USB-C DFP 5V/500mA；FAULT→RP2040；CC Rp 56kΩ','TPS2552/2553 同族','中'),
('目标选压/防倒灌','U23–U26','高电流负载开关 ×3 + LM66100','TPS22975（5.7V/6A，SON 8-pin 2×2mm，带散热焊盘）×3；LM66100',1,'SON 8-pin 2×2mm（带散热焊盘）','1.8/3.3/5V 选一，支持 2A 连续/3A 限流；先断后合/QOD；目标输出理想二极管；TPS22918 2A 不再适用；SON 2×2 为小封装例外，需热风/散热焊盘','同族；需核对 QOD/上升时间/热','中'),
('串口收发器','U19,U20,U44','TRSF3243E + THVD1426 + ADM3491','TRSF3243E（SSOP-28）；THVD1426（半双工自动方向）；ADM3491（全双工 10Mbps，SOIC-14）',1,'SSOP-28 + SOIC-14','RS232 全 9 线；CH D 共用 5-pin RS485/RS422 端子；半双工自动方向（THVD1426）或全双工 RS485/422（ADM3491）二选一，模式开关切换；不能同时','ADM3491/THVD1426 同族；全双工 10Mbps','中'),
('RS485/RS422 模式选择','SW9','全双工/半双工硬件模式选择','多刀双掷（≥6 刀）或两块 4PDT 联动；或 6 位跳线块',1,'2.54mm/面板','同时切换 CH D TXD/RXD 与 5-pin 端子；未选收发器断开/禁用；仅断电切换；不能同时使用；不能由软件切换','多刀开关/跳线块','中'),
('自动量程','U27,Q1','TLV3501 + 旁路 N-MOS','TLV3501 候选；CSD18540Q5B 候选',1,'SOT-23-5/8 + SON 5×6','30/20mA 迟滞；1Ω+50mA 保险低量程支路与旁路 MOSFET 并联；EVT 做失效/短路测试','需按响应/功耗/成本比较','高'),
('外供高边开关','Q2,Q3,U28','0–30V/5A 高边通断 + 驱动','背靠背 MOSFET（SO-8/DPAK，5A 级）+ 高边驱动（30V+ / 5A 级）',1,'SO-8/DPAK + 驱动','软件 power cycle；反接/反向阻断；TVS；输入 0–30V 仅测量/通断，不供板卡；5A 热/压降需验证','待原理图验证；30V 以上额定/5A','高'),
('30W 隔离模块','U7','30W 5V→5V/6A 隔离模块','5V 输入/5V 6A 输出、3kVrms 级；具体型号待确认',1,'DIP/模块','输入来自 5V/8A 母线；模块负载为目标 2A/3A + 2×隔离 USB-C（15W/20W）；含板卡总输入 18W/23W；确认尺寸/效率/认证/EMC','第二来源需同封装/规格','高'),
('VIO 选择','SW6–SW8','6 选 1 DIP 开关（1.2/1.8/2.5/3.3/5/EXT）','6-position DIP / jumper block',3,'2.54mm DIP','UART0/UART1/扩展口各自独立；增加 1.2V/2.5V；默认 EXT；仅断电切换；不输出 VCC','6 位拨码/跳线座','中'),
('1.2V/2.5V VIO 电源','U46,U47','1.2V/0.5A、2.5V/0.5A LDO','低噪声 LDO（SOT-23/SOT-223 候选）',2,'SOT-23/SOT-223','供 TTL UART/扩展口 1.2V/2.5V VIO 档；只作电平参考，不向目标供电；热/噪声按手册','可选 1.2V/2.5V 模块/外部参考','中'),
('1.2V 电平转换（TXU）','U45–','TXU0101/0104/0304（约 15 颗）','TXU0101（SOT-23-6）；TXU0104（TSSOP-14）；TXU0304（TSSOP-14）',15,'SOT-23-6 / TSSOP-14','1.1–5.5V；JTAG/SWD/TTL/目标控制/扩展口；SWDIO/GPIO 双向用 OE 方向控制；1.2V 时序降额；具体数量按原理图冻结；1.2V 仅接口电平，不向目标供电','TI TXU 系列（需核对封装/库存）','高'),
('I²C 1.2V 电平转换','U48,U49','TCA39306 ×2（低/高两条路径）','TCA39306（VSSOP-8/SOT-23-8 优先）',2,'VSSOP-8/SOT-23-8','扩展口 I²C 1.2–5.5V、1MHz；单颗固定方向不能同时覆盖 1.2V 与 5V 目标：LOW 路径 VREF1=目标(1.2–3.3V)/VREF2=3.3V，HIGH 路径 VREF1=3.3V/VREF2=目标(5V)；EN 互斥、未选高阻；目标侧上拉到 VIO_EXT；小封装例外','TCA39306 同族；双路径需 SW10 档位','中'),
('I²C 范围选择','SW10','LOW 1.2–3.3V / HIGH 5V 档位','2 位拨码/跳线块',1,'2.54mm','与两颗 TCA39306 的 EN 互斥；默认 LOW；VIO=EXT 时按目标实际电平选择；切换前断电','2 位跳线','中'),
('电平/ESD（非 1.2V /开漏）','U29–U32,D1–','LVC1T45/LVC1G07 + TVS','SN74LVC 系列；TVS',1,'TSSOP/SOT-23','开漏 nRESET/PWR_EN/nTRST/nSRST 等与 TVS；1.2V 推挽通路已由 TXU 覆盖；具体数量按原理图冻结','TI SN74LVC 系列','中'),
('精密分流/保护','R1–R3,F1–F3','1Ω / 10mΩ 分流；PTC 4A hold；50mA/5A 保险','1Ω 0.1% 2W；10mΩ 0.5–1% 3–5W；PTC 4A hold；5A 保险；TVS',1,'2512；按安规','低量程 1Ω+50mA；高量程与目标 10mΩ；目标 PTC 4A hold（eFuse 3A 主保护，避免 2A 连续热降额误跳）；5A 路径 5A 香蕉/开关/保险','需按脉冲/认证要求选型','高'),
('连接器/端子','J1–J15,BT1–BT5','4× USB-C + JTAG20 + SWD10 + SWD4 + 2×TTL UART + DB9 + 5-pin RS485/RS422 + 2×6 + 2×10 + 2-pin + TRIG + 5×4mm 香蕉（3+2 两排）','180×120 手工友好：TTL UART 1×8、SWD4 1×4、香蕉 2 排（3+2，10mm 间距）；RS485/RS422 5-pin',1,'按引脚表','USB-C 16-pin（3A 触点）；4×M3；5A 香蕉；2 排香蕉约 30×20mm 包络；连接器高度/伸出量待结构确认','多来源','中'),
('本地 UI','DS1,SW1–SW5,BZ1','2.0″ IPS TFT 240×320；5 按键；蜂鸣器','2.0″ IPS TFT 240×320（ST7789V，SPI，3.3V，8-pin 2.54mm 排针，无触摸，横向安装）；轻触；3.3V SMD 蜂鸣器',1,'模块/贴片','顶面；SPI1/PIO 优先，扩展 SPI0 不变；背光 N-MOS/PWM；ST7789 内置 GRAM、局部刷新；5 键在屏外；屏由 4×M2.5 铜柱加高；开窗/开孔待结构；保留 5 键+蜂鸣器','通用 2.0″ 240×320 IPS TFT 模块；需核对模块尺寸/排针/背光电压','低'),
('显示安装件','—','4×M2.5 铜柱/螺钉（H=10mm 默认）','M2.5 铜柱（黄铜/尼龙）+ 螺钉/垫片；2.0″ TFT 模块带 4 安装孔或转接框',1,'M2.5','屏高 H=10mm 默认（8–15mm 可调）；H=屏下最高件+2mm；屏下器件 ≤8mm；5 键在屏外；4×M3 板角孔独立；防松/绝缘','黄铜/尼龙；需防松/绝缘','低'),
('晶振/无源','Y1,Y2,L1,L3...','GL852G 12MHz；FT4232H 12MHz；阻容 0603/0805','按选定器件',1,'按原理图','无 24MHz（GL852G 用 12MHz）；RP2040 Stamp 自带 12MHz/Flash；LDO/电感按 datasheet','通用','中'),
('结构','—','4×M3 定位孔（中心距边 8mm，孔距 164×104mm）；180×120mm','—',1,'—','6 层 1.6mm；4×M3 孔位优先已定案（Ø3.2 暂定 NPTH、Ø7 禁布）；顶面高度目标 <32mm；2.0″ TFT 4×M2.5 铜柱加高（H=10mm）/按键/蜂鸣器/连接器伸出量与外壳配合；5×香蕉改 3+2 两排','—','低'),
]
headers=['序号','类别','建议位号','器件 / 规格','候选型号（待核实）','数量','封装 / 尺寸','关键备注 / 设计约束','第二来源 / 替代','询价优先级']
with open(OUT/'UDB-1_关键BOM_v0.9.2.csv','w',newline='',encoding='utf-8-sig') as f:
    w=csv.writer(f); w.writerow(headers)
    for i,row in enumerate(rows,1): w.writerow([i]+list(row))
wb=Workbook(); ws=wb.active; ws.title='Key BOM'
teal='0B4F5C'; line='D7DEE6'; thin=Side(style='thin',color=line); border=Border(left=thin,right=thin,top=thin,bottom=thin)
ws.merge_cells('A1:J1'); ws['A1']='UDB-1 v0.9.2 关键器件 BOM（显示螺柱加高询价基线）'; ws['A1'].font=Font(bold=True,size=14,color='FFFFFF'); ws['A1'].fill=PatternFill('solid',fgColor=teal); ws['A1'].alignment=Alignment(horizontal='left',vertical='center'); ws.row_dimensions[1].height=28
ws.merge_cells('A2:J2'); ws['A2']='v0.9.2：2.0″ TFT 用 4×M2.5 铜柱加高（H=10mm 默认），屏下释放为器件区（≤8mm）；4×M3 孔位优先、5×香蕉 3+2 两排不变；沿用 v0.9 UI 与 v0.8 电源/1.2V/全双工/180×120mm。日期 2026-12-31；候选型号/封装/价格需实时核实。'; ws['A2'].font=Font(size=9,color='5B6573'); ws['A2'].alignment=Alignment(wrap_text=True,vertical='center'); ws.row_dimensions[2].height=32
for c,h in enumerate(headers,1):
    cell=ws.cell(row=3,column=c,value=h); cell.font=Font(bold=True,color='FFFFFF',size=10); cell.fill=PatternFill('solid',fgColor=teal); cell.alignment=Alignment(wrap_text=True,vertical='center',horizontal='center'); cell.border=border
ws.row_dimensions[3].height=32
for r,row in enumerate(rows,4):
    vals=[r-3]+list(row)
    for c,v in enumerate(vals,1):
        cell=ws.cell(row=r,column=c,value=v); cell.font=Font(size=9); cell.alignment=Alignment(wrap_text=True,vertical='top'); cell.border=border
        if c in (1,6,10): cell.alignment=Alignment(horizontal='center',vertical='top')
        if (r-4)%2==1: cell.fill=PatternFill('solid',fgColor='F7F9FB')
    ws.row_dimensions[r].height=60
for c,w in {1:5,2:16,3:13,4:28,5:42,6:8,7:24,8:60,9:30,10:10}.items(): ws.column_dimensions[get_column_letter(c)].width=w
ws.freeze_panes='A4'; ws.auto_filter.ref=f'A3:J{3+len(rows)}'; ws.sheet_view.showGridLines=False
ns=wb.create_sheet('Notes')
notes=[
('UDB-1 v0.9.2 显示螺柱加高 BOM',''),
('范围','关键 IC、连接器、保护与功能件；不包含全部阻容、螺丝、包装与线缆。完整生产 BOM 在原理图冻结后由 EDA 导出。'),
('与 v0.9.1 的主要变化','2.0″ TFT 由 4×M2.5 铜柱加高（H=10mm 默认，8–15mm 可调），屏下释放为器件区（默认 ≤8mm）；5 键保留在屏外；4×M3 板角孔仍为 (8,8)/(172,8)/(8,112)/(172,112)mm，与显示铜柱独立；5×香蕉 3+2 两排、边预算、v0.9 UI、v0.8 电源/1.2V/全双工/180×120mm 沿用；BOM 新增显示安装件行（33→34 行）。'),
('DATA 优先策略','DATA ≥8.5V 优先；DATA <8.5V 且 PD POWER >4.5V 用 PD POWER；PD POWER 不在位且 DATA >4.5V 用 DATA 5V；否则 OFF。比较器 LM339 阈值与迟滞由 3.3V 基准/分压设定；PD POWER 路径上电默认使能，主机 3.3V 建立后由比较器接管。'),
('手工焊接例外','INA226/INA228 为 VSSOP-10；TPS25947 为 2×2mm QFN；TPS22975 为 SON 8-pin 2×2mm（带散热焊盘）；TCA39306×2/TPS2553 为 VSSOP/SOT-23；TXU 为 TSSOP-14/SOT-23-6；USB-C、1.27mm SWD 与 DB9 为必要细间距/多脚件；LM5176 HTSSOP-28、LTC4359 MSOP-8、LM339 SOIC-14、ISO1540/ISO7741、FT4232H LQFP-64 仍为手工可拖焊/热风。若要求全部插件/大间距，需额外模块/转接，面积与成本再增加。'),
('RP2040 Stamp','1×1 inch 预焊模块，含 RP2040、8MB Flash、12MHz、3.3V LDO、USB 与全部 GPIO 引出；需确认其 USB D+/D− 引脚定义、供货与版本。'),
('GL852G','4 口 USB 2.0 HS Hub，SSOP-28，MTT，内置 5V→3.3V 与 3.3V→1.8V LDO，12MHz 晶振，默认 mask ROM 无需 EEPROM；需确认默认端口配置与供货。'),
('隔离/上游供电','U33/LM339/ISO1540/ISO7741 的侧1、主机 3.3V LDO 均在主机侧；ISOUSB211 上游 VBUS1/VCC1 由 5V 母线供电（4.25–5.5V），禁止接 J1 15V。ISO1540/ISO7741 与 ISOUSB211 同等级跨隔离带。'),
('CH224K','用于两路 USB-C PD 受电，请求 15V/3A；封装/后缀与 9V/12V 回退能力需向 WCH 核实；优先选 SOP/ESSOP。'),
('成本基准','v0.9.2 估算约 US$240–370/套（1–10 套），100 套约 US$180–275（±30–40%）；相对 v0.9 增加约 US$1–3（4×M2.5 铜柱/螺钉，含在估算误差内）；相对 v0.7 增加约 US$45–80。'),
('1.2V 边界','1.2V 是目标接口电平支持（JTAG/SWD、2×TTL UART、目标控制、扩展口），不是新增 1.2V 目标电源；目标供电仍 1.8/3.3/5V。1.2V 目标需外部供电或走外供通道。TXU 在 1.2V 的传播/OE 延迟明显大于 3.3–5V，JTAG/SWD/UART/SPI 速率须降额并经 EVT 实测。I²C 因 TCA39306 的单向低压/高压参考，采用两颗低/高路径 + SW10 档位，不能只装一颗覆盖 1.2–5V。'),
('全双工/半双工','CH D 与同一 5-pin 端子；THVD1426 半双工 12Mbps 自动方向，ADM3491 全双工 10Mbps；硬件模式开关同时选通逻辑与总线，二选一、不能同时；SWO 仍在 CH B，不增加 UART/Hub。'),
('5V-only 输入','5V-only 源（PC 5V/500mA、900mA 或 5V/3A）不能支撑 30W 满载；PD 15V/3A 是 2A 连续 + 2×隔离 USB-C 满载的前提。固件须按隔离后的输入遥测降载/提示。'),
('显示升级','1.3″ 128×64 OLED → 2.0″ 240×320 IPS TFT（ST7789V，SPI，3.3V，横向 320×240）；5 按键/蜂鸣器保留、无触摸；专用 SPI1/PIO 优先，扩展 SPI0 不变；I²C0 释放 OLED；ST7789 内置 GRAM，局部刷新，不做整屏 16-bit framebuffer；字体/图标放 8MB Flash。'),
('机械/定位孔','孔位优先已定案：4×M3 定位孔保留，中心距边 8mm（坐标 (8,8)/(172,8)/(8,112)/(172,112)），孔距 164×104mm；Ø3.2 成品孔/Ø7 禁布（暂定 NPTH）；右侧 5×香蕉改 3+2 两排；右缘连接器 82mm/孔间净空 97mm；下边间隙收紧至 6mm。连接器 MPN/伸出量、2.0″ TFT/按键位置、M2.5/M3 铜柱高度仍待结构图冻结。'),
('显示螺柱加高','2.0″ TFT 用 4×M2.5 铜柱抬高 H=10mm 默认（8–15mm 可调）；H=屏下最高件+2mm；屏下器件 ≤8mm；4×M3 板角孔与显示铜柱独立；5 键在屏外；外壳顶面仍目标 <32mm（必要时允许 38mm）；模块需 4 安装孔或转接框；BOM 新增 4×M2.5 铜柱/螺钉（34 行）。'),
('尺寸/热','180×120mm 是工作目标、非冻结；主机侧 58mm 需容纳 30W 模块、5V/8A 升降压、输入优先/隔离；30W 模块含 3–4W 损耗，需热测试；2.0″ TFT 横放在右上 UI 区，5 按键移到屏下；若放不下或温升过高，评估 190×130mm/散热结构。'),
('安规/认证','PTC/保险丝、30W 隔离模块、USB-C 连接器、LTC4359 优先切换、LM5176 5V/8A、5A 外供、ADM3491 全双工、TCA39306 双路径与 1.2V 电平转换均需按最终认证要求验证。'),
]
ns.column_dimensions['A'].width=24; ns.column_dimensions['B'].width=120
for r,(a,b) in enumerate(notes,1):
    ca=ns.cell(row=r,column=1,value=a); cb=ns.cell(row=r,column=2,value=b)
    ca.font=Font(bold=True,color=teal if r>1 else 'FFFFFF',size=10); cb.font=Font(size=9)
    ca.alignment=Alignment(wrap_text=True,vertical='top'); cb.alignment=Alignment(wrap_text=True,vertical='top')
    if r==1: ns.merge_cells('A1:B1'); ca.fill=PatternFill('solid',fgColor=teal); ca.font=Font(bold=True,size=14,color='FFFFFF'); ns.row_dimensions[1].height=28
    else: ns.row_dimensions[r].height=46
ns.sheet_view.showGridLines=False
wb.save(OUT/'UDB-1_关键BOM_v0.9.2.xlsx')
print('wrote',len(rows),'rows')
