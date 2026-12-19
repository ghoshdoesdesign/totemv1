"""Build the Totem v1 board (KiCad 9) from the netlist that design.py writes.

    /usr/bin/python3 build_pcb.py            # writes totem_board_v1.kicad_pcb

Connectivity comes only from ../totem_board_v1_netlist.csv; this script decides
footprints, the layer stack and part placement. The outline comes from
../mech/board_outline.json (written by ../mech/shell_fit.py from the shell's inside profile):
board x and y are the shell drawing's X and Z, seen from the board's front, which faces the
shell floor. Parts sit on both sides: the camera connector J1 (opening towards the camera),
the camera regulators and camera passives on the back, everything else on the front.
Tracks are not routed yet.
"""
import csv, json, math, os, re, sys
import numpy as np
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
KF = '/usr/share/kicad/footprints/'
ESP = os.path.join(HW, 'lib', 'Espressif.pretty')
MM = pcbnew.FromMM

# ---------- outline (mm) ----------
OUTLINE = json.load(open(os.path.join(HW, 'mech', 'board_outline.json')))
MAIN = [tuple(p) for p in OUTLINE['main']]         # main board corners
TX0, TY0, TX1, TY1 = OUTLINE['tail']               # snap-off USB tail, at the speaker end
BX0, BY0, BX1, BY1 = OUTLINE['bridge']             # the bridge that carries tracks across the slot
X0, X1 = min(x for x, _ in MAIN), max(x for x, _ in MAIN)
Y0, Y1 = min(y for _, y in MAIN), max(y for _, y in MAIN)
CX, CY = (X0 + X1) / 2, (Y0 + Y1) / 2
EDGE = 0.25                                        # courtyard to board edge


def poly_mask(poly, x0, y0, nx, ny, g):
    """Cells of a grid (pitch g, origin x0, y0) whose centres lie inside the polygon."""
    xs = x0 + (np.arange(nx) + 0.5) * g; ys = y0 + (np.arange(ny) + 0.5) * g
    gx, gy = np.meshgrid(xs, ys); m = np.zeros(gx.shape, bool)
    for (ax, ay), (bx, by) in zip(poly, poly[1:] + poly[:1]):
        if ay == by: continue
        hit = ((ay > gy) != (by > gy)) & (gx < (bx - ax) * (gy - ay) / (by - ay) + ax)
        m ^= hit
    return m


MG = 0.05
MASK = poly_mask(MAIN, X0 - 1, Y0 - 1, int((X1 - X0 + 2) / MG), int((Y1 - Y0 + 2) / MG), MG)


def in_main(r):
    """True when the box r, grown by EDGE, lies inside the main outline."""
    ix0, iy0 = int((r[0] - EDGE - X0 + 1) / MG), int((r[1] - EDGE - Y0 + 1) / MG)
    ix1, iy1 = int((r[2] + EDGE - X0 + 1) / MG), int((r[3] + EDGE - Y0 + 1) / MG)
    if ix0 < 0 or iy0 < 0 or ix1 >= MASK.shape[1] or iy1 >= MASK.shape[0]: return False
    return bool(MASK[iy0, ix0:ix1 + 1].all() and MASK[iy1, ix0:ix1 + 1].all() and
                MASK[iy0:iy1 + 1, ix0].all() and MASK[iy0:iy1 + 1, ix1].all())

