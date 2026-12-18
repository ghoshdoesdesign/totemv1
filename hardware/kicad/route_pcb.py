"""Route the Totem v1 board (KiCad 9 + Freerouting).

    /usr/bin/python3 build_pcb.py       # placement, writes totem_board_v1.kicad_pcb
    FREEROUTING_JAR=/path/freerouting-2.1.0.jar /usr/bin/python3 route_pcb.py

Steps, in the order of the layout rules:
  1. net classes: battery (VSYS) 0.4 mm, speaker 0.3 mm, other supplies 0.2 mm, signals 0.1 mm
  2. layer 2 (In1) is an unbroken ground plane over the whole outline
  3. ground vias: a grid in U1's centre pad, a grid in U6's centre pad, one via beside
     every other surface ground pad (two at the battery and charge pads, 0.4 mm stubs)
  4. the antenna path drawn by hand and locked; tracks and vias kept out from beneath it
  5. every other connection routed by Freerouting (Specctra DSN/SES round trip)
  6. ground pours on the outer layers, zones filled
The values in ROUTE are proposed: confirm them against the chosen factory before ordering.
"""
import os, subprocess, sys, tempfile
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, 'totem_board_v1.kicad_pcb')
MM = pcbnew.FromMM

# ---------- proposed values (configuration, not design facts) ----------
ROUTE = {
    'classes': {   # name: (track width, clearance, nets) ; widths for BATT and SPK are rule minimums
        'POWER': (0.15, 0.10, ['VBUS', '3V3', 'GND', 'CAM_2V8', 'CAM_1V5', 'CAM_AVDD']),   # under 100 mA each
        'BATT': (0.40, 0.10, ['VSYS']),          # rule: VSYS at least 0.4 mm from the battery pads to U2 and U6
        'SPK': (0.30, 0.10, ['SPK_P', 'SPK_N']),  # rule: speaker traces at least 0.3 mm
        'RF': (0.15, 0.15, ['RF_A', 'RF_B']),   # U1 pins 1 and 2 are 0.18 mm apart
    },
    # 50 ohm width from JLCPCB's impedance calculator, read 2026-12-18, for the stack-up named below
    # (4 layers, 0.8 mm, 1 oz outer, 0.5 oz inner; top layer over layer 2 through 0.0994 mm of 3313 prepreg):
    # 0.151 mm with no copper beside the track, 0.142 mm with ground 0.18 mm away on both sides.
    # This board has ground on one side, so 0.15 mm. The default stack-up (JLC04081H-7628) would need 0.36 mm.
    'rf_width': 0.15,
    'stackup': 'JLC04081H-3313',
    'rf_keepout': 0.30,    # mm beyond the antenna track edge kept free of tracks and vias on layers 3 and 4
    'rf_stitch': 0.80,     # pitch of the ground vias along both sides of the antenna path, mm
    'thermal': (0.15, 0.20),   # outer ground pour: thermal relief gap and spoke width, mm
    'escape': [r for r in os.environ.get('ROUTE_ESCAPE', 'U1,U6').split(',') if r],   # dog-bone vias per pin
    # proposed: JLCPCB capabilities page read 2026-12-18: multilayer minimum via 0.15 mm hole / 0.25 mm pad,
    # pad at least hole + 0.1 (0.15 preferred), via hole to other tracks 0.2, hole to hole 0.2.
    # 0.35 / 0.15 gives a 0.1 ring, so the 0.1 copper clearance also keeps 0.2 from the hole.
    # Holes under 0.2 mm cost more: pick the matching via size option when ordering.
    'via': tuple(float(x) for x in os.environ.get('ROUTE_VIA', '0.35,0.15').split(',')),   # diameter, drill
    # vias inside pads (JLCPCB via-in-pad: filled and capped, via diameters 0.15 to 0.55 mm)
    # J1 contacts under U1's left pin column: corner_fan() plans that corner; these contacts are
    # then left to the routers
    'no_escape': set(os.environ.get('ROUTE_NO_ESCAPE',
                     'J1.8,J1.9,J1.10,J1.11,J1.12').split(',')),
    'plane_gap': 0.10,     # layer 2 plane to other nets' vias, mm
    'via_in_pad': os.environ.get('ROUTE_VIP', '1') == '1',
    'u1_ep_vias': 3,       # N x N ground vias in U1's centre pad (via in pad: order filled and capped)
    'u6_ep_vias': 2,
    'bat_vias': 2,
    'plane3': os.environ.get('PLANE3', ''),   # layer 3 as a plane for this net ('' = layer 3 routes signals)
    'fill3': '3V3',        # with layer 3 routing signals: a 3V3 pour fills what the tracks leave
    'lock_fanout': os.environ.get('ROUTE_LOCK_FANOUT', '1') == '1',   # plane vias next to each pad fixed
    'passes': int(os.environ.get('ROUTE_PASSES', '200')),
    'timeout': os.environ.get('ROUTE_TIMEOUT', '00:20:00'),   # Freerouting 2.1 does not always stop at max_passes
}


