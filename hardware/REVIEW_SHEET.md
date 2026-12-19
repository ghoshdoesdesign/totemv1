# Totem board v1: layout review sheet (2026-12-19, board reshaped to the shell)

Board file: `kicad/totem_board_v1.kicad_pcb`. Checks: `kicad/check_pcb_netlist.py` (NETLIST MATCH),
KiCad design rules check (0 errors, 0 open), `kicad/check_layout_rules.py` (12 pass, 3 fail, 5 notes).
Status: **design rules clean; ON HOLD. Three layout rules are NOT MET and the owner has not yet decided on them.**
The acceptances given on 2026-12-18 were for the 30 x 11 mm board and do not carry over (`accepted_departures.json` is empty).

## Outline
- Main board follows the inside of the owner's shell `body_v2`, lengthened and deepened (`mech/README.md`):
  22.5 x 18.2 mm overall, 327 mm2, 24 corners, 0.8 mm thick, 0.4 mm from the shell wall.
- Snap-off tail 16.0 x 11.0 mm (USB-C, BOOT, RESET, test pads) at the speaker end, joined by a 4 mm bridge;
  39.4 x 18.3 mm overall before snapping.
- Front (layer 1) faces the shell's open face: U1, camera connector J1, antenna connector, wire pads.
  Back faces the battery: every other part.
- A plain rectangle does not fit: the largest is 22.5 x 10.8 mm (242 mm2), too narrow for J1, which is
  about 16.4 mm long and must lie across the shell because the flat camera cable cannot twist.

## Stack
| Layer | Use |
|---|---|
| 1 (front) | U1, J1, antenna parts, wire pads, signals, antenna track, ground pour |
| 2 | ground plane, no tracks, one unbroken piece |
| 3 | signals; 3.3 V fill in the gaps |
| 4 (back) | all other parts, signals, ground pour |

## Camera connector
- J1 lies across the board at the camera end, opening towards the camera, centred on the camera axis.
- Ordered part: Hirose FH12A-24S-0.5SH(55), **top contact** (JLCPCB C506794). The earlier bottom-contact
  FH12-24S-0.5SH would have mirrored all 24 pins against the Seeed OV3660 cable (contacts on the side away
  from the lens, pin 1 on the right with the contacts facing you and the camera up).
- Footprint: KiCad's FH12-24S land pattern. **Checked on 2026-12-19 against Hirose's own drawing** (FH12 Series
  Catalog, page 10, "Recommended FPC/FFC dimensions and Land/Metal Mask dimensions"; the copy LCSC lists for C506794).
  Hirose gives one land drawing for both the bottom-contact and the top-contact 0.5 mm types:

  | | Hirose, 24 contacts | Board (KiCad footprint) | LCSC footprint for C506794 |
  |---|---|---|---|
  | Contact land | 0.30 +/-0.03 x 1.3 +/-0.1 mm, pitch 0.5 | 0.30 x 1.30 mm, pitch 0.5 | 0.30 x 1.30 mm, pitch 0.5 |
  | First to last contact (A) | 11.5 mm | 11.5 mm | 11.5 mm |
  | Mounting lands, outside to outside (B) | 17.1 mm | 17.1 mm | 17.6 mm |
  | Mounting lands, inside to inside (C) | 13.5 mm | 13.5 mm | 13.6 mm |
  | Mounting land length | 2.2 +/-0.1 mm | 2.2 mm | 1.5 mm |
  | Gap, contact land to mounting land | 1.5 +/-0.1 mm | 1.5 mm | 1.9 mm |

  The board matches Hirose's drawing on every dimension. Pin 1 is at the same end (Hirose's polarizing mark).
- The Seeed cable end matches Hirose's recommended cable: 0.30 mm thick (0.3 +/-0.05), 12.5 mm wide (12.5 +/-0.07),
  stiffened for 4.0 mm (3.5 minimum).
- Connector body from the same catalog (page 6): 2.0 mm high, 6.2 mm deep plus 0.8 mm of leads. The height of the
  cable slot above the board is not dimensioned; the fit study takes 1.0 mm.
- Nine camera lines (Y2-Y8, PCLK, XCLK) run straight from U1 to J1 on layer 1, 1.9 to 2.1 mm, no vias.