# ---------- footprints ----------
FP = {
    'U1': (ESP, 'LGA-56-1EP_7x7mm_P0.4mm_EP4x4mm'),
    'U2': (KF + 'Package_TO_SOT_SMD.pretty', 'SOT-23-5'),
    'U3': (KF + 'Package_TO_SOT_SMD.pretty', 'SOT-23-5'),
    'U4': (KF + 'Package_TO_SOT_SMD.pretty', 'SOT-23-5'),
    'U5': (KF + 'Package_TO_SOT_SMD.pretty', 'SOT-23-5'),
    'U6': (KF + 'Package_DFN_QFN.pretty', 'TQFN-16-1EP_3x3mm_P0.5mm_EP1.23x1.23mm'),
    'MK1': (KF + 'Sensor_Audio.pretty', 'Knowles_LGA-5_3.5x2.65mm'),
    'J1': (KF + 'Connector_FFC-FPC.pretty', 'Hirose_FH12-24S-0.5SH_1x24-1MP_P0.50mm_Horizontal'),
    'J2': (KF + 'Connector_Coaxial.pretty', 'U.FL_Hirose_U.FL-R-SMT-1_Vertical'),
    'J3': (KF + 'Connector_USB.pretty', 'USB_C_Receptacle_HCTL_HC-TYPE-C-16P-01A'),
    'SW1': (KF + 'Button_Switch_SMD.pretty', 'SW_Push_1P1T-SH_NO_CK_KMR2xxG'),
    'SW2': (KF + 'Button_Switch_SMD.pretty', 'SW_Push_1P1T-SH_NO_CK_KMR2xxG'),
}
PKG = {}   # ref -> package column of the parts file (filled by read_netlist)
def passive_fp(ref, value):
    if PKG.get(ref) == '0201':
        return (KF + ('Resistor_SMD.pretty' if ref[0] == 'R' else 'Capacitor_SMD.pretty'),
                ('R' if ref[0] == 'R' else 'C') + '_0201_0603Metric')
    if ref.startswith('R'): return (KF + 'Resistor_SMD.pretty', 'R_0402_1005Metric')
    if ref.startswith('D'): return (KF + 'LED_SMD.pretty', 'LED_0402_1005Metric')
    if ref.startswith('FB'): return (KF + 'Inductor_SMD.pretty', 'L_0402_1005Metric')
    if ref.startswith('C'):
        return (KF + 'Capacitor_SMD.pretty', 'C_0603_1608Metric' if '0603' in value else 'C_0402_1005Metric')
    return None

# netlist pin -> footprint pad, where they differ
USBC = {'GND': ['A1', 'A12', 'B1', 'B12'], 'VBUS': ['A4', 'A9', 'B4', 'B9'], 'CC1': ['A5'], 'CC2': ['B5'],
        'DP1': ['A6'], 'DN1': ['A7'], 'DP2': ['B6'], 'DN2': ['B7'], 'SBU1': ['A8'], 'SBU2': ['B8'], 'SHIELD': ['S1']}
def pads_for(ref, pin):
    if ref == 'J3': return USBC[pin]
    if ref == 'J2' and pin == '3': return ['2']          # both U.FL ground pads are numbered 2
    if ref.startswith('D'): return [{'1': '2', '2': '1'}[pin]]   # netlist pin 1 = anode; KiCad LED pad 2 = anode
    return [pin]

# copper-only pads (no part): (width, height) mm
PADSIZE = {'BAT+': (1.6, 1.2), 'BAT-': (1.6, 1.2), 'SPK+': (1.2, 1.0), 'SPK-': (1.2, 1.0), 'TOUCH': (1.2, 1.0),
           'CHG+': (1.6, 1.2), 'CHG-': (1.6, 1.2)}
TP = 0.9  # test pad diameter

