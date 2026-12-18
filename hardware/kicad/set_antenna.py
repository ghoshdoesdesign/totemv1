#!/usr/bin/env python3
"""Set the antenna track width on the finished board without re-routing it.

The width comes from ROUTE['rf_width'] in route_pcb.py, which holds the 50 ohm width
JLCPCB's impedance calculator gives for the ordered stack-up (see ROUTE['stackup']).
Only the width of the RF_A / RF_B tracks changes; their centre lines stay where they are.
Run it, then check_pcb_netlist.py, check_layout_rules.py and make_factory.py.
"""
import json, os, re, sys
import pcbnew
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
src = open(os.path.join(HERE, 'route_pcb.py')).read()
W = float(re.search(r"'rf_width':\s*([0-9.]+)", src).group(1))
PCB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'totem_board_v1.kicad_pcb')
b = pcbnew.LoadBoard(PCB)
n = 0; old = set()
for t in b.GetTracks():
    if t.Type() == pcbnew.PCB_TRACE_T and t.GetNetname() in ('RF_A', 'RF_B'):
        old.add(round(pcbnew.ToMM(t.GetWidth()), 3)); t.SetWidth(pcbnew.FromMM(W)); n += 1
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
b.Save(PCB)
pro = PCB.replace('.kicad_pcb', '.kicad_pro')
d = json.load(open(pro))
for c in d['net_settings']['classes']:
    if c['name'] == 'RF': c['track_width'] = W
json.dump(d, open(pro, 'w'), indent=2)
print(f'{n} antenna track pieces: {sorted(old)} -> {W} mm')
