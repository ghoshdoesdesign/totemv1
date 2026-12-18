"""Finish the connections Freerouting left open: a grid maze router (A*) with rip-up and
reroute, over the top and bottom copper with vias.

    /usr/bin/python3 finish_routes.py [passes]

Each pass reads KiCad's own design rules check (JSON):
  1. autorouted (unlocked) tracks and vias that break a rule are removed;
  2. every open connection is routed with its net-class width. Locked copper (the antenna
     path, camera fan, ground and 3.3 V vias) and all pads are hard obstacles; unlocked tracks
     of other nets may be crossed at a cost, and the crossed tracks are ripped up and their
     connections routed again in the next pass (a history cost makes the passes settle);
  3. zones are refilled and the board saved.
At the end, dangling unlocked track ends are trimmed.
Layers 2 and 3 are planes (ground, 3.3 V) and are not used for tracks.
"""
import ctypes, heapq, json, math, os, subprocess, sys, tempfile
import numpy as np
from matplotlib.path import Path
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.environ.get('FIN_PCB', os.path.join(HERE, 'totem_board_v1.kicad_pcb'))
sys.path.insert(0, HERE)
from route_pcb import ROUTE, apply_classes, pour

MM, TO = pcbnew.FromMM, pcbnew.ToMM
G = float(os.environ.get('FIN_GRID', '0.025'))        # grid, mm
MARGIN = float(os.environ.get('FIN_MARGIN', '0.01'))  # extra clearance for grid rounding
CLR = 0.10            # copper clearance (default class)
RF_EXTRA = 0.05       # the antenna nets keep 0.15 mm
EDGE = 0.20           # copper to board edge
HOLE_CLR = 0.15
H2H = 0.20            # via hole to via hole (JLCPCB capabilities page)
VIA_D, VIA_DRILL = ROUTE['via']
PRIO = os.environ.get('FIN_PRIO', '')      # one net: route it first through anything rippable, then lock it
HARD = os.environ.get('FIN_HARD') == '1'   # route only where nothing else is; never overlap
VIA_COST = 1.0 / G    # a via costs as much as 1 mm of track
RIP = float(os.environ.get('FIN_RIP', '2.0')) / G
DEBUG = os.environ.get('FIN_DEBUG') == '1'   # crossing another net's autorouted track
HIST = 0.5 / G
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)
WIDTH = {n: w for _, (w, _, nets) in ROUTE['classes'].items() for n in nets}
# camera Y9 runs from the far side of U1: routed first and direct, to hold the data-line length spread down
SHORT = [n for n in os.environ.get('FIN_SHORT', 'CAM_Y9').split(',') if n]
WIDE = sorted((n for n, w in WIDTH.items() if w >= 0.3), key=lambda n: -WIDTH[n])
STEPS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]


def _lib():
    so = os.path.join(HERE, 'libastar.so')
    src = os.path.join(HERE, 'astar.c')
    if not os.path.exists(so) or os.path.getmtime(so) < os.path.getmtime(src):
        subprocess.run(['gcc', '-O2', '-shared', '-fPIC', '-o', so, src, '-lm'], check=True)
    lib = ctypes.CDLL(so)
    lib.astar.restype = ctypes.c_int
    return lib


LIB = _lib()


def drc(path):
    js = os.path.join(tempfile.mkdtemp(prefix='fin_'), 'drc.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--severity-all', '--format', 'json', '-o', js, path],
                   capture_output=True)
    return json.load(open(js))


