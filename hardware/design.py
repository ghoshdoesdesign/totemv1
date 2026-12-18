"""Totem board v1: netlist builder and rule checks.

Builds the full netlist by pin NAME from verified pin tables, runs the rule
checks, and writes out/totem_board_v1_netlist.csv and out/totem_board_v1_parts.csv.

Needs Espressif's KiCad symbol library file (Espressif.kicad_sym).
Pass its path as the first argument or in the ESPRESSIF_KICAD_SYM variable:
    python3 design.py /path/to/Espressif.kicad_sym
A clean run prints "ERRORS: none".
"""
import re, csv, collections, sys, os
ESP_LIB = os.environ.get('ESPRESSIF_KICAD_SYM') or (sys.argv[1] if len(sys.argv) > 1 else None)
if not ESP_LIB or not os.path.exists(ESP_LIB):
    sys.exit('Give the path to Espressif.kicad_sym (argument 1 or ESPRESSIF_KICAD_SYM).')
os.makedirs('out', exist_ok=True)
# ---------- verified pin tables (name -> pin numbers) ----------
def pico_table():
    s=open(ESP_LIB).read()
    i=s.index('(symbol "ESP32-S3-PICO-1"'); j=s.index('(symbol "ESP32-S3-WROOM-1"',i)
    t={}
    for typ,name,num in re.findall(r'\(pin (\w+) \w+.*?\(name "([^"]*)".*?\(number "([^"]*)"',s[i:j],flags=re.S):
        nums=[int(x) for x in re.findall(r'\d+',num)]
        m=re.search(r'GPIO(\d+)',name)
        key='GPIO'+m.group(1) if m else name.split('/')[0]
        t.setdefault(key,[]).extend(nums); t[key]=sorted(set(t[key]))
    return t
PICO=pico_table()
# cross-check against the datasheet page fetched separately
DS={1:'LNA_IN',4:'CHIP_PU',5:'GPIO0',15:'GPIO10',19:'GPIO14',21:'GPIO15',22:'GPIO16',23:'GPIO17',24:'GPIO18',25:'GPIO19',26:'GPIO20',27:'GPIO21',36:'GPIO48',37:'GPIO47',43:'GPIO38',44:'GPIO39',45:'GPIO40',47:'GPIO41',48:'GPIO42',49:'GPIO43',50:'GPIO44',51:'GPIO45',52:'GPIO46',57:'GND'}
for n,k in DS.items(): assert n in PICO[k], (n,k,PICO[k])
T={
 'U2':{'VIN':[1],'GND':[2],'CE':[3],'NC':[4],'VOUT':[5]},                 # XC6220B331MR  (KiCad lib)
 'U3':{'STAT':[1],'VSS':[2],'VBAT':[3],'VDD':[4],'PROG':[5]},             # MCP73831-2-OT (KiCad lib)
 'U4':{'IN':[1],'GND':[2],'EN':[3],'NC':[4],'OUT':[5]},                   # LP5907MFX     (KiCad lib)
 'U5':{'IN':[1],'GND':[2],'EN':[3],'NC':[4],'OUT':[5]},
 'U6':{'DIN':[1],'GAIN_SLOT':[2],'GND':[3,11,15,17],'SD_MODE':[4],'NC':[5,6,12,13],'VDD':[7,8],'OUTP':[9],'OUTN':[10],'LRCLK':[14],'BCLK':[16]}, # MAX98357A TQFN (datasheet)
 'MK1':{'DATA':[1],'SEL':[2],'GND':[3],'CLOCK':[4],'VDD':[5]},            # SPH0641LU4H-1 (KiCad lib)
 'J1':{'STROBE':[1],'AGND':[2],'SIO_D':[3],'AVDD':[4],'SIO_C':[5],'RESET':[6],'VSYNC':[7],'PWDN':[8],'HREF':[9],'DVDD':[10],'DOVDD':[11],
       'Y9':[12],'XCLK':[13],'Y8':[14],'DGND':[15],'Y7':[16],'PCLK':[17],'Y6':[18],'Y2':[19],'Y5':[20],'Y3':[21],'Y4':[22],'Y1':[23],'Y0':[24]},
 'J2':{'SIG':[1],'GND':[2,3]},
}
NPINS={'U1':57,'U2':5,'U3':5,'U4':5,'U5':5,'U6':17,'MK1':5,'J1':24,'J2':3}
nets=collections.defaultdict(list); used=collections.defaultdict(dict)
def con(ref,pin,net):
    assert pin not in used[ref], (ref,pin); used[ref][pin]=net
    if net!='NC': nets[net].append(f'{ref}.{pin}')