# ---------- fixed placement: ref -> (x, y, rotation deg, side) ----------
# Front = the side facing the shell's open face. J1 and U1 are both on the front:
# J1: opening towards the camera (+x), its centre line on the camera axis, pad 1 at the high-y end.
# U1: straight left of J1's contact row, turned so its camera pins 15-24 face J1 pins 13-22 in the same
# order (short straight tracks on layer 1, no vias); the antenna pin 1 is at U1's lower left, next to J2.
J1_X, J1_Y = OUTLINE['j1_open_x'] - 4.45, OUTLINE['j1_axis_y']
U1_GAP = float(os.environ.get('U1_GAP', '0.9'))    # U1's pads to J1's contacts: room for the camera tracks
U1_X, U1_Y = J1_X - 1.85 - 0.65 - U1_GAP - 3.77, J1_Y - 3.46
TYM = (TY0 + TY1) / 2
FIXED = {
    'J1': (J1_X, J1_Y, 90, 'F'),
    'U1': (U1_X, U1_Y, 90, 'F'),
    'J2': (U1_X - 7.8, U1_Y + 2.3, 180, 'F'),      # antenna connector left of U1, signal pad towards U1 pin 1
    'R3': (U1_X - 4.92, U1_Y + 3.42, 180, 'F'),     # 0R antenna link, pad 1 towards U1 pin 1 (path under 5 mm)
    # microphone on the back with its sound port through the board into the clear corner between U1
    # and J1 (the port faces the shell's open face); the end away from the speaker
    'MK1': (J1_X - 2.39, J1_Y - 7.0, 'port-up', 'B'),
    # wire pads, grouped at the speaker end of the front
    'SPK+': (7.0, 2.6, 0, 'F'), 'SPK-': (8.6, 2.6, 0, 'F'),
    'BAT+': (6.9, 4.7, 0, 'F'), 'BAT-': (8.8, 4.7, 0, 'F'),
    'CHG+': (10.7, 3.35, 0, 'F'), 'CHG-': (10.7, 5.0, 0, 'F'),   # clear of the two speaker tracks along the edge
    # touch: its series resistor on the front straight below U1's touch pin, the wire pad beside it (no vias)
    'R18': (U1_X - 0.2, U1_Y + 5.11, 270, 'F'), 'TOUCH': (14.2, 12.15, 0, 'F'),
    # the way from the board to the tail (front, y 5.6 to 7.0 at the speaker-end edge) is kept free of pads.
    # charger on the back under the battery pads, next to the tail's USB power
    'U3': (8.6, 3.9, 180, 'B'),
    # speaker amplifier on the back below U1, next to U1's sound pins
    'U6': (20.5, 13.9, 180, 'B'),                   # speaker pins away from J1's via rows
    # tail
    'J3': (TX0 + 4.2, TYM, 270, 'F'),
    'SW1': (TX1 - 3.3, TYM - 3.1, 0, 'F'),
    'SW2': (TX1 - 3.3, TYM + 3.1, 0, 'F'),
}
# anchors for the larger back parts (the placer takes the nearest free spot)
ANCHOR = {'U4': (J1_X + 0.5, J1_Y + 4.5), 'U5': (J1_X + 0.5, J1_Y + 0.5),
          'U2': (U1_X - 1.0, U1_Y - 0.4)}
# decoupling: capacitor -> the chip pin it serves. Proposed assignment (the requirements name no pairs);
# layout rule: each sits within DECAP_MAX of that pin. Placed right after the chips, either side.
DECAP = {
    'C4': ('U1', '2'), 'C3': ('U1', '3'), 'C5': ('U1', '20'), 'C7': ('U1', '20'), 'C6': ('U1', '46'),
    'C8': ('U1', '56'), 'C25': ('MK1', '5'),
    'C2': ('U2', '5'), 'C1': ('U2', '3'), 'C15': ('U4', '1'), 'C20': ('U5', '1'),
    'C13': ('U3', '3'), 'C12': ('U3', '4'), 'C26': ('U6', '7'), 'C27': ('U6', '8'),
    'C16': ('U4', '5'), 'C22': ('U5', '5'), 'C19': ('J1', '11'), 'C23': ('J1', '10'),
    'C17': ('J1', '4'), 'C18': ('J1', '4'),
}
DECAP_MAX = 2.0
# antenna matching pads (not fitted by default): placed hard against the antenna pad they shunt
RFPAD = {'C10': ('R3', '1'), 'C11': ('J2', '1')}
TARGET = {**DECAP, **RFPAD}
# parts placed next to a named part's pin on the given net, so their nets do not cross the board:
# the camera pull-ups and ferrite at the camera connector, the mic select straps at the mic,
# the regulator enable pull-down at the regulator, the battery divider's top resistor at the battery pad
NEAR = {'R10': ('J1', 'CAM_SIOD'), 'R11': ('J1', 'CAM_SIOC'), 'R12': ('J1', 'CAM_RESET'), 'FB1': ('J1', 'CAM_AVDD'),
        'R15': ('MK1', 'MIC_SEL'), 'R16': ('MK1', 'MIC_SEL'), 'R8': ('U4', 'CAM_PWR_EN'), 'R6': ('BAT+', 'VSYS')}
TAIL_REFS = {'J3', 'SW1', 'SW2', 'R20', 'R21'} | {r for r in ['TP_3V3', 'TP_EN', 'TP_IO0', 'TP_TX', 'TP_RX',
                                                              'TP_DP', 'TP_DN', 'TP_GND']}
WIRE_PADS = {'BAT+', 'BAT-', 'SPK+', 'SPK-', 'TOUCH', 'CHG+', 'CHG-'}   # on the front: reachable with the board in the shell
HOLE_CLEAR = 0.6  # mm, front-side keep-clear around the microphone's sound port (the mic is on the back)


