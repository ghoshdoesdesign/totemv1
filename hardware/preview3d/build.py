"""Build the data for the interactive 3-D preview (index.html + data.js).

    python3 build.py        # needs kicad-cli and KiCad's Python (/usr/bin/python3), numpy, shapely

Everything is taken from the routed board file and from the fit study in ../mech; nothing is typed in
by hand except the four part bodies KiCad has no 3-D model for (BODIES, with the source of each size).

Scene coordinates (mm): x = board x, z = board y (KiCad's y, downwards in the 2-D drawings),
y = up out of the board's front face. The board's back face is y = 0, its front face y = 0.8.
"""
import csv, json, math, os, struct, subprocess, sys, tempfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, '..', 'kicad', 'totem_board_v1.kicad_pcb')
KIPY = os.environ.get('KICAD_PYTHON', '/usr/bin/python3')

# Bodies for the parts whose 3-D model is not in KiCad's library: (size along the part's own x, y; height; colour; source)
BODIES = {
    'U1': (7.0, 7.0, 0.96, '#2b2d31', "Espressif ESP32-S3-PICO-1 datasheet, drawing 6-1 LGA56: D = E = 7.000, A = 0.960 nominal"),
    'U6': (3.0, 3.0, 0.75, '#222326', "MAX98357A datasheet: 16-pin TQFN 3 mm x 3 mm x 0.75 mm"),
    'MK1': (2.65, 3.5, 0.98, '#b9bcc2', "KiCad's model of the same Knowles 3.5 x 2.65 mm package (SPH0645LM4H): 2.65 x 3.5 x 0.98; Knowles' own drawing not fetched"),
    'J3': (7.35, 8.94, 3.26, '#c4c7cc', "HCTL HC-TYPE-C-16P-01A drawing: 8.94 wide, 7.35 long; 4.16 overall less the 0.90 pegs = 3.26 high"),
}
CLASS_COLOUR = [('C', '#b3936a'), ('R', '#2c2d30'), ('D', '#efe6c2'), ('FB', '#45474b'), ('U', '#1d1e21'), ('SW', '#b4b8be'), ('J2', '#cfae5f')]
NAMES = {   # plain names for the labels in the picture
    'U1': 'Processor', 'J1': 'Camera connector', 'J2': 'Antenna connector', 'MK1': 'Microphone', 'U6': 'Speaker amplifier',
    'U3': 'Battery charger', 'U2': '3.3 V regulator', 'U4': 'Camera 2.8 V', 'U5': 'Camera 1.5 V', 'J3': 'USB-C socket',
    'SW1': 'BOOT button', 'SW2': 'RESET button', 'BAT+': 'Battery +', 'BAT-': 'Battery −', 'SPK+': 'Speaker +', 'SPK-': 'Speaker −',
    'CHG+': 'Charge +', 'CHG-': 'Charge −', 'TOUCH': 'Touch pad', 'SW3': 'Button pads',
}


def srgb(lin):
    c = [max(0.0, min(1.0, v)) for v in lin[:3]]
    c = [12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055 for v in c]
    return '#' + ''.join(f'{round(v * 255):02x}' for v in c)


def quat_m(q):
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def glb_parts(path):
    """{ref: [(colour, vertices Nx3 in mm, triangles Mx3)]} from KiCad's GLB export, in world coordinates."""
    d = open(path, 'rb').read()
    n = struct.unpack('<I', d[12:16])[0]; j = json.loads(d[20:20 + n]); binc = d[20 + n + 8:]
    CT = {5120: 'i1', 5121: 'u1', 5122: '<i2', 5123: '<u2', 5125: '<u4', 5126: '<f4'}; NC = {'SCALAR': 1, 'VEC3': 3}

    def acc(i):
        a = j['accessors'][i]; bv = j['bufferViews'][a['bufferView']]
        if a.get('sparse'): raise SystemExit('GLB layout not handled')
        off = bv.get('byteOffset', 0) + a.get('byteOffset', 0); k = NC[a['type']]
        dt = np.dtype(CT[a['componentType']]); stride = bv.get('byteStride') or dt.itemsize * k
        raw = np.frombuffer(binc, dtype='u1', count=(a['count'] - 1) * stride + dt.itemsize * k, offset=off)
        rows = np.lib.stride_tricks.as_strided(raw, shape=(a['count'], dt.itemsize * k), strides=(stride, 1))
        return np.ascontiguousarray(rows).view(dt).reshape(-1, k)

    def local(nd):
        m = np.eye(4)
        if 'matrix' in nd: return np.array(nd['matrix'], float).reshape(4, 4).T
        if 'scale' in nd: m[:3, :3] = np.diag(nd['scale'])
        if 'rotation' in nd: m[:3, :3] = quat_m(nd['rotation']) @ m[:3, :3]
        if 'translation' in nd: m[:3, 3] = nd['translation']
        return m

    def walk(i, m, out):
        nd = j['nodes'][i]; m = m @ local(nd)
        if 'mesh' in nd:
            for pr in j['meshes'][nd['mesh']]['primitives']:
                if pr.get('mode', 4) != 4: raise SystemExit('GLB primitive is not triangles')
                v = acc(pr['attributes']['POSITION']).astype(float)
                v = (v @ m[:3, :3].T + m[:3, 3]) * 1000.0
                t = acc(pr['indices']).reshape(-1, 3).astype(int)
                if np.linalg.det(m[:3, :3]) < 0: t = t[:, ::-1]
                mat = j['materials'][pr['material']] if 'material' in pr else {}
                col = srgb(mat['pbrMetallicRoughness']['baseColorFactor']) if 'pbrMetallicRoughness' in mat else None
                out.append((col, v, t))
        for c in nd.get('children', []): walk(c, m, out)

    root = j['nodes'][j['scenes'][j.get('scene', 0)]['nodes'][0]]; parts = {}
    for c in root.get('children', []):
        name = j['nodes'][c].get('name', '')
        if name.startswith('=>'): continue             # the board body and its copper: drawn from the board file instead
        out = []; walk(c, local(root), out); parts[name] = out
    return parts


