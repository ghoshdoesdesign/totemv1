"""Totem v1 assembly concept: the board with the battery, camera, speaker and antenna inside a 14 mm shell.

    python3 build_assembly.py      # needs cadquery; reads ../kicad/out/totem_board_v1.step
                                    # writes out/totem_assembly_v1.step and out/*.stl

Coordinates (mm) follow the board's 3D export: x along the length from the antenna end,
y across the width (board from y = -11 to 0, y = 0 is the long edge the camera cable leaves over),
z up through the board (front face up, board from z = 0 to 0.8).

Sizes marked PLACEHOLDER are not chosen parts: replace them when the parts are picked.
"""
import os
import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
BOARD_STEP = os.path.join(HERE, '..', 'kicad', 'out', 'totem_board_v1.step')
OUT = os.path.join(HERE, 'out')
os.makedirs(OUT, exist_ok=True)

L, W, T = 25.0, 11.0, 0.8           # main board (tail snapped off)
FRONT_TOP = 2.34                     # tallest front part in the board model (U.FL receptacle)
UFL_MATED = 2.5                      # PLACEHOLDER: U.FL receptacle + plug height; confirm on Hirose's drawing
BACK_LOW = -2.09                     # lowest back part (camera connector J1)
GAP = 0.2                            # air gap between stacked parts
WALL = 0.8                           # shell wall

# ---------- parts ----------
def box(x0, x1, y0, y1, z0, z1):
    return cq.Workplane('XY').box(x1 - x0, y1 - y0, z1 - z0).translate(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))

board_all = cq.importers.importStep(BOARD_STEP)
# keep the main board: cut away the snap-off tail
board = board_all.intersect(box(-1, L, -W - 1, 1, -5, 5))

# battery: Zbotic 401020, 20 x 10 x 4 mm, under the back-side parts. It stops at x = 21.5 so the
# microphone's sound port (x 22.75) has a clear path to a hole in the shell's bottom face.
BAT = dict(x0=1.5, x1=21.5, y0=-10.5, y1=-0.5)
bat_z1 = BACK_LOW - GAP
bat_z0 = bat_z1 - 4.0
battery = box(BAT['x0'], BAT['x1'], BAT['y0'], BAT['y1'], bat_z0, bat_z1)

# stack heights
z_top = max(FRONT_TOP, UFL_MATED + T) + GAP
z_bot = bat_z0 - GAP
zc = (z_top + z_bot) / 2

# camera: OV3660 module (Seeed drawing): 8 x 8 mm board, 5.3 mm from back to lens tip, lens 6.2 mm across.
# It stands at the front end with the lens looking forward (-x).
cam_back = -0.4
cam_body = box(cam_back - 2.6, cam_back, -W / 2 - 4, -W / 2 + 4, zc - 4, zc + 4)
lens = (cq.Workplane('YZ').circle(3.1).extrude(2.7)
        .translate((cam_back - 2.6 - 2.7, -W / 2, zc)))
camera = cam_body.union(lens)
lens_tip = cam_back - 5.3

# camera cable (stock 24-pin, 0.5 mm pitch). Its 12.5 mm plug end sits in J1 on the back face; the cable
# leaves over the y = 0 edge, folds down the side wall and runs forward to the camera.
# The fold path is approximate: check it with the paper-and-cable test.
J1X = 9.35
FLEX_T = 0.15
side_y = 0.45                        # cable fold, just outside the board's y = 0 edge
plug = box(J1X - 6.25, J1X + 6.25, -3.0, side_y, -1.4, -1.4 + 0.3)   # sits inside J1 by design
flex_down = box(J1X - 3.25, J1X + 3.25, side_y, side_y + FLEX_T, zc - 3.25, -1.1)
flex_run = box(cam_back, J1X + 3.25, side_y, side_y + FLEX_T, zc - 3.25, zc + 0.25)
flex_to_cam = box(cam_back - 0.4, cam_back, -W / 2 + 4 - 0.1, side_y + FLEX_T, zc - 3.25, zc + 0.25)
cable = plug.union(flex_down).union(flex_run).union(flex_to_cam)

