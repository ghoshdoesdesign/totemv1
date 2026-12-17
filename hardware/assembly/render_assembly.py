"""Render PNG views of the assembly from the STL files that build_assembly.py writes.

Uses VTK only to read the STL files and matplotlib to draw (no GPU or display needed).
"""
import os
import numpy as np
import vtk
from vtk.util.numpy_support import vtk_to_numpy
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'out')
COL = {'board': (0.10, 0.45, 0.25), 'battery': (0.20, 0.35, 0.85), 'camera': (0.15, 0.15, 0.15),
       'camera_cable': (0.95, 0.62, 0.10), 'speaker': (0.55, 0.55, 0.65), 'antenna': (0.95, 0.80, 0.20),
       'touch_pad': (0.85, 0.50, 0.30), 'shell': (0.80, 0.82, 0.86)}
LABEL = {'board': 'Board 25 x 11 mm', 'battery': 'Battery 401020 (80 mAh)', 'camera': 'Camera OV3660',
         'camera_cable': 'Camera cable', 'speaker': 'Speaker (placeholder)', 'antenna': 'Antenna (placeholder)',
         'touch_pad': 'Touch pad', 'shell': 'Shell'}
LIGHT = np.array([0.4, -0.5, 0.8]); LIGHT /= np.linalg.norm(LIGHT)


def load(name):
    r = vtk.vtkSTLReader(); r.SetFileName(os.path.join(OUT, f'{name}.stl')); r.Update()
    pd = r.GetOutput()
    pts = vtk_to_numpy(pd.GetPoints().GetData())
    cells = vtk_to_numpy(pd.GetPolys().GetData()).reshape(-1, 4)[:, 1:]
    return pts[cells]


MESH = {}


def render(fname, parts, shell_alpha, elev, azim, title):
    fig = plt.figure(figsize=(12, 8), dpi=150)
    ax = fig.add_subplot(111, projection='3d')
    allpts = []
    for n in parts:
        if n not in MESH: MESH[n] = load(n)
        tri = MESH[n]
        nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        ln = np.linalg.norm(nrm, axis=1); ok = ln > 1e-12
        tri, nrm = tri[ok], nrm[ok] / ln[ok, None]
        shade = 0.35 + 0.65 * np.abs(nrm @ LIGHT)
        base = np.array(COL[n])
        fc = np.clip(base[None, :] * shade[:, None], 0, 1)
        alpha = shell_alpha if n == 'shell' else 1.0
        pc = Poly3DCollection(tri, facecolors=np.c_[fc, np.full(len(fc), alpha)], edgecolors='none', linewidths=0)
        ax.add_collection3d(pc)
        allpts.append(tri.reshape(-1, 3))
        ax.plot([], [], [], color=base, lw=8, label=LABEL[n])
    p = np.vstack(allpts); lo, hi = p.min(0), p.max(0); c = (lo + hi) / 2; r = (hi - lo).max() / 2
    ax.set_xlim(c[0] - r, c[0] + r); ax.set_ylim(c[1] - r, c[1] + r); ax.set_zlim(c[2] - r, c[2] + r)
    ax.set_box_aspect((1, 1, 1)); ax.view_init(elev=elev, azim=azim); ax.set_axis_off()
    ax.legend(loc='upper left', fontsize=10, frameon=False)
    ax.set_title(title, fontsize=14)
    fig.savefig(os.path.join(OUT, fname), bbox_inches='tight', facecolor='white'); plt.close(fig)
    print('wrote', fname)


if __name__ == '__main__':
    inside = ['board', 'battery', 'camera', 'camera_cable', 'speaker', 'antenna']
    render('assembly_closed.png', ['shell', 'touch_pad'], 1.0, 25, -60,
           'Totem v1: closed shell, about 34.5 x 13.8 x 11.6 mm')
    render('assembly_inside.png', inside, 1.0, 25, -60, 'Inside: parts without the shell (front side up)')
    render('assembly_inside_from_below.png', inside, 1.0, -30, -60, 'Inside, seen from below: battery under the board')
    render('assembly_cable_side.png', inside, 1.0, 10, 80, 'Cable side: camera cable folds down the side wall')
    render('assembly_side_section.png', inside + ['shell'], 0.12, 0, -90, 'Side view through the shell: the stack')