def pack(groups, dy, q=0.002):
    """Merge equal vertices, shift by dy, store as integers of q mm."""
    res = []
    by = {}
    for col, v, t in groups: by.setdefault(col, []).append((v, t))
    for col, lst in by.items():
        idx = {}; vs = []; tris = []
        for v, t in lst:
            vi = np.round((v + [0, dy, 0]) / q).astype(int)
            m = [idx.setdefault(tuple(p), len(idx)) for p in map(tuple, vi)]
            for a, b, c in t:
                a, b, c = m[a], m[b], m[c]
                if a != b and b != c and a != c: tris.append((a, b, c))
        vs = [int(x) for p in idx for x in p]
        res.append({'c': col, 'v': vs, 'i': [x for t in tris for x in t]})
    return res


def main():
    tmp = tempfile.mkdtemp()
    bj = os.path.join(tmp, 'board.json'); glb = os.path.join(tmp, 'board.glb')
    subprocess.run([KIPY, os.path.join(HERE, 'dump_board.py'), PCB, bj], check=True)
    subprocess.run(['kicad-cli', 'pcb', 'export', 'glb', '--subst-models', '--force', '-o', glb, PCB], check=True, stdout=subprocess.DEVNULL)
    b = json.load(open(bj)); meshes = glb_parts(glb); T = b['thickness']
    jobs = {r['Ref']: r for r in csv.DictReader(open(os.path.join(HERE, '..', 'totem_board_v1_parts.csv')))}
    if len(b['outline']) != 1 or len(b['outline'][0]) != 1: raise SystemExit('board outline is not one piece without cut-outs')

    parts = []; problems = []
    for p in sorted(b['parts'], key=lambda p: p['ref']):
        ref = p['ref']; back = p['side'] == 'B'; j = jobs.get(ref, {})
        e = dict(ref=ref, side=p['side'], x=p['x'], y=p['y'], rot=p['rot'], value=p['value'], fp=p['fp'],
                 pkg=j.get('Package', ''), job=j.get('Job', ''), name=NAMES.get(ref, ''),
                 pads=[dict(l=q['layer'], p=q['poly'], d=q['drill'], c=q['c']) for q in p['pads']], npads=len({q['n'] for q in p['pads'] if q['n']}))
        if ref in meshes and meshes[ref]:
            allv = np.vstack([v for _, v, _ in meshes[ref]])
            lo, hi = allv.min(0), allv.max(0)
            seat = hi[1] if back else lo[1]                       # the face that sits on the board
            dy = (0.0 if back else T) - seat
            # KiCad's export carries no colour for most STEP models: colour those by the kind of part
            kind = next((c for k, c in CLASS_COLOUR if ref.startswith(k)), '#8a8d92')
            e['mesh'] = pack([(c or kind, v, t) for c, v, t in meshes[ref]], dy)
            e['box'] = [round(float(v), 3) for v in (lo[0], lo[2], hi[0], hi[2])]; e['h'] = round(float(hi[1] - lo[1]), 3)
            e['src'] = "shape from KiCad's 3-D model library"
            # the model must sit where the footprint is, on the footprint's side
            if p['fab']:
                f = p['fab']; cx, cz = (lo[0] + hi[0]) / 2, (lo[2] + hi[2]) / 2
                if not (f[0] - 0.3 <= cx <= f[2] + 0.3 and f[1] - 0.3 <= cz <= f[3] + 0.3): problems.append(f'{ref}: model centre {cx:.2f},{cz:.2f} outside its outline {f}')
            if back != (hi[1] < T / 2 + 0.2): problems.append(f'{ref}: model on the wrong side (y {lo[1]:.2f}..{hi[1]:.2f})')
        elif ref in BODIES:
            w, l, h, col, src = BODIES[ref]
            if round(p['rot']) % 180 == 90: w, l = l, w
            if round(p['rot']) % 90: problems.append(f'{ref}: rotation {p["rot"]} not a multiple of 90')
            e['box'] = [round(p['x'] - w / 2, 3), round(p['y'] - l / 2, 3), round(p['x'] + w / 2, 3), round(p['y'] + l / 2, 3)]
            if ref == 'J3':                                      # the socket's body is not centred on its origin: take the outline drawn on the board
                f = p['fab']; e['box'] = [f[0] + 0.05, f[1] + 0.05, f[2] - 0.05, f[3] - 0.05]
            e['h'] = h; e['col'] = col; e['src'] = src
            f = p['fab']; bx = e['box']
            if max(abs(bx[i] - f[i]) for i in range(4)) > 0.16: problems.append(f'{ref}: body {bx} differs from the outline on the board {f}')
        else:
            if p['fab'] or p['smd'] and not ref.startswith(('TP_', 'BAT', 'SPK', 'CHG', 'TOUCH', 'SW3')): problems.append(f'{ref}: no 3-D shape')
            xs = [pt[0] for q in p['pads'] for pt in q['poly']]; ys = [pt[1] for q in p['pads'] for pt in q['poly']]
            e['box'] = [min(xs), min(ys), max(xs), max(ys)]; e['h'] = 0; e['src'] = 'bare copper pad, no part'
            if not e['job']: e['job'] = p['value']
        parts.append(e)
    if problems: raise SystemExit('PROBLEMS:\n  ' + '\n  '.join(problems))

    # the rest of the device, from the fit study (all proposals; see ../mech/README.md)
    sys.path.insert(0, os.path.join(HERE, '..', 'mech'))
    import build_fit as bf
    sf = bf.sf; f = sf.FIT; p = bf.p; s = bf.STACK
    Y = lambda depth: round(T + s['board_front'] - depth, 3)       # depth below the lid's inside face -> scene y
    Z = lambda shell_z: round(sf.WIDTH - shell_z, 3)                # shell Z -> board y
    zc = f['cam_axis_z']; cav = p['cav'].simplify(0.02)
    wall = cav.buffer(1.0).simplify(0.02)
    ring = lambda poly: [[round(x, 3), Z(z)] for x, z in list(poly.exterior.coords)[:-1]]
    BAT = bf.BAT; OUTL = bf.o
    mech = dict(
        lid_y=Y(0), floor_y=Y(bf.DEPTH), shell_in=ring(cav), shell_out=ring(wall), floor_t=1.5,
        hole=dict(x0=round(p['xw'] - 0.3, 3), x1=round(p['xw'] + 1.3, 3), z=Z(zc), y=Y(bf.cam_axis), r=2.5),
        camera=dict(x0=round(p['cam_back'], 3), x1=round(p['seat'] - 2.7, 3), z0=Z(zc + 4), z1=Z(zc - 4), y0=Y(bf.cam_axis + 4), y1=Y(bf.cam_axis - 4),
                    barrel=dict(x0=round(p['seat'] - 2.7, 3), x1=round(p['seat'], 3), z=Z(zc), y=Y(bf.cam_axis), r=3.1)),
        cable=dict(path=[[round(x, 3), Y(dp)] for x, dp in bf.cable_path()], z0=Z(zc + f['cable_neck_w'] / 2), z1=Z(zc - f['cable_neck_w'] / 2), t=0.12),
        battery=dict(x0=BAT['x0'], x1=BAT['x1'], z0=Z(BAT['z1']), z1=Z(BAT['z0']), y0=Y(bf.bat1), y1=Y(bf.bat0)),
        tail_cut=dict(x=OUTL['bridge'][2], z0=OUTL['bridge'][1], z1=OUTL['bridge'][3]),      # where the tail snaps off
        speaker=dict(x0=round(p['spk'].bounds[0], 3), x1=round(p['spk'].bounds[0] + f['speaker'][1], 3), z=Z(sf.A[1]), y=Y(bf.DEPTH / 2), r=f['speaker'][0] / 2),
    )
    data = dict(t=T, outline=b['outline'][0][0], tracks=b['tracks'], vias=b['vias'],
                zones={k: [z['poly'][0] for z in v] for k, v in b['zones'].items()}, parts=parts, mech=mech)
    out = os.path.join(HERE, 'data.js')
    with open(out, 'w') as fh:
        fh.write('// Generated by build.py from ../kicad/totem_board_v1.kicad_pcb and ../mech. Do not edit.\nwindow.TOTEM = ')
        json.dump(data, fh, separators=(',', ':')); fh.write(';\n')
    nm = sum(1 for e in parts if 'mesh' in e); nb = sum(1 for e in parts if 'col' in e); npad = sum(1 for e in parts if e['h'] == 0)
    print(f'{len(parts)} footprints: {nm} with KiCad 3-D shapes, {nb} as sized blocks, {npad} bare pads; '
          f'{sum(len(e["pads"]) for e in parts)} pad shapes; data.js {os.path.getsize(out) / 1024:.0f} KB')
    print('mech:', json.dumps({k: v for k, v in mech.items() if k not in ('shell_in', 'shell_out', 'cable')}))


if __name__ == '__main__':
    main()
