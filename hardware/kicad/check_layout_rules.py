"""Measure the routed board against the layout rules in the requirements (Layout rules, p.12-13).

    /usr/bin/python3 check_layout_rules.py [board.kicad_pcb]

Prints one line per rule with PASS / FAIL / NOTE and the measured numbers. NOTE means
the rule needs a person (paper print, factory calculator) or is reported, not judged.
"""
import math, os, re, sys
from collections import defaultdict
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'totem_board_v1.kicad_pcb')
mm = pcbnew.ToMM
CHIPS = ('U1', 'U2', 'U3', 'U4', 'U5', 'U6', 'MK1')
results = []


def say(status, rule, text):
    results.append(status)
    print(f'{status:5} {rule}: {text}')


def main():
    b = pcbnew.LoadBoard(PCB)
    tracks = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    pads = list(b.GetPads())
    pad = lambda r, n: next(p for p in b.FindFootprintByReference(r).Pads() if p.GetNumber() == n)
    by_net = defaultdict(list)
    for t in tracks: by_net[t.GetNetname()].append(t)
    vias_net = defaultdict(int)
    for v in vias: vias_net[v.GetNetname()] += 1

    # ---- outline ----
    bb = b.GetBoardEdgesBoundingBox()
    import json
    o = json.load(open(os.path.join(HERE, '..', 'mech', 'board_outline.json')))
    xs = [q[0] for q in o['main']]; ys = [q[1] for q in o['main']]
    main_w, main_h = max(xs) - min(xs), max(ys) - min(ys)
    say('NOTE', 'Outline', f'{mm(bb.GetWidth()):.1f} x {mm(bb.GetHeight()):.1f} mm overall including the snap-off tail; '
        f'main board {main_w:.1f} x {main_h:.1f} mm after snapping, {o["area"]:.0f} mm2, shaped to the shell cavity '
        f'(mech/shell_fit.py)')

    # ---- layers ----
    n = b.GetCopperLayerCount(); th = mm(b.GetDesignSettings().GetBoardThickness())
    say('PASS' if n == 4 and abs(th - 0.8) < 1e-6 else 'FAIL', 'Layers', f'{n} copper layers, {th:.2f} mm')
    in1_tracks = [t for t in b.GetTracks() if t.GetLayer() == pcbnew.In1_Cu and t.Type() == pcbnew.PCB_TRACE_T]
    z1 = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetLayer() == pcbnew.In1_Cu]
    nets1 = {z.GetNetname() for z in z1}
    pieces = sum(z.GetFilledPolysList(pcbnew.In1_Cu).OutlineCount() for z in z1)
    ok = not in1_tracks and nets1 == {'GND'} and pieces == 1
    say('PASS' if ok else 'FAIL', 'Layer 2 ground plane',
        f'{len(in1_tracks)} tracks on layer 2, zone nets {sorted(nets1)}, filled as {pieces} piece(s)')

    # ---- chip footprint ----
    fp = b.FindFootprintByReference('U1')
    ep = pad('U1', '57')
    inside = [v for v in vias if v.GetNetname() == 'GND' and ep.GetEffectiveShape(pcbnew.F_Cu).Collide(
        pcbnew.SEG(v.GetPosition(), v.GetPosition()), 0)]
    say('PASS' if str(fp.GetFPID().GetLibItemName()) == 'LGA-56-1EP_7x7mm_P0.4mm_EP4x4mm' and len(inside) >= 4 else 'FAIL',
        'Chip footprint', f'{fp.GetFPID().GetLibItemName()} (Espressif library), {len(inside)} ground vias in the centre pad')

    # ---- antenna ----
    rf = by_net['RF_A'] + by_net['RF_B']
    def path_len(net, a, bpt):
        # length along this net's tracks between two pads (tracks form a simple chain)
        ts = by_net[net]; adj = defaultdict(list)
        key = lambda p: (round(p.x, -3), round(p.y, -3))
        for t in ts:
            adj[key(t.GetStart())].append((key(t.GetEnd()), t.GetLength()))
            adj[key(t.GetEnd())].append((key(t.GetStart()), t.GetLength()))
        import heapq
        dist = {key(a): 0}; q = [(0, key(a))]
        while q:
            d, u = heapq.heappop(q)
            if u == key(bpt): return d
            for w, l in adj[u]:
                if d + l < dist.get(w, 1e18): dist[w] = d + l; heapq.heappush(q, (d + l, w))
        return None
    la = path_len('RF_A', pad('U1', '1').GetPosition(), pad('R3', '1').GetPosition())
    lb = path_len('RF_B', pad('R3', '2').GetPosition(), pad('J2', '1').GetPosition())
    r3 = (pad('R3', '1').GetPosition() - pad('R3', '2').GetPosition()).EuclideanNorm()
    if la is None or lb is None:
        say('FAIL', 'Antenna trace length', 'path not complete')
    else:
        tot = mm(la + r3 + lb)
        say('PASS' if tot < 5.0 else 'FAIL', 'Antenna trace length',
            f'U1.1->R3 {mm(la):.2f} + R3 pad to pad {mm(r3):.2f} + R3->J2.1 {mm(lb):.2f} = {tot:.2f} mm (limit 5)')
    widths = sorted({round(mm(t.GetWidth()), 3) for t in rf})
    _src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'route_pcb.py')).read()
    _w = float(re.search(r"'rf_width':\s*([0-9.]+)", _src).group(1))
    _st = re.search(r"'stackup':\s*'([^']+)'", _src).group(1)
    say('PASS' if widths == [_w] else 'FAIL', 'Antenna trace width',
        f"{widths} mm; JLCPCB's calculator gives {_w} mm for 50 ohm on stack-up {_st} (must be ordered with that stack-up)")
    stub = path_len('RF_B', pad('J2', '1').GetPosition(), pad('C11', '1').GetPosition())
    if stub: say('NOTE', 'Antenna matching pad C11', f'reached by a {mm(stub):.2f} mm stub from J2 (no room beside J2)')
    # nothing beneath: other-net tracks or vias on layers 3/4 within 0.3 mm of the antenna tracks
    under = []
    for t in tracks + vias:
        if t.GetNetname() in ('RF_A', 'RF_B'): continue
        if t.Type() == pcbnew.PCB_TRACE_T and t.GetLayer() not in (pcbnew.In2_Cu, pcbnew.B_Cu): continue
        if t.Type() == pcbnew.PCB_VIA_T and t.GetNetname() == 'GND': continue   # ground stitching is fine
        for r in rf:
            if r.GetEffectiveShape().Collide(t.GetEffectiveShape(t.GetLayer() if t.Type() == pcbnew.PCB_TRACE_T
                                                                  else pcbnew.F_Cu), pcbnew.FromMM(0.3)):
                under.append(f'{t.GetNetname()}'); break
    say('PASS' if not under else 'FAIL', 'Nothing routed beneath the antenna trace',
        f'{len(under)} other-net tracks or vias within 0.3 mm on layers 3-4 {sorted(set(under))}')
    # ground on both sides on the top layer: sample points 0.35 mm either side along each antenna segment
    fz = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetNetname() == 'GND' and z.IsOnLayer(pcbnew.F_Cu)]
    def gnd_at(pt):
        return any(z.GetFilledPolysList(pcbnew.F_Cu).Contains(pt) for z in fz) or \
            any(p.GetNetname() == 'GND' and p.IsOnLayer(pcbnew.F_Cu) and
                p.GetEffectiveShape(pcbnew.F_Cu).Collide(pcbnew.SEG(pt, pt), 0) for p in pads)
    samples = hits = 0
    for t in [t for t in rf if t.GetLayer() == pcbnew.F_Cu]:
        a, c = t.GetStart(), t.GetEnd(); L = (c - a).EuclideanNorm()
        if L == 0: continue
        nx, ny = -(c.y - a.y) / L, (c.x - a.x) / L
        off = t.GetWidth() / 2 + pcbnew.FromMM(0.35)
        for k in range(1, 4):
            m = pcbnew.VECTOR2I(int(a.x + (c.x - a.x) * k / 4), int(a.y + (c.y - a.y) * k / 4))
            for s in (1, -1):
                samples += 1
                hits += gnd_at(pcbnew.VECTOR2I(int(m.x + s * nx * off), int(m.y + s * ny * off)))
    say('PASS' if samples and hits / samples >= 0.75 else 'FAIL', 'Ground beside the antenna trace',
        f'top-layer ground found at {hits} of {samples} sample points 0.35 mm either side')

    # ---- decoupling: each capacitor within 2 mm of the pin it is assigned to (build_pcb.DECAP) ----
    sys.path.insert(0, HERE)
    from build_pcb import DECAP, DECAP_MAX
    bad, rows, notes = [], [], []
    for ref, (chip, pin) in DECAP.items():
        cpad = [p for p in b.FindFootprintByReference(ref).Pads() if p.GetNumber() and p.GetNetname() not in ('GND', '')][0]
        d = mm((cpad.GetPosition() - pad(chip, pin).GetPosition()).EuclideanNorm())
        side = 'back' if b.FindFootprintByReference(ref).IsFlipped() != b.FindFootprintByReference(chip).IsFlipped() else 'same side'
        txt = f'{ref}->{chip}.{pin} {d:.2f} mm ({side})'
        if chip.startswith('J'): notes.append(txt)
        else:
            rows.append(txt)
            if d > DECAP_MAX: bad.append(txt)
    say('PASS' if not bad else 'FAIL', 'Decoupling within 2 mm of its chip pin',
        f'{len(rows) - len(bad)} of {len(rows)} within {DECAP_MAX} mm (distance in the board plane, pad centre to pad centre)'
        + (f'; over: {", ".join(bad)}' if bad else ''))
    say('NOTE', 'Camera supply capacitors at J1 (connector, not a chip)', '; '.join(notes))
    decap_rows = rows

    # ---- camera ----
    j1 = b.FindFootprintByReference('J1')
    along_len = j1.GetOrientationDegrees() % 180 == 0
    j1_len = 15.2; edge = main_w if along_len else main_h
    say('PASS' if edge >= max(main_w, main_h) else 'FAIL', 'J1 along a long edge',
        f'J1 (about {j1_len} mm long) lies along the camera-end edge, which is {edge:.1f} mm; the longer side of the board is '
        f'{max(main_w, main_h):.1f} mm. The flat cable cannot twist, so J1 must be parallel to the camera face at the end of the shell')
    for net in ('CAM_XCLK', 'CAM_PCLK'):
        dm = None
        for t in by_net[net]:
            for r in rf:
                for pt in (t.GetStart(), t.GetEnd()):
                    x = mm(pcbnew.SEG(r.GetStart(), r.GetEnd()).Distance(pt))
                    dm = x if dm is None else min(dm, x)
        say('PASS' if dm is not None and dm >= 2.0 else 'FAIL', f'{net} away from the antenna trace',
            f'nearest track end {dm:.1f} mm from it' if dm is not None else 'not routed')
    lens = {}
    for k in range(2, 10):
        net = f'CAM_Y{k}'
        lens[net] = mm(sum(t.GetLength() for t in by_net[net])) + 0.8 * vias_net[net]
    spread = max(lens.values()) - min(lens.values())
    say('PASS' if spread <= 5.0 and all(lens.values()) else 'FAIL', 'Camera data lines matched within 5 mm',
        f'spread {spread:.1f} mm (' + ', '.join(f'{k[4:]} {v:.1f}' for k, v in lens.items()) + '), vias counted as 0.8 mm')
    say('NOTE', 'Connector direction', 'print the board 1:1 and lay the real camera cable on J1 before ordering')

    # ---- microphone ----
    holes = [p for p in b.FindFootprintByReference('MK1').Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH]
    hc = holes[0].GetPosition() if holes else None
    spk = [p for r in ('SPK+', 'SPK-') for p in b.FindFootprintByReference(r).Pads()]
    dsp = min(mm((p.GetPosition() - hc).EuclideanNorm()) for p in spk) if hc else 0
    say('PASS' if holes else 'FAIL', 'Microphone hole', f'{len(holes)} sound-port hole(s) from Knowles footprint; '
        f'{dsp:.1f} mm from the nearest speaker pad (reported; as far as placement allows)')

    # ---- speaker ----
    sw = [mm(t.GetWidth()) for n in ('SPK_P', 'SPK_N') for t in by_net[n]]
    sl = {n: mm(sum(t.GetLength() for t in by_net[n])) for n in ('SPK_P', 'SPK_N')}
    say('PASS' if sw and min(sw) >= 0.3 else 'FAIL', 'Speaker traces at least 0.3 mm',
        f'min width {min(sw) if sw else 0:.2f} mm; lengths SPK_P {sl["SPK_P"]:.1f}, SPK_N {sl["SPK_N"]:.1f} mm')

    # ---- battery ----
    vw = [mm(t.GetWidth()) for t in by_net['VSYS']]
    gw = [mm(t.GetWidth()) for t in by_net['GND'] if any(
        t.GetStart() == p.GetPosition() or t.GetEnd() == p.GetPosition() for p in b.FindFootprintByReference('BAT-').Pads())]
    bp = b.FindFootprintByReference('BAT-').Pads()[0]
    inpad = [v for v in vias if v.GetNetname() == 'GND' and
             (v.GetPosition() - bp.GetPosition()).EuclideanNorm() + v.GetWidth(pcbnew.F_Cu) // 2 <= bp.GetSize().x // 2]
    gnd_ok = (gw and min(gw) >= 0.4 - 1e-9) or (not gw and len(inpad) >= 2)
    say('PASS' if vw and min(vw) >= 0.4 - 1e-9 and gnd_ok else 'FAIL', 'Battery traces at least 0.4 mm',
        f'VSYS min {min(vw) if vw else 0:.2f} mm over {len(vw)} segments; BAT- ' +
        (f'ground stubs {gw} mm to plane vias' if gw else
         f'has no trace: {len(inpad)} ground vias inside the pad go straight to the layer-2 ground plane'))

    # ---- touch pad ----
    tp = b.FindFootprintByReference('TOUCH')
    s = tp.Pads()[0].GetSize() if tp else None
    say('NOTE', 'Touch pad', f'board pad {mm(s.x):.1f} x {mm(s.y):.1f} mm is a wire pad for the 6-8 mm touch '
        f'plate on the outer face; no plate on this board' if s else 'TOUCH pad missing')

    print(f'\n{results.count("PASS")} pass, {results.count("FAIL")} fail, {results.count("NOTE")} notes')
    return 1 if 'FAIL' in results else 0


if __name__ == '__main__':
    sys.exit(main())
