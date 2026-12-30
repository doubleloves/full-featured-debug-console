from pathlib import Path
import csv
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUT=Path('out'); OUT.mkdir(exist_ok=True)
rows=[
('隔离核心','U6','ISOUSB211DPR','ISOUSB211DPR',1,'28-SSOP','HS/FS/LS 480Mbps；5kVrms；隔离侧优先外供 3.3V/1.8V 降自热','TI 单源，需提前备货','高'),
('USB Hub','U1','TUSB2514B 4 口 HS Hub','TUSB2514B（RHH，36-VQFN）',1,'36-VQFN 6×6mm','pin-strap 配置、无需 EEPROM；P1–P4 全部使用（FT4232H、RP2040、2×隔离 USB-C）','Microchip USB2514B（需改板，不 pin-to-pin）','高'),
('USB 桥','U2','FT4232H','FT4232H（封装/后缀按实时供货）',1,'LQFP-64 / QFN-56（按料号）','CH A MPSSE→JTAG；CH B UART→SWO/辅助 UART；CH C→RS232；CH D→RS485；需 93LC56B 配置通道模式','无 pin-to-pin 二供；需提前打样','高'),
('配置 EEPROM','U3','93LC56B','93LC56B',1,'SOIC-8 / TSSOP-8','保存 FT4232H 通道模式与 USB 描述符配置','Microchip 同族；替代料需核对 FTDI 兼容时序','中'),
('探针 MCU','U4','RP2040','RP2040',1,'QFN-56','SWD CMSIS-DAP v2；2×TTL UART；SPI/I²C/GPIO 控制 CDC；自动化/遥测；OLED/按键/蜂鸣器','无 pin-to-pin 二供','高'),
('程序 Flash','U5','W25Q16JV（16Mbit）','W25Q16JV',1,'SOIC-8','RP2040 固件与本地宏存储','GD25Q16（需核对时序/ID）','中'),
('GPIO 扩展','U8,U9','MCP23017','MCP23017-E/SS',2,'SSOP-28 / SOIC-28','按键/LED/蜂鸣器、电源使能、自动量程旁路、目标控制慢速 I/O','MCP23017-E/SO；同族','中'),
('目标 eFuse','U10','TPS25947','TPS25947（2A 限流设定）',1,'按数据手册','5V 输入侧；2.7–23V；反接/反向阻断；目标 2A 限流；1.8V 输出不直接串 eFuse','TI 同族；需核对封装与限流设定','中'),
('目标电流监测','U11','INA226','INA226AIDGSR',1,'VSSOP-10','目标输出；10mΩ 分流；I²C；16-bit；1A 连续/2A 限流','INA226 同族','中'),
('外供电流监测','U12,U13','INA228 ×2','INA228AIDGSR',2,'VSSOP-10','高量程 0–3A（10mΩ）与低量程 0–40mA（1Ω）各一颗；85V 共模；20-bit','无 pin-to-pin 二供','高'),
('PD 输入监测','U33','INA226（PD 15V 输入）','INA226AIDGSR',1,'VSSOP-10','PD 输入 0–15V/3A；10mΩ 分流；I²C 0x41；实现 PD IN 电压/电流/功率显示与功率预算；v0.5 新增','INA226 同族','中'),
('PD 受电','U14','USB PD 3.0 sink 控制器','候选：CH224K / STUSB4500；原理图前锁定',1,'按选定型号','优先 15V/3A；兼容 9V/3A、12V/3A、20V/2.25A 需实测；仅供电、不走数据','二供待定；需核对 PD 3.0 与多协议充电器兼容性','高'),
('5V 中间母线','U15','5V/4A 同步 buck（≥20W）','LM61460（6A/36V）候选；TPS54560B（5A/60V）备选',1,'按选定型号','PD 15V/3A→5V/4A；v0.5 工程加固（v0.4 为 3A），给 15W 隔离模块输入留余量；不改变接口/目标规格','TPS54560B 等；需核对效率/热','中'),
('3.3V 逻辑电源','U16','3.3V/2A buck','TPS62130（3A，可调）候选',1,'按选定型号','隔离侧 3.3V 数字逻辑与接口参考','TBD','中'),
('1.8V 目标电源','U17','1.8V/1A buck','TPS62130（3A，可调）候选',1,'按选定型号','目标供电 1.8V 档','TBD','中'),
('1.8V_AUX','U18','1.8V/300mA LDO','TPS7A20 系列 1.8V 候选',1,'按选定型号','ISOUSB211 隔离侧、TTL/扩展低噪声参考','TBD','中'),
('RS232 收发器','U19','TRSF3243E','TRSF3243E',1,'SSOP-28（核对封装）','3T/5R；3–5.5V；1Mbps；±15kV HBM / ±8kV IEC；DB9 公头 DTE 全 9 线','MAX3243E（需核对引脚/保护等级）','中'),
('RS485 收发器','U20','THVD1426','THVD1426',1,'8-pin（核对封装）','12Mbps；自动方向；fail-safe；半双工','MAX13487E 等（需核对 12Mbps/自动方向）','中'),
('隔离 USB-C 限流','U21,U22','TPS2553 ×2','TPS2553DBVR',2,'SOT-23-6','2× 隔离 USB-C DFP，每口 5V/500mA；FAULT→RP2040','TPS2552/2553 同族需核对','中'),
('目标选压开关','U23–U25','TPS22918 ×3','TPS22918DBVR',3,'SOT-23-6','1.8/3.3/5V 三选一；可调上升时间/QOD；先断后合','同族；需核对 QOD/上升时间','中'),
('目标防倒灌','U26','LM66100','LM66100',1,'按数据手册','目标输出理想二极管，防外部目标反灌','TBD','中'),
('自动量程比较器','U27','高速比较器（30/20mA 迟滞）','TLV3501 候选；LMV7219 备选',1,'SOT-23-5/8（按型号）','1Ω 上 30mV/20mV 阈值；快速关断旁路；EVT 做短路/旁路失效测试','需按响应时间/功耗/成本比较','高'),
('自动量程旁路','Q1','低 Rds(on) N-MOSFET','CSD18540Q5B 候选',1,'SON 5×6','跨接 1Ω 低量程分流；旁路失效时由 50mA 保险保护；栅极驱动需核算','需按 3A/热/栅极驱动选型','高'),
('外供高边开关/驱动','Q2,Q3 + U28','0–24V/3A 高边通断 + 驱动','背靠背 MOSFET + 高边驱动（如 LTC7001 候选）',1,'按方案','外部供电软件 power cycle；反接/反向阻断；TVS/保险；方案需原理图阶段验证','TBD；30V 以上额定电压','高'),
('15W 隔离模块','U7','15W 5V→5V/3A 隔离模块','5V 输入/5V 3A 输出、3kVrms 级；候选 TRACO TIM 15 系列（具体型号待确认）',1,'模块','输入来自 5V/4A 中间母线；需确认尺寸/效率/认证/EMC/隔离耐压','TBD；第二来源需同样封装/规格','高'),
('OLED','DS1','1.3″ 128×64 I²C OLED','SSD1306 模块',1,'模块','3.3V；顶面；显示目标/外供/PD/宏/故障','通用模块，多来源','低'),
('按键','SW1–SW5','5× 轻触按键','SMD/直插 轻触开关',5,'SMD','PWR/RST/BOOT/AUTO/MENU；顶面操作','通用','低'),
('蜂鸣器','BZ1','3.3V SMD 蜂鸣器','有源蜂鸣器',1,'SMD','故障/宏完成/上电提示；可静音','通用','低'),
('VIO 选择','SW6–SW8','4 选 1 DIP 开关（1.8/3.3/5V/EXT）','4-position DIP / jumper block',3,'2.54mm DIP','UART0、UART1、扩展口各自独立；默认 EXT；仅断电切换；不输出 VCC','2×3 跳线座替代','中'),
('电平转换','U29–','SN74LVC8T245 / LVC1T45 / LVC1G07','LVC8T245 ×1；LVC1T45 ×约 34；LVC1G07 ×约 8（待原理图）','按图','按原理图','1.65–5.5V；Ioff；JTAG/SWD/TTL/SPI/GPIO/目标控制；具体通道数/位号按原理图冻结','TI SN74LVC 系列；需核对 Ioff/驱动','中'),
('I²C 电平/扩展','U32','PCA9306','PCA9306',1,'按数据手册','扩展口 I²C 电平转换；内部 I²C 为 3.3V','TBD','中'),
('ESD 保护','D1–','TPD4E05U06 / CDSOT23-SM712 / 等','按连接器配置', '按图','按原理图','USB-C、JTAG/SWD、TTL、RS485、TRIG 等端口；具体数量/位号按原理图','通用 TVS/ESD 阵列，需核对电容/钳位','中'),
('精密分流电阻','R1–R3','1Ω 低量程 / 10mΩ 高量程 / 10mΩ 目标','1Ω 0.1% 2W；10mΩ 0.5–1% 2W',3,'2512','低量程 1Ω 并在旁路 MOSFET 两端；高量程与目标 10mΩ；温漂/功率核算','Vishay/Bourns/国巨等','高'),
('保护件','F1–F3 / PTC','PTC 2A；保险 50mA；保险 3A','自恢复/熔断按安规要求', '按图','按原理图','目标 PTC 2A；低量程 50mA；高量程 3A；TVS 输入保护','需按认证与分断能力选型','高'),
('连接器/端子','J1–J15 / BT1–BT5','4× USB-C + JTAG 20 + SWD 10 + SWD 4 + 2×TTL UART + DB9 + RS485 + 2×6 + 2×10 + 2-pin + TRIG + 5×4mm 香蕉','USB-C 16-pin（USB2.0+CC+VBUS）；紧凑连接器组',1,'见引脚表','150×100mm 前提：TTL UART 2×4、SWD4 2×2、香蕉座约 9mm 间距；4×M3；连接器高度/伸出量待结构确认','多来源；需核对额定电流/插拔寿命','中'),
('晶振/无源','Y1–Y3 / L1–L3 等','24MHz、12MHz、12MHz；buck 电感等','按选定器件', '按图','按手册','TUSB2514B 24MHz；FT4232H/RP2040 12MHz；负载电容/ESR 按手册；电感饱和电流≥1.5×','通用；需按 BOM 询价','中'),
('结构件','—','4×M3 安装孔；顶面 UI','—',1,'—','150×100mm；6 层 1.6mm；顶面高度目标 <28mm；OLED/按键/蜂鸣器开口配合','—','低'),
]
headers=['序号','类别','建议位号','器件 / 规格','候选型号（待核实）','数量','封装 / 尺寸','关键备注 / 设计约束','第二来源 / 替代','询价优先级']
# CSV
with open(OUT/'UDB-1_关键BOM_v0.5.csv','w',newline='',encoding='utf-8-sig') as f:
    w=csv.writer(f); w.writerow(headers)
    for i,row in enumerate(rows,1):
        w.writerow([i]+list(row))
