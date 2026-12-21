"""Remove the thin ground strip and its via between U1's centre pad and the track beside it (front layer).

The board maker's check (2026-12-21) pointed at this spot: a strip of ground fill about 0.25 mm wide, joined to the
rest of the ground only through one via. The via is deleted and a no-fill area keeps the copper fill out of the gap.

    /usr/bin/python3 fix_dfm_strip.py        # edits totem_board_v1.kicad_pcb in place; safe to run twice
"""
import os
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, 'totem_board_v1.kicad_pcb')
MM = pcbnew.FromMM; mm = pcbnew.ToMM
VIA = (13.99, 6.90)                      # the via in the strip
AREA = (13.72, 5.20, 14.20, 8.40)        # x0, y0, x1, y1 of the gap: U1's left pin row to its centre pad
NAME = 'no-fill-beside-U1-centre-pad'

b = pcbnew.LoadBoard(PCB)
gone = 0
for t in list(b.GetTracks()):
    if t.Type() == pcbnew.PCB_VIA_T:
        p = t.GetPosition()
        if abs(mm(p.x) - VIA[0]) < 0.03 and abs(mm(p.y) - VIA[1]) < 0.03:
            if t.GetNetname() != 'GND': raise SystemExit(f'via at {VIA} is on {t.GetNetname()}, not GND: nothing changed')
            b.Remove(t); gone += 1
if not any(z.GetZoneName() == NAME for z in b.Zones()):
    z = pcbnew.ZONE(b); z.SetIsRuleArea(True); z.SetZoneName(NAME); z.SetLayer(pcbnew.F_Cu)
    z.SetDoNotAllowCopperPour(True); z.SetDoNotAllowTracks(False); z.SetDoNotAllowVias(False)
    z.SetDoNotAllowPads(False); z.SetDoNotAllowFootprints(False)
    x0, y0, x1, y1 = AREA; o = z.Outline(); o.NewOutline()
    for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)): o.Append(MM(x), MM(y))
    b.Add(z)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
pcbnew.SaveBoard(PCB, b)
print(f'vias removed: {gone}; vias left: {sum(1 for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T)}')
