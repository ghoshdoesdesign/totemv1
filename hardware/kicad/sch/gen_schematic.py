"""Generate the Totem v1 schematic (KiCad 9) from the netlist file.

    /usr/bin/python3 gen_schematic.py     # writes ../totem_board_v1.kicad_sch

Every pin carries a net label named as in ../../totem_board_v1_netlist.csv; unused pins get a no-connect flag.
Parts are grouped by block. Symbols come from KiCad's standard libraries and Espressif's library.
"""
import copy, csv, os, sys, uuid
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from sexpr import parse, dump, find, first, walk, Str
from build_pcb import pads_for, FP, passive_fp, PADSIZE

HW = os.path.dirname(os.path.dirname(HERE))
S = '/usr/share/kicad/symbols/'
ESP_SYM = os.path.join(HW, 'lib', 'Espressif.kicad_sym')
U = lambda: Str(str(uuid.uuid4()))

SYM = {  # ref prefix or ref -> (lib file, lib nickname, symbol name)
    'U1': (ESP_SYM, 'Espressif', 'ESP32-S3-PICO-1'),
    'U2': (S + 'Regulator_Linear.kicad_sym', 'Regulator_Linear', 'XC6220B331MR'),
    'U3': (S + 'Battery_Management.kicad_sym', 'Battery_Management', 'MCP73831-2-OT'),
    'U4': (S + 'Regulator_Linear.kicad_sym', 'Regulator_Linear', 'LP5907MFX-2.8'),
    'U5': (S + 'Regulator_Linear.kicad_sym', 'Regulator_Linear', 'LP5907MFX-1.5'),
    'U6': (S + 'Audio.kicad_sym', 'Audio', 'MAX98357A'),
    'MK1': (S + 'Sensor_Audio.kicad_sym', 'Sensor_Audio', 'SPH0641LU4H-1'),
    'J1': (S + 'Connector_Generic.kicad_sym', 'Connector_Generic', 'Conn_01x24'),
    'J2': (S + 'Connector.kicad_sym', 'Connector', 'Conn_Coaxial'),
    'J3': (S + 'Connector.kicad_sym', 'Connector', 'USB_C_Receptacle_USB2.0_16P'),
    'R': (S + 'Device.kicad_sym', 'Device', 'R'),
    'C': (S + 'Device.kicad_sym', 'Device', 'C'),
    'D': (S + 'Device.kicad_sym', 'Device', 'LED'),
    'FB': (S + 'Device.kicad_sym', 'Device', 'FerriteBead'),
    'SW': (S + 'Switch.kicad_sym', 'Switch', 'SW_Push'),
    'PAD': (S + 'Connector.kicad_sym', 'Connector', 'TestPoint'),
    'PWR_FLAG': (S + 'power.kicad_sym', 'power', 'PWR_FLAG'),
}
def sym_key(ref):
    if ref in SYM: return ref
    if ref in PADSIZE or ref.startswith('TP_'): return 'PAD'
    for k in ('FB', 'SW', 'R', 'C', 'D'):
        if ref.startswith(k): return k
    raise KeyError(ref)

BLOCKS = [  # (title, x0, y0, width, refs)
    ('Power: USB-C, charger, 3.3 V, battery', 20, 30, 380, ['J3', 'U3', 'U2', 'R20', 'R21', 'C12', 'R4', 'R5', 'D1', 'C13', 'C1',
        'C2', 'C3', 'R6', 'R7', 'C14', 'BAT+', 'BAT-', 'CHG+', 'CHG-']),
    ('Processor: ESP32-S3-PICO-1, antenna, buttons, light, touch, debug', 20, 175, 380, ['U1', 'J2', 'R3', 'C10', 'C11', 'C4', 'C5',
        'C6', 'C7', 'C8', 'C15', 'C20', 'R1', 'C9', 'SW2', 'R2', 'SW1', 'R19', 'D3', 'R18', 'TOUCH', 'SW3', 'TP_3V3', 'TP_EN',
        'TP_IO0', 'TP_TX', 'TP_RX', 'TP_DP', 'TP_DN', 'TP_GND']),
    ('Camera: connector, 2.8 V and 1.5 V supplies, privacy light', 420, 30, 400, ['J1', 'U4', 'U5', 'R8', 'C16', 'FB1', 'C17',
        'C18', 'C19', 'R9', 'C21', 'C22', 'C23', 'R10', 'R11', 'R12', 'C24', 'R13', 'R14', 'D2']),
    ('Sound: microphone, speaker amplifier', 420, 330, 400, ['MK1', 'R15', 'R16', 'C25', 'U6', 'R17', 'C26', 'C27', 'SPK+', 'SPK-']),
]