def V(x, y): return pcbnew.VECTOR2I(int(x), int(y))
def xy(x, y): return V(MM(x), MM(y))
def pt_mm(p): return (pcbnew.ToMM(p.x), pcbnew.ToMM(p.y))


def pad(board, ref, num):
    for p in board.FindFootprintByReference(ref).Pads():
        if p.GetNumber() == num: return p
    sys.exit(f'no pad {ref}.{num}')


def add_track(board, a, b, net, width, layer=pcbnew.F_Cu):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(a); t.SetEnd(b); t.SetWidth(width); t.SetLayer(layer)
    t.SetNet(net); t.SetLocked(True); board.Add(t)
    return t


def add_via(board, pos, net):
    v = pcbnew.PCB_VIA(board); v.SetPosition(pos)
    v.SetWidth(MM(ROUTE['via'][0])); v.SetDrill(MM(ROUTE['via'][1]))
    v.SetNet(net); v.SetLocked(True); board.Add(v)
    return v


def via_grid(board, ref, num, n, net, ok):
    """Up to N x N ground vias inside a centre pad; any via that would touch copper of
    another net on another layer (parts on the back) is left out."""
    pd = pad(board, ref, num); c, size = pd.GetPosition(), pd.GetSize()
    step = min(MM(1.2), (min(size.x, size.y) - MM(ROUTE['via'][0])) // max(n - 1, 1))
    kept = 0
    for i in range(n):
        for j in range(n):
            q = V(c.x + (i - (n - 1) / 2) * step, c.y + (j - (n - 1) / 2) * step)
            if ok(q, pd):
                add_via(board, q, net); kept += 1
    print(f'{ref} centre pad: {kept} of {n * n} ground vias')


def checker(board, gap=0.10, own_gap=0.05, mic_gap=0.6, edge=0.2):
    """Clearance tests for placing locked vias and tracks before autorouting.
    via_ok(pt, net, own): a via of `net` at pt; stub_ok(a, b, layer, width, net): a track."""
    vr = MM(ROUTE['via'][0]) // 2
    pads = list(board.GetPads())
    edges = [d for d in board.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    outline = pcbnew.SHAPE_POLY_SET(); board.GetBoardPolygonOutlines(outline)
    keepouts = [z for fp in board.GetFootprints() for z in fp.Zones() if z.GetIsRuleArea()]
    keepouts += [z for z in board.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()]
    vias = [v for v in board.GetTracks() if v.Type() == pcbnew.PCB_VIA_T]
    tracks = [t for t in board.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T]
    cu = (pcbnew.F_Cu, pcbnew.B_Cu)
    key = lambda p: (p.GetParentFootprint().GetReference(), p.GetNumber(), p.GetPosition().x, p.GetPosition().y)
    cl = lambda n: MM(0.15) if n.startswith('RF') else MM(gap)
    polys = {}

    def via_ok(pt, net='GND', own=None):
        s = pcbnew.SEG(pt, pt)
        if not outline.Contains(pt): return False
        if any(e.GetEffectiveShape().Collide(s, vr + MM(edge)) for e in edges): return False
        if any(z.Outline().Collide(pt, int(vr)) for z in keepouts): return False
        for p in pads:
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or p.GetDrillSizeX() > 0:
                g = mic_gap if p.GetParentFootprint().GetReference() == 'MK1' else 0.15
                if p.GetEffectiveHoleShape().Collide(s, vr + MM(g)): return False
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH or (own is not None and key(p) == key(own)): continue
            g = MM(own_gap) if p.GetNetname() == net else cl(p.GetNetname())
            for L in cu:
                if not p.IsOnLayer(L): continue
                if p.GetShape() == pcbnew.PAD_SHAPE_CUSTOM:      # e.g. the microphone's ground ring: use its outline
                    k = (key(p), L)
                    if k not in polys:
                        polys[k] = pcbnew.SHAPE_POLY_SET()
                        p.TransformShapeToPolygon(polys[k], L, 0, MM(0.005), pcbnew.ERROR_OUTSIDE)
                    if polys[k].Collide(pt, int(vr + g)): return False
                elif p.GetEffectiveShape(L).Collide(s, vr + g): return False
        if any((v.GetPosition() - pt).EuclideanNorm() < vr * 2 + MM(gap) for v in vias): return False
        for t in tracks:
            if t.GetNetname() != net and t.GetEffectiveShape().Collide(s, vr + cl(t.GetNetname())): return False
        return True

    def stub_ok(a, b, layer, w, net):
        seg = pcbnew.SEG(a, b)
        if any(z.IsOnLayer(layer) and z.Outline().Collide(seg, int(w // 2)) for z in keepouts): return False
        for p in pads:
            if p.GetNetname() == net or not p.IsOnLayer(layer): continue
            if p.GetEffectiveShape(layer).Collide(seg, w // 2 + max(cl(p.GetNetname()), cl(net))): return False
        for t in tracks:
            if t.GetLayer() == layer and t.GetNetname() != net and \
               t.GetEffectiveShape().Collide(seg, w // 2 + max(cl(t.GetNetname()), cl(net))): return False
        for v in vias:
            if v.GetNetname() != net and (v.GetPosition() - a).EuclideanNorm() < MM(3) and \
               seg.Distance(v.GetPosition()) < w // 2 + vr + MM(gap): return False
        return True

    return via_ok, stub_ok, vias, tracks


def ground_fanout(board, gnd, skip, own_gap=0.05, netname='GND'):
    """One ground via beside every surface ground pad, joined by a short locked track,
    so each ground pad reaches the layer-2 plane before autorouting."""
    via_ok, stub_ok, vias, tracks = checker(board)
    pads = list(board.GetPads())
    vr = MM(ROUTE['via'][0]) // 2
    placed, failed, nip = 0, [], 0
    for p in pads:
        if p.GetNetname() != netname or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD: continue
        ref = p.GetParentFootprint().GetReference()
        if (ref, p.GetNumber()) in skip: continue
        heavy = ref in ('BAT-', 'CHG-')
        want, w = (ROUTE['bat_vias'], MM(0.4)) if heavy else (1, MM(0.2))
        layer = pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu
        c, shape = p.GetPosition(), p.GetEffectiveShape(layer)
        cands = []
        for i in range(-30, 31):
            for j in range(-30, 31):
                q = V(c.x + i * MM(0.05), c.y + j * MM(0.05))
                inside = shape.Collide(pcbnew.SEG(q, q), 0)
                if not (inside and ROUTE['via_in_pad']) and shape.Collide(pcbnew.SEG(q, q), vr + MM(own_gap)): continue
                cands.append(((q - c).EuclideanNorm(), q))
        cands.sort(key=lambda t: t[0])
        got = 0
        for _, q in cands:
            inpad = shape.Collide(pcbnew.SEG(q, q), 0)
            if via_ok(q, netname, p) and (inpad or stub_ok(c, q, layer, w, netname)):
                vias.append(add_via(board, q, gnd)); nip += inpad
                if not ROUTE['lock_fanout']: vias[-1].SetLocked(False)   # the autorouter may then move them
                if not inpad:
                    tracks.append(add_track(board, c, q, gnd, w, layer))
                    if not ROUTE['lock_fanout']: tracks[-1].SetLocked(False)
                placed += 1; got += 1
                if got == want: break
        if got < want: failed.append(f'{ref}.{p.GetNumber()}')
    print(f'{netname} fanout: {placed} vias ({nip} inside pads); pads left to the router: {failed or "none"}')


def camera_fan(board):
    """Camera lines whose J1 contact (back) sits under the U1 pin it goes to (front): one via
    between J1's contact row and U1's pin row, a short back track and a short front track.
    Floor plan B puts U1 pins 15-24 over J1 pins 13-22, in the same order."""
    via_ok, stub_ok, vias, tracks = checker(board)
    u1 = {}
    for p in board.FindFootprintByReference('U1').Pads():
        if p.GetNumber(): u1.setdefault(p.GetNetname(), []).append(p)
    w = MM(0.1); done, left = [], []
    for jp in sorted(board.FindFootprintByReference('J1').Pads(), key=lambda p: p.GetPosition().x):
        n = jp.GetNetname()
        if n in ('', 'GND') or n not in u1: continue
        up = min(u1[n], key=lambda p: (p.GetPosition() - jp.GetPosition()).EuclideanNorm())
        if (up.GetPosition() - jp.GetPosition()).EuclideanNorm() > MM(3): left.append(n); continue
        a, c = jp.GetPosition(), up.GetPosition()
        best = None
        for i in range(-10, 11):
            for k in range(1, 20):                     # via between the two pads, on a 0.05 mm x grid
                v = V(a.x + i * MM(0.05), a.y + (c.y - a.y) * k / 20)
                for mid in (None, V(c.x, v.y + MM(0.4))):
                    path_f = [v, c] if mid is None else [v, mid, c]
                    L = (v - a).EuclideanNorm() + sum((q - p).EuclideanNorm() for p, q in zip(path_f, path_f[1:]))
                    if best and L >= best[0]: continue
                    if not via_ok(v, n): continue
                    if not stub_ok(a, v, pcbnew.B_Cu, w, n): continue
                    if not all(stub_ok(p, q, pcbnew.F_Cu, w, n) for p, q in zip(path_f, path_f[1:])): continue
                    best = (L, v, path_f)
        if not best: left.append(n); continue
        _, v, path_f = best
        net = jp.GetNet()
        vias.append(add_via(board, v, net))
        tracks.append(add_track(board, a, v, net, w, pcbnew.B_Cu))
        for p, q in zip(path_f, path_f[1:]): tracks.append(add_track(board, p, q, net, w, pcbnew.F_Cu))
        done.append(f'{n} {pcbnew.ToMM(best[0]):.2f}')
    print(f'camera fan: {len(done)} lines [{", ".join(done)}]; left to the router: {left or "none"}')


def pin_escape(board, ref, skip=('', 'GND', 'RF_A', 'RF_B')):
    """Fine-pitch chips: each signal pin not yet connected gets its own locked via just outside
    the pin row (a dog-bone), so no pin is walled in by its neighbours and nearby parts."""
    via_ok, stub_ok, vias, tracks = checker(board)
    fp = board.FindFootprintByReference(ref)
    c0 = fp.GetPosition()
    layer = pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu
    w = MM(0.1); done, left = 0, []
    pads = [p for p in fp.Pads() if p.GetNumber() and p.GetNetname() not in skip and
            f'{ref}.{p.GetNumber()}' not in ROUTE['no_escape'] and
            not p.GetNetname().startswith('unconnected')]
    def side(q):
        dx, dy = q.GetPosition().x - c0.x, q.GetPosition().y - c0.y
        return (((1 if dx > 0 else -1), 0) if abs(dx) > abs(dy) else (0, (1 if dy > 0 else -1)))
    parity, groups = {}, {}
    for q in fp.Pads():
        if q.GetNumber() and (q.GetPosition() - c0).EuclideanNorm() > MM(0.5):
            groups.setdefault(side(q), []).append(q)
    for sd, qs in groups.items():
        qs.sort(key=lambda q: q.GetPosition().y if sd[0] else q.GetPosition().x)
        for i, q in enumerate(qs): parity[q.GetNumber()] = i
    def plan(p, general):
        """Candidate (cost, via point, track path) list for pad p: the staggered pattern spots, or
        (general) any spot out to 3.5 mm and 2.5 mm sideways, reached by an L-shaped track."""
        pc = p.GetPosition()
        dx, dy = pc.x - c0.x, pc.y - c0.y
        nx, ny = ((1 if dx > 0 else -1), 0) if abs(dx) > abs(dy) else (0, (1 if dy > 0 else -1))
        bb = p.GetBoundingBox()
        half = (bb.GetWidth() if nx else bb.GetHeight()) / 2
        edge = V(int(pc.x + nx * (half + MM(0.05))), int(pc.y + ny * (half + MM(0.05))))
        def at(d, t):
            return V(int(edge.x + MM(nx * d - ny * t)), int(edge.y + MM(ny * d + nx * t)))
        out = []
        if not general:
            # staggered rows: pins alternate between a near and a far row, each via on its own pin
            # line (a far-row track passes between two near-row vias); then under the chip, between
            # the pin row and the centre pad; then further out
            k = parity[p.GetNumber()]
            rows = [0.30, 0.80] if k % 2 == 0 else [0.80, 0.30]
            for d in rows: out.append((0, at(d, 0), [pc, edge, at(d, 0)]))
            out.append((0, at(-(2 * half / MM(1) + 0.40), 0), [pc, at(-(2 * half / MM(1) + 0.40), 0)]))
            for d in (1.30, 1.80): out.append((0, at(d, 0), [pc, edge, at(d, 0)]))
            if ROUTE['via_in_pad']:                    # last: a via inside the pin's own pad
                for d in (0.0, 0.15, -0.15):
                    q = V(int(pc.x + MM(nx * d)), int(pc.y + MM(ny * d)))
                    out.append((0, q, [pc, q]))
        else:
            for i in range(6, 71):
                for j in range(-50, 51):
                    d, t = i * 0.05, j * 0.05
                    out.append((d + 1.5 * abs(t), at(d, t), [pc, edge, at(d, 0), at(d, t)] if j else [pc, edge, at(d, 0)]))
            out.sort(key=lambda c: c[0])
        return out

    wide = {n: MM(cw) for _, (cw, _, nets) in ROUTE['classes'].items() for n in nets if cw >= 0.3}
    def first_ok(p, general):
        n = p.GetNetname()
        for cost, q, path in plan(p, general):
            if via_ok(q, n, p) and all(stub_ok(u, v, layer, wide.get(n, w), n) for u, v in zip(path, path[1:])):
                return cost, q, path
        return None

    def place(p, q, path):
        net = p.GetNet()
        vias.append(add_via(board, q, net))
        for u, v in zip(path, path[1:]):
            if u != v: tracks.append(add_track(board, u, v, net, wide.get(p.GetNetname(), w), layer))

    pending = []
    for p in pads:
        if p.GetNumber() not in parity: continue
        n = p.GetNetname()
        sh = p.GetEffectiveShape(layer)
        if any(t.GetNetname() == n and (sh.Collide(pcbnew.SEG(t.GetStart(), t.GetStart()), 0) or
                                        sh.Collide(pcbnew.SEG(t.GetEnd(), t.GetEnd()), 0)) for t in tracks):
            continue                                           # already has a locked track (camera fan)
        r = first_ok(p, False)
        if r: place(p, r[1], r[2]); done += 1
        else: pending.append(p)
    # the rest, cheapest first, so the L-shaped tracks nest instead of crossing
    while pending:
        opts = [(r, p) for p in pending for r in [first_ok(p, True)] if r]
        if not opts: break
        r, p = min(opts, key=lambda o: o[0][0])
        place(p, r[1], r[2]); done += 1
        pending = [q for q in pending if q.GetNumber() != p.GetNumber()]
    left = [f'{ref}.{p.GetNumber()} {p.GetNetname()}' for p in pending]
    print(f'{ref} pin escapes: {done} vias; left to the router: {left or "none"}', flush=True)


def row_escape(board, ref, skip=('', 'GND')):
    """Single-row connector on the back: each signal contact with no locked track yet gets its own
    locked via, so other parts' vias cannot wall the contact in. First inside the contact pad
    (alternate ends, so the vias stagger), then just beyond either end of the pad."""
    via_ok, stub_ok, vias, tracks = checker(board)
    fp = board.FindFootprintByReference(ref)
    layer = pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu
    w = MM(0.1); done, left = 0, []
    row = sorted([p for p in fp.Pads() if p.GetNumber().isdigit()], key=lambda p: p.GetPosition().x)
    for k, p in enumerate(row):
        n = p.GetNetname()
        if n in skip or n.startswith('unconnected') or f'{ref}.{p.GetNumber()}' in ROUTE['no_escape']: continue
        sh = p.GetEffectiveShape(layer)
        if any(t.GetNetname() == n and (sh.Collide(pcbnew.SEG(t.GetStart(), t.GetStart()), 0) or
                                        sh.Collide(pcbnew.SEG(t.GetEnd(), t.GetEnd()), 0)) for t in tracks):
            continue
        pc = p.GetPosition(); half = p.GetBoundingBox().GetHeight() / 2
        s = 1 if k % 2 else -1
        offs = []
        if ROUTE['via_in_pad']:
            offs += [s * (half - MM(0.2)), -s * (half - MM(0.2)), s * (half - MM(0.45)), -s * (half - MM(0.45)), 0]
        for d in (0.30, 0.80, 1.30):
            offs += [s * (half + MM(d)), -s * (half + MM(d))]
        for o in offs:
            q = V(pc.x, int(pc.y + o))
            if via_ok(q, n, p) and stub_ok(pc, q, layer, w, n):
                vias.append(add_via(board, q, p.GetNet()))
                if abs(o) > half: tracks.append(add_track(board, pc, q, p.GetNet(), w, layer))
                done += 1; break
        else: left.append(f'{ref}.{p.GetNumber()} {n}')
    print(f'{ref} contact escapes: {done} vias; left to the router: {left or "none"}', flush=True)


def corner_fan(board, pins=('14', '13', '12', '11', '10'), col_gap=1.10, pitch=0.45, lane=0.2):
    """U1's lower left pins sit over J1's contacts, so they cannot drop a via beside themselves.
    Planned by hand instead: their vias stack in one column just below J1's contact row, and their
    front tracks nest (the lowest pin takes the lowest via). J1.11 joins C19.1 straight below it."""
    via_ok, stub_ok, vias, tracks = checker(board)
    w = MM(0.1); done, left = 0, []
    j1 = [p for p in board.FindFootprintByReference('J1').Pads() if p.GetNumber().isdigit()]
    row_bottom = max(p.GetBoundingBox().GetBottom() for p in j1)
    u = {n: pad(board, 'U1', n) for n in pins}
    x_edge = min(p.GetBoundingBox().GetLeft() for p in u.values())
    vx = x_edge - MM(col_gap)
    r = MM(ROUTE['via'][0]) // 2
    y0 = row_bottom + MM(0.1) + r + MM(0.075)
    k = len(pins)
    for i, n in enumerate(pins):                      # i = 0: lowest pin, lowest via, innermost lane
        p = u[n]; net = p.GetNetname(); pc = p.GetPosition()
        q = V(vx, y0 + (k - 1 - i) * MM(pitch))
        xl = x_edge - MM(0.15) - i * MM(lane)
        if i == k - 1:                                # top pin: down the via column itself
            path = [pc, V(x_edge - MM(0.1), pc.y), V(x_edge - MM(0.2), pc.y + MM(0.1)), V(vx + MM(0.1), pc.y + MM(0.1)),
                    V(vx, pc.y + MM(0.2)), q]
        else:
            path = [pc, V(xl + (pc.y > q.y) * 0, pc.y), V(xl, q.y) if abs(q.y - pc.y) > MM(0.05) else V(xl, pc.y), q]
            # 45 degree corners
            a, b_, c = path[1], path[2], path[3]
            d = min(MM(0.1), abs(b_.y - a.y) // 2)
            sgn = 1 if b_.y > a.y else -1
            path = [pc, V(a.x + d, a.y), V(a.x, a.y + sgn * d), V(b_.x, b_.y - sgn * d), V(b_.x - d, b_.y), q]
        ok = via_ok(q, net, p) and all(stub_ok(a, b_, pcbnew.F_Cu, w, net) for a, b_ in zip(path, path[1:]) if a != b_)
        if not ok: left.append(f'U1.{n} {net}'); continue
        vias.append(add_via(board, q, p.GetNet()))
        for a, b_ in zip(path, path[1:]):
            if a != b_: tracks.append(add_track(board, a, b_, p.GetNet(), w, pcbnew.F_Cu))
        done += 1
    a, c = pad(board, 'J1', '11'), pad(board, 'C19', '1')
    if a.GetNetname() == c.GetNetname() and stub_ok(a.GetPosition(), c.GetPosition(), pcbnew.B_Cu, MM(0.15), a.GetNetname()):
        tracks.append(add_track(board, a.GetPosition(), c.GetPosition(), a.GetNet(), MM(0.15), pcbnew.B_Cu)); done += 1
    else: left.append('J1.11 to C19.1')
    print(f'corner fan: {done} of {k + 1} placed; left to the router: {left or "none"}', flush=True)


def apply_classes(board):
    ns = board.GetDesignSettings().m_NetSettings
    for name, (w, cl, nets) in ROUTE['classes'].items():
        nc = pcbnew.NETCLASS(name)
        nc.SetTrackWidth(MM(w)); nc.SetClearance(MM(cl))
        nc.SetViaDiameter(MM(ROUTE['via'][0])); nc.SetViaDrill(MM(ROUTE['via'][1]))
        ns.SetNetclass(name, nc)
        for n in nets: ns.SetNetclassPatternAssignment(n, name)
    board.SynchronizeNetsAndNetClasses(True)


def rf_stitch(board, tracks, net):
    """Ground vias along both sides of the antenna path, just outside its keep-out, so the top
    ground beside the trace is tied to the layer 2 plane (rule: ground on both sides)."""
    via_ok = checker(board)[0]
    r = ROUTE['via'][0] / 2
    placed = []
    for t in tracks:
        a, c = t.GetStart(), t.GetEnd(); L = (c - a).EuclideanNorm()
        if L == 0: continue
        ux, uy = (c.x - a.x) / L, (c.y - a.y) / L
        off = t.GetWidth() / 2 + MM(ROUTE['rf_keepout'] + r + 0.05)
        n = max(1, int(round(pcbnew.ToMM(L) / ROUTE['rf_stitch'])))
        for k in range(n + 1):
            m = (a.x + (c.x - a.x) * k / n, a.y + (c.y - a.y) * k / n)
            for s in (1, -1):
                q = V(int(m[0] - s * uy * off), int(m[1] + s * ux * off))
                if via_ok(q, 'GND', None) and all((q - p).EuclideanNorm() > MM(0.6) for p in placed):
                    add_via(board, q, net); placed.append(q)
    return len(placed)


def keepout(board, tracks, layers, margin):
    """Rule area, no tracks and no vias, over the given tracks plus a margin, on the given layers."""
    poly = pcbnew.SHAPE_POLY_SET()
    for t in tracks:
        t.TransformShapeToPolygon(poly, t.GetLayer(), MM(margin), MM(0.005), pcbnew.ERROR_OUTSIDE)
    poly.Simplify()
    for i in range(poly.OutlineCount()):
        z = pcbnew.ZONE(board)
        ls = pcbnew.LSET()
        for L in layers: ls.AddLayer(L)
        z.SetLayerSet(ls); z.SetIsRuleArea(True)
        z.SetDoNotAllowTracks(True); z.SetDoNotAllowVias(True); z.SetDoNotAllowCopperPour(False)
        z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
        z.SetZoneName('antenna keep-out')
        ol = z.Outline(); ol.NewOutline()
        o = poly.Outline(i)
        for k in range(o.PointCount()): ol.Append(o.CPoint(k))
        board.Add(z)


def pour(board, net, layers, priority, name):
    bb = board.GetBoardEdgesBoundingBox()
    z = pcbnew.ZONE(board)
    ls = pcbnew.LSET()
    for L in layers: ls.AddLayer(L)
    z.SetLayerSet(ls); z.SetNet(net); z.SetAssignedPriority(priority); z.SetZoneName(name)
    z.SetLocalClearance(MM(0.15)); z.SetMinThickness(MM(0.15))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
    z.SetThermalReliefGap(MM(ROUTE['thermal'][0])); z.SetThermalReliefSpokeWidth(MM(ROUTE['thermal'][1]))
    z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
    ol = z.Outline(); ol.NewOutline()
    for px, py in [(bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()),
                   (bb.GetRight(), bb.GetBottom()), (bb.GetLeft(), bb.GetBottom())]:
        ol.Append(px, py)
    board.Add(z)
    return z


def main():
    jar = os.environ.get('FREEROUTING_JAR')
    if not jar or not os.path.exists(jar): sys.exit('set FREEROUTING_JAR to the Freerouting 2.1 jar')
    # always start from a fresh placement (build_pcb.py is deterministic)
    r = subprocess.run([sys.executable, os.path.join(HERE, 'build_pcb.py')], capture_output=True, text=True)
    if r.returncode: sys.exit('build_pcb.py failed:\n' + r.stdout + r.stderr)
    board = pcbnew.LoadBoard(PCB)

    # ---- 1. net classes ----
    apply_classes(board)

    # ---- 2. layer 2: ground plane over the whole outline (board, bridge and tail) ----
    board.SetLayerType(pcbnew.In1_Cu, pcbnew.LT_POWER)
    bb = board.GetBoardEdgesBoundingBox()
    for z in board.Zones():
        if z.GetLayer() == pcbnew.In1_Cu:
            z.SetZoneName('layer 2 ground plane')
            # small openings round other nets' vias, so the plane stays in one piece: 0.1 ring + 0.1
            # = 0.2 mm from the via hole (JLCPCB inner layer via hole to copper)
            z.SetLocalClearance(MM(ROUTE['plane_gap'])); z.SetMinThickness(MM(0.1))
            ol = z.Outline(); ol.RemoveAllContours(); ol.NewOutline()
            for px, py in [(bb.GetLeft(), bb.GetTop()), (bb.GetRight(), bb.GetTop()),
                           (bb.GetRight(), bb.GetBottom()), (bb.GetLeft(), bb.GetBottom())]:
                ol.Append(px, py)
    gnd = board.FindNet('GND')

    # ---- 4 (first, so the vias avoid it). antenna path: U1.1 -> R3 (0R) -> J2.1, and the matching pads ----
    p = lambda r, k: pad(board, r, k).GetPosition()
    u1, r31, r32, j21, c10, c11 = p('U1', '1'), p('R3', '1'), p('R3', '2'), p('J2', '1'), p('C10', '1'), p('C11', '1')
    rf_a, rf_b, w = board.FindNet('RF_A'), board.FindNet('RF_B'), MM(ROUTE['rf_width'])
    def link(a, b, net):
        """Shortest clear path a->b on the top layer: straight, else one bend (L or 45 degrees)."""
        stub_ok = checker(board)[1]
        dx, dy = b.x - a.x, b.y - a.y
        s_ = min(abs(dx), abs(dy))
        sx, sy = (1 if dx >= 0 else -1), (1 if dy >= 0 else -1)
        bends = [None, V(a.x, b.y), V(b.x, a.y), V(a.x + sx * s_, a.y + sy * s_), V(b.x - sx * s_, b.y - sy * s_)]
        for k in bends:
            pts = [a, b] if k is None else [a, k, b]
            if all(stub_ok(p, q, pcbnew.F_Cu, w, net.GetNetname()) for p, q in zip(pts, pts[1:])):
                return [add_track(board, p, q, net, w) for p, q in zip(pts, pts[1:]) if p != q]
        print(f'WARN antenna link {net.GetNetname()} has no clear path; drawn straight')
        return [add_track(board, a, b, net, w)]
    rf = link(u1, r31, rf_a) + link(r32, j21, rf_b)        # the antenna path itself first
    rf += link(r31, c10, rf_a) + link(j21, c11, rf_b)      # then the two matching-pad stubs
    below = [L for L in board.GetEnabledLayers().CuStack() if L not in (pcbnew.F_Cu, pcbnew.In1_Cu)]
    keepout(board, rf, below, ROUTE['rf_keepout'])
    print(f'antenna: {rf_stitch(board, rf, gnd)} ground stitching vias beside the path', flush=True)

    # ---- 3. ground vias ----
    ok = lambda q, own: checker(board)[0](q, 'GND', own)
    via_grid(board, 'U1', '57', ROUTE['u1_ep_vias'], gnd, ok)
    via_grid(board, 'U6', '17', ROUTE['u6_ep_vias'], gnd, ok)
    camera_fan(board)
    corner_fan(board)
    row_escape(board, 'J1')
    for ref in ROUTE['escape']: pin_escape(board, ref)
    ground_fanout(board, gnd, skip={('U1', '57'), ('U6', '17')})
    if ROUTE['plane3']:
        pn = board.FindNet(ROUTE['plane3'])
        board.SetLayerType(pcbnew.In2_Cu, pcbnew.LT_POWER)
        z = pour(board, pn, (pcbnew.In2_Cu,), 0, f'layer 3 {ROUTE["plane3"]} plane')
        ground_fanout(board, pn, skip=set(), netname=ROUTE['plane3'])
    if not ROUTE['plane3'] and ROUTE['fill3']:     # each fill-net pad drops to the layer 3 fill
        ground_fanout(board, board.FindNet(ROUTE['fill3']), skip=set(), netname=ROUTE['fill3'])
    if os.environ.get('ROUTE_STOP') == 'fanout':
        board.Save(os.environ['ROUTE_OUT']); return

    # ---- 5. autoroute the rest ----
    work = tempfile.mkdtemp(prefix='route_')
    dsn, ses = os.path.join(work, 'board.dsn'), os.path.join(work, 'board.ses')
    if not pcbnew.ExportSpecctraDSN(board, dsn): sys.exit('DSN export failed')
    if ROUTE['via_in_pad']:                # let the autorouter drop a via on a surface pad
        t = open(dsn).read().replace('(attach off)', '(attach on)')
        t = t.replace('  (structure\n', '  (structure\n    (control (via_at_smd on))\n', 1)
        open(dsn, 'w').write(t)
    cmd = ['java', '-Djava.awt.headless=true', '-jar', jar, '-de', dsn, '-do', ses,
           '--router.max_passes=' + str(ROUTE['passes']), '--router.max_threads=4',
           '--router.job_timeout=' + ROUTE['timeout'], '--gui.enabled=false',
           '--usage_and_diagnostic_data.disable_analytics=true', '--profile.allow_telemetry=false']
    if os.environ.get('ROUTE_FANOUT') == '1': cmd.append('--router.fanout.enabled=true')
    print(' '.join(cmd), flush=True)
    r = subprocess.run(cmd, capture_output=True, text=True)
    log = os.path.join(work, 'freerouting.log'); open(log, 'w').write(r.stdout + r.stderr)
    if not os.path.exists(ses): sys.exit(f'Freerouting wrote no SES; log: {log}')
    if not pcbnew.ImportSpecctraSES(board, ses): sys.exit('SES import failed')

    # ---- 6. outer ground pours, fill ----
    pour(board, gnd, (pcbnew.F_Cu, pcbnew.B_Cu), 0, 'outer ground pour')
    # the layer 3 fill is added by finish_routes.py once every net is joined by tracks
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)          # also writes the project file (rules and net classes)
    print('routed; log', log)


if __name__ == '__main__':
    main()
