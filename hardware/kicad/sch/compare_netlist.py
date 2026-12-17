"""Work-plan step 2 pass check: the schematic's netlist must equal totem_board_v1_netlist.csv.

    kicad-cli sch export netlist --format kicadsexpr -o /tmp/sch.net ../totem_board_v1.kicad_sch
    python3 compare_netlist.py /tmp/sch.net      # prints "NETLIST MATCH" or the differences
"""
import csv, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from sexpr import parse, find, first

HW = os.path.dirname(os.path.dirname(HERE))
USBC = {'GND': ['A1', 'A12', 'B1', 'B12'], 'VBUS': ['A4', 'A9', 'B4', 'B9'], 'CC1': ['A5'], 'CC2': ['B5'],
        'DP1': ['A6'], 'DN1': ['A7'], 'DP2': ['B6'], 'DN2': ['B7'], 'SBU1': ['A8'], 'SBU2': ['B8'], 'SHIELD': ['S1']}
def pins_for(ref, pin):   # same mapping as build_pcb.pads_for, without needing pcbnew
    if ref == 'J3': return USBC[pin]
    if ref == 'J2' and pin == '3': return ['2']
    if ref.startswith('D'): return [{'1': '2', '2': '1'}[pin]]
    return [pin]

want = {}
with open(os.path.join(HW, 'totem_board_v1_netlist.csv')) as f:
    for net, conns in list(csv.reader(f))[1:]:
        for c in conns.split():
            ref, pin = c.rsplit('.', 1)
            for p in pins_for(ref, pin): want[(ref, p)] = net

net = parse(open(sys.argv[1]).read())[0]
have = {}
for n in find(first(net, 'nets'), 'net'):
    name = first(n, 'name')[1].lstrip('/')
    for node in find(n, 'node'):
        ref, pin = first(node, 'ref')[1], first(node, 'pin')[1]
        if ref.startswith('#'): continue                      # power flags
        if name.startswith('unconnected-'): continue           # no-connect pins
        have[(ref, pin)] = name

err = [f'{r}.{p}: schematic {have.get((r, p))!r}, netlist {n!r}' for (r, p), n in want.items() if have.get((r, p)) != n]
err += [f'{r}.{p}: in schematic as {n!r}, not in netlist' for (r, p), n in have.items() if (r, p) not in want]
print('NETLIST MATCH' if not err else 'DIFFERENCES:\n  ' + '\n  '.join(sorted(err)))
print(f'{len(want)} pin connections, {len(set(want.values()))} nets')
sys.exit(1 if err else 0)