def load_symbol(libfile, nick, name):
    top = parse(open(libfile).read())[0]
    syms = {s[1]: s for s in find(top, 'symbol')}
    s = copy.deepcopy(syms[name])
    ext = first(s, 'extends')
    if ext:  # flatten: base graphics and pins, this symbol's properties
        base = copy.deepcopy(syms[ext[1]])
        props = find(s, 'property')
        s = [x for x in base if not (isinstance(x, list) and x and x[0] == 'property')]
        s[1] = name
        for i, p in enumerate(props): s.insert(2 + i, p)
        for sub in find(s, 'symbol'):
            sub[1] = Str(name + sub[1][len(ext[1]):])
    # split pins written as "[a,b]" into stacked pins (KiCad 9 does not read the bracket form)
    for sub in walk(s):
        for i, p in enumerate(list(sub)):
            if isinstance(p, list) and p and p[0] == 'pin':
                num = first(p, 'number')
                if num and num[1].startswith('['):
                    nums = num[1].strip('[]').split(',')
                    num[1] = Str(nums[0])
                    for extra in nums[1:]:
                        q = copy.deepcopy(p); first(q, 'number')[1] = Str(extra)
                        sub.append(q)
    # KiCad 10 display settings that KiCad 9 cannot read (Espressif's library is saved by KiCad 10)
    def strip(x):
        if isinstance(x, list):
            x[:] = [i for i in x if not (isinstance(i, list) and i and i[0] in ('show_name', 'do_not_autoplace', 'duplicate_pin_numbers_are_jumpers', 'in_pos_files'))]
            for i in x: strip(i)
    strip(s)
    s[1] = Str(f'{nick}:{name}')
    return s


def pin_points(libsym):
    """number -> (x, y, angle) in symbol coordinates (y up)."""
    out = {}
    for n in walk(libsym):
        if n and n[0] == 'pin':
            at = first(n, 'at'); num = first(n, 'number')[1]
            out.setdefault(num, (float(at[1]), float(at[2]), int(float(at[3]) if len(at) > 3 else 0)))
    return out


def extent(libsym):
    xs, ys = [], []
    for n in walk(libsym):
        if n and n[0] in ('pin',):
            at = first(n, 'at'); xs.append(float(at[1])); ys.append(float(at[2]))
        if n and n[0] == 'rectangle':
            for k in ('start', 'end'):
                a = first(n, k); xs.append(float(a[1])); ys.append(float(a[2]))
    return min(xs), max(xs), min(ys), max(ys)


def grid(v): return round(v / 2.54) * 2.54


