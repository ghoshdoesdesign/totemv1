"""Fit study: the new board, battery, camera with its cable, speaker and antenna plug inside the
lengthened, deepened shell. A check that the parts fit and a drawing for whoever models the shell;
not a shell ready to print.

    python3 build_fit.py     # needs cadquery, shapely, matplotlib; writes out/fit_plan.png,
                             # out/fit_section.png and out/totem_fit_v2.step

Model coordinates (mm): x = shell X (from the speaker end), y = shell Z (across), z = minus the depth
below the lid's inside face (z = 0 lid, z = -depth floor). Sizes marked PROPOSED are not chosen parts."""
import json, math, os
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from shapely.geometry import Polygon, box as sbox
import shell_fit as sf

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out'); os.makedirs(OUT, exist_ok=True)
f = sf.FIT; p = sf.plan()
o = json.load(open(os.path.join(HERE, 'board_outline.json')))     # the board as laid out, not recomputed
DEPTH = f['cavity_depth']
STACK = {                      # depths below the lid's inside face, mm
    'lid_gap': 0.3,
    'j1_height': 2.09,         # KiCad model of FH12-24S; FH12A taken as the same (not checked on Hirose's drawing)
    'ufl_mated': 2.5,          # PROPOSED: U.FL receptacle with its plug on
    'slot_above_board': 1.0,   # PROPOSED: height of the cable slot above the board face
    'board_front': 4.0,        # board's front face (J1, U1 side)
    'board_t': 0.8,
    'back_parts': 1.45,        # tallest back part: SOT-23-5 body, maximum
    'bat_gap': 0.2,
    'bend_r': 1.0,             # owner's choice 2026-12-19: radius of the camera cable's three bends
    'cable_free': 9.2, 'cable_tab_out': 0.5, 'cable_slack': 0.25,   # Seeed drawing: 21.2 - 8 - 4 = 9.2 mm of bare cable
}
s = STACK
board_back = s['board_front'] + s['board_t']
bat0 = board_back + s['back_parts'] + s['bat_gap']; bat1 = bat0 + f['battery'][2]
slot = s['board_front'] - s['slot_above_board']
# camera cable: leaves the camera's floor-side edge, three quarter bends (down-to-back, back-to-up, up-to-back)
r = s['bend_r']; G = f['cable_run']
c_ = s['cable_tab_out']; a_ = G - 3 * r - c_
b_ = s['cable_free'] + c_ - s['cable_slack'] - 3 * (math.pi / 2) * r - a_ - c_
cam_edge = slot + r + b_; cam_axis = cam_edge - f['cam_body'][0] / 2
BAT = dict(x0=5.9, x1=25.9, z0=9.4, z1=19.4)        # battery under the board's back, along the straight wall


