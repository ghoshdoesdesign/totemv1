# Shell fit study (board v2 shape)

The board is shaped to the inside of the owner's shell `body_v2`, made longer and deeper.
Every size here is a **proposal** held in `shell_fit.py` (`FIT`) and `build_fit.py` (`STACK`); nothing is a
chosen part or a finished shell. The shell itself is the owner's drawing; this folder says what it must
give room for.

```bash
python3 shell_fit.py     # inside profile, board keep-in, writes board_outline.json (read by kicad/build_pcb.py)
python3 build_fit.py     # fit checks; writes out/fit_plan.png, out/fit_section.png, out/totem_fit_v2.step
```

Coordinates are those of sheet 02 of the body_v2 drawing: X along the length from the speaker end,
Z across the width, seen from the open face.

## Changes to body_v2

| What | body_v2 | Needed | Why |
|---|---|---|---|
| Outside length | 34.93 mm | 37.70 mm | A 2.77 mm straight piece inserted at X = 24.4: room for the camera (5.3 mm deep) and its cable bend behind it |
| Outside width | 21.0 mm | 21.0 mm | Unchanged |
| Inside depth | 5.0 mm | 9.7 mm | The camera is 8 mm tall; board, parts and battery stack to 9.55 mm |
| Camera hole centre, across the width | Z = 6.66 | Z = 10.2 | The 8 mm camera body must clear the curved corner |
| Camera hole centre, in depth | 2.40 mm below the rim | 4.2 mm below the lid's inside face | Set by the cable length |
| Camera hole diameter | 3.5 mm | about 5.0 mm (estimate) | The lens barrel is 6.2 mm; the clear opening of the lens is not on Seeed's drawing |
| Camera end wall, inside | curved | flat seat 9 mm wide at X = 36.14, 0.5 mm in from the end wall | The lens barrel sits square against it |
| Speaker end | curved | flat seat for an 8 mm x 2.5 mm speaker (proposed part) | Speaker faces out of the end opposite the camera |
| Open face | open, no lid | a lid, with a sound hole over the microphone port at X = 21.0, Z = 18.0 | The microphone port opens towards the lid |

Inside the shell the floor-to-wall corner radius (about 3.8 mm in body_v2) must be 0.5 mm or less along the
straight wall and at the camera end, or the battery and the camera do not reach the floor zone they are drawn in.

## Depth stack (mm below the lid's inside face)

| Item | From | To |
|---|---|---|
| Camera (8 mm tall) | 0.22 | 8.22 |
| Antenna plug on its socket (proposed 2.5 mm) | 0.60 | 3.10 |
| Camera connector J1 | 1.01 | 3.10 |
| Board (0.8 mm), front face up | 3.10 | 3.90 |
| Back-side parts (tallest 1.45 mm) | 3.90 | 5.35 |
| Battery 20 x 10 x 4 mm | 5.55 | 9.55 |
| Camera cable bend, lowest point | | 8.97 |
| Floor | 9.70 | |

## Not proven

- **Cable bend.** See "Camera cable bend" below: 0.76 mm radius at this depth, below the usual rule for a two-layer cable.
- **J1 slot height** above the board is taken as 1.0 mm and J1's body from KiCad's model of FH12-24S; the
  ordered part is FH12A-24S-0.5SH(55) (top contact). Its pads were cross-checked against LCSC's footprint for that part (`../REVIEW_SHEET.md`); Hirose's own drawing was not read, so the slot height is still an assumption.
- **Speaker, antenna plug height, battery position** are proposed, not chosen parts.
- The 3-D model is boxes and cylinders for a clash check; it found no clashes.

## Camera cable bend

The cable leaves the camera's floor-side edge, turns back up and enters J1: three quarter-bends. The bend
radius is not a free choice. The bare cable is 9.2 mm long (Seeed drawing: 21.2 overall, less the 8 mm camera
and the 4 mm stiffened end), and it has to cover the 6.1 mm height from the camera's lower edge up to J1's slot.
What is left over sets the radius:

    radius = (9.45 - 0.5 - height from camera edge to J1 slot) / 3.71        (0.25 mm slack, 0.5 mm of stiffened end outside J1)

Seeed's drawing gives no bend limit and no cable thickness (only 0.30 mm for cable plus stiffener at the end).
Rules of thumb for a bend made once at assembly, from flex-circuit guides: 6 times the cable thickness for a
one-layer cable, 10 to 12 times for a two-layer cable. For a cable about 0.1 mm thick that is 0.6 mm or 1.0 to 1.2 mm.

| Bend radius | Inside depth | Outside length | Camera to J1 gap | Against the rule of thumb |
|---|---|---|---|---|
| 0.76 mm (as drawn) | 9.7 mm | 37.7 mm | 2.8 mm | meets the one-layer figure, below the two-layer figure |
| 1.0 mm | 10.6 mm | 38.4 mm | 3.5 mm | meets the lower two-layer figure |
| 1.2 mm | 11.4 mm | 39.0 mm | 4.1 mm | meets the upper two-layer figure |

A larger radius needs J1's slot deeper in the shell (the board and battery move towards the floor together) and a
longer gap behind the camera. **The board itself is the same in all three rows**: this is a shell decision and does
not hold up the board. The owner has not chosen a row; the fit study is drawn for the first.