def read_netlist():
    pins = {}   # ref -> {pin: net}
    with open(os.path.join(HW, 'totem_board_v1_netlist.csv')) as f:
        for row in list(csv.reader(f))[1:]:
            net, conns = row[0], row[1].split()
            for c in conns:
                ref, pin = c.rsplit('.', 1)
                pins.setdefault(ref, {})[pin] = net
    vals = {}
    with open(os.path.join(HW, 'totem_board_v1_parts.csv')) as f:
        for row in list(csv.reader(f))[1:]:
            vals[row[0]] = row[1]; PKG[row[0]] = row[2]
    return pins, vals


def custom_pad_fp(board, ref, w, h, round_=False):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref); fp.SetValue('pad')
    fp.SetFPID(pcbnew.LIB_ID('Totem', f'Pad_{"Round" if round_ else "Rect"}_{w:g}x{h:g}mm'))   # named, for DSN/SES
    p = pcbnew.PAD(fp)
    p.SetNumber('1')
    p.SetShape(pcbnew.PAD_SHAPE_CIRCLE if round_ else pcbnew.PAD_SHAPE_ROUNDRECT)
    p.SetSize(pcbnew.VECTOR2I(MM(w), MM(h)))
    p.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
    p.SetLayerSet(p.SMDMask())
    fp.Add(p)
    return fp


def two_pad_fp(board, ref):
    fp = pcbnew.FOOTPRINT(board)
    fp.SetReference(ref); fp.SetValue('button pads (optional)')
    fp.SetFPID(pcbnew.LIB_ID('Totem', 'Pads_2x_0.8x1.0mm_P1.4mm'))
    for n, x in (('1', -0.7), ('2', 0.7)):
        p = pcbnew.PAD(fp)
        p.SetNumber(n); p.SetShape(pcbnew.PAD_SHAPE_ROUNDRECT)
        p.SetSize(pcbnew.VECTOR2I(MM(0.8), MM(1.0)))
        p.SetAttribute(pcbnew.PAD_ATTRIB_SMD); p.SetLayerSet(p.SMDMask())
        p.SetPosition(pcbnew.VECTOR2I(MM(x), 0))
        fp.Add(p)
    return fp


def rect(fp, margin=0.0):
    """Axis-aligned keep box of a placed footprint: courtyard if any, else pads, in mm."""
    xs, ys = [], []
    lay = pcbnew.F_CrtYd if not fp.IsFlipped() else pcbnew.B_CrtYd
    for it in fp.GraphicalItems():
        if it.GetLayer() == lay:
            b = it.GetBoundingBox()
            xs += [b.GetLeft(), b.GetRight()]; ys += [b.GetTop(), b.GetBottom()]
    if not xs:
        for p in fp.Pads():
            b = p.GetBoundingBox()
            xs += [b.GetLeft(), b.GetRight()]; ys += [b.GetTop(), b.GetBottom()]
        margin += 0.15
    return (min(xs) / 1e6 - margin, min(ys) / 1e6 - margin, max(xs) / 1e6 + margin, max(ys) / 1e6 + margin)


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def grow(r, d):
    return (r[0] - d, r[1] - d, r[2] + d, r[3] + d)


# routing room (proposed): only U1's own decoupling capacitors may sit within U1_RING of U1's pads on
# the front, so its signal pins can fan out; other parts keep PART_GAP between courtyards for tracks
U1_RING = float(os.environ.get('U1_RING', '1.8'))
PART_GAP = float(os.environ.get('PART_GAP', '0.15'))


