"""Dump the routed board's geometry to JSON for the 3-D preview. Run with KiCad's Python:

    /usr/bin/python3 dump_board.py ../kicad/totem_board_v1.kicad_pcb out.json
"""
import json, sys
import pcbnew

mm = pcbnew.ToMM
R = lambda v: round(mm(v), 3)


def chain(c):
    return [[R(c.CPoint(i).x), R(c.CPoint(i).y)] for i in range(c.PointCount())]


def polyset(ps):
    """[[outline, hole, hole, ...], ...]"""
    out = []
    for i in range(ps.OutlineCount()):
        out.append([chain(ps.Outline(i))] + [chain(ps.Hole(i, j)) for j in range(ps.HoleCount(i))])
    return out


b = pcbnew.LoadBoard(sys.argv[1])
d = {'thickness': mm(b.GetDesignSettings().GetBoardThickness())}

ps = pcbnew.SHAPE_POLY_SET()
if not b.GetBoardPolygonOutlines(ps): raise SystemExit('no closed board outline')
d['outline'] = polyset(ps)

LAYERS = {pcbnew.F_Cu: 'F', pcbnew.In1_Cu: 'In1', pcbnew.In2_Cu: 'In2', pcbnew.B_Cu: 'B'}
d['tracks'] = {n: [] for n in LAYERS.values()}; d['vias'] = []
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition(); d['vias'].append([R(p.x), R(p.y), R(t.GetWidth(pcbnew.F_Cu)), R(t.GetDrillValue())])
    elif t.Type() == pcbnew.PCB_TRACE_T:
        s, e = t.GetStart(), t.GetEnd(); d['tracks'][LAYERS[t.GetLayer()]].append([R(s.x), R(s.y), R(e.x), R(e.y), R(t.GetWidth())])
    else:
        raise SystemExit(f'track type not handled: {t.GetClass()}')

d['zones'] = {n: [] for n in LAYERS.values()}
for z in b.Zones():
    if z.GetIsRuleArea(): continue
    for L, n in LAYERS.items():
        if z.IsOnLayer(L):
            fp = z.GetFilledPolysList(L)
            d['zones'][n] += [dict(net=z.GetNetname(), poly=p) for p in polyset(fp)]

d['parts'] = []
for f in b.GetFootprints():
    back = f.IsFlipped(); cu = pcbnew.B_Cu if back else pcbnew.F_Cu
    fab = pcbnew.B_Fab if back else pcbnew.F_Fab
    xs, ys = [], []
    for g in f.GraphicalItems():
        if g.GetLayer() == fab and g.Type() == pcbnew.PCB_SHAPE_T:
            r = g.GetBoundingBox(); xs += [r.GetLeft(), r.GetRight()]; ys += [r.GetTop(), r.GetBottom()]
    pads = []
    for p in f.Pads():
        for L, n in ((pcbnew.F_Cu, 'F'), (pcbnew.B_Cu, 'B')):
            if not p.IsOnLayer(L): continue
            poly = pcbnew.SHAPE_POLY_SET()
            p.TransformShapeToPolygon(poly, L, 0, pcbnew.FromMM(0.01), pcbnew.ERROR_INSIDE)
            pads.append(dict(n=p.GetNumber(), net=p.GetNetname(), layer=n, poly=polyset(poly)[0][0],
                             drill=R(p.GetDrillSize().x) if p.GetDrillSize().x else 0,
                             c=[R(p.GetPosition().x), R(p.GetPosition().y)]))
    d['parts'].append(dict(ref=f.GetReference(), value=f.GetValue(), fp=str(f.GetFPID().GetLibItemName()),
                           side='B' if back else 'F', x=R(f.GetPosition().x), y=R(f.GetPosition().y),
                           rot=f.GetOrientationDegrees(), dnp=bool(f.IsDNP()),
                           smd=bool(f.GetAttributes() & pcbnew.FP_SMD), no_bom=bool(f.GetAttributes() & pcbnew.FP_EXCLUDE_FROM_BOM),
                           fab=[R(min(xs)), R(min(ys)), R(max(xs)), R(max(ys))] if xs else None, pads=pads))
json.dump(d, open(sys.argv[2], 'w'))
print(f"{len(d['parts'])} parts, {sum(len(p['pads']) for p in d['parts'])} pad shapes, "
      f"{ {k: len(v) for k, v in d['tracks'].items()} } tracks, {len(d['vias'])} vias, "
      f"zone polys { {k: len(v) for k, v in d['zones'].items()} }, outline {len(d['outline'])} piece(s) {len(d['outline'][0][0])} pts")