class Grid:
    def __init__(self, board):
        bb = board.GetBoardEdgesBoundingBox()
        self.x0, self.y0 = TO(bb.GetLeft()), TO(bb.GetTop())
        self.nx = int(TO(bb.GetWidth()) / G) + 2
        self.ny = int(TO(bb.GetHeight()) / G) + 2
        xs = self.x0 + (np.arange(self.nx) + 0.5) * G
        ys = self.y0 + (np.arange(self.ny) + 0.5) * G
        self.cx, self.cy = np.meshgrid(xs, ys)
        self.outline = pcbnew.SHAPE_POLY_SET(); board.GetBoardPolygonOutlines(self.outline)

    def cell(self, x, y):
        return int((x - self.x0) / G), int((y - self.y0) / G)

    def xy(self, ix, iy):
        return pcbnew.VECTOR2I(MM(float(self.x0 + (ix + 0.5) * G)), MM(float(self.y0 + (iy + 0.5) * G)))

    def raster(self, poly):
        m = np.zeros((self.ny, self.nx), bool)
        for iy0, iy1, ix0, ix1, sub in self.raster_parts(poly): m[iy0:iy1, ix0:ix1] |= sub
        return m

    def raster_parts(self, poly):
        """The polygon's cells as (row range, column range, mask) pieces, one per outline."""
        out = []
        for i in range(poly.OutlineCount()):
            o = poly.Outline(i)
            pts = np.array([(TO(o.CPoint(k).x), TO(o.CPoint(k).y)) for k in range(o.PointCount())])
            if len(pts) < 3: continue
            ix0, iy0 = self.cell(pts[:, 0].min(), pts[:, 1].min())
            ix1, iy1 = self.cell(pts[:, 0].max(), pts[:, 1].max())
            ix0, iy0 = max(ix0, 0), max(iy0, 0); ix1, iy1 = min(ix1 + 1, self.nx - 1), min(iy1 + 1, self.ny - 1)
            if ix1 < ix0 or iy1 < iy0: continue
            sx, sy = self.cx[iy0:iy1 + 1, ix0:ix1 + 1], self.cy[iy0:iy1 + 1, ix0:ix1 + 1]
            q = np.c_[sx.ravel(), sy.ravel()]
            inside = Path(pts).contains_points(q).reshape(sx.shape)
            for h in range(poly.HoleCount(i)):          # zone fills have holes round other nets' copper
                o = poly.Hole(i, h)
                hp = np.array([(TO(o.CPoint(k).x), TO(o.CPoint(k).y)) for k in range(o.PointCount())])
                if len(hp) < 3: continue
                hx0, hy0 = self.cell(hp[:, 0].min(), hp[:, 1].min())
                hx1, hy1 = self.cell(hp[:, 0].max(), hp[:, 1].max())
                hx0, hy0 = max(hx0, ix0), max(hy0, iy0); hx1, hy1 = min(hx1 + 1, ix1), min(hy1 + 1, iy1)
                if hx1 < hx0 or hy1 < hy0: continue
                sub = (slice(hy0 - iy0, hy1 - iy0 + 1), slice(hx0 - ix0, hx1 - ix0 + 1))
                qq = np.c_[sx[sub].ravel(), sy[sub].ravel()]
                inside[sub] &= ~Path(hp).contains_points(qq).reshape(sx[sub].shape)
            out.append((iy0, iy1 + 1, ix0, ix1 + 1, inside))
        return out

    def inflated(self, poly, d):
        p = pcbnew.SHAPE_POLY_SET(poly)
        if d > 0: p.Inflate(MM(d), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.005))
        return self.raster(p)


def item_poly(item, layer, infl):
    poly = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(poly, layer, MM(infl), MM(0.005), pcbnew.ERROR_OUTSIDE)
    return poly


def set_layers(board):
    """Route on the top and bottom, and on layer 3 when it is a signal layer (not a plane)."""
    global LAYERS
    LAYERS = (pcbnew.F_Cu, pcbnew.In2_Cu, pcbnew.B_Cu) if board.GetLayerType(pcbnew.In2_Cu) == pcbnew.LT_SIGNAL \
        else (pcbnew.F_Cu, pcbnew.B_Cu)


def layers_of(it):
    if it.Type() == pcbnew.PCB_VIA_T: return list(LAYERS)
    if it.Type() == pcbnew.PCB_TRACE_T: return [it.GetLayer()] if it.GetLayer() in LAYERS else []
    if it.Type() == pcbnew.PCB_PAD_T:
        return [L for L in LAYERS if it.IsOnLayer(L)] if it.GetAttribute() != pcbnew.PAD_ATTRIB_NPTH else []
    return []


class Cover:
    """Per layer: 0 free, a net code if only that net's copper (inflated) covers it, -1 if several."""
    def __init__(self, g, infl, items):
        self.g, self.infl = g, infl
        self.a = {L: np.zeros((g.ny, g.nx), np.int32) for L in LAYERS}
        for it in items: self.add(it)

    def add(self, it):
        code = it.GetNetCode() or -1
        extra = RF_EXTRA if it.GetNetname().startswith('RF') else 0
        for L in layers_of(it):
            m = self.g.raster(item_poly(it, L, self.infl + extra))
            a = self.a[L]
            free = m & (a == 0)
            a[m & (a != code) & ~free] = -1
            a[free] = code

    def blocked(self, L, net):
        a = self.a[L]
        return (a != 0) & (a != net)


