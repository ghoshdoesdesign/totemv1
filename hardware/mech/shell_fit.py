"""Inside profile of the shell (body_v2, lengthened) and the keep-in for the board.

    python3 shell_fit.py            # prints the numbers, writes board_outline.json and fit_plan.png

Coordinates are the shell drawing's rim coordinates (sheet 02 of body_v2-dimensions.pdf): X along
the length from the speaker end, Z across the width, seen from the open face. The board's front
(layer 1: the chip and the camera connector) faces the open face, so board x = X and board
y = 21 - Z (KiCad's y runs downwards).
All values in FIT are proposals; change them here."""
import json, math, os
from shapely.geometry import Polygon, Point, box
from shapely import affinity

FIT = {
    'stretch': 3.473,        # straight length added at X = 24.4 (outside length 34.927 -> 38.4)
    'stretch_at': 24.4,
    'cavity_depth': 10.6,    # lid inside face to floor (stack in build_fit.py)
    'board_gap': 0.40,       # board edge to shell wall
    'cam_axis_z': 10.2,      # camera hole centre across the width (was 6.663)
    'cam_seat': 0.5,         # flat lens seat stands this far in from the straight end wall
    'cam_body': (8.0, 8.0, 5.3),   # Seeed OV3660 drawing: face 8 x 8, depth 5.3 (lens tip to back)
    'cam_clear': 0.2,
    'cable_run': 3.5,        # camera back to J1's opening: room for the cable's bends of 1.0 mm radius (owner's choice)
    'cable_tab_w': 12.5, 'cable_neck_w': 6.5,
    'speaker': (8.0, 2.5),   # diameter, thickness (proposed part)
    'speaker_gap': 0.4,
    'battery': (20.0, 10.0, 4.0),
}
# inner profile of body_v2 at the rim (sheet 02): arcs as (centre x, centre z, inner radius)
A = (7.1, 13.909, 6.1); B = (9.638, -1.707, 9.886); C = (24.399, 10.5, 9.5); D = (31.868, 3.058, 2.065)
TOP, BOT, RIGHT = 20.0, 0.993, 33.869
WIDTH = 21.0            # outside width; board y = WIDTH - Z


def arc(c, a0, a1, n=60):
    return [(c[0] + c[2] * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             c[1] + c[2] * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


def circ_x(c1, c2, pick):
    """Intersection of two circles; pick chooses by a key function."""
    (x1, y1, r1), (x2, y2, r2) = c1, c2
    d = math.hypot(x2 - x1, y2 - y1); a = (r1 * r1 - r2 * r2 + d * d) / (2 * d); h = math.sqrt(max(0, r1 * r1 - a * a))
    xm, ym = x1 + a * (x2 - x1) / d, y1 + a * (y2 - y1) / d
    pts = [(xm + h * (y2 - y1) / d, ym - h * (x2 - x1) / d), (xm - h * (y2 - y1) / d, ym + h * (x2 - x1) / d)]
    return max(pts, key=pick)


def ang(c, p): return math.degrees(math.atan2(p[1] - c[1], p[0] - c[0]))


def cavity(stretch=0.0):
    """Inner outline at the rim as a polygon, counter-clockwise from the top of the speaker-end arc."""
    pAB = circ_x(A, B, lambda p: -p[0])            # where the speaker-end arc meets the waist (left one)
    pBC = circ_x(B, C, lambda p: -p[1])            # where the waist meets the lower right arc (lower one)
    pts = arc(A, 90, 360 + ang(A, pAB) if ang(A, pAB) < 90 else ang(A, pAB))      # round the speaker end
    a0, a1 = ang(B, pAB), ang(B, pBC)
    pts += arc(B, a0, a1)                          # the waist (concave: the cavity is outside this circle)
    pts += arc(C, ang(C, pBC) % 360, 270)          # lower right arc down to the lower edge
    pts += [(D[0], BOT)] + arc(D, 270, 360) + [(RIGHT, C[1])]
    pts += arc((C[0] - 0.03, C[1], C[2]), 0, 90) + [(A[0], TOP)]
    s, at = stretch, FIT['stretch_at']
    return Polygon([(x + s if x >= at else x, z) for x, z in pts]).buffer(0)


def plan():
    f = FIT; cav = cavity(f['stretch'])
    xw = RIGHT + f['stretch']                                  # inside of the straight end wall
    seat = xw - f['cam_seat']
    cam_back = seat - f['cam_body'][2] - f['cam_clear']
    x_open = cam_back - f['cable_run']                         # J1's opening
    zc = f['cam_axis_z']
    cam = box(cam_back, zc - 4, seat - 2.7, zc + 4)            # the 8 x 8 base; the barrel reaches the seat
    barrel = box(seat - 2.7, zc - 3.1, seat, zc + 3.1)
    cable = box(x_open, zc - f['cable_tab_w'] / 2, cam_back, zc + f['cable_tab_w'] / 2)
    # speaker: flat against a seat at the speaker end, centred on the end arc
    half = f['speaker'][0] / 2 + 0.2
    sx0 = A[0] - math.sqrt(A[2] ** 2 - half ** 2)
    spk = box(sx0, A[1] - half, sx0 + f['speaker'][1], A[1] + half)
    x_min = sx0 + f['speaker'][1] + f['speaker_gap']
    keep = cav.buffer(-f['board_gap']).intersection(box(x_min, -5, x_open + 0.25, 30))
    return dict(cav=cav, xw=xw, seat=seat, cam_back=cam_back, x_open=x_open, cam=cam, barrel=barrel, cable=cable,
                spk=spk, x_min=x_min, keep=keep)


def frozen_board_fits():
    """Does the board as laid out (board_outline.json) still fit this shell, with J1 where the shell expects it?"""
    o = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'board_outline.json')))
    p = plan(); board = Polygon([(x, WIDTH - y) for x, y in o['main']])
    gap = min(Point(q).distance(p['cav'].exterior) for q in board.exterior.coords)
    dx = o['j1_open_x'] - p['x_open']
    ok = p['cav'].contains(board) and gap >= FIT['board_gap'] - 0.05 and abs(dx) < 0.01
    return ok, (f"board as laid out: {board.area:.1f} mm2, nearest wall {gap:.2f} mm (wanted {FIT['board_gap']}); "
                f"J1 opening {dx:+.3f} mm from where the shell expects it")


