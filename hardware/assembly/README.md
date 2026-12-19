# Totem v1: assembly concept

**Superseded on 2026-12-19.** This study shows the earlier 25 mm board in a 14 mm wide shell. The board is now shaped to the owner's shell `body_v2`; see `../mech/README.md` for the current fit study.

The board with everything inside the shell: battery, camera and its cable, speaker, antenna and touch pad.
It is a layout study to check that the parts fit, not a shell ready to print (that is work-plan step 10).

```bash
cd hardware/assembly
python3 build_assembly.py      # needs cadquery; reads ../kicad/out/totem_board_v1.step
python3 render_assembly.py     # PNG views into out/
```

Open `renders/totem_assembly_v1.step` in any CAD viewer (FreeCAD, Fusion, Onshape, or an online STEP viewer)
to turn it around. `renders/*.png` are fixed views.

## Result

| | |
|---|---|
| Outside size | **about 34.5 long × 13.8 wide × 11.6 thick (mm)** |
| Brief's targets | 14 mm wide: met. 36 mm long: met. Thickness: no target yet ("report the real stack") |
| Collisions | None. The cable plug sits inside J1 and the cable joins the camera, as intended |

### Stack, front face up (z, mm)
| Layer | z |
|---|---|
| Top of the U.FL antenna plug (tallest part on the front) | +3.3 |
| Board | 0 to 0.8 |
| Lowest back part (camera connector J1) | −2.1 |
| Battery, Zbotic 401020, 20 × 10 × 4 mm | −2.3 to −6.3 |
| Shell walls | 0.8 mm each, plus 0.2 mm gaps |

What sets the thickness: parts on both sides of the board (+2.1 mm under it) and the antenna plug (+2.5 mm over it).
A thinner device would come from a lower antenna connector or an antenna soldered straight to the board.

### Where things are
- **Camera** at the front end, lens looking forward through a 6.4 mm window.
- **Camera cable**: its plug sits in J1 on the board's back. The cable leaves over the long edge, folds down the side
  wall and runs forward to the camera. **The fold path is approximate.** Check it with the real cable on the 1:1 print.
- **Battery** under the back-side parts. It stops 1.3 mm short of the end so the microphone's sound port has a
  path to a 0.8 mm hole in the shell's bottom face.
- **Speaker** at the back end, facing the ear, behind a grille of nine 0.7 mm holes.
- **Antenna** on the inside of the opposite side wall. Its position needs tuning on the real device.
- **Touch pad**: copper foil on the outer top face, wired to the board's TOUCH pad.

## Placeholders: replace when the parts are chosen
- Speaker: 8 mm round, 2.5 mm thick, 8 Ω.
- Antenna: 15 × 5 mm flexible 2.4 GHz antenna with a U.FL plug.
- U.FL mated height: 2.5 mm. Confirm on Hirose's drawing.
- Camera body: from Seeed's OV3660 drawing (8 × 8 mm, 5.3 mm deep, lens 6.2 mm across). Check against the
  Electropeak module when it arrives.
