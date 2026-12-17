"""Check that every pad on totem_board_v1.kicad_pcb carries the net the netlist file gives it.

    /usr/bin/python3 check_pcb_netlist.py      # prints "NETLIST MATCH" or the differences
"""
import csv, os, sys
import pcbnew
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_pcb import pads_for, HW, HERE

want = {}   # (ref, pad) -> net
with open(os.path.join(HW, 'totem_board_v1_netlist.csv')) as f:
    for net, conns in list(csv.reader(f))[1:]:
        for c in conns.split():
            ref, pin = c.rsplit('.', 1)
            for pad in pads_for(ref, pin):
                want[(ref, pad)] = net

board = pcbnew.LoadBoard(os.path.join(HERE, 'totem_board_v1.kicad_pcb'))
have = {}
for fp in board.GetFootprints():
    for p in fp.Pads():
        if p.GetNumber() == '': continue                      # paste/holes
        n = p.GetNetname()
        if n: have[(fp.GetReference(), p.GetNumber())] = n

err = []
for k, n in want.items():
    if have.get(k) != n: err.append(f'{k[0]}.{k[1]}: board {have.get(k)!r}, netlist {n!r}')
for k, n in have.items():
    if k not in want: err.append(f'{k[0]}.{k[1]}: on board as {n!r}, not in netlist')
print('NETLIST MATCH' if not err else 'DIFFERENCES:\n  ' + '\n  '.join(err))
print(f'{len(want)} netlist pad connections, {len({n for n in want.values()})} nets')
sys.exit(1 if err else 0)