def report():
    rows = [
        ('Lid inside face', 0.0),
        ('Top of J1 (camera connector)', s['board_front'] - s['j1_height']),
        ('Top of the antenna plug', s['board_front'] - s['ufl_mated']),
        ('Camera top edge', cam_axis - 4),
        ('Cable slot in J1', slot),
        ('Board', (s['board_front'], board_back)),
        ('Tallest back part ends', board_back + s['back_parts']),
        ('Camera hole axis', cam_axis),
        ('Battery', (bat0, bat1)),
        ('Camera bottom edge (cable leaves here)', cam_edge),
        ('Lowest point of the cable bend', cam_edge + r),
        ('Floor', DEPTH),
    ]
    print('depth below the lid inside face (mm):')
    for n, v in rows: print(f'  {n:42} ' + (f'{v[0]:.2f} to {v[1]:.2f}' if isinstance(v, tuple) else f'{v:.2f}'))
    ok = True
    def chk(name, cond, text):
        nonlocal ok; ok &= bool(cond); print(f'  {"ok  " if cond else "FAIL"} {name}: {text}')
    print('checks:')
    chk('cable length', a_ >= 0 and b_ > 0, f'three {r} mm bends + {a_:.2f} + {b_:.2f} + {c_:.2f} mm straight = '
        f'{3 * math.pi / 2 * r + a_ + b_ + c_:.2f} mm of the {s["cable_free"] + c_:.2f} mm available ({s["cable_slack"]} mm slack)')
    chk('camera under the lid', cam_axis - 4 >= 0.2, f'{cam_axis - 4:.2f} mm above the camera')
    chk('cable bend above the floor', cam_edge + r <= DEPTH - 0.1, f'{DEPTH - cam_edge - r:.2f} mm under the bend')
    chk('battery above the floor', bat1 <= DEPTH - 0.1, f'{DEPTH - bat1:.2f} mm under the battery')
    chk('J1 under the lid', s['board_front'] - s['j1_height'] >= s['lid_gap'], f'{s["board_front"] - s["j1_height"]:.2f} mm')
    chk('antenna plug under the lid', s['board_front'] - s['ufl_mated'] >= s['lid_gap'], f'{s["board_front"] - s["ufl_mated"]:.2f} mm')
    fits, txt = sf.frozen_board_fits(); chk('board fits this shell', fits, txt)
    cav = p['cav']
    bat = sbox(BAT['x0'], BAT['z0'], BAT['x1'], BAT['z1'])
    chk('battery inside the outline', cav.buffer(-0.3).contains(bat), f'x {BAT["x0"]}..{BAT["x1"]}, Z {BAT["z0"]}..{BAT["z1"]}')
    chk('battery clear of the cable and camera', BAT['x1'] <= p['x_open'] - 0.5, f'{p["x_open"] - BAT["x1"]:.2f} mm')
    chk('battery clear of the speaker', BAT['x0'] >= p['spk'].bounds[2] + 0.3, f'{BAT["x0"] - p["spk"].bounds[2]:.2f} mm')
    chk('camera inside the outline', cav.buffer(-0.15).contains(p['cam']) and cav.contains(p['barrel']), 'base and barrel')
    return ok


def board_poly():
    return Polygon([(x, sf.WIDTH - y) for x, y in o['main']])