# XLSX
wb=Workbook(); ws=wb.active; ws.title='Key BOM'
teal='0B4F5C'; light='E6F4F1'; line='D7DEE6'
thin=Side(style='thin',color=line)
border=Border(left=thin,right=thin,top=thin,bottom=thin)
ws.merge_cells('A1:J1'); ws['A1']='UDB-1 v0.5 关键器件 BOM（询价基线）'; ws['A1'].font=Font(bold=True,size=14,color='FFFFFF'); ws['A1'].fill=PatternFill('solid',fgColor=teal); ws['A1'].alignment=Alignment(horizontal='left',vertical='center'); ws.row_dimensions[1].height=28
ws.merge_cells('A2:J2'); ws['A2']='架构冻结自 v0.4（全 USB-C / 4 口 Hub / 150×100mm）；本表是关键物料与询价基线，不是完整生产 BOM。候选型号/数量需按原理图与实时供货核实。日期：2026-12-30'; ws['A2'].font=Font(size=9,color='5B6573'); ws['A2'].alignment=Alignment(wrap_text=True,vertical='center'); ws.row_dimensions[2].height=32
for c,h in enumerate(headers,1):
    cell=ws.cell(row=3,column=c,value=h); cell.font=Font(bold=True,color='FFFFFF',size=10); cell.fill=PatternFill('solid',fgColor=teal); cell.alignment=Alignment(wrap_text=True,vertical='center',horizontal='center'); cell.border=border
