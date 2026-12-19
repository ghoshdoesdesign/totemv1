"""Give a solid ground connection to any pad whose thermal relief the pour could only half make.

    /usr/bin/python3 fix_thermals.py       # run after finish_routes.py; rewrites totem_board_v1.kicad_pcb

KiCad reports such a pad as 'starved_thermal' (fewer spokes than the zone asks for). The pad is already
connected; a solid connection removes the weak single spoke. Each pad changed is printed."""
import json, os, subprocess, sys, tempfile
import pcbnew

def drc(warn=False):
    rpt = os.path.join(tempfile.mkdtemp(), 'drc.json')
    subprocess.run(['kicad-cli', 'pcb', 'drc', '--format', 'json'] + ([] if warn else ['--severity-error']) + ['-o', rpt, PCB],
                   capture_output=True)
    return json.load(open(rpt)).get('violations', [])


HERE = os.path.dirname(os.path.abspath(__file__))
PCB = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, 'totem_board_v1.kicad_pcb')

for _ in range(5):
    bad = [v for v in drc() if v['type'] == 'starved_thermal']
    if not bad: break
    b = pcbnew.LoadBoard(PCB)
    for v in bad:
        for it in v['items']:
            d = it['description']
            if not d.startswith('Pad'): continue
            num, ref = d.split()[1], d.split(' of ')[1].split()[0]
            for p in b.FindFootprintByReference(ref).Pads():
                if p.GetNumber() == num:
                    p.SetLocalZoneConnection(pcbnew.ZONE_CONNECTION_FULL); print(f'solid ground connection: {ref}.{num}')
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(PCB)
else:
    sys.exit('starved thermals remain')
