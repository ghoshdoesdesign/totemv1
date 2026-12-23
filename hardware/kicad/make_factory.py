"""Write the factory pack for JLCPCB from the routed board.

    /usr/bin/python3 make_factory.py

Writes hardware/factory/:
  gerbers/            copper (4 layers), mask, paste, silk, outline + Excellon drill files
  totem_board_v1_gerbers.zip
  totem_board_v1_bom_jlc.csv        Comment, Designator, Footprint, JLCPCB Part #
  totem_board_v1_cpl_jlc.csv        Designator, Mid X, Mid Y, Layer, Rotation
  totem_board_v1_print_1to1.pdf     front and back at 1:1 with a 10 mm scale bar (camera-cable check)
  drc_report.txt
  STATUS.txt                        ORDER-READY only when DRC has no errors and nothing unconnected
Parts with value "pad" (bare copper pads), "DNP" and SW3 (optional pads) are left out of the BOM
and placement files. JLCPCB part numbers come from hardware/jlc_parts.json.
"""
import csv, glob, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from collections import OrderedDict
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
PCB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'totem_board_v1.kicad_pcb')
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HW, 'factory')
LAYERS = ['F.Cu', 'In1.Cu', 'In2.Cu', 'B.Cu', 'F.Paste', 'B.Paste', 'F.Silkscreen', 'B.Silkscreen',
          'F.Mask', 'B.Mask', 'Edge.Cuts']


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in (0, 5):   # kicad-cli drc returns 5 when it finds violations
        sys.exit(f'failed: {" ".join(cmd)}\n{r.stdout}\n{r.stderr}')
    return r


def parts():
    rows = OrderedDict()
    with open(os.path.join(HW, 'totem_board_v1_parts.csv')) as f:
        for r in list(csv.reader(f))[1:]:
            rows[r[0]] = (r[1], r[2])
    return rows