ws.row_dimensions[3].height=32
for r,row in enumerate(rows,4):
    vals=[r-3]+list(row)
    for c,v in enumerate(vals,1):
        cell=ws.cell(row=r,column=c,value=v); cell.font=Font(size=9); cell.alignment=Alignment(wrap_text=True,vertical='top'); cell.border=border
        if c==1: cell.alignment=Alignment(horizontal='center',vertical='top')
        if c==6: cell.alignment=Alignment(horizontal='center',vertical='top')
        if c==10: cell.alignment=Alignment(horizontal='center',vertical='top')
        if (r-4)%2==1: cell.fill=PatternFill('solid',fgColor='F7F9FB')
    ws.row_dimensions[r].height=54
widths={1:5,2:16,3:12,4:28,5:38,6:8,7:18,8:56,9:30,10:10}
for c,w in widths.items(): ws.column_dimensions[get_column_letter(c)].width=w
ws.freeze_panes='A4'; ws.auto_filter.ref=f'A3:J{3+len(rows)}'
ws.sheet_view.showGridLines=False
# notes sheet
ns=wb.create_sheet('Notes')
notes=[
('UDB-1 v0.5 关键 BOM 说明',''),
('范围','关键 IC、连接器、保护与功能件；不包含全部阻容、螺丝、包装与线缆。完整生产 BOM 在原理图冻结后由 EDA 导出。'),
('候选型号','候选 MPN 仅用于询价与风险比较，需核对封装、引脚、参数、生命周期与供货；标注“候选/TBD/待确认”的项目尚未锁定。'),
('v0.5 工程加固','PD 15V→5V 中间母线由 v0.4 的 5V/3A 提升到 5V/4A（≥20W），用于给 15W 隔离模块输入留余量；新增 U33 INA226 测 PD 输入电压/电流/功率，兑现 OLED/协议中的 PD 状态显示。不改变 USB-C、目标 1A/2A、15W 隔离或 150×100mm 规格。'),
('150×100mm 布局前提','TTL UART 使用 2×4 2.54mm 连接器，4-pin SWD 使用 2×2 2.54mm，外部 4mm 香蕉座按约 9mm 间距；否则需放宽板边或调整连接器。详见 v0.5 PDF 第 8 章。'),
('关键待选','PD sink 控制器（CH224K / STUSB4500）、15W 隔离模块具体型号、外供高边开关/驱动器、5V/4A buck 具体型号、VIO 选择开关形式。'),
('安规/认证','PTC、保险丝、15W 隔离模块、USB-C 连接器及整板绝缘配合需按最终认证要求选型；本表不构成认证结论。'),
('价格基准','2026-12-30 调研量级；FT4232H、ISOUSB211、RP2040 有立创快照，其他需实时询价。v0.5 成本维持 v0.4 的 US$160–245/套（1–10 套）量级。'),
]
ns.column_dimensions['A'].width=22; ns.column_dimensions['B'].width=110
for r,(a,b) in enumerate(notes,1):
    ca=ns.cell(row=r,column=1,value=a); cb=ns.cell(row=r,column=2,value=b)
    ca.font=Font(bold=True,color=teal if r>1 else 'FFFFFF',size=10); cb.font=Font(size=9)
    ca.alignment=Alignment(wrap_text=True,vertical='top'); cb.alignment=Alignment(wrap_text=True,vertical='top')
    if r==1:
        ns.merge_cells('A1:B1'); ca.fill=PatternFill('solid',fgColor=teal); ca.font=Font(bold=True,size=14,color='FFFFFF'); ns.row_dimensions[1].height=28
    else:
        ns.row_dimensions[r].height=42
ns.sheet_view.showGridLines=False
wb.save(OUT/'UDB-1_关键BOM_v0.5.xlsx')
print('wrote', len(rows), 'BOM rows')