# speaker: PLACEHOLDER 8 mm round, 2.5 mm thick, 8 ohm; at the back end, facing the ear (+x).
spk_x0 = L + 0.4
speaker = (cq.Workplane('YZ').circle(4.0).extrude(2.5).translate((spk_x0, -W / 2, zc)))

# antenna: PLACEHOLDER flexible 2.4 GHz FPC antenna, 15 x 5 x 0.15 mm, on the inside of the side wall
# opposite the camera cable, kept off the board's ground plane as far as the shell allows. Position to be tuned.
ant_y = -W - 0.25
antenna = box(L - 15.0, L, ant_y - FLEX_T, ant_y, zc - 2.5, zc + 2.5)

# ---------- shell ----------
in_y0, in_y1 = ant_y - FLEX_T - 0.05, side_y + FLEX_T + 0.1
in_x0, in_x1 = cam_back - 2.6 - 0.2, spk_x0 + 2.5 + 0.1
outer = box(lens_tip, in_x1 + WALL, in_y0 - WALL, in_y1 + WALL, z_bot - WALL, z_top + WALL)
outer = outer.edges('|X').fillet(2.0)
inner = box(in_x0, in_x1, in_y0, in_y1, z_bot, z_top)
shell = outer.cut(inner)
# lens window, speaker grille, microphone port (bottom face, under the mic's sound hole)
shell = shell.cut(cq.Workplane('YZ').circle(3.2).extrude(10).translate((lens_tip - 5, -W / 2, zc)))
for dy in (-1.5, 0, 1.5):
    for dz in (-1.5, 0, 1.5):
        shell = shell.cut(cq.Workplane('YZ').circle(0.35).extrude(5).translate((in_x1 - 1, -W / 2 + dy, zc + dz)))
shell = shell.cut(cq.Workplane('XY').circle(0.4).extrude(5).translate((22.75, -9.27, z_bot - WALL - 1)))
# touch pad: PLACEHOLDER copper foil on the outer face, wired to the TOUCH pad
touch = box(8.0, 18.0, -W / 2 - 3.0, -W / 2 + 3.0, z_top + WALL, z_top + WALL + 0.1)

parts = {
    'board': (board, (0.10, 0.40, 0.20)),
    'battery': (battery, (0.20, 0.30, 0.80)),
    'camera': (camera, (0.15, 0.15, 0.15)),
    'camera_cable': (cable, (0.85, 0.55, 0.10)),
    'speaker': (speaker, (0.55, 0.55, 0.60)),
    'antenna': (antenna, (0.90, 0.75, 0.20)),
    'touch_pad': (touch, (0.80, 0.50, 0.30)),
    'shell': (shell, (0.85, 0.85, 0.85)),
}

if __name__ == '__main__':
    asm = cq.Assembly(name='totem_v1')
    for name, (shape, rgb) in parts.items():
        asm.add(shape, name=name, color=cq.Color(*rgb))
        cq.exporters.export(shape, os.path.join(OUT, f'{name}.stl'), tolerance=0.02, angularTolerance=0.2)
    asm.save(os.path.join(OUT, 'totem_assembly_v1.step'))
    bb = shell.val().BoundingBox()
    print(f'device outside: {bb.xlen:.1f} long x {bb.ylen:.1f} wide x {bb.zlen:.1f} thick (mm)')
    print(f'stack: front parts top z={z_top - GAP:.2f}, board 0-{T}, back parts to z={BACK_LOW}, battery z={bat_z0:.2f}..{bat_z1:.2f}')
    # check: nothing collides with anything else
    names = [n for n in parts if n != 'shell']
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            v = parts[a][0].intersect(parts[b][0]).val().Volume() if True else 0
            expected = {('board', 'camera_cable'), ('camera', 'camera_cable')}  # plug in J1; cable joins camera
            if v > 0.01: print(f'{"contact (expected)" if (a, b) in expected else "COLLISION"} {a} / {b}: {v:.2f} mm3')
    for n in names:
        if n == 'touch_pad': continue
        v = parts[n][0].intersect(shell).val().Volume()
        if v > 0.01 and n not in ('camera',): print(f'COLLISION {n} / shell: {v:.2f} mm3')
