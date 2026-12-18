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

- **Cable bend.** The camera cable makes three quarter-bends of 0.75 mm inside radius in a 2.8 mm gap. Seeed's
  drawing gives no minimum bend radius. Check with the real cable before the shell is fixed.
- **J1 slot height** above the board is taken as 1.0 mm and J1's body from KiCad's model of FH12-24S; the
  ordered part is FH12A-24S-0.5SH(55) (top contact) and Hirose's drawing was not read.
- **Speaker, antenna plug height, battery position** are proposed, not chosen parts.
- The 3-D model is boxes and cylinders for a clash check; it found no clashes.
