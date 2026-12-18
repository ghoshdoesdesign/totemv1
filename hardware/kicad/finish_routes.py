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
import heapq, json, math, os, subprocess, sys, tempfile
import numpy as np
from matplotlib.path import Path
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.environ.get('FIN_PCB', os.path.join(HERE, 'totem_board_v1.kicad_pcb'))
sys.path.insert(0, HERE)
from route_pcb import ROUTE, apply_classes

MM, TO = pcbnew.FromMM, pcbnew.ToMM
G = float(os.environ.get('FIN_GRID', '0.025'))        # grid, mm
MARGIN = float(os.environ.get('FIN_MARGIN', '0.01'))  # extra clearance for grid rounding
CLR = 0.10            # copper clearance (default class)
RF_EXTRA = 0.05       # the antenna nets keep 0.15 mm
EDGE = 0.20           # copper to board edge
HOLE_CLR = 0.15
VIA_D, VIA_DRILL = ROUTE['via']
VIA_COST = 1.0 / G    # a via costs as much as 1 mm of track
RIP = float(os.environ.get('FIN_RIP', '2.0')) / G
DEBUG = os.environ.get('FIN_DEBUG') == '1'   # crossing another net's autorouted track
HIST = 4.0 / G
LAYERS = (pcbnew.F_Cu, pcbnew.B_Cu)
WIDTH = {n: w for _, (w, _, nets) in ROUTE['classes'].items() for n in nets}
STEPS = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
         (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]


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
                if len(hp) >= 3: inside &= ~Path(hp).contains_points(q).reshape(sx.shape)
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
    for p in board.GetPads():
        if p.GetDrillSizeX() > 0:
            hp = pcbnew.SHAPE_POLY_SET()
            p.GetEffectiveHoleShape().TransformToPolygon(hp, MM(0.005), pcbnew.ERROR_OUTSIDE)
            holes |= g.inflated(hp, VIA_DRILL / 2 + HOLE_CLR + MARGIN)
    def via_hole(c):
        return (g.cx - TO(c.x)) ** 2 + (g.cy - TO(c.y)) ** 2 < (VIA_DRILL + HOLE_CLR + MARGIN) ** 2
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

    def cells(group, w):
        """Goal mask per layer for a group of same-net copper, and a via-to-plane mask."""
        m = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}
        pm = np.zeros((g.ny, g.nx), bool)
        for it in group:
            if it.Type() == pcbnew.PCB_ZONE_T:
                for L in LAYERS:
                    if it.IsOnLayer(L): m[L] |= g.raster(it.GetFilledPolysList(L))
                if any(it.IsOnLayer(L) and L not in LAYERS for L in (pcbnew.In1_Cu, pcbnew.In2_Cu)): pm |= plane_mask(it)
                continue
            for L in layers_of(it):
                d = -min(w / 2, 0.05) if it.Type() == pcbnew.PCB_PAD_T else 0
                r = g.raster(item_poly(it, L, d))
                if not r.any(): r = g.raster(item_poly(it, L, 0))
                m[L] |= r
        return m, pm

    def nets_open():
        out = {}
        items = pads + list(soft_items.values()) + [t for t in hard_items if t.Type() != pcbnew.PCB_PAD_T]
        for net in sorted({p.GetNetCode() for p in pads if p.GetNetCode() > 0}):
            comps = components(board, net, items, zones)
            if len(comps) > 1: out[net] = comps
        return out

    netname = {p.GetNetCode(): p.GetNetname() for p in pads}
    opened = nets_open()
    print(f'  {sum(len(c) - 1 for c in opened.values())} open connections in {len(opened)} nets', flush=True)
    queue = sorted(opened, key=lambda n: sum(len(c) for c in opened[n]))
    tries, made, ripped, failed = {}, 0, 0, []
    while queue and budget > 0:
        net = queue.pop(0)
        items = pads + list(soft_items.values()) + [t for t in hard_items if t.Type() != pcbnew.PCB_PAD_T]
        comps = components(board, net, items, zones)
        if len(comps) < 2: continue
        tries[net] = tries.get(net, 0) + 1
        if tries[net] > 6: failed.append(netname[net] + ' (gave up)'); continue
        budget -= 1
        name = [it for it in comps[0]][0].GetNetname()
        w = WIDTH.get(name, 0.10)
        # the smallest group (no zone) is the source; everything else of the net is the goal
        comps.sort(key=lambda c: (any(it.Type() == pcbnew.PCB_ZONE_T for it in c), len(c)))
        src_m, _ = cells(comps[0], w)
        dst_m = {L: np.zeros((g.ny, g.nx), bool) for L in LAYERS}; dst_p = np.zeros((g.ny, g.nx), bool)
        for c in comps[1:]:
            m, pm = cells(c, w)
            for L in LAYERS: dst_m[L] |= m[L]
            dst_p |= pm
        infl = w / 2 + CLR + MARGIN
        vinfl = VIA_D / 2 + CLR + MARGIN
        own = [t for t in soft_items.values() if t.GetNetCode() == net]
        hc, sc, vh, vs = hcover(infl), scover(infl), hcover(vinfl), scover(vinfl)
        passable = {L: ~hc.blocked(L, net) & ~no_track(L, w / 2) for L in LAYERS}
        penalty = {L: np.where(sc.blocked(L, own), RIP, 0.0) + HIST * H[i] for i, L in enumerate(LAYERS)}
        via_ok = ~via_block
        for L in LAYERS: via_ok &= ~vh.blocked(L, net)
        for t in own:
            if t.Type() == pcbnew.PCB_VIA_T: via_ok &= ~via_hole(t.GetPosition())
        vsb = vholes > 0
        for L in LAYERS: vsb |= vs.blocked(L, own)
        via_pen = np.where(vsb, RIP, 0.0)
        plane_goal = dst_p & via_ok
        goal = [dst_m[L] for L in LAYERS]
        anyg = plane_goal.copy()
        for gm in goal: anyg |= gm
        ys, xs = np.nonzero(anyg)
        if not len(xs) or not any(src_m[L].any() for L in LAYERS):
            failed.append(name); continue
        best, prev, hq = {}, {}, []
        # heuristic: distance to the nearest goal cell, from a coarse distance map
        step = 8
        gx, gy = xs[::max(1, len(xs) // 4000)], ys[::max(1, len(ys) // 4000)]
        def hfun(x, y):
            return float(np.min(np.hypot(gx - x, gy - y)))
        hcache = {}
        def h(x, y):
            k = (x // step, y // step)
            if k not in hcache: hcache[k] = max(0.0, hfun(k[0] * step + step // 2, k[1] * step + step // 2) - step)
            return hcache[k]
        for l, L in enumerate(LAYERS):
            sy, sx = np.nonzero(src_m[L])
            for x, y in zip(sx.tolist(), sy.tolist()):
                best[(l, x, y)] = 0.0; heapq.heappush(hq, (h(x, y), 0.0, (l, x, y)))
        found, n, via_end = None, 0, False
        while hq and n < 1500000:
            f, gc, k = heapq.heappop(hq)
            if gc > best.get(k, 1e18): continue
            n += 1
            l, x, y = k
            if goal[l][y, x] and gc > 0: found = k; break
            if plane_goal[y, x] and gc > 0: found = k; via_end = True; break
            L = LAYERS[l]; pas = passable[L]; pen = penalty[L]
            for sx_, sy_, c in STEPS:
                X, Y = x + sx_, y + sy_
                if not (0 <= X < g.nx and 0 <= Y < g.ny): continue
                isg = goal[l][Y, X]
                if not isg and not pas[Y, X]: continue
                if sx_ and sy_ and not isg and not (pas[y, X] and pas[Y, x]): continue
                ng = gc + c + (0 if isg else pen[Y, X])
                nk = (l, X, Y)
                if ng < best.get(nk, 1e18):
                    best[nk] = ng; prev[nk] = k
                    heapq.heappush(hq, (ng + h(X, Y), ng, nk))
            if via_ok[y, x]:
                for l2 in range(nl):
                    if l2 == l: continue
                    nk = (l2, x, y)
                    if goal[l2][y, x] or passable[LAYERS[l2]][y, x]:
                        ng = gc + VIA_COST + via_pen[y, x] + penalty[LAYERS[l2]][y, x]
                        if ng < best.get(nk, 1e18):
                            best[nk] = ng; prev[nk] = k
                            heapq.heappush(hq, (ng + h(x, y), ng, nk))
        if not found:
            failed.append(f'{name} ({n})'); continue
        path = [found]
        while path[-1] in prev: path.append(prev[path[-1]])
        path.reverse()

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
        # rip up other nets' autorouted copper that the new copper touches
        rip = []
        for s in list(soft_items.values()):
            if s.GetNetCode() == net: continue
            for t in new:
                common = [L for L in layers_of(t) if L in layers_of(s)]
                hole = t.Type() == pcbnew.PCB_VIA_T and s.Type() == pcbnew.PCB_VIA_T and \
                    (t.GetPosition() - s.GetPosition()).EuclideanNorm() < MM(VIA_DRILL + HOLE_CLR)
                if hole or any(t.GetEffectiveShape(L).Collide(s.GetEffectiveShape(L), MM(CLR) - 1) for L in common):
                    rip.append(s); break
        npen = 0
        for c in path:
            if penalty[LAYERS[c[0]]][c[2], c[1]] >= RIP: H[c[0], c[2], c[1]] += 1; npen += 1
        if DEBUG and rip:
            print(f'    {name}: {len(path)} cells, {npen} penalised, cost {best[found]:.0f}, ripped '
                  f'{[(r.GetNetname(), b_.GetLayerName(r.GetLayer()) if r.Type() == pcbnew.PCB_TRACE_T else "via") for r in rip for b_ in [board]]}', flush=True)
        def drop(r):
            for cv in scovers.values(): cv.add(r, -1)
            if r.Type() == pcbnew.PCB_VIA_T: vholes[...] -= via_hole(r.GetPosition())
            del soft_items[r.m_Uuid.AsString()]
            remove(board, r)
        hit = set()
        for r in rip:
            drop(r); hit.add(r.GetNetCode())
            if r.GetNetCode() not in queue: queue.append(r.GetNetCode())
        # what is left of a ripped net that no longer touches a pad or zone goes too
        for hn in hit:
            items_ = pads + list(soft_items.values()) + [t for t in hard_items if t.Type() != pcbnew.PCB_PAD_T]
            for comp in components(board, hn, items_, zones):
                if all(it.Type() in (pcbnew.PCB_TRACE_T, pcbnew.PCB_VIA_T) and soft(it) for it in comp):
                    for it in comp: drop(it); ripped += 1
        ripped += len(rip)
        for t in new:
            soft_items[t.m_Uuid.AsString()] = t
            for cv in scovers.values(): cv.add(t, 1)
            if t.Type() == pcbnew.PCB_VIA_T:
                vholes += via_hole(t.GetPosition())
        made += 1
        if len(comps) > 2 and net not in queue: queue.insert(0, net)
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
    print(f'pass {ps}: removed {len(bad)} autorouted items that broke a rule; '
          f'design rules check reports {len(d["unconnected_items"])} open', flush=True)
    hist = [np.load(hist_file) if os.path.exists(hist_file) else None]
    made, ripped, failed, left = route_pass(board, hist)
    if hist[0] is not None: np.save(hist_file, hist[0])
    print(f'pass {ps}: routed {made}, ripped {ripped} items, unfinished nets {left}, failed {failed}', flush=True)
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
    if len(sys.argv) > 1 and sys.argv[1] == '--trim':
        sys.exit(1 if trim() else 0)
    passes = int(sys.argv[1]) if len(sys.argv) > 1 else 15
    hist_file = os.path.join(tempfile.mkdtemp(prefix='fin_'), 'hist.npy')
    me = [sys.executable, os.path.abspath(__file__)]
    for ps in range(1, passes + 1):
        if not drc(PCB)['unconnected_items']: break
        subprocess.run(me + ['--pass', str(ps), hist_file], check=True)
    for _ in range(20):
        if subprocess.run(me + ['--trim']).returncode == 0: break
    d = drc(PCB)
    errs = [v for v in d['violations'] if v['severity'] == 'error']
    print(f'final: {len(d["unconnected_items"])} open connections, {len(errs)} rule errors: '
          f'{sorted({v["type"] for v in errs})}')


if __name__ == '__main__':
    main()
