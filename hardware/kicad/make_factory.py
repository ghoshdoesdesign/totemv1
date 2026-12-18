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
import csv, glob, os, re, shutil, subprocess, sys, tempfile, zipfile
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
    with open(os.path.join(OUT, 'STATUS.txt'), 'w') as f:
        f.write(('ORDER-READY by DRC' if ready else 'NOT FOR ORDER') + '\n\n')
        f.write(f'DRC: {errors} errors, {unconnected} unconnected items\n')
        for k, v in counts.items(): f.write(f'  {k}: {v}\n')
        f.write('\nBefore any order: the layout-rule check (kicad/check_layout_rules.py), the 1:1 camera-cable\n'
                'check on the printed page, JLCPCB stock for every BOM line (part numbers are blank),\n'
                'rotation check in JLCPCB\'s placement preview, and the designer review.\n')
    print(open(os.path.join(OUT, 'STATUS.txt')).read())
    print(f'BOM lines {len(groups)}, placed parts {len(placed)}')


if __name__ == '__main__':
    main()