def main():
    pins, vals = read_netlist()
    board = pcbnew.BOARD()
    board.SetCopperLayerCount(int(os.environ.get('LAYERS', '4')))   # requirement: 4
    ds = board.GetDesignSettings()
    ds.SetBoardThickness(MM(0.8))
    # proposed rules: confirm against the chosen factory's published capabilities before ordering
    ds.m_TrackMinWidth = MM(0.1); ds.m_MinClearance = MM(0.1)
    ds.m_ViasMinSize = MM(0.25); ds.m_MinThroughDrill = MM(0.15)   # JLCPCB multilayer minimums (capabilities page, 2026-12-18)
    ds.m_HoleToHoleMin = MM(0.2)
    ds.m_CopperEdgeClearance = MM(0.2)
    ds.m_HoleClearance = MM(0.15)  # USB-C footprint: its own pads sit 0.18 mm from its locating holes
    nc = ds.m_NetSettings.GetDefaultNetclass()
    nc.SetClearance(MM(0.1)); nc.SetTrackWidth(MM(0.1)); nc.SetViaDiameter(MM(0.4)); nc.SetViaDrill(MM(0.2))

    nets = {}
    def net(name):
        if name not in nets:
            n = pcbnew.NETINFO_ITEM(board, name); board.Add(n); nets[name] = n
        return nets[name]

    # ---- outline: main board, slot, tail ----
    def seg(a, b):
        s = pcbnew.PCB_SHAPE(board); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(pcbnew.Edge_Cuts)
        s.SetStart(pcbnew.VECTOR2I(MM(a[0]), MM(a[1]))); s.SetEnd(pcbnew.VECTOR2I(MM(b[0]), MM(b[1])))
        s.SetWidth(MM(0.05)); board.Add(s)
    # main outline; on its straight speaker-end edge the bridge leads out to the tail
    poly = []
    for a, b in zip(MAIN, MAIN[1:] + MAIN[:1]):
        poly.append(a)
        if abs(a[0] - X0) < 1e-6 and abs(b[0] - X0) < 1e-6:        # the speaker-end edge
            ya, yb = (BY0, BY1) if a[1] < b[1] else (BY1, BY0)
            ta, tb = (TY0, TY1) if a[1] < b[1] else (TY1, TY0)
            poly += [(X0, ya), (TX1, ya), (TX1, ta), (TX0, ta), (TX0, tb), (TX1, tb), (TX1, yb), (X0, yb)]
    for a, b in zip(poly, poly[1:] + poly[:1]): seg(a, b)

    # ---- create footprints ----
    fps = {}
    for ref in pins:
        if ref in FP: lib, name = FP[ref]
        elif ref == 'SW3': fps[ref] = two_pad_fp(board, ref); continue
        elif ref in PADSIZE: fps[ref] = custom_pad_fp(board, ref, *PADSIZE[ref]); continue
        elif ref.startswith('TP_'): fps[ref] = custom_pad_fp(board, ref, TP, TP, round_=True); continue
        else: lib, name = passive_fp(ref, vals.get(ref, ''))
        fp = pcbnew.FootprintLoad(lib, name)
        if fp is None: sys.exit(f'footprint not found for {ref}: {name}')
        fp.SetReference(ref); fp.SetValue(vals.get(ref, ''))
        fps[ref] = fp
    for ref, fp in fps.items():
        # the board is too dense for printed labels: references go on the assembly (fab) layer
        fp.Reference().SetLayer(pcbnew.F_Fab); fp.Value().SetVisible(False)
        board.Add(fp)
        for pin, n in pins[ref].items():
            for padnum in pads_for(ref, pin):
                found = [p for p in fp.Pads() if p.GetNumber() == padnum]
                if not found: sys.exit(f'{ref}: no pad {padnum} for netlist pin {pin}')
                for p in found: p.SetNet(net(n))

    placed = {'F': [], 'B': []}
    def put(ref, x, y, rot, side):
        fp = fps[ref]
        if fp.IsFlipped() != (side == 'B'):
            fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
        fp.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        fp.SetOrientationDegrees(rot)
        return rect(fp)

    def inside(r, tail):
        if not tail: return in_main(r)
        return r[0] >= TX0 + EDGE and r[2] <= TX1 - EDGE and r[1] >= TY0 + EDGE and r[3] <= TY1 - EDGE

    def port_xy():
        for p in fps['MK1'].Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH:
                return p.GetPosition().x / 1e6, p.GetPosition().y / 1e6
    mic_hole = None
    for ref, (x, y, rot, side) in FIXED.items():
        if rot == 'port-up':                       # the turn that puts the sound port above the part's centre
            rot = next(a for a in (0, 180) if put(ref, x, y, a, side) and port_xy()[1] < y)
        r = put(ref, x, y, rot, side)
        if ref == 'MK1':
            cx, cy = port_xy()
            mic_hole = (cx - HOLE_CLEAR, cy - HOLE_CLEAR, cx + HOLE_CLEAR, cy + HOLE_CLEAR)
        if ref == 'J2':
            # J2's copper keep-out under its signal pin applies to every layer: block it on the back too
            for z in fps['J2'].Zones():
                bb = z.GetBoundingBox()
                placed['B'].append(('J2-keepout', (bb.GetLeft() / 1e6 - 0.1, bb.GetTop() / 1e6 - 0.1,
                                                   bb.GetRight() / 1e6 + 0.1, bb.GetBottom() / 1e6 + 0.1)))
        if ref == 'R3':
            # no part on the back under the antenna track: its pads could only be reached by copper beneath the antenna
            placed['B'].append(('antenna-keepout', (x - 3.4, y - 1.45, x + 1.7, y + 0.45)))
        tail = x < X0
        if not inside(r, tail) and ref != 'J3':
            print(f'WARN fixed {ref} outside outline: {[round(v, 2) for v in r]}')
        placed[side].append((ref, r))
    u1p = [p.GetBoundingBox() for p in fps['U1'].Pads()]
    ring = grow((min(b.GetLeft() for b in u1p) / 1e6, min(b.GetTop() for b in u1p) / 1e6,
                 max(b.GetRight() for b in u1p) / 1e6, max(b.GetBottom() for b in u1p) / 1e6), U1_RING)
    def blocked(ref, r, side):
        own = ref in TARGET and TARGET[ref][0] == 'U1' or ref in RFPAD
        if side == 'F' and not own and overlap(r, ring): return True
        g = 0 if ref in TARGET else PART_GAP
        return any(overlap(grow(r, g), q) for _, q in placed[side])

    # microphone: front, near the free back corner so its sound hole has clear copper on the back
    # anchors for remaining parts
    def pad_xy(ref, pin):
        fp = fps[ref]
        for padnum in pads_for(ref, pin):
            for p in fp.Pads():
                if p.GetNumber() == padnum:
                    return p.GetPosition().x / 1e6, p.GetPosition().y / 1e6
    ic_like = set(FP)

    # ---- greedy placement ----
    order = ['U4', 'U5', 'U2']
    rest = [r for r in pins if r not in FIXED and r not in order]
    # passives on the antenna path first, then by size
    pri = {'C10': 0, 'C11': 0}
    # order: antenna passives, board-edge pads, decoupling, then the rest (capacitors first)
    rank = lambda r: pri.get(r, 1 if r in WIRE_PADS else 2 if r in DECAP else 3)
    dorder = list(DECAP)
    rest.sort(key=lambda r: (rank(r), dorder.index(r) if r in DECAP else 0, 0 if r.startswith('C') else 1, r))
    def anchor(ref):
        if ref in NEAR and os.environ.get('NEAR', '1') == '1':
            other, n = NEAR[ref]
            for opin, on in pins.get(other, {}).items():
                if on == n and (other in FIXED or other in done) and pad_xy(other, opin): return pad_xy(other, opin)
        best = None
        for pin, n in pins[ref].items():
            if n in ('GND', 'NC'): continue
            for other, op in pins.items():
                if other == ref or other not in FIXED and other not in done: continue
                for opin, on in op.items():
                    if on == n:
                        xy = pad_xy(other, opin)
                        if xy and (best is None or (other in ic_like and best[1] not in ic_like)):
                            best = (xy, other)
        return best[0] if best else (((TX0 + TX1) / 2, TYM) if ref in TAIL_REFS else (CX, CY))
    def side_of(ref):
        if ref in WIRE_PADS: return 'F'
        if ref.startswith('TP_'): return 'B'
        return 'B'                                  # every other part: the back (shell floor side)

    done = set(FIXED)

    def place_decap(ref):
        chip, pin = TARGET[ref]
        tx, ty = pad_xy(chip, pin)
        fp = fps[ref]
        sup = [p for p in fp.Pads() if p.GetNumber() and p.GetNetname() not in ('GND', '')][0]
        offs = []
        for side in (('F',) if ref in RFPAD else ('F', 'B')):      # antenna pads stay on the antenna's layer
            for rot in (0, 90, 180, 270):
                put(ref, 0, 0, rot, side)
                offs.append((side, rot, sup.GetPosition().x / 1e6, sup.GetPosition().y / 1e6))
        cands = []
        for i in range(-30, 31):
            for j in range(-30, 31):
                for side, rot, ox, oy in offs:
                    x, y = tx + i * 0.1 - ox, ty + j * 0.1 - oy      # supply pad lands on a 0.1 mm grid round the pin
                    d = math.hypot(i * 0.1, j * 0.1)
                    cands.append((d, side, rot, x, y))
        home = FIXED[chip][3] if chip in FIXED else 'B'        # at equal distance, the chip's own side first
        cands.sort(key=lambda c: (round(c[0], 3), c[1] != home))
        if home == 'B' and ref not in RFPAD:                   # a back chip's capacitor stays on the back while one fits in range
            cands = [c for c in cands if c[1] == 'B' and c[0] <= DECAP_MAX] + cands
        for d, side, rot, x, y in cands:
            r = put(ref, x, y, rot, side)
            if not inside(r, False): continue
            if blocked(ref, r, side): continue
            if side == 'F' and mic_hole and overlap(r, mic_hole): continue
            placed[side].append((ref, r)); done.add(ref)
            if ref in DECAP and d > DECAP_MAX: print(f'WARN {ref}: {d:.2f} mm from {chip}.{pin} (limit {DECAP_MAX})')
            return r
        return None

    sw3_front = os.environ.get('SW3_FRONT', '1') == '1'
    fails = []
    for ref in order + rest:
        side = side_of(ref)
        if ref == 'SW3':  # optional button pads: whichever side has room
            side = 'B' if not sw3_front else 'F'
        tail = ref in TAIL_REFS
        if ref in TARGET:
            r = place_decap(ref)
            if r is None: fails.append(ref)
            continue
        ax, ay = anchor(ref) if ref not in ANCHOR else ANCHOR[ref]
        x0, x1 = (TX0, TX1) if tail else (X0, X1)
        ya_, yb_ = (TY0, TY1) if tail else (Y0, Y1)
        cands = []
        step = 0.25
        xi = x0
        while xi <= x1:
            yi = ya_
            while yi <= yb_:
                cands.append(((xi - ax) ** 2 + (yi - ay) ** 2, xi, yi))
                yi += step
            xi += step
        cands.sort()
        ok = False
        for _, x, y in cands:
            for rot in (0, 90):
                r = put(ref, x, y, rot, side)
                if not inside(r, tail): continue
                if blocked(ref, r, side): continue
                if side == 'F' and mic_hole and overlap(r, mic_hole): continue
                ok = True; break
            if ok: break
        if not ok:
            fails.append(ref); continue
        placed[side].append((ref, r)); done.add(ref)
    # the sound port hole (0.5 mm) is part of Knowles' footprint for MK1

    # ---- ground zones on the inner layer 2 (unbroken plane) and pours on outer layers ----
    for layer, pri_ in ((pcbnew.In1_Cu, 0),):
        z = pcbnew.ZONE(board); z.SetLayer(layer); z.SetNet(net('GND')); z.SetAssignedPriority(pri_)
        ol = z.Outline(); ol.NewOutline()
        for px, py in [(TX0, Y0), (X1, Y0), (X1, Y1), (TX0, Y1)]:
            ol.Append(MM(px), MM(py))
        board.Add(z)
    # zones are filled by `kicad-cli pcb drc --refill-zones` (filling here crashes pcbnew 9 in scripts)

    out = os.path.join(HERE, 'totem_board_v1.kicad_pcb')
    board.Save(out)
    # report
    def area(side, tail=False):
        return sum((r[2] - r[0]) * (r[3] - r[1]) for ref, r in placed[side] if (ref in TAIL_REFS) == tail)
    print(f'main board {X1 - X0:.1f} x {Y1 - Y0:.1f} mm overall ({OUTLINE["area"]:.0f} mm2), tail {TX1 - TX0:.1f} x {TY1 - TY0:.1f} mm')
    print(f'front parts on main: {sum(1 for r, _ in placed["F"] if r not in TAIL_REFS)}  courtyard area {area("F"):.0f} mm2')
    print(f'back  parts on main: {sum(1 for r, _ in placed["B"] if r not in TAIL_REFS)}  courtyard area {area("B"):.0f} mm2')
    if os.environ.get('SHOW'):
        for s_ in 'FB':
            for ref, r in placed[s_]: print(s_, ref, [round(v, 2) for v in r])
    print('NOT PLACED:', fails if fails else 'none')
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