def main():
    if os.path.exists(OUT): shutil.rmtree(OUT)
    os.makedirs(os.path.join(OUT, 'gerbers'))
    gdir = os.path.join(OUT, 'gerbers')

    # ---- design rules check ----
    drc = os.path.join(OUT, 'drc_report.txt')
    run(['kicad-cli', 'pcb', 'drc', '--severity-all', '-o', drc, PCB])
    js = os.path.join(tempfile.mkdtemp(prefix='drc_'), 'drc.json')
    run(['kicad-cli', 'pcb', 'drc', '--severity-all', '--format', 'json', '-o', js, PCB])
    import json
    d = json.load(open(js))
    items = d.get('violations', []) + d.get('unconnected_items', []) + d.get('schematic_parity', [])
    unconnected = len(d.get('unconnected_items', []))
    errors = sum(1 for v in d.get('violations', []) if v.get('severity') == 'error')
    counts = {}
    for v in items:
        k = f"{v.get('type')} ({v.get('severity')})"; counts[k] = counts.get(k, 0) + 1

    # ---- gerbers and drill ----
    run(['kicad-cli', 'pcb', 'export', 'gerbers', '-o', gdir + '/', '-l', ','.join(LAYERS),
         '--subtract-soldermask', PCB])
    run(['kicad-cli', 'pcb', 'export', 'drill', '-o', gdir + '/', '--format', 'excellon',
         '--excellon-separate-th', '--generate-map', '--map-format', 'pdf', PCB])
    zp = os.path.join(OUT, 'totem_board_v1_gerbers.zip')
    with zipfile.ZipFile(zp, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(glob.glob(os.path.join(gdir, '*'))):
            if not f.endswith('.pdf'): z.write(f, os.path.basename(f))

    # ---- BOM and placement (JLCPCB column names) ----
    pv = parts()
    JLC = json.load(open(os.path.join(HERE, '..', 'jlc_parts.json')))
    missing = []
    board = pcbnew.LoadBoard(PCB)
    placed = []
    for fp in board.GetFootprints():
        ref = fp.GetReference()
        val, pkg = pv.get(ref, ('', ''))
        if val in ('pad', 'DNP', '') or ref == 'SW3': continue
        placed.append((ref, val, str(fp.GetFPID().GetLibItemName()), fp))
    key = lambda r: (re.sub(r'\d+', '', r), int(re.sub(r'\D', '', r) or 0))
    groups = OrderedDict()
    for ref, val, fpn, _ in sorted(placed, key=lambda t: key(t[0])):
        groups.setdefault((val, fpn), []).append(ref)
    with open(os.path.join(OUT, 'totem_board_v1_bom_jlc.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['Comment', 'Designator', 'Footprint', 'JLCPCB Part #'])
        for (val, fpn), refs in groups.items():
            if val not in JLC: missing.append(val)
            w.writerow([val, ','.join(refs), fpn, JLC.get(val, {}).get('code', '')])
    with open(os.path.join(OUT, 'totem_board_v1_cpl_jlc.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for ref, val, fpn, fp in sorted(placed, key=lambda t: key(t[0])):
            p = fp.GetPosition()
            # JLCPCB reads a bottom-side rotation as seen from the bottom, so it is 180 minus KiCad's
            # (the same rule as the Fabrication Toolkit plugin JLCPCB points KiCad users to)
            rot = 180 - fp.GetOrientationDegrees() if fp.IsFlipped() else fp.GetOrientationDegrees()
            w.writerow([ref, f'{pcbnew.ToMM(p.x):.3f}mm', f'{-pcbnew.ToMM(p.y):.3f}mm',
                        'Bottom' if fp.IsFlipped() else 'Top', f'{rot % 360:.0f}'])

    # ---- 1:1 print with a 10 mm scale bar ----
    tmpd = tempfile.mkdtemp(prefix='print_')
    tb = os.path.join(tmpd, 'print.kicad_pcb')
    b2 = pcbnew.LoadBoard(PCB)
    bb = b2.GetBoardEdgesBoundingBox()
    for layer in (pcbnew.F_Fab, pcbnew.B_Fab):
        s = pcbnew.PCB_SHAPE(b2); s.SetShape(pcbnew.SHAPE_T_RECT); s.SetLayer(layer)
        y = bb.GetBottom() + pcbnew.FromMM(2)
        s.SetStart(pcbnew.VECTOR2I(bb.GetLeft(), y)); s.SetEnd(pcbnew.VECTOR2I(bb.GetLeft() + pcbnew.FromMM(10), y + pcbnew.FromMM(1)))
        s.SetWidth(pcbnew.FromMM(0.1)); s.SetFilled(True); b2.Add(s)
        t = pcbnew.PCB_TEXT(b2); t.SetLayer(layer); t.SetText('10 mm: measure this bar; the print must be 1:1')
        t.SetPosition(pcbnew.VECTOR2I(bb.GetLeft() + pcbnew.FromMM(12), y + pcbnew.FromMM(0.5)))
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(0.8), pcbnew.FromMM(0.8))); t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT)
        if layer == pcbnew.B_Fab: t.SetMirrored(True)
        b2.Add(t)
    b2.Save(tb)
    front = os.path.join(tmpd, 'front.pdf'); back = os.path.join(tmpd, 'back.pdf')
    run(['kicad-cli', 'pcb', 'export', 'pdf', '-o', front, '-l', 'F.Cu,F.Fab,Edge.Cuts', '--mode-single',
         '--sketch-pads-on-fab-layers', tb])
    run(['kicad-cli', 'pcb', 'export', 'pdf', '-o', back, '-l', 'B.Cu,B.Fab,Edge.Cuts', '--mode-single',
         '--mirror', '--sketch-pads-on-fab-layers', tb])
    pdf = os.path.join(OUT, 'totem_board_v1_print_1to1.pdf')
    if shutil.which('pdfunite'): run(['pdfunite', front, back, pdf])
    else: shutil.copy(front, pdf)

    # ---- status ----
    ready = unconnected == 0 and errors == 0
    rules = subprocess.run([sys.executable, os.path.join(HERE, 'check_layout_rules.py')], capture_output=True, text=True).stdout
    fails = [l for l in rules.splitlines() if l.startswith('FAIL')]
    # departures the owner has accepted, by rule title: ../accepted_departures.json
    acc_file = os.path.join(HW, 'accepted_departures.json')
    accepted = json.load(open(acc_file)) if os.path.exists(acc_file) else {}
    title = lambda l: l[4:].strip().split(':')[0]
    open_fails = [l for l in fails if title(l) not in accepted]
    if not ready: head = 'NOT FOR ORDER'
    elif open_fails: head = (f'DRC CLEAN, ON HOLD: {len(open_fails)} layout rule(s) not met; '
                             'the owner accepts or changes them before any order')
    elif fails: head = f'ORDER-READY by DRC; {len(fails)} layout rule(s) not met and accepted by the owner (below)'
    else: head = 'ORDER-READY by DRC'
    with open(os.path.join(OUT, 'STATUS.txt'), 'w') as f:
        f.write(head + '\n\n')
        f.write(f'DRC: {errors} errors, {unconnected} unconnected items\n')
        for k, v in counts.items(): f.write(f'  {k}: {v}\n')
        f.write('\nLayout rules (kicad/check_layout_rules.py):\n')
        for l in rules.splitlines():
            if l[:4] in ('PASS', 'FAIL', 'NOTE') or 'pass,' in l: f.write('  ' + l + '\n')
        if accepted:
            f.write('\nAccepted departures (accepted_departures.json):\n')
            for k, v in accepted.items(): f.write(f'  {k}: {v}\n')
        f.write('\nBefore any order: the layout-rule check (kicad/check_layout_rules.py), the 1:1 camera-cable\n'
                'check on the printed page, JLCPCB stock for every BOM line on the day (numbers are in the BOM),\n'
                'rotation check in JLCPCB\'s placement preview, and the designer review.\n')
    # ---- assembly notes ----
    bd = pcbnew.LoadBoard(PCB)
    vias = [t for t in bd.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    smd = [p for p in bd.GetPads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD]
    def on_pad(v):
        r = v.GetWidth(pcbnew.F_Cu) // 2; s_ = pcbnew.SEG(v.GetPosition(), v.GetPosition())
        return any(p.IsOnLayer(L) and p.GetEffectiveShape(L).Collide(s_, r) for p in smd for L in (pcbnew.F_Cu, pcbnew.B_Cu))
    sizes = sorted({(pcbnew.ToMM(v.GetWidth(pcbnew.F_Cu)), pcbnew.ToMM(v.GetDrill())) for v in vias})
    widths = [pcbnew.ToMM(t.GetWidth()) for t in bd.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    STACK = re.search(r"'stackup':\s*'([^']+)'", open(os.path.join(HERE, 'route_pcb.py')).read()).group(1)
    thin = ''.join(f"  - {k}: {v['code']} {v['note']}\n" for k, v in JLC.items() if not k.startswith('_') and v.get('note'))
    ANT = sorted({pcbnew.ToMM(t.GetWidth()) for t in bd.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname().startswith('RF_')})
    with open(os.path.join(OUT, 'ASSEMBLY_NOTES.md'), 'w') as f:
        f.write(f"""# Totem board v1: order and assembly notes (JLCPCB)

Status: see STATUS.txt. Do not order while it says ON HOLD or NOT FOR ORDER.

## Board order
- 4 layers, 0.8 mm thick, 1 oz outer copper. Layer 2 is a solid ground plane.
- Surface finish: ENIG (needed for the 0.4 mm pitch chip and for vias in pads).
- Vias: {len(vias)} in all, sizes (pad / hole, mm) {sizes}. Holes of 0.15 mm are below JLCPCB's
  preferred 0.2 mm: pick the matching "min via hole size / diameter" option. It costs more.
- **Via in pad: {sum(on_pad(v) for v in vias)} vias sit on or touch a part's pad. Order the via-in-pad process
  (epoxy filled and capped).** Without it solder runs down the holes.
- Smallest track {min(widths):.2f} mm, smallest spacing 0.10 mm, copper to edge 0.2 mm.
- Antenna track: {ANT} mm wide. This is the 50 ohm width from JLCPCB's impedance calculator for
  stack-up **{STACK}** (read {JLC['_impedance']['date']}): {JLC['_impedance']['note']}
  Order with "Specify Stackup: Yes" and pick {STACK}. With the default stack-up the track would be about 68 ohm.
- Outline: main board plus a snap-off tail joined by a bridge; the tail (USB-C, two buttons, test
  pads) is cut off after bring-up.

## Assembly order
- Standard assembly (not Economic), both sides.
- X-ray inspection of U1 (the ESP32-S3 chip): its pads are under the body.
- Files: totem_board_v1_bom_jlc.csv, totem_board_v1_cpl_jlc.csv. The JLCPCB part numbers are filled in
  from hardware/jlc_parts.json (picked from JLCPCB's stock on the date in that file; all are
  extended-library parts). Check stock again on the day. Lines without a number: {missing or 'none'}.
{thin}- R16 is not fitted (DNP).
- Rotation: bottom-side rotations in the placement file follow JLCPCB's rule (180 minus KiCad's).
  JLCPCB's own zero position for each part number is only visible in its placement preview after
  the files are uploaded to a signed-in account, so it was NOT checked here. In the preview look at:
  U1 (pin-1 dot), U2 U3 U4 U5 (five-pin parts, the usual ones to come out turned), U6, MK1, J1, J3,
  D1 D2 D3 (polarity), SW1 SW2. Also choose "Confirm Parts Placement: Yes" so JLCPCB's engineers
  send a picture to approve before they build.
- Battery, speaker, camera cable, antenna and touch wire are soldered or plugged by hand afterwards.

## Price check ({JLC['_price']['date']}, JLCPCB quote page, not signed in)
{JLC['_price']['text']}

## Before ordering
- Print totem_board_v1_print_1to1.pdf at 100 %, measure the 10 mm bar, and lay the real camera
  cable on J1 to check the contact side.
- Read STATUS.txt: the layout rules marked FAIL need the owner's decision.
""")
    print(open(os.path.join(OUT, 'STATUS.txt')).read())
    print(f'BOM lines {len(groups)}, placed parts {len(placed)}')


# Yageo part numbers for the resistors, read from LCSC's record of each JLCPCB stock number on 2026-12-23
# (wmsc.lcsc.com product detail, field productModel).
RESISTOR_MPN = {'10k': 'RC0201FR-0710KL', '0R': 'RC0201JR-070RL', '13.7k 1%': 'RC0201FR-0713K7L', '1k': 'RC0201FR-071KL',
                '1M 1%': 'RC0201FR-071ML', '100k': 'RC0201FR-07100KL', '4.7k': 'RC0201FR-074K7L',
                '470R': 'RC0201FR-07470RL', '5.1k': 'RC0201FR-075K1L'}


# Parts PCB Power's suppliers (DigiKey, RS, Mouser, element14) do not list, and what replaces them in the
# maker's-part-number list only. Specs read from DigiKey's listings on 2026-12-23. The JLCPCB list is unchanged.
MPN_SWAP = {'C1005X5R1A475KTJ00E': ('Murata', 'GRM155R61A475MEAAD', '4.7uF 10V X5R 0402, 20%'),
            'BL-HJC37A-AV-TRB': ('Kingbright', 'APHHS1005SYCK', 'yellow 590 nm, 2 V, 0402; replaces the amber BrtLed part')}


def bom_mpn():
    """The parts list for an assembler other than JLCPCB: maker and maker's part number in place of JLCPCB's stock number,
    one line per part number (PCB Power's parts tool refuses the same number on two lines). Makers and numbers are the
    ones recorded in jlc_parts.json; R16 (not fitted) is left out."""
    import csv, json, re
    parts = json.load(open(os.path.join(HERE, '..', 'jlc_parts.json')))
    rows = list(csv.DictReader(open(os.path.join(OUT, 'totem_board_v1_bom_jlc.csv'))))
    size = lambda fp: next((k for k in ('0201', '0402', '0603') if '_' + k + '_' in fp), '')
    out = {}
    for r in rows:
        val, refs, fp = r['Comment'], r['Designator'], r['Footprint']
        text = parts[val]['part']; note = ''
        m = re.match(r'(.+?) \((.+)\)$', text)
        if m: text, note = m.group(1), m.group(2)
        maker, _, mpn = text.partition(' ')
        if maker == 'Analog': maker, mpn = 'Analog Devices', text[len('Analog Devices '):]
        desc = val
        if refs[0] == 'R':
            mpn = RESISTOR_MPN[val]; desc = f'Resistor {val.replace(" 1%", "")}, {size(fp)}'; note = ''
        elif refs[0] == 'C':
            desc = f'Capacitor {val}' + ('' if size(fp) in val else f', {size(fp)}')
        if val == 'LP5907MFX-2.8/NOPB':
            maker, mpn, note = 'TI', 'LP5907MFX-2.8/NOPB', 'LP5907QMFX-2.8Q1 is the same part in car grade and may be used'
        if mpn in MPN_SWAP: maker, mpn, note = MPN_SWAP[mpn]
        if mpn in out:
            out[mpn][0] += ',' + refs
            out[mpn][2] = {'KMR231GLFS': 'Push button (BOOT, RESET)'}.get(mpn, 'Capacitor 4.7uF 10V X5R 0402'); out[mpn][4] = MPN_SWAP.get('C1005X5R1A475KTJ00E')[2] if refs == 'C13' else out[mpn][4]
        else:
            out[mpn] = [refs, maker, desc, fp, note]
    with open(os.path.join(OUT, 'totem_board_v1_bom_mpn.csv'), 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['Sr#', 'Ref Designator', 'Mfg Name', 'Manufacturer Part Number', 'QTY', 'Description', 'Footprint', 'Remarks'])
        for i, (mpn, (refs, maker, desc, fp, note)) in enumerate(out.items(), 1):
            w.writerow([i, refs, maker, mpn, len(refs.split(',')), desc, fp, note])
    assert sum(len(v[0].split(',')) for v in out.values()) == 61


def merge_jlc_bom():
    """One line per JLCPCB part number: JLCPCB's parts table does not match a number that is on two lines."""
    import csv
    p = os.path.join(OUT, 'totem_board_v1_bom_jlc.csv')
    rows = list(csv.DictReader(open(p))); out = {}
    for r in rows:
        k = r['JLCPCB Part #']
        if k in out: out[k]['Designator'] += ',' + r['Designator']
        else: out[k] = dict(r)
    with open(p, 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader(); w.writerows(out.values())


def package():
    """Assembly drawing, then one zip with everything a factory asks for."""
    import zipfile
    subprocess.run([sys.executable, os.path.join(HERE, 'make_assembly_drawing.py')], check=True, capture_output=True)
    merge_jlc_bom(); bom_mpn()
    names = ['totem_board_v1_bom_jlc.csv', 'totem_board_v1_bom_mpn.csv', 'totem_board_v1_cpl_jlc.csv', 'totem_board_v1_assembly_drawing.pdf',
             'totem_board_v1_gerbers.zip', 'gerbers/totem_board_v1-PTH.drl', 'gerbers/totem_board_v1-NPTH.drl',
             'ASSEMBLY_NOTES.md', 'STATUS.txt']
    with zipfile.ZipFile(os.path.join(OUT, 'totem_board_v1_factory_package.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
        for n in names: z.write(os.path.join(OUT, n), os.path.basename(n))


if __name__ == '__main__':
    main(); package()