GRAVE = []   # removed items stay referenced: a removed item's wrapper being garbage-collected
             # corrupts pcbnew's SWIG type table (later calls return bare SwigPyObjects)


def remove(board, it):
    board.Remove(it); GRAVE.append(it)


def soft(it):
    return it.Type() in (pcbnew.PCB_TRACE_T, pcbnew.PCB_VIA_T) and not it.IsLocked()


def load():
    board = pcbnew.LoadBoard(PCB); apply_classes(board); set_layers(board)
    uid = {it.m_Uuid.AsString(): it for it in list(board.GetPads()) + list(board.GetTracks())}
    return board, uid


def save(board):
    pcbnew.ZONE_FILLER(board).Fill(board.Zones())
    pcbnew.SaveBoard(PCB, board)


class SoftCover:
    """Counts of autorouted (unlocked) copper, inflated, per layer; items can be added and removed."""
    def __init__(self, g, infl, items):
        self.g, self.infl = g, infl
        self.tot = {L: np.zeros((g.ny, g.nx), np.int16) for L in LAYERS}
        self.cache = {}
        for it in items: self.add(it, 1)

    def parts(self, it, L):
        k = (it.m_Uuid.AsString(), L)
        if k not in self.cache: self.cache[k] = self.g.raster_parts(item_poly(it, L, self.infl))
        return self.cache[k]

    def add(self, it, sign):
        for L in layers_of(it):
            for iy0, iy1, ix0, ix1, sub in self.parts(it, L): self.tot[L][iy0:iy1, ix0:ix1] += sign * sub

    def blocked_at(self, L, y, x):
        return self.tot[L][y, x] > 0

    def blocked(self, L, own_items):
        t = self.tot[L].copy()
        for it in own_items:
            if L in layers_of(it):
                for iy0, iy1, ix0, ix1, sub in self.parts(it, L): t[iy0:iy1, ix0:ix1] -= sub
        return t > 0


def components(board, net, items, zones):
    """Groups of this net's copper that touch each other (pads, tracks, vias, zone fills)."""
    its = [it for it in items if it.GetNetCode() == net]
    zs = [z for z in zones if z.GetNetCode() == net]
    n = len(its) + len(zs); parent = list(range(n))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    def all_layers(it):
        if it.Type() == pcbnew.PCB_VIA_T or (it.Type() == pcbnew.PCB_PAD_T and it.GetDrillSizeX() > 0):
            return list(board.GetEnabledLayers().CuStack())
        return layers_of(it)
    for i in range(len(its)):
        for j in range(i + 1, len(its)):
            common = [L for L in layers_of(its[i]) if L in layers_of(its[j])]
            if common and find(i) != find(j) and any(
                    its[i].GetEffectiveShape(L).Collide(its[j].GetEffectiveShape(L), 0) for L in common):
                parent[find(i)] = find(j)
        for k, z in enumerate(zs):
            for L in all_layers(its[i]):
                if z.IsOnLayer(L) and z.GetFilledPolysList(L).Collide(its[i].GetEffectiveShape(L), 0):
                    parent[find(i)] = find(len(its) + k); break
    groups = {}
    for i in range(n): groups.setdefault(find(i), []).append(its[i] if i < len(its) else zs[i - len(its)])
    return list(groups.values())