def main():
    nets_by_pin = {}  # (ref, symbol pin) -> net
    with open(os.path.join(HW, 'totem_board_v1_netlist.csv')) as f:
        for net, conns in list(csv.reader(f))[1:]:
            for c in conns.split():
                ref, pin = c.rsplit('.', 1)
                for p in pads_for(ref, pin): nets_by_pin[(ref, p)] = net
    vals = {}
    with open(os.path.join(HW, 'totem_board_v1_parts.csv')) as f:
        for row in list(csv.reader(f))[1:]: vals[row[0]] = row[1]
    refs = sorted({r for r, _ in nets_by_pin})

    libs = {}
    for k, (lf, nick, name) in SYM.items():
        libs[k] = load_symbol(lf, nick, name)

    root = U()
    sch = ['kicad_sch', ['version', '20250114'], ['generator', Str('eeschema')], ['generator_version', Str('9.0')],
           ['uuid', root], ['paper', Str('A1')],
           ['title_block', ['title', Str('Totem board v1')], ['date', Str('2026-12-17')], ['rev', Str('1')],
            ['comment', '1', Str('Generated from totem_board_v1_netlist.csv by gen_schematic.py')]]]
    used_libs = {}
    items = []

    def place(ref, key, x, y, value, footprint):
        lib = libs[key]; used_libs[key] = lib
        x, y = grid(x), grid(y)
        inst = ['symbol', ['lib_id', lib[1]], ['at', x, y, 0], ['unit', 1], ['exclude_from_sim', 'no'], ['in_bom', 'yes'],
                ['on_board', 'yes'], ['dnp', 'yes' if value == 'DNP' else 'no'], ['uuid', U()]]
        x0, x1, y0, y1 = extent(lib)
        ref_vis = key != 'PWR_FLAG'
        inst.append(['property', Str('Reference'), Str(ref), ['at', x + x1 + 1.5, y - y1, 0],
                     ['effects', ['font', ['size', 1.27, 1.27]], ['justify', 'left']] + ([] if ref_vis else [['hide', 'yes']])])
        inst.append(['property', Str('Value'), Str(value), ['at', x + x1 + 1.5, y - y1 + 2.0, 0],
                     ['effects', ['font', ['size', 1.0, 1.0]], ['justify', 'left']]])
        inst.append(['property', Str('Footprint'), Str(footprint), ['at', x, y, 0],
                     ['effects', ['font', ['size', 1.27, 1.27]], ['hide', 'yes']]])
        pp = pin_points(lib)
        for num in pp: inst.append(['pin', Str(num), ['uuid', U()]])
        inst.append(['instances', ['project', Str('totem_board_v1'), ['path', Str('/' + root), ['reference', Str(ref)], ['unit', 1]]]])
        items.append(inst)
        return x, y, pp

    def label(net, px, py, pang):
        ang = {0: 180, 180: 0, 90: 270, 270: 90}[pang % 360]
        items.append(['label', Str(net), ['at', round(px, 4), round(py, 4), ang],
                      ['effects', ['font', ['size', 1.0, 1.0]], ['justify', 'right' if ang in (180, 270) else 'left']],
                      ['uuid', U()]])

    def fp_name(ref):
        if ref in FP: lib, n = FP[ref]
        elif ref in PADSIZE or ref.startswith('TP_') or ref == 'SW3': return 'Totem:pad'
        else: lib, n = passive_fp(ref, vals.get(ref, ''))
        return os.path.basename(lib).replace('.pretty', '') + ':' + n

    placed = set()
    for title, bx, by, bw, brefs in BLOCKS:
        items.append(['text', Str(title), ['exclude_from_sim', 'no'], ['at', bx, by - 8, 0],
                      ['effects', ['font', ['size', 3, 3], ['bold', 'yes']], ['justify', 'left']], ['uuid', U()]])
        cx, cy, rowh = bx + 12, by + 8, 0
        for ref in brefs:
            key = sym_key(ref); lib = libs[key]
            x0, x1, y0, y1 = extent(lib)
            w = (x1 - x0) + 30; h = (y1 - y0) + 18
            if cx + w > bx + bw: cx, cy, rowh = bx + 12, cy + rowh, 0
            x, y, pp = place(ref, key, cx - x0 + 12, cy + y1 + 4, vals.get(ref, ''), fp_name(ref))
            placed.add(ref)
            for num, (px, py, pang) in pp.items():
                net = nets_by_pin.get((ref, num))
                sx, sy = x + px, y - py
                if net: label(net, sx, sy, pang)
                else: items.append(['no_connect', ['at', round(sx, 4), round(sy, 4)], ['uuid', U()]])
            cx += w; rowh = max(rowh, h)
    missing = set(refs) - placed
    if missing: sys.exit(f'not placed in any block: {sorted(missing)}')

    # power flags on nets that no part drives
    for i, net in enumerate(os.environ.get('PWR_FLAGS', 'GND,VBUS,CAM_AVDD').split(',')):
        x, y, pp = place(f'#FLG0{i + 1}', 'PWR_FLAG', 760 + 22 * i, 540, 'PWR_FLAG', '')
        for num, (px, py, pang) in pp.items(): label(net, x + px, y - py, pang)

    sch.append(['lib_symbols'] + list(used_libs.values()))
    sch += items
    sch.append(['sheet_instances', ['path', Str('/'), ['page', Str('1')]]])
    out = os.path.join(os.path.dirname(HERE), 'totem_board_v1.kicad_sch')
    open(out, 'w').write(dump(sch) + '\n')
    print('wrote', out, f'({len(placed)} parts)')


if __name__ == '__main__':
    main()
