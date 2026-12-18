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
and placement files. JLCPCB part numbers are left blank until stock is checked.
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
        for (val, fpn), refs in groups.items(): w.writerow([val, ','.join(refs), fpn, ''])
    with open(os.path.join(OUT, 'totem_board_v1_cpl_jlc.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        for ref, val, fpn, fp in sorted(placed, key=lambda t: key(t[0])):
            p = fp.GetPosition()
            w.writerow([ref, f'{pcbnew.ToMM(p.x):.3f}mm', f'{-pcbnew.ToMM(p.y):.3f}mm',
                        'Bottom' if fp.IsFlipped() else 'Top', f'{fp.GetOrientationDegrees() % 360:.0f}'])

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
                'check on the printed page, JLCPCB stock for every BOM line (part numbers are blank),\n'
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
- Antenna track: {ANT} mm wide is a placeholder. Ask for controlled impedance, take the 50 ohm width
  for the chosen stack-up from JLCPCB's impedance calculator, and change it in route_pcb.py first.
- Outline: main board plus a snap-off tail joined by a bridge; the tail (USB-C, two buttons, test
  pads) is cut off after bring-up.

## Assembly order
- Standard assembly (not Economic), both sides.
- X-ray inspection of U1 (the ESP32-S3 chip): its pads are under the body.
- Files: totem_board_v1_bom_jlc.csv, totem_board_v1_cpl_jlc.csv. JLCPCB part numbers are blank:
  pick each from stock and check the footprint matches (most passives are 0201).
- R16 is not fitted (DNP).
- Check every part's rotation in JLCPCB's placement preview before paying; watch U1 pin 1,
  the three regulators, the microphone and the two lights.
- Battery, speaker, camera cable, antenna and touch wire are soldered or plugged by hand afterwards.

## Before ordering
- Print totem_board_v1_print_1to1.pdf at 100 %, measure the 10 mm bar, and lay the real camera
  cable on J1 to check the contact side.
- Read STATUS.txt: the layout rules marked FAIL need the owner's decision.
""")
    print(open(os.path.join(OUT, 'STATUS.txt')).read())
    print(f'BOM lines {len(groups)}, placed parts {len(placed)}')


if __name__ == '__main__':
    main()