def byname(ref,name,net):
    for p in (PICO if ref=='U1' else T[ref])[name]: con(ref,p,net)
def two(ref,a,b): con(ref,1,a); con(ref,2,b)
# ---------- U1 ----------
GP={0:'IO0',1:'VBAT_SENSE',2:'TOUCH_IO',3:'NC',4:'BTN',5:'I2S_BCLK',6:'I2S_LRCLK',7:'I2S_DOUT',8:'AMP_SD',9:'CAM_PWR_EN',
 10:'CAM_XCLK',11:'CAM_Y8',12:'CAM_Y7',13:'CAM_PCLK',14:'CAM_Y6',15:'CAM_Y2',16:'CAM_Y5',17:'CAM_Y3',18:'CAM_Y4',
 19:'USB_DN',20:'USB_DP',21:'LED_STAT',26:'NC',33:'NC',34:'NC',35:'NC',36:'NC',37:'NC',38:'CAM_VSYNC',39:'CAM_SIOC',40:'CAM_SIOD',
 41:'MIC_DATA',42:'MIC_CLK',43:'U0TX',44:'U0RX',45:'NC',46:'NC',47:'CAM_HREF',48:'CAM_Y9'}
for g,n in GP.items(): byname('U1','GPIO%d'%g,n)
byname('U1','LNA_IN','RF_A'); byname('U1','CHIP_PU','EN'); byname('U1','GND','GND')
for k in ('VDD3P3','VDD3P3_RTC','VDD3P3_CPU','VDDA'): byname('U1',k,'3V3')
byname('U1','VDD_SPI','NC'); byname('U1','NC','NC')
# ---------- power ----------
byname('U2','VIN','VSYS'); byname('U2','CE','VSYS'); byname('U2','GND','GND'); byname('U2','NC','NC'); byname('U2','VOUT','3V3')
byname('U3','VDD','VBUS'); byname('U3','VBAT','VSYS'); byname('U3','VSS','GND'); byname('U3','PROG','CHG_PROG'); byname('U3','STAT','CHG_STAT')
byname('U4','IN','3V3'); byname('U4','EN','CAM_PWR_EN'); byname('U4','GND','GND'); byname('U4','NC','NC'); byname('U4','OUT','CAM_2V8')
byname('U5','IN','3V3'); byname('U5','EN','CAM_1V5_EN'); byname('U5','GND','GND'); byname('U5','NC','NC'); byname('U5','OUT','CAM_1V5')
# ---------- amp / mic ----------
byname('U6','DIN','I2S_DOUT'); byname('U6','BCLK','I2S_BCLK'); byname('U6','LRCLK','I2S_LRCLK'); byname('U6','SD_MODE','AMP_SD')
byname('U6','GAIN_SLOT','AMP_GAIN'); byname('U6','VDD','VSYS'); byname('U6','GND','GND'); byname('U6','NC','NC'); byname('U6','OUTP','SPK_P'); byname('U6','OUTN','SPK_N')
byname('MK1','DATA','MIC_DATA'); byname('MK1','CLOCK','MIC_CLK'); byname('MK1','SEL','MIC_SEL'); byname('MK1','VDD','3V3'); byname('MK1','GND','GND')
# ---------- camera ----------
CAM={'STROBE':'NC','AGND':'GND','SIO_D':'CAM_SIOD','AVDD':'CAM_AVDD','SIO_C':'CAM_SIOC','RESET':'CAM_RESET','VSYNC':'CAM_VSYNC','PWDN':'CAM_PWDN','HREF':'CAM_HREF',
 'DVDD':'CAM_1V5','DOVDD':'CAM_2V8','Y9':'CAM_Y9','XCLK':'CAM_XCLK','Y8':'CAM_Y8','DGND':'GND','Y7':'CAM_Y7','PCLK':'CAM_PCLK','Y6':'CAM_Y6','Y2':'CAM_Y2','Y5':'CAM_Y5','Y3':'CAM_Y3','Y4':'CAM_Y4','Y1':'NC','Y0':'NC'}