def plan_png():
    fig, ax = plt.subplots(figsize=(13, 7.5))
    cav = p['cav']; out = cav.buffer(1.0)
    ax.fill(*out.exterior.xy, color='#cfdde2'); ax.fill(*cav.exterior.xy, color='white')
    ax.plot(*cav.exterior.xy, 'k-', lw=1)
    old = sf.cavity(0); ax.plot(*old.exterior.xy, color='#999', lw=0.8, ls='--', label='body_v2 inside outline (before)')
    bp = board_poly(); ax.fill(*bp.exterior.xy, color='#2e8b57', alpha=0.35); ax.plot(*bp.exterior.xy, color='#1d5c3a', lw=1.2)
    def rect(g, c, name, **kw):
        x0, y0, x1, y1 = g.bounds
        ax.add_patch(plt.Rectangle((x0, y0), x1 - x0, y1 - y0, fc=c, ec='k', lw=0.8, alpha=kw.get('alpha', 0.8)))
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, name, ha='center', va='center', fontsize=8, rotation=kw.get('rot', 0))
    rect(sbox(BAT['x0'], BAT['z0'], BAT['x1'], BAT['z1']), '#6f8fd8', 'battery 20 x 10 x 4\n(under the board)', alpha=0.35)
    rect(p['cam'], '#444', '', ); rect(p['barrel'], '#777', '')
    ax.text(p['cam'].centroid.x + 1.2, p['cam'].centroid.y, 'camera', color='w', ha='center', va='center', fontsize=8, rotation=90)
    rect(p['cable'], '#e39a2d', 'cable\nbend', alpha=0.6)
    rect(p['spk'], '#9a9aa5', 'speaker', rot=90)
    j1 = sbox(p['x_open'] - 5.7, f['cam_axis_z'] - 7.6, p['x_open'], f['cam_axis_z'] + 7.6); rect(j1, '#d9d2c0', 'J1')
    ax.plot([p['xw'] - 1, p['xw'] + 3], [f['cam_axis_z']] * 2, 'r-.', lw=0.8)
    ax.annotate(f'camera hole axis\nZ = {f["cam_axis_z"]}', (p['xw'] + 1.2, f['cam_axis_z']), (p['xw'] + 1.6, f['cam_axis_z'] + 3.2), fontsize=8,
                arrowprops=dict(arrowstyle='->', lw=0.6))
    mic = (21.0, sf.WIDTH - 3.0); ax.plot(*mic, 'o', ms=5, mfc='none', mec='r'); ax.annotate('microphone port\n(opens towards the lid)', mic, (mic[0] - 6, mic[1] + 1.7), fontsize=8, arrowprops=dict(arrowstyle='->', lw=0.6))
    x0, z0, x1, z1 = out.bounds
    ax.annotate('', (x0, z0 - 1.2), (x1, z0 - 1.2), arrowprops=dict(arrowstyle='<->')); ax.text((x0 + x1) / 2, z0 - 2.0, f'outside length {x1 - x0:.1f} (was 34.9)', ha='center', fontsize=9)
    ax.annotate('', (x0 - 1.2, z0), (x0 - 1.2, z1), arrowprops=dict(arrowstyle='<->')); ax.text(x0 - 2.0, (z0 + z1) / 2, f'outside width {z1 - z0:.1f} (unchanged)', va='center', rotation=90, fontsize=9)
    at = f['stretch_at']; ax.axvspan(at, at + f['stretch'], color='#ffd54f', alpha=0.25)
    ax.text(at + f['stretch'] / 2, z1 + 0.6, f'{f["stretch"]:.2f} mm straight piece added here\n(X = {at} on the body_v2 drawing)', ha='center', fontsize=8)
    ax.set_aspect('equal'); ax.set_xlim(x0 - 4, x1 + 7); ax.set_ylim(z0 - 3.5, z1 + 3)
    ax.set_xlabel('X, mm (speaker end to camera end)'); ax.set_ylabel('Z, mm'); ax.legend(loc='lower left', fontsize=8)
    ax.set_title('Totem shell v3 fit study: seen from the open face (same view as body_v2 sheet 02)')
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'fit_plan.png'), dpi=130); plt.close(fig)


def cable_path():
    """Centre line of the cable in (x, depth), from the camera edge to J1's opening."""
    pts = []
    x, d = p['cam_back'], cam_edge
    def arcpts(cx, cd, a0, a1):
        return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / 12)), cd + r * math.sin(math.radians(a0 + (a1 - a0) * i / 12))) for i in range(13)]
    pts += arcpts(x - r, d, 0, 90)                         # down, then towards the board
    x1 = x - r - a_; pts.append((x1, d + r))
    pts += arcpts(x1, d, 90, 180)                          # up
    pts.append((x1 - r, d - b_))
    pts += arcpts(x1 - 2 * r, d - b_, 0, -90)              # over into the connector
    pts.append((p['x_open'] - 3.3, slot))
    return pts


