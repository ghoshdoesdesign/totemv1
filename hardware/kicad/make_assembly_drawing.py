"""Assembly drawing: where each part sits, front and back, enlarged, with pin 1 / polarity marked.

    /usr/bin/python3 make_assembly_drawing.py     # writes ../factory/totem_board_v1_assembly_drawing.pdf

Page 1 the front (layer 1), page 2 the back as seen from the back. Drawn from the board file, so it
always matches the placement file. Parts in grey are not fitted (pads only)."""
import os, sys
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.join(HERE, 'totem_board_v1.kicad_pcb')
OUT = os.path.join(HERE, '..', 'factory', 'totem_board_v1_assembly_drawing.pdf')
mm = pcbnew.ToMM
POLAR = ('U', 'D', 'J', 'MK')          # parts whose pin 1 matters


def main():
    b = pcbnew.LoadBoard(PCB)
    edges = [d for d in b.GetDrawings() if d.GetLayer() == pcbnew.Edge_Cuts]
    fitted = set()
    cpl = os.path.join(HERE, '..', 'factory', 'totem_board_v1_cpl_jlc.csv')
    if os.path.exists(cpl):
        fitted = {l.split(',')[0].strip('"') for l in open(cpl).read().splitlines()[1:]}
    bb = b.GetBoardEdgesBoundingBox()
    x0, x1, y0, y1 = mm(bb.GetLeft()), mm(bb.GetRight()), mm(bb.GetTop()), mm(bb.GetBottom())
    with PdfPages(OUT) as pdf:
        for side, name in ((False, 'FRONT (layer 1): faces the lid'), (True, 'BACK (layer 4): faces the battery, seen from the back')):
            fig, ax = plt.subplots(figsize=(16.5, 11.7))        # A3 landscape
            sx = -1 if side else 1                              # mirror the back so it reads as seen from the back
            for d in edges:
                if d.GetShape() == pcbnew.SHAPE_T_SEGMENT:
                    ax.plot([sx * mm(d.GetStart().x), sx * mm(d.GetEnd().x)], [mm(d.GetStart().y), mm(d.GetEnd().y)], 'k-', lw=1.2)
                elif d.GetShape() == pcbnew.SHAPE_T_POLY:
                    pts = d.GetPolyShape().Outline(0)
                    xy = [(sx * mm(pts.CPoint(i).x), mm(pts.CPoint(i).y)) for i in range(pts.PointCount())]; xy.append(xy[0])
                    ax.plot([q[0] for q in xy], [q[1] for q in xy], 'k-', lw=1.2)
            n = 0
            for f in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
                if f.IsFlipped() != side: continue
                ref = f.GetReference(); on = not fitted or ref in fitted
                col = '#1f4e8c' if on else '#aaaaaa'
                pads = [p for p in f.Pads() if p.GetNumber() != '']
                for p in f.Pads():
                    r = p.GetBoundingBox()
                    first = p.GetNumber() == '1' and ref.rstrip('0123456789+-') in POLAR
                    ax.add_patch(plt.Rectangle((sx * mm(r.GetLeft()) - (mm(r.GetWidth()) if side else 0), mm(r.GetTop())), mm(r.GetWidth()), mm(r.GetHeight()),
                                               fc='#d62728' if first else '#f0c060' if on else '#e6e6e6', ec='none', alpha=0.9))
                cy = f.GetCourtyard(pcbnew.B_CrtYd if side else pcbnew.F_CrtYd).BBox()
                if cy.GetWidth() <= 0: cy = f.GetBoundingBox(False, False)
                w, h = mm(cy.GetWidth()), mm(cy.GetHeight())
                cx, cyy = sx * mm(cy.GetCenter().x), mm(cy.GetCenter().y)
                ax.add_patch(plt.Rectangle((cx - w / 2, cyy - h / 2), w, h, fc='none', ec=col, lw=0.8))
                small = min(w, h) < 1.2
                ax.text(cx, cyy, ref, ha='center', va='center', fontsize=5.5 if small else 8, color=col,
                        rotation=90 if h > w * 1.3 and small else 0, fontweight='bold')
                n += on
            ax.set_aspect('equal')
            xs = sorted((sx * x0, sx * x1)); ax.set_xlim(xs[0] - 1.5, xs[1] + 1.5); ax.set_ylim(y1 + 1.5, y0 - 1.5)
            ax.set_xlabel('mm' + (' (mirrored)' if side else '')); ax.set_ylabel('mm')
            ax.grid(alpha=0.25, lw=0.4)
            ax.set_title(f'Totem board v1: assembly drawing, {name}\n{n} fitted parts on this side. Red pad = pin 1 of chips, '
                         f'connectors, LEDs and the microphone. Grey = not fitted. Not to scale on paper (about 9:1).', fontsize=11)
            fig.tight_layout(); pdf.savefig(fig); plt.close(fig)
    print('wrote', os.path.normpath(OUT))


if __name__ == '__main__':
    main()