if __name__ == '__main__':
    p = plan(); f = FIT
    print(f"cavity at rim: {p['cav'].bounds}, area {p['cav'].area:.1f} mm2 (body_v2 says 475.76 before lengthening: {cavity(0).area:.1f})")
    print(f"end wall inside X={p['xw']:.2f}  lens seat X={p['seat']:.2f}  camera back X={p['cam_back']:.2f}  J1 opening X={p['x_open']:.2f}")
    print(f"camera base inside cavity: {p['cav'].contains(p['cam'])}; barrel: {p['cav'].contains(p['barrel'])}; speaker: {p['cav'].buffer(0.01).contains(p['spk'])}")
    print(f"board keep-in: x {p['keep'].bounds[0]:.2f}..{p['keep'].bounds[2]:.2f}, y {p['keep'].bounds[1]:.2f}..{p['keep'].bounds[3]:.2f}, area {p['keep'].area:.1f} mm2")


def outline():
    """The board outline (straight pieces) inside the keep-in, plus the snap-off tail at the speaker end."""
    p = plan()
    main = p['keep'].simplify(0.04)
    if not p['keep'].buffer(0.05).contains(main): raise SystemExit('outline left the keep-in')
    main = affinity.translate(affinity.scale(main, 1, -1, origin=(0, 0)), 0, WIDTH)      # y = 21 - Z
    x0, y0, x1, y1 = main.bounds
    # the tail hangs off the straight speaker-end edge, joined by a 4 mm bridge
    ys = [y for x, y in main.exterior.coords if abs(x - x0) < 1e-6]
    ya, yb = min(ys), max(ys); ym = (ya + yb) / 2
    slot, tail_len, tail_w = 0.8, 16.0, 11.0
    return {'main': [[round(x, 3), round(y, 3)] for x, y in list(main.exterior.coords)[:-1]],
            'tail': [x0 - slot - tail_len, ym - tail_w / 2, x0 - slot, ym + tail_w / 2],
            'bridge': [x0 - slot, ym - 2.0, x0, ym + 2.0],
            'j1_open_x': round(p['x_open'], 3), 'j1_axis_y': round(WIDTH - FIT['cam_axis_z'], 3),
            'area': round(main.area, 1), 'left_edge_y': [round(ya, 3), round(yb, 3)]}


if __name__ == '__main__':
    import sys
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'board_outline.json')
    if '--write-outline' in sys.argv:          # only for a new board: the routed board is built on this file
        o = outline(); json.dump(o, open(path, 'w'), indent=1)
        print(f"board outline WRITTEN: {len(o['main'])} corners, {o['area']} mm2; speaker-end edge y {o['left_edge_y']}; tail {o['tail']}")
    else:
        ok, txt = frozen_board_fits(); print(('ok   ' if ok else 'FAIL ') + txt)
        sys.exit(0 if ok else 1)