def section_png():
    fig, ax = plt.subplots(figsize=(13, 5.2))
    x0, x1 = 1.0, p['xw']
    ax.add_patch(plt.Rectangle((x0 - 1, -1.0), x1 - x0 + 2, DEPTH + 3.0, fc='#cfdde2', ec='none'))
    ax.add_patch(plt.Rectangle((x0, 0), x1 - x0, DEPTH, fc='white', ec='k', lw=1))
    ax.add_patch(plt.Rectangle((p['seat'], 0), p['xw'] - p['seat'], DEPTH, fc='#cfdde2', ec='k', lw=0.5))       # lens seat
    ax.add_patch(plt.Rectangle((p['seat'], cam_axis - 2.5), 3.0, 5.0, fc='white', ec='none'))                    # hole
    bx0, bx1 = o['main'][0][0], p['x_open'] + 0.25
    bx0 = min(x for x, _ in o['main'])
    ax.add_patch(plt.Rectangle((bx0, s['board_front']), bx1 - bx0, s['board_t'], fc='#2e8b57', ec='k', lw=0.6)); ax.text(bx0 + 3.5, s['board_front'] + 0.4, 'board', va='center', fontsize=8, color='w')
    ax.add_patch(plt.Rectangle((p['x_open'] - 5.7, s['board_front'] - s['j1_height']), 5.7, s['j1_height'], fc='#d9d2c0', ec='k', lw=0.6)); ax.text(p['x_open'] - 2.85, s['board_front'] - 1.0, 'J1', ha='center', va='center', fontsize=8)
    ax.add_patch(plt.Rectangle((12.7, s['board_front'] - 1.0), 7.0, 1.0, fc='#555', ec='k', lw=0.6)); ax.text(16.2, s['board_front'] - 0.5, 'U1', ha='center', va='center', color='w', fontsize=8)
    ax.add_patch(plt.Rectangle((8.3, s['board_front'] - s['ufl_mated']), 2.7, s['ufl_mated'], fc='#c9a227', ec='k', lw=0.6)); ax.text(9.65, s['board_front'] - 1.25, 'antenna\nplug', ha='center', va='center', fontsize=7)
    ax.add_patch(plt.Rectangle((bx0 + 0.3, board_back), bx1 - bx0 - 0.6, s['back_parts'], fc='#bbb', ec='k', lw=0.4, alpha=0.6)); ax.text(13, board_back + 0.72, 'back parts (up to 1.45)', va='center', fontsize=7)
    ax.add_patch(plt.Rectangle((BAT['x0'], bat0), BAT['x1'] - BAT['x0'], bat1 - bat0, fc='#6f8fd8', ec='k', lw=0.6)); ax.text(16, (bat0 + bat1) / 2, 'battery 20 x 10 x 4', ha='center', va='center', fontsize=9)
    ax.add_patch(plt.Rectangle((p['cam_back'], cam_axis - 4), f['cam_body'][2] - 2.7 + f['cam_clear'], 8, fc='#444', ec='k', lw=0.6))
    ax.add_patch(plt.Rectangle((p['seat'] - 2.7, cam_axis - 3.1), 2.7, 6.2, fc='#777', ec='k', lw=0.6)); ax.text(p['cam_back'] + 1.4, cam_axis, 'camera', color='w', rotation=90, ha='center', va='center', fontsize=8)
    cp = cable_path(); ax.plot([q[0] for q in cp], [q[1] for q in cp], color='#e3801d', lw=2.2); ax.text(p['x_open'] + 0.25, cam_edge - 1.2, 'cable', color='#b35f0e', fontsize=8)
    sx0, _, sx1, _ = p['spk'].bounds
    ax.add_patch(plt.Rectangle((sx0, DEPTH / 2 - 4), sx1 - sx0, 8, fc='#9a9aa5', ec='k', lw=0.6)); ax.text((sx0 + sx1) / 2, DEPTH / 2, 'speaker', rotation=90, ha='center', va='center', fontsize=8)
    ax.plot([p['seat'] - 4, p['xw'] + 3], [cam_axis] * 2, 'r-.', lw=0.8); ax.text(p['xw'] + 1.3, cam_axis - 0.3, f'hole axis {cam_axis:.1f}\nbelow the lid face', fontsize=8)
    ax.annotate('', (x0 - 2.2, 0), (x0 - 2.2, DEPTH), arrowprops=dict(arrowstyle='<->')); ax.text(x0 - 2.6, DEPTH / 2, f'inside depth {DEPTH} (was 5.0)', rotation=90, va='center', ha='right', fontsize=9)
    ax.text((x0 + x1) / 2, -0.45, 'lid', ha='center', fontsize=8); ax.text((x0 + x1) / 2, DEPTH + 1.1, 'floor (outer face)', ha='center', fontsize=8)
    ax.set_xlim(x0 - 6, x1 + 8); ax.set_ylim(DEPTH + 2.4, -1.4); ax.set_aspect('equal')
    ax.set_xlabel('X, mm'); ax.set_ylabel('depth below the lid inside face, mm')
    ax.set_title('Section along the length, through the camera axis (parts off the axis drawn through)')
    fig.tight_layout(); fig.savefig(os.path.join(OUT, 'fit_section.png'), dpi=130); plt.close(fig)