for k,n in CAM.items(): byname('J1',k,n)
byname('J2','SIG','RF_B'); byname('J2','GND','GND')
# ---------- passives / misc (ref, value, a, b) ----------
P=[('C1','22uF 6.3V X5R 0603','VSYS','GND'),('C2','22uF 6.3V X5R 0603','3V3','GND'),('C3','10uF 6.3V X5R 0402','3V3','GND'),('C4','0.1uF','3V3','GND'),
 ('C5','0.1uF','3V3','GND'),('C6','0.1uF','3V3','GND'),('C7','1uF','3V3','GND'),('C8','0.1uF','3V3','GND'),('C9','1uF','EN','GND'),
 ('R1','10k','EN','3V3'),('R2','10k','IO0','3V3'),('R3','0R','RF_A','RF_B'),('C10','DNP','RF_A','GND'),('C11','DNP','RF_B','GND'),
 ('C12','4.7uF 10V X5R 0402','VBUS','GND'),('C13','4.7uF 6.3V X5R 0402','VSYS','GND'),('R4','13.7k 1%','CHG_PROG','GND'),('R5','1k','VBUS','CHG_LED_A'),('D1','LED amber 0402','CHG_LED_A','CHG_STAT'),
 ('R6','1M 1%','VSYS','VBAT_SENSE'),('R7','1M 1%','VBAT_SENSE','GND'),('C14','0.1uF','VBAT_SENSE','GND'),
 ('C15','1uF','3V3','GND'),('C16','1uF','CAM_2V8','GND'),('R8','100k','CAM_PWR_EN','GND'),('FB1','ferrite 120R@100MHz 0402','CAM_2V8','CAM_AVDD'),
 ('C17','1uF','CAM_AVDD','GND'),('C18','0.1uF','CAM_AVDD','GND'),('C19','0.1uF','CAM_2V8','GND'),('C20','1uF','3V3','GND'),
 ('R9','10k','CAM_2V8','CAM_1V5_EN'),('C21','0.1uF','CAM_1V5_EN','GND'),('C22','1uF','CAM_1V5','GND'),('C23','0.1uF','CAM_1V5','GND'),
 ('R10','4.7k','CAM_SIOD','CAM_2V8'),('R11','4.7k','CAM_SIOC','CAM_2V8'),('R12','10k','CAM_RESET','CAM_2V8'),('C24','0.1uF','CAM_RESET','GND'),('R13','0R','CAM_PWDN','GND'),
 ('R14','470R','CAM_2V8','PRIV_LED_A'),('D2','LED red 0402','PRIV_LED_A','GND'),
 ('C25','0.1uF','3V3','GND'),('R15','0R','MIC_SEL','GND'),('R16','DNP','MIC_SEL','3V3'),
 ('C26','10uF 6.3V X5R 0402','VSYS','GND'),('C27','0.1uF','VSYS','GND'),('R17','0R','AMP_GAIN','VSYS'),
 ('R18','470R','TOUCH_IO','TOUCH_PAD'),('R19','1k','LED_STAT','LED_STAT_A'),('D3','LED green 0402','LED_STAT_A','GND'),
 # tail
 ('R20','5.1k','CC1','GND'),('R21','5.1k','CC2','GND'),('SW1','button BOOT','IO0','GND'),('SW2','button RESET','EN','GND'),('SW3','button pads (optional)','BTN','GND')]
for ref,val,a,b in P: two(ref,a,b)
PADS={'BAT+':'VSYS','BAT-':'GND','CHG+':'VBUS','CHG-':'GND','SPK+':'SPK_P','SPK-':'SPK_N','TOUCH':'TOUCH_PAD','TP_3V3':'3V3','TP_EN':'EN','TP_IO0':'IO0','TP_TX':'U0TX','TP_RX':'U0RX','TP_DP':'USB_DP','TP_DN':'USB_DN','TP_GND':'GND'}
for k,n in PADS.items(): con(k,1,n)
USBC={'VBUS':'VBUS','GND':'GND','SHIELD':'GND','CC1':'CC1','CC2':'CC2','DP1':'USB_DP','DP2':'USB_DP','DN1':'USB_DN','DN2':'USB_DN','SBU1':'NC','SBU2':'NC'}
for k,n in USBC.items(): con('J3',k,n)
# ---------- checks ----------
err=[]
for ref,n in NPINS.items():
    miss=[p for p in range(1,n+1) if p not in used[ref]]
    if miss: err.append(f'{ref} pins unassigned: {miss}')
for net,pl in nets.items():
    if len(pl)<2: err.append(f'single-pin net {net}: {pl}')