## Antenna geometry (U1 pin 1 -> R3 -> J2)
| Item | Value |
|---|---|
| Length | 2.00 + 0.64 (across R3) + 1.88 = **4.52 mm** (limit 5) |
| Width | 0.15 mm: JLCPCB's calculator, 50 ohm on stack-up JLC04081H-3313. Must be ordered with that stack-up |
| Beneath | nothing on layers 3 and 4 within 0.3 mm; no parts on the back under the track; layer 2 ground solid under it |
| Ground vias | 5 beside the path |
| Matching pads | C10 at R3; C11 on a 1.40 mm stub at J2 |
| Ground both sides | **NOT MET.** Top-layer ground found at 5 of 24 sample points 0.35 mm either side of the track. |

## Decoupling distances (pad centre to pin centre, limit 2 mm)
C4->U1.2 0.00; C3->U1.3 0.90; C5->U1.20 0.00; C7->U1.20 0.80; C6->U1.46 0.00; C8->U1.56 0.60;
C25->MK1.5 1.10; C2->U2.5 1.61; C1->U2.3 1.60; C15->U4.1 1.20; C20->U5.1 1.20; C13->U3.3 1.30;
C12->U3.4 1.30; C26->U6.7 1.20; C27->U6.8 1.81; C16->U4.5 1.20; C22->U5.5 1.20. (0.00 = directly
opposite on the other side, joined by a via.) All 17 within 2 mm.
At the camera connector (a connector, not a chip): C19->J1.11 0.20; C23->J1.10 1.06; C17->J1.4 1.49; C18->J1.4 1.60.

## Other rules
| Rule | Result |
|---|---|
| Espressif LGA-56 footprint, via grid in the centre pad | 6 of 9 vias |
| J1 along a long edge | **NOT MET as worded.** J1 lies along the camera-end edge (18.2 mm); the longer side is 22.5 mm. Forced by the shell: the camera looks out of the end, and the cable cannot twist. |
| XCLK, PCLK away from the antenna | 6.1 mm and 6.4 mm |
| 8 camera data lines within 5 mm | **NOT MET: 13.7 mm.** Y2-Y8 are 1.9 to 2.1 mm each. Y9 is 15.6 mm. The requirements fix Y9 on GPIO48, U1 pin 36, on the side of U1 away from J1 pin 12; the shortest possible path is about 9.4 mm, so the spread cannot go below about 7.5 mm. 13.7 mm of track is about 0.09 ns of delay. |
| Microphone hole | Knowles footprint; port through the board towards the lid; 12.4 mm from the nearest speaker pad |
| Speaker tracks at least 0.3 mm, short | 0.30 mm; 17.6 and 18.4 mm (the amplifier sits beside U1's sound pins, the speaker pads at the speaker end) |
| VSYS and ground at least 0.4 mm | VSYS 0.40 mm throughout; BAT- has 2 vias in the pad straight to the plane |
| Touch pad 6-8 mm, no ground beneath | the board carries a 1.2 x 1.0 mm wire pad; the plate is on the shell |
| 1:1 print | `factory/totem_board_v1_print_1to1.pdf` (owner checks the camera cable on it) |

## Departures and things to know
1. Three rules not met (above): camera length match, ground on both sides of the antenna, J1 on a long edge.
2. The speaker tracks are 17.6 and 18.4 mm, against 4.5 and 7.2 mm on the earlier board. The rule asks for short tracks without a number.
3. Vias are 0.35 mm with 0.15 mm holes, and 78 of 190 sit on or touch pads. This needs JLCPCB's small-via
   option and its via-in-pad (filled and capped) process. The price was quoted for the earlier outline only.
4. U6 (amplifier) centre pad has 1 of 4 ground vias; it is also joined to the back ground pour.
5. VSYS reaches U6 through single 0.35 mm vias between layers. The track rule is met; the via current
   rating was not checked against the amplifier's peak current.
6. C15's ground pad has a solid connection to the pour (`kicad/fix_thermals.py`); the pour had left it one spoke.
7. The routing came from an autorouter plus scripts and has had no human designer's review. 11 dangling-via warnings remain.
8. The shell sizes the outline depends on are proposals (`mech/README.md`): length 37.7 mm, inside depth 9.7 mm,
   camera hole position, and a camera cable bend of 0.76 mm radius. That radius is set by the cable's length; it is below
   the usual rule for a two-layer cable. A larger radius needs a deeper, longer shell, not a different board (`mech/README.md`).
9. Still proposed: MAX98357A pad size, JLCPCB stock on the day (`jlc_parts.json`).
10. Not checked: each part's rotation in JLCPCB's placement preview; the C&K KMR231GLFS button
    and the LP5907QMFX-2.8Q1 regulator against their datasheets (the files would not download here).