def step():
    import cadquery as cq
    def prism(poly, d0, d1):
        pts = list(poly.exterior.coords)[:-1]
        return cq.Workplane('XY').polyline(pts).close().extrude(d1 - d0).translate((0, 0, -d1))
    def bx(x0, x1, y0, y1, d0, d1):
        return cq.Workplane('XY').box(x1 - x0, y1 - y0, d1 - d0).translate(((x0 + x1) / 2, (y0 + y1) / 2, -(d0 + d1) / 2))
    cav = p['cav'].simplify(0.02)
    shell = prism(cav.buffer(1.0).simplify(0.02), 0, DEPTH + 1.5).cut(prism(cav, -0.01, DEPTH))
    seat = bx(p['seat'], p['xw'] + 0.2, f['cam_axis_z'] - 4.5, f['cam_axis_z'] + 4.5, 0, DEPTH)
    shell = shell.union(seat.intersect(prism(cav, 0, DEPTH)))
    hole = cq.Workplane('YZ').circle(2.5).extrude(4).translate((p['seat'] - 0.5, f['cam_axis_z'], -cam_axis))
    shell = shell.cut(hole)
    zc = f['cam_axis_z']
    parts = {
        'shell': (shell, (0.80, 0.86, 0.90)),
        'board': (prism(board_poly(), s['board_front'], board_back), (0.10, 0.45, 0.25)),
        'J1': (bx(p['x_open'] - 5.7, p['x_open'], zc - 7.6, zc + 7.6, s['board_front'] - s['j1_height'], s['board_front']), (0.85, 0.82, 0.75)),
        'battery': (bx(BAT['x0'], BAT['x1'], BAT['z0'], BAT['z1'], bat0, bat1), (0.25, 0.40, 0.85)),
        'camera': (bx(p['cam_back'], p['seat'] - 2.7, zc - 4, zc + 4, cam_axis - 4, cam_axis + 4).union(
            cq.Workplane('YZ').circle(3.1).extrude(2.7).translate((p['seat'] - 2.7, zc, -cam_axis))), (0.2, 0.2, 0.2)),
        'speaker': (cq.Workplane('YZ').circle(f['speaker'][0] / 2).extrude(f['speaker'][1]).translate((p['spk'].bounds[0], sf.A[1], -DEPTH / 2)), (0.6, 0.6, 0.65)),
    }
    cp = cable_path()
    from shapely.geometry import LineString
    strip = list(LineString(cp).buffer(0.06, cap_style=2).simplify(0.005).exterior.coords)[:-1]
    cable = cq.Workplane('XZ').polyline([(x, -d) for x, d in strip]).close().extrude(f['cable_neck_w']).translate((0, zc + f['cable_neck_w'] / 2, 0))
    parts['camera_cable'] = (cable, (0.9, 0.55, 0.1))
    asm = cq.Assembly(name='totem_fit_v2')
    for n, (sh, rgb) in parts.items(): asm.add(sh, name=n, color=cq.Color(*rgb))
    asm.save(os.path.join(OUT, 'totem_fit_v2.step'))
    names = [n for n in parts if n != 'shell']
    for n in names:
        v = parts[n][0].intersect(parts['shell'][0]).val().Volume()
        if v > 0.02: print(f'  COLLISION {n} / shell: {v:.2f} mm3')
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = parts[a][0].intersect(parts[b][0]).val().Volume()
            if v > 0.02 and {a, b} not in ({'J1', 'camera_cable'}, {'board', 'J1'}, {'camera', 'camera_cable'}):
                print(f'  COLLISION {a} / {b}: {v:.2f} mm3')
    print('  3-D model written: out/totem_fit_v2.step')


if __name__ == '__main__':
    ok = report(); plan_png(); section_png()
    try: step()
    except Exception as e:
        import traceback; traceback.print_exc()
    raise SystemExit(0 if ok else 1)