# no GPIO net reused on U1
u1=[n for p,n in used['U1'].items() if n not in ('NC','GND','3V3')]
dup=[n for n,c in collections.Counter(u1).items() if c>1]
if dup: err.append(f'U1 nets on more than one pin: {dup}')
# pins that must stay unconnected on N8R8
for g in (26,33,34,35,36,37,45,46,3):
    for p in PICO['GPIO%d'%g]:
        if used['U1'][p]!='NC': err.append(f'GPIO{g} must be NC')
for p in PICO['NC']+PICO['VDD_SPI']:
    if used['U1'][p]!='NC': err.append(f'U1.{p} must be NC')
# XIAO ESP32S3 Sense camera + mic map (Seeed wiki) must match
XIAO={'XCLK':10,'Y8':11,'Y7':12,'PCLK':13,'Y6':14,'Y2':15,'Y5':16,'Y3':17,'Y4':18,'VSYNC':38,'SIO_C':39,'SIO_D':40,'HREF':47,'Y9':48}
for sig,g in XIAO.items():
    if GP[g]!=CAM[sig]: err.append(f'camera {sig} not on GPIO{g}')
if GP[41]!='MIC_DATA' or GP[42]!='MIC_CLK': err.append('mic pins differ from XIAO')
if GP[19]!='USB_DN' or GP[20]!='USB_DP': err.append('USB pins wrong')
# every supply net has decoupling
caps=collections.Counter()
for ref,val,a,b in P:
    if ref.startswith('C') and val!='DNP': caps[a]+=1
for rail in ('VSYS','3V3','VBUS','CAM_2V8','CAM_AVDD','CAM_1V5'):
    if caps[rail]<1: err.append(f'no capacitor on {rail}')
# touch / wake pins must be RTC+touch capable (GPIO1-14)
assert GP[2]=='TOUCH_IO' and GP[4]=='BTN' and GP[1]=='VBAT_SENSE'
print('ERRORS:',err if err else 'none')
print('nets:',len(nets),' U1 used signal pins:',len(u1))
# ---------- exports ----------
with open('out/totem_board_v1_netlist.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['Net','Connected pins (ref.pin)'])
    for net in sorted(nets): w.writerow([net,' '.join(nets[net])])
MPN={'U1':('ESP32-S3-PICO-1-N8R8','LGA-56 7x7 mm','Processor, radio, memory'),'U2':('XC6220B331MR-G','SOT-25','3.3 V regulator'),
 'U3':('MCP73831T-2ACI/OT','SOT-23-5','Battery charger'),'U4':('LP5907MFX-2.8/NOPB','SOT-23-5','Camera 2.8 V regulator'),
 'U5':('LP5907MFX-1.5/NOPB','SOT-23-5','Camera 1.5 V regulator'),'U6':('MAX98357AETE+T','TQFN-16 3x3 mm','Speaker amplifier'),
 'MK1':('SPH0641LU4H-1','LGA-5 3.5x2.65 mm','Microphone'),'J1':('24-pin 0.5 mm pitch FPC connector','SMD','Camera connector'),
 'J2':('U.FL-R-SMT-1(80)','SMD','Antenna connector'),'J3':('USB-C receptacle, USB 2.0, 16-pin','SMD','On snap-off tail')}
with open('out/totem_board_v1_parts.csv','w',newline='') as f:
    w=csv.writer(f); w.writerow(['Ref','Value / part number','Package','Job'])
    for r,(m,pk,j) in MPN.items(): w.writerow([r,m,pk,j])
    # change 2: resistors and the 0.1 uF / 1 uF capacitors in 0201, so decoupling fits within 2 mm of its chip pin
    pkg=lambda ref,val: '0201' if ref[0]=='R' or (ref[0]=='C' and val.split()[0] in ('0.1uF','1uF','DNP')) else '0402' if ref[0] in 'CR' and '06' not in val else ''
    for ref,val,a,b in P: w.writerow([ref,val,pkg(ref,val), f'{a} to {b}'])
    for k,n in PADS.items(): w.writerow([k,'pad','', n])
print('U1 map:'); 
for p in sorted(used['U1']):
    n=used['U1'][p]
    if n not in ('NC',): 
        name=[k for k,v in PICO.items() if p in v][0]; print(f' {p}:{name}={n}',end=';')
print(); print('counts: C',sum(1 for r in P if r[0][0]=='C'),'R',sum(1 for r in P if r[0][0]=='R'))