def route_pass(board, hist, budget=int(os.environ.get('FIN_BUDGET', '400'))):
    g = Grid(board)
    nl = len(LAYERS)
    if hist[0] is None or hist[0].shape != (nl, g.ny, g.nx): hist[0] = np.zeros((nl, g.ny, g.nx), np.float32)
    H = hist[0]
    pads = [p for p in board.GetPads() if layers_of(p)]
    tracks = [t for t in board.GetTracks() if layers_of(t)]
    hard_items = pads + [t for t in tracks if not soft(t)]
    soft_items = {t.m_Uuid.AsString(): t for t in tracks if soft(t)}
    zones = [z for z in board.Zones() if not z.GetIsRuleArea()]

    def edge_mask(infl):
        inn = pcbnew.SHAPE_POLY_SET(g.outline)
        inn.Deflate(MM(infl), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.005))
        return ~g.raster(inn)
    rule_areas = [z for z in board.Zones() if z.GetIsRuleArea()] + \
                 [z for fp in board.GetFootprints() for z in fp.Zones() if z.GetIsRuleArea()]
    holes = np.zeros((g.ny, g.nx), bool)
    npth = []                                       # unplated holes: tracks keep clear too
    for p in board.GetPads():
        if p.GetDrillSizeX() > 0:
            hp = pcbnew.SHAPE_POLY_SET()
            p.GetEffectiveHoleShape().TransformToPolygon(hp, MM(0.005), pcbnew.ERROR_OUTSIDE)
            holes |= g.inflated(hp, VIA_DRILL / 2 + HOLE_CLR + MARGIN)
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH: npth.append(hp)
    def via_hole(c):
        return (g.cx - TO(c.x)) ** 2 + (g.cy - TO(c.y)) ** 2 < (VIA_DRILL + H2H + MARGIN) ** 2
    vholes = np.zeros((g.ny, g.nx), np.int16)       # holes of autorouted vias (can be ripped)
    for v in tracks:
        if v.Type() == pcbnew.PCB_VIA_T:
            if soft(v): vholes += via_hole(v.GetPosition())
            else: holes |= via_hole(v.GetPosition())
    no_via = np.zeros((g.ny, g.nx), bool)
    for z in rule_areas:
        if z.GetDoNotAllowVias(): no_via |= g.inflated(z.Outline(), VIA_D / 2 + MARGIN)
    via_block = no_via | holes | edge_mask(VIA_D / 2 + EDGE + MARGIN)

    hcovers, scovers = {}, {}
    def hcover(infl):
        k = round(infl, 3)
        if k not in hcovers: hcovers[k] = Cover(g, k, hard_items)
        return hcovers[k]
    def scover(infl):
        k = round(infl, 3)
        if k not in scovers: scovers[k] = SoftCover(g, k, soft_items.values())
        return scovers[k]
    track_masks = {}
    def no_track(L, half):
        k = (L, round(half, 3))
        if k not in track_masks:
            m = np.zeros((g.ny, g.nx), bool)
            for z in rule_areas:
                if z.IsOnLayer(L) and z.GetDoNotAllowTracks(): m |= g.inflated(z.Outline(), half + MARGIN)
            for hp in npth: m |= g.inflated(hp, half + HOLE_CLR + MARGIN)
            track_masks[k] = m | edge_mask(half + EDGE + MARGIN)
        return track_masks[k]
    planes = {}
    def plane_mask(z):
        k = z.m_Uuid.AsString()
        if k not in planes:
            m = np.zeros((g.ny, g.nx), bool)
            for L in (pcbnew.In1_Cu, pcbnew.In2_Cu):
                if z.IsOnLayer(L) and L not in LAYERS:
                    fp = pcbnew.SHAPE_POLY_SET(z.GetFilledPolysList(L))
                    fp.Deflate(MM(VIA_D / 2 + 0.05), pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, MM(0.005))
                    m |= g.raster(fp)
            planes[k] = m
        return planes[k]

    zcache, icache = {}, {}

    def cells(group, w):
        """Goal mask per layer for a group of same-net copper, and a via-to-plane mask."""
        m = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}
        zm = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}
        pm = np.zeros((g.ny, g.nx), bool)
        for it in group:
            if it.Type() == pcbnew.PCB_ZONE_T:
                for L in LAYERS:
                    if it.IsOnLayer(L):
                        k = (it.m_Uuid.AsString(), L)
                        if k not in zcache: zcache[k] = g.raster(it.GetFilledPolysList(L))
                        zm[L] |= zcache[k]
                if any(it.IsOnLayer(L) and L not in LAYERS for L in (pcbnew.In1_Cu, pcbnew.In2_Cu)): pm |= plane_mask(it)
                continue
            for L in layers_of(it):
                k = (it.m_Uuid.AsString(), L, round(w, 3))
                if k not in icache:
                    d = -min(w / 2, 0.05) if it.Type() == pcbnew.PCB_PAD_T else 0
                    parts = g.raster_parts(item_poly(it, L, d))
                    if not any(p_[4].any() for p_ in parts): parts = g.raster_parts(item_poly(it, L, 0))
                    icache[k] = parts
                for iy0, iy1, ix0, ix1, sub in icache[k]: m[L][iy0:iy1, ix0:ix1] |= sub
        return m, zm, pm

    def nets_open():
        out = {}
        items = pads + list(soft_items.values()) + [t for t in hard_items if t.Type() != pcbnew.PCB_PAD_T]
        for net in sorted({p.GetNetCode() for p in pads if p.GetNetCode() > 0}):
            comps = components(board, net, items, zones)
            if len(comps) > 1: out[net] = comps
        return out

    netname = {p.GetNetCode(): p.GetNetname() for p in pads}
    vhole_parts = {}
    def vh_mask(v):
        k = v.m_Uuid.AsString()
        if k not in vhole_parts: vhole_parts[k] = via_hole(v.GetPosition()).astype(np.int16)
        return vhole_parts[k]

    def drop(r):
        for cv in scovers.values(): cv.add(r, -1)
        if r.Type() == pcbnew.PCB_VIA_T: vholes[...] -= vh_mask(r)
        del soft_items[r.m_Uuid.AsString()]
        remove(board, r)

    def keep(t):
        soft_items[t.m_Uuid.AsString()] = t
        for cv in scovers.values(): cv.add(t, 1)
        if t.Type() == pcbnew.PCB_VIA_T: vholes[...] += vh_mask(t)

    def search(net, name, w, comps, pfac):
        """A* from the smallest group of the net to the rest; other nets' autorouted copper costs
        pfac * RIP per cell (negotiated: it may be overlapped, and the overlap is resolved later)."""
        comps.sort(key=lambda c: (any(it.Type() == pcbnew.PCB_ZONE_T for it in c), len(c)))
        src_m, src_z, _ = cells(comps[0], w)
        dst_m = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}; dst_p = np.zeros((g.ny, g.nx), bool)
        dst_z = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}
        for c in comps[1:]:
            m, zm, pm = cells(c, w)
            for L in LAYERS: dst_m[L] |= m[L]; dst_z[L] |= zm[L]
            dst_p |= pm
        infl = w / 2 + CLR + MARGIN
        vinfl = VIA_D / 2 + CLR + MARGIN
        own = [t for t in soft_items.values() if t.GetNetCode() == net]
        hc, sc, vh, vs = hcover(infl), scover(infl), hcover(vinfl), scover(vinfl)
        cost = pfac * RIP
        passable = {L: ~hc.blocked(L, net) & ~no_track(L, w / 2) for L in LAYERS}
        # a pour was filled before this pass: only where no other copper has since been laid is it a goal
        for L in LAYERS:
            free = passable[L] & ~sc.blocked(L, own)
            dst_m[L] |= dst_z[L] & free
            src_m[L] = src_m[L] | (src_z[L] & free)
        penalty = {L: np.where(sc.blocked(L, own), cost, 0.0) + HIST * H[i] for i, L in enumerate(LAYERS)}
        via_ok = ~via_block
        for L in LAYERS: via_ok &= ~vh.blocked(L, net)
        for t in own:
            if t.Type() == pcbnew.PCB_VIA_T: via_ok &= ~(vh_mask(t) > 0)
        vsb = vholes > 0
        for t in own:
            if t.Type() == pcbnew.PCB_VIA_T: vsb &= ~(vh_mask(t) > 0) | (vholes > vh_mask(t))
        for L in LAYERS: vsb |= vs.blocked(L, own)
        via_pen = np.where(vsb, cost, 0.0) + HIST * H.max(axis=0)
        if HARD:                             # no overlaps at all: other nets' copper is a wall
            for L in LAYERS: passable[L] = passable[L] & (~sc.blocked(L, own) | dst_m[L] | src_m[L])
            via_ok &= ~vsb
        plane_goal = dst_p & via_ok
        goal = [dst_m[L] for L in LAYERS]
        anyg = plane_goal.copy()
        for gm in goal: anyg |= gm
        ys, xs = np.nonzero(anyg)
        if not len(xs) or not any(src_m[L].any() for L in LAYERS): return None, False, 0
        A_ = g.ny * g.nx
        pas_a = np.ascontiguousarray(np.stack([passable[L] for L in LAYERS]), dtype=np.uint8)
        pen_a = np.ascontiguousarray(np.stack([penalty[L] for L in LAYERS]), dtype=np.float32)
        goal_a = np.ascontiguousarray(np.stack(goal), dtype=np.uint8)
        src_a = np.ascontiguousarray(np.stack([src_m[L] for L in LAYERS]), dtype=np.uint8)
        pg_a = np.ascontiguousarray(plane_goal, dtype=np.uint8)
        vo_a = np.ascontiguousarray(via_ok, dtype=np.uint8)
        vp_a = np.ascontiguousarray(via_pen, dtype=np.float32)
        cap = 200000
        out = np.zeros(cap, np.int32); ve = ctypes.c_int(0); ex = ctypes.c_long(0)
        P = lambda arr: arr.ctypes.data_as(ctypes.c_void_p)
        ln = LIB.astar(nl, g.ny, g.nx, P(pas_a), P(pen_a), P(goal_a), P(pg_a), P(vo_a), P(vp_a), P(src_a),
                       ctypes.c_float(VIA_COST), ctypes.c_long(3000000), P(out), cap, ctypes.byref(ve), ctypes.byref(ex))
        n = ex.value
        if ln == 0: return None, False, n
        path = [(int(i) // A_, int(i) % A_ % g.nx, int(i) % A_ // g.nx) for i in out[:ln]]
        via_end = bool(ve.value)
        if DEBUG:
            ch = [(a_, b_) for a_, b_ in zip(path, path[1:]) if a_[0] != b_[0]]
            print(f'    {name}: {len(path)} cells, {len(ch)} vias ({sum(via_pen[b_[2], b_[1]] > 0 for a_, b_ in ch)} '
                  f'penalised, {sum(not via_ok[b_[2], b_[1]] for a_, b_ in ch)} not allowed), '
                  f'{sum(penalty[LAYERS[c[0]]][c[2], c[1]] >= cost for c in path)} penalised cells, '
                  f'{sum(not passable[LAYERS[c[0]]][c[2], c[1]] and not goal[c[0]][c[2], c[1]] for c in path[1:])} blocked cells, expanded {n}', flush=True)
        for c in path:                       # history: cells where this net overlapped another
            if cost > 0 and sc.blocked_at(LAYERS[c[0]], c[2], c[1]): H[c[0], c[2], c[1]] += 1
        rv = int(round((VIA_D / 2 + CLR) / G))
        for a_, b_ in zip(path, path[1:]):   # and round every via that overlapped
            if a_[0] != b_[0] and vsb[b_[2], b_[1]]:
                H[:, max(0, b_[2] - rv):b_[2] + rv + 1, max(0, b_[1] - rv):b_[1] + rv + 1] += 1
        return path, via_end, n

    def build(path, via_end, name, w):
        nobj, new = board.FindNet(name), []
        def add_via(c):
            v = pcbnew.PCB_VIA(board); v.SetPosition(g.xy(c[1], c[2]))
            v.SetWidth(MM(VIA_D)); v.SetDrill(MM(VIA_DRILL)); v.SetNet(nobj); board.Add(v); new.append(v)
        def flush(run):
            if len(run) < 2: return
            pts = [run[0]]
            for i in range(1, len(run) - 1):
                if (run[i][1] - run[i - 1][1], run[i][2] - run[i - 1][2]) != \
                   (run[i + 1][1] - run[i][1], run[i + 1][2] - run[i][2]): pts.append(run[i])
            pts.append(run[-1])
            for p0, p1 in zip(pts, pts[1:]):
                t = pcbnew.PCB_TRACK(board); t.SetStart(g.xy(p0[1], p0[2])); t.SetEnd(g.xy(p1[1], p1[2]))
                t.SetWidth(MM(w)); t.SetLayer(LAYERS[run[0][0]]); t.SetNet(nobj); board.Add(t); new.append(t)
        run = [path[0]]
        for c in path[1:]:
            if c[0] != run[-1][0]:
                flush(run); add_via(c); run = [c]
            else:
                run.append(c)
        flush(run)
        if via_end: add_via(path[-1])
        return new

    def bbox(it):
        b_ = it.GetBoundingBox(); m = MM(CLR)
        return (b_.GetLeft() - m, b_.GetTop() - m, b_.GetRight() + m, b_.GetBottom() + m)

    def conflicts(items):
        """Other nets whose autorouted copper breaks clearance with these items."""
        out = set()
        boxes = [(t, bbox(t)) for t in items]
        for s_ in soft_items.values():
            if s_.GetNetCode() == items[0].GetNetCode(): continue
            sb = bbox(s_)
            for t, tb in boxes:
                if tb[0] > sb[2] or sb[0] > tb[2] or tb[1] > sb[3] or sb[1] > tb[3]: continue
                common = [L for L in layers_of(t) if L in layers_of(s_)]
                hole = t.Type() == pcbnew.PCB_VIA_T and s_.Type() == pcbnew.PCB_VIA_T and \
                    (t.GetPosition() - s_.GetPosition()).EuclideanNorm() < MM(VIA_DRILL + HOLE_CLR)
                if hole or any(t.GetEffectiveShape(L).Collide(s_.GetEffectiveShape(L), MM(CLR) - 1) for L in common):
                    out.add(s_.GetNetCode())
                    if DEBUG:
                        kind = lambda i: 'via' if i.Type() == pcbnew.PCB_VIA_T else board.GetLayerName(i.GetLayer())
                        print(f'      {t.GetNetname()} {kind(t)} x {s_.GetNetname()} {kind(s_)} at '
                              f'{TO(t.GetPosition().x):.2f},{TO(t.GetPosition().y):.2f} hole={hole}', flush=True)
                    break
        return out

    def all_items():
        return pads + list(soft_items.values()) + [t for t in hard_items if t.Type() != pcbnew.PCB_PAD_T]

    def route_net(net, pfac):
        """Rip this net's autorouted copper and route it again in full."""
        for t in [t for t in soft_items.values() if t.GetNetCode() == net]: drop(t)
        name = netname[net]; w = WIDTH.get(name, 0.10); made_, fails = 0, 0
        while True:
            comps = components(board, net, all_items(), zones)
            if len(comps) < 2: break
            path, via_end, n = search(net, name, w, comps, pfac)
            if path is None: fails += 1; break
            for t in build(path, via_end, name, w): keep(t)
            made_ += 1
        return made_, fails

    netname = {p.GetNetCode(): p.GetNetname() for p in pads}
    # start: nets with open connections, and nets whose autorouted copper already conflicts
    todo = set(nets_open())
    for s_ in list(soft_items.values()):
        if s_.GetNetCode() not in todo:
            pass
    print(f'  {len(todo)} nets with open connections', flush=True)
    if PRIO:
        code = next((c for c, n in netname.items() if n == PRIO), None)
        if code is None: return 0, 0, {}, 0
        m_, f_ = route_net(code, 0.02) if code in todo or PRIO in SHORT else (0, 0)   # SHORT nets are redone direct
        mine = [t for t in soft_items.values() if t.GetNetCode() == code]
        victims = conflicts(mine) if mine else set()
        for v in victims:
            for t in [t for t in soft_items.values() if t.GetNetCode() == v]: drop(t)
        if not f_:
            for t in mine: t.SetLocked(True)
        print(f'  {PRIO}: {m_} links made, {"NOT complete, " if f_ else ""}cleared {sorted(netname[v] for v in victims)}, '
              f'{"locked" if not f_ else "left unlocked"}', flush=True)
        return m_, 0, ({PRIO: 1} if f_ else {}), 0
    made, ripped, failed = 0, 0, []
    pfac, it_ = float(os.environ.get('FIN_PFAC', '0.5')), 0
    rng = np.random.default_rng(1)
    max_it = int(os.environ.get('FIN_ITERS', '25'))
    while todo and it_ < max_it:
        it_ += 1
        order = sorted(todo); rng.shuffle(order)
        fails, routed_now = [], set()
        for net in order:
            m_, f_ = route_net(net, pfac)
            made += m_; routed_now.add(net)
            if f_: fails.append(netname[net])
        # conflicts left after this round: every net in an overlap goes round again
        nxt = set()
        for net in routed_now:
            mine = [t for t in soft_items.values() if t.GetNetCode() == net]
            if not mine: continue
            c_ = conflicts(mine)
            if c_: nxt |= c_ | {net}
        nxt |= {n for n in routed_now if netname[n] in fails}
        print(f'  round {it_}: penalty x{pfac:.2f}, rerouted {len(routed_now)} nets, '
              f'{len(nxt)} still in conflict or open, failed {fails}', flush=True)
        todo = nxt; failed = fails
        pfac = min(pfac * 1.3, 50.0)
    # anything still overlapping cannot stay: remove the conflicting copper of the later net
    left = 0
    for net in list(todo):
        mine = [t for t in soft_items.values() if t.GetNetCode() == net]
        if mine and conflicts(mine):
            for t in mine: drop(t)
            left += 1
    queue = [None] * left
    names = {}
    for f_ in failed: names[f_] = names.get(f_, 0) + 1
    return made, ripped, names, len(queue)


def one_pass(ps, hist_file):
    """One pass in its own process (pcbnew cannot reload a board in one process)."""
    d = drc(PCB)
    board, uid = load()
    bad = set()
    for v in d['violations']:
        if v['severity'] != 'error' or v['type'] == 'starved_thermal': continue
        for i in v['items']:
            it = uid.get(i['uuid'])
            if it is not None and soft(it): bad.add(i['uuid'])
    for u in bad: remove(board, uid.pop(u))
    # the layer 3 fill is in many pieces between the tracks; it is no connection to count on, so it
    # is taken off while routing and put back by add_fill() at the end
    for z in [z for z in board.Zones() if not z.GetIsRuleArea() and z.GetLayerSet().Contains(pcbnew.In2_Cu)
              and pcbnew.In2_Cu in LAYERS]:
        remove(board, z)
    print(f'pass {ps}: removed {len(bad)} autorouted items that broke a rule; '
          f'design rules check reports {len(d["unconnected_items"])} open', flush=True)
    hist = [np.load(hist_file) if os.path.exists(hist_file) else None]
    made, ripped, failed, left = route_pass(board, hist)
    if hist[0] is not None: np.save(hist_file, hist[0])
    print(f'pass {ps}: routed {made}, ripped {ripped} items, unfinished nets {left}, failed {failed}', flush=True)
    save(board)


def add_fill():
    """Layer 3: once the nets are joined by tracks, a pour of the fill net takes what the tracks leave."""
    net = ROUTE['fill3']
    if ROUTE['plane3'] or not net: return
    board, _ = load()
    if any(z.IsOnLayer(pcbnew.In2_Cu) and not z.GetIsRuleArea() for z in board.Zones()): return
    pour(board, board.FindNet(net), (pcbnew.In2_Cu,), 0, f'layer 3 {net} fill')
    save(board)


def trim():
    d = drc(PCB)
    board, uid = load()
    dang = {i['uuid'] for v in d['violations'] if v['type'] in ('track_dangling', 'via_dangling')
            for i in v['items'] if i['uuid'] in uid and soft(uid[i['uuid']])}
    for u in dang: remove(board, uid[u])
    if dang: save(board)
    print(f'trimmed {len(dang)} dangling items', flush=True)
    return len(dang)


def main():
    if len(sys.argv) > 2 and sys.argv[1] == '--pass':
        one_pass(int(sys.argv[2]), sys.argv[3]); return
    if len(sys.argv) > 1 and sys.argv[1] == '--fill':
        add_fill(); return
    if len(sys.argv) > 1 and sys.argv[1] == '--trim':
        sys.exit(1 if trim() else 0)
    passes = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    hist_file = os.path.join(tempfile.mkdtemp(prefix='fin_'), 'hist.npy')
    me = [sys.executable, os.path.abspath(__file__)]
    for net in WIDE + SHORT:                           # wide nets, then nets to keep short; fixed for the rest
        subprocess.run(me + ['--pass', '0', hist_file], check=True, env=dict(os.environ, FIN_PRIO=net))
    for ps in range(1, passes + 1):
        if not drc(PCB)['unconnected_items']: break
        env = dict(os.environ)
        if ps > 1 and ps % 2 == 0:                     # even passes: place what is open with no overlap at all
            env.update(FIN_HARD='1', FIN_ITERS='1')
        elif ps > 1: env.setdefault('FIN_PFAC', '5')   # odd passes: negotiate again for what is still open
        subprocess.run(me + ['--pass', str(ps), hist_file], check=True, env=env)
    for _ in range(20):
        if subprocess.run(me + ['--trim']).returncode == 0: break
    if not drc(PCB)['unconnected_items']: subprocess.run(me + ['--fill'], check=True)
    d = drc(PCB)
    errs = [v for v in d['violations'] if v['severity'] == 'error']
    print(f'final: {len(d["unconnected_items"])} open connections, {len(errs)} rule errors: '
          f'{sorted({v["type"] for v in errs})}')


if __name__ == '__main__':
    main()
