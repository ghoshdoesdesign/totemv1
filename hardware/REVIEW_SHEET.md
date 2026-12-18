# Totem board v1: layout review sheet (2026-12-18)

Board file: `kicad/totem_board_v1.kicad_pcb`. Checks: `kicad/check_pcb_netlist.py` (NETLIST MATCH),
KiCad design rules check (0 errors, 0 open), `kicad/check_layout_rules.py` (12 pass, 2 fail, 6 notes).
Status: **design rules clean. The two rules marked NOT MET were accepted by the owner on 2026-12-18 for the first sample board** (`accepted_departures.json`). Measure Wi-Fi range at bring-up.

## Outline
- Main board 30.0 x 11.0 mm, 0.8 mm thick. The shell is 14 mm wide with a 36 mm target length.
- Snap-off tail 16.0 x 11.0 mm (USB-C, BOOT, RESET, test pads), joined by a bridge; 46.9 x 11.1 mm overall before snapping.
- The board grew from 25 to 27 to 30 mm during layout (owner agreed 30 mm on 2026-12-18).

## Stack
| Layer | Use |
|---|---|
| 1 (top) | parts, signals, antenna track, ground pour |
| 2 | ground plane, no tracks, one unbroken piece (openings only round vias, 0.1 mm clearance) |
| 3 | signals; 3.3 V fill in the gaps |
| 4 (bottom) | parts, camera connector J1, signals, ground pour |

Layer 3 is a signal layer, not a 3.3 V plane: the board could not be routed on two signal layers.
The requirements fix only layer 2.

## Antenna geometry (U1 pin 1 -> R3 -> J2)
| Item | Value |
|---|---|
| Length | 1.26 + 0.64 (across R3) + 1.68 = **3.58 mm** (limit 5) |
| Width | 0.15 mm: JLCPCB's calculator, 50 ohm on stack-up JLC04081H-3313 (0.0994 mm prepreg to layer 2). Gives 0.151 mm with no side copper and 0.142 mm with ground 0.18 mm away on both sides; this track has ground on one side. Must be ordered with that stack-up |
| Beneath | nothing on layers 3 and 4 within 0.3 mm (keep-out); layer 2 ground is solid under it |
| Ground vias | 5 beside the path |
| Matching pads | C10 on a 0.8 mm stub at R3; C11 on a 1.61 mm stub at J2 |
| Ground both sides | **NOT MET.** One side has top-layer ground beside the track along nearly the whole path: 0.18 mm away for most of it, widening to 0.55 mm near J2. On the other side: U1.1 -> R3 runs beside U1 pin 2 (3.3 V, 0.4 mm pitch), so no ground fits; R3 -> J2 has ground 0.55 to 1.0 mm away in the middle and none near J2, where the C11 stub leaves. |

## Decoupling distances (pad centre to pin centre, limit 2 mm)
C4->U1.2 1.16; C3->U1.3 1.92; C5->U1.20 0.68; C7->U1.20 1.05; C6->U1.46 1.10; C8->U1.56 1.10;
C25->MK1.5 1.10; C2->U2.5 0.40; C1->U2.3 0.80; C15->U4.1 0.00; C20->U5.1 1.43; C13->U3.3 0.00;
C12->U3.4 0.00; C26->U6.7 0.50; C27->U6.8 1.10; C16->U4.5 0.00; C22->U5.5 0.00. (0.00 = directly
opposite on the other side, joined by a via.) All 17 within 2 mm.
At the camera connector (a connector, not a chip): C19->J1.11 1.60; C23->J1.10 1.40; C17->J1.4 0.00; C18->J1.4 0.80.

## Other rules
| Rule | Result |
|---|---|
| Espressif LGA-56 footprint, via grid in the centre pad | 6 of 9 vias (3 would hit J1's contacts on the back) |
| J1 along a long edge | yes |
| XCLK, PCLK away from the antenna | 4.2 mm and 4.8 mm |
| 8 camera data lines within 5 mm | **NOT MET: 7.6 mm.** Y2-Y8 are 2.7 mm each (one via between U1 and J1). Y9 is 10.3 mm (8.7 mm of track + 2 vias at 0.8). The requirements fix Y9 on GPIO48, U1 pin 36, on the far side of U1 from J1 pin 12: the straight-line distance alone is 7.2 mm, so the smallest possible spread is about 5.3 mm unless the other seven lines are lengthened, for which there is no room between the pin rows. |
| Microphone hole | Knowles footprint; 5.4 mm from the nearest speaker pad |
| Speaker tracks at least 0.3 mm, short | 0.30 mm; 4.5 and 7.2 mm |
| VSYS and ground at least 0.4 mm, battery pads to U2 and U6 | VSYS 0.40 mm throughout; BAT- has 2 vias in the pad straight to the plane |
| Touch pad 6-8 mm, no ground beneath | the board carries a 1.2 x 1.0 mm wire pad; the plate is on the shell |
| 1:1 print | `factory/totem_board_v1_print_1to1.pdf` (owner checks the camera cable on it) |

## Departures and things to know
1. Two rules not met (above): camera length match, ground on both sides of the antenna.
2. Board is 30 mm, not 25 mm.
3. Vias are 0.35 mm with 0.15 mm holes, and 99 of 272 sit on or touch pads. This needs JLCPCB's small-via
   option and its via-in-pad (filled and capped) process. Limits read from JLCPCB's capabilities page on
   2026-12-18; prices not checked.
4. U6 (amplifier) centre pad has 2 of 4 ground vias; the speaker pads on the back block the others.
5. VSYS reaches U6 through single 0.35 mm vias between layers. The track rule is met; the via current
   rating was not checked against the amplifier's peak current.
6. The battery divider's top resistor R6, the camera pull-ups R10-R12, the ferrite FB1, the mic straps
   R15/R16 and R8 were moved next to the parts they serve. No net changed.
7. The routing came from an autorouter plus scripts and has had no human designer's review. 12 dangling-via
   and 1 copper-sliver warnings remain.
8. Still proposed: MAX98357A pad size, J1 contact side, JLCPCB stock on the day (`jlc_parts.json`).
9. Not checked: each part's rotation in JLCPCB's placement preview (needs a signed-in upload); the C&K KMR231GLFS button and the LP5907QMFX-2.8Q1 regulator against their datasheets (the files would not download here).
