# Board changes from the schematic baseline

Every change is made in `design.py`, re-run until it prints `ERRORS: none`, and listed here.

## 1. R4: 27k → 13.7k 1% (faster charging for an 80 mAh cell) — 2026-12-17

**Why.** The owner chose an 80 mAh protected LiPo cell with faster charging.
The baseline R4 = 27k set about 37 mA, sized for a ~40 mAh cell.

**Source:** Microchip MCP73831/2 datasheet DS20001984H.
- Charge current: `IREG (mA) = 1000 V / RPROG (kΩ)` (section 5.1.2, page 15).
- RPROG range for charging: 2 to 67 kΩ (DC characteristics, page 4).
- Accuracy: 90 / 100 / 110 mA at RPROG = 10 kΩ, i.e. ±10% (page 3).
- "Preferred fast charge current … is at the 1C rate, with an absolute maximum current at the 2C rate" (section 6.1.1.1, page 17).

**Cell limit.** Candidate 401020 80 mAh listings state a maximum charging current of 1C (80 mA).
This must be confirmed on the datasheet of the cell actually bought.

**Result.** 1000 / 13.7 = 73 mA nominal; with the ±10% accuracy, 66 to 80 mA.
The worst case stays at the cell's 1C limit. The baseline gave 37 mA (33 to 41 mA).

**Effect.** Charge time roughly halves. No other part or net changes.
If the chosen cell allows only 0.5C charging, put R4 back to 27k.

## 2. Resistors and 0.1 µF / 1 µF capacitors: 0402 → 0201 (decoupling distance) — 2026-12-17

**Why.** Layout rule (requirements, Layout rules): each capacitor named against a chip pin
sits within 2 mm of that pin. On the 25 x 11 mm board, with J1 filling most of the back,
the 0402 parts could not all reach their pins: the best 0402 placement left 3 to 7 parts
unplaced or 2 to 5 capacitors at 2.1 to 3.1 mm. The requirements allow footprint-only
changes for size ("The circuit stays the same and only footprints change").

**Change.** `design.py` writes package `0201` for every resistor and for the 0.1 µF, 1 µF and
DNP capacitors (42 parts). Values, nets and every other part are unchanged; the 4.7 µF,
10 µF (0402) and 22 µF (0603) capacitors and the lights and ferrite stay as they were.
`design.py` prints `ERRORS: none`; the netlist file is byte-identical, the parts file differs
only in its Package column.

**Result.** With the regulator column moved to x = 16 mm, all 17 capacitors assigned to a
chip pin sit within 2 mm of it (`kicad/check_layout_rules.py`).

**To confirm.** JLCPCB stock of each 0201 value, and the voltage rating and DC-bias
capacitance on the datasheet of the 0201 part chosen for each rail (VSYS up to 4.2 V).
0201 parts are hard to rework by hand.
To undo, restore the `pkg` line in `design.py`.

## 3. Layout: 30 mm board, small vias, vias in pads, parts moved — 2026-12-18

No change to `design.py`, the netlist or the parts list. Listed here because it changes what is ordered.

**Why.** The 27 x 11 mm board could not be routed (28 connections open at best). The owner agreed
to 30 mm. That alone still left 17 open.

**Change.**
- Main board 30.0 x 11.0 mm (`BOARD_LEN` in `kicad/build_pcb.py`).
- Vias 0.35 mm pad / 0.15 mm hole (were 0.4 / 0.2), and vias allowed inside pads (`ROUTE` in
  `kicad/route_pcb.py`). From JLCPCB's capabilities page, read 2026-12-18.
- Layer 3 carries signals with a 3.3 V fill; layer 2 stays the unbroken ground plane.
- R6, R8, R10, R11, R12, R15, R16 and FB1 are placed next to the part they serve (`NEAR` in `build_pcb.py`).

**Result.** 0 connections open, 0 design-rule errors, netlist match. Two layout rules are not met
(camera data length match 7.6 mm against 5; ground on one side only of the antenna track):
see `REVIEW_SHEET.md`. The owner accepted both on 2026-12-18 for the first
sample board (`accepted_departures.json`); Wi-Fi range is to be measured at bring-up.

**To confirm.** The shell and assembly model still show the shorter board. (Prices: see entry 4.)

## 4. Antenna width, stack-up, JLCPCB part numbers, one regulator part number — 2026-12-18

No change to `design.py` or the netlist. Listed here because it changes what is ordered.

**Antenna track 0.20 -> 0.15 mm, and a named stack-up.** JLCPCB's impedance calculator
(4 layers, 0.8 mm, 1 oz outer, 0.5 oz inner, top layer over layer 2) gives for 50 ohm:

| Stack-up | Prepreg to layer 2 | No side copper | Ground 0.18 mm both sides |
|---|---|---|---|
| JLC04081H-7628 (default) | 0.2104 mm | 0.359 mm | 0.292 mm |
| JLC04081H-2116B | 0.1164 mm | 0.181 mm | 0.164 mm |
| **JLC04081H-3313** | 0.0994 mm | **0.151 mm** | **0.142 mm** |

The default needs 0.36 mm, which does not fit beside U1's pins (0.4 mm pitch). The board is now
0.15 mm and must be ordered with "Specify Stackup: JLC04081H-3313" (no extra charge on the quote page).
Only the width of the four antenna track pieces changed (`kicad/set_antenna.py`); nothing was re-routed.
Checks after the change: 0 design-rule errors, 0 open, netlist match, layout rules as before.

**JLCPCB part numbers.** `jlc_parts.json` holds a part number for every one of the 31 BOM lines,
picked from JLCPCB's stock on 2026-12-18; `make_factory.py` writes them into the BOM. All are
extended-library parts. Points to know:
- U4 is ordered as **LP5907QMFX-2.8Q1** (C2861774, TI's car-grade version, 489 in stock), because the
  plain LP5907MFX-2.8/NOPB had 16 in stock against a minimum buy of 28. Same maker, voltage and
  package; its pin table was not re-read from the datasheet (the file would not download here).
- D3 is a yellow-green light (2 V). True-green 0402 lights need 2.6-3.6 V, too close to the 3.3 V supply.
- SW1, SW2: C&K KMR231GLFS (3 N). It is in the family the footprint is named for; not checked by dimension.
- Thin stock: J1 769, U1 585.

**Placement file.** Bottom-side rotations are now written the way JLCPCB reads them (180 minus
KiCad's); this changes J1 only. Each part's rotation in JLCPCB's preview is still to be checked.

**Price (JLCPCB quote page, 5 bare boards, normal build time).** 91.93 USD, of which 0.15 mm vias
53.11 (33.21 plus a forced Kelvin test 16.58 and TG155 material 3.32) and filled-and-capped vias
19.92 (16.61 plus plating 3.31). Detail in `factory/ASSEMBLY_NOTES.md`. Assembly not priced.

## 2026-12-19: board reshaped to fit the owner's shell; camera connector corrected

**Why.** Two findings against the 30 x 11 mm board, both before any order:
- **Camera connector mirrored.** Checked against Seeed's OV3660 drawing (contacts on the side away from the lens):
  with the bottom-contact FH12-24S-0.5SH (C202112) cable pin n landed on pad 25 - n. J1 is now the top-contact
  **FH12A-24S-0.5SH(55), JLCPCB C506794** (2,256 in stock on 2026-12-18). The net list is unchanged. The land
  pattern is taken as the same; Hirose's drawing could not be downloaded to confirm.
- **Shell.** The owner's shell `body_v2` has the camera looking out of one end and the speaker at the other.
  The flat cable cannot twist, so J1 must lie across the shell; the 30 x 11 mm board could not do that. The owner
  chose to redesign the board and, on 2026-12-19, to keep it shaped to the shell rather than rectangular.

**What changed.**
- Outline: follows the shell's inside (`mech/shell_fit.py` writes `mech/board_outline.json`): 22.5 x 18.2 mm
  overall, 327 mm2 (the 30 x 11 mm board was 330 mm2). Tail unchanged in size, now at the speaker end.
- Sides: U1, J1, antenna parts and wire pads on the front (towards the lid); all else on the back.
- Placement and routing redone (`kicad/build_pcb.py`, `route_pcb.py`); `kicad/fix_thermals.py` added.
- `check_layout_rules.py`: outline read from the shell fit; the J1 rule is measured against the board's sides;
  the battery ground is reported as vias in the pad when it has no track.
- Shell: needs 37.7 mm outside length (was 34.9), 9.7 mm inside depth (was 5.0), the camera hole moved, flat
  seats for the camera and speaker, and a lid. Detail and the depth stack in `mech/README.md`. All proposals.

**Checks.** 0 design-rule errors, 0 open, NETLIST MATCH (237 connections, 55 nets). Layout rules: 12 pass,
**3 fail**: camera lines spread 13.7 mm (limit 5), ground beside the antenna at 5 of 24 points, J1 on the
18.2 mm edge instead of the long side. `accepted_departures.json` is cleared: the earlier acceptances were
for the earlier board. Status: on hold until the owner decides.

**Not done.** JLCPCB price not re-quoted for the new outline. The assembly concept in `assembly/` still
shows the earlier board and shell; `mech/` replaces it.

**2026-12-19, cross-checks asked for by the owner.**
- J1 pad pattern: compared with LCSC/EasyEDA's footprint for C506794. Contact pads identical (0.30 x 1.30 mm,
  0.5 mm pitch, same pin 1 end); mounting pads overlap. Then read Hirose's FH12 catalog itself (page 10): one land
  drawing serves the bottom-contact and top-contact types, and the board's footprint matches it on every dimension
  (A 11.5, B 17.1, C 13.5 mm; lands 0.3 x 1.3; mounting lands 2.2 long; 1.5 gap). No change to the board. Table in `REVIEW_SHEET.md`.
- Camera cable bend: the radius follows from the cable length and is 0.76 mm with the shell as drawn; guides give
  6 times the thickness for a one-layer cable and 10 to 12 times for a two-layer cable. Options of 1.0 and 1.2 mm
  radius (deeper, longer shell; same board) are in `mech/README.md`. No change to the board.
- Owner chose the 1.0 mm bend radius (2026-12-19). Shell proposal is now 38.4 mm outside length and 10.6 mm inside
  depth, with the board 4.0 mm below the lid. The board is unchanged: `mech/shell_fit.py` no longer rewrites
  `board_outline.json` unless asked, and checks that the laid-out board fits (0.40 mm to the nearest wall).
- Owner accepted the three unmet layout rules for the first sample (2026-12-19); recorded in `accepted_departures.json`.

## 2026-12-21: ground strip beside U1's centre pad removed (board maker's check)

**Why.** A second board maker's check of the Gerbers pointed at the front layer beside U1's centre pad: a strip of
ground fill about 0.25 mm wide between the centre pad and the track next to it, joined to the rest of the ground only
through one via at (13.99, 6.90). The owner asked for it to be removed before the maker confirmed the spot.

**Change.** `kicad/fix_dfm_strip.py`: that via deleted (190 → 189 vias) and a no-fill area added over the gap
(x 13.72 to 14.20, y 5.20 to 8.40, front layer). No track, part or net changed.

**Checks after.** Design rules 0 errors, 0 unconnected; netlist match (237 connections, 55 nets); layout rules 12
pass and the same 3 accepted departures; U1's centre pad keeps its 6 ground vias. Factory files regenerated.

**Open with this maker.** Whether their smallest via pad is 0.30 mm across (the board's 0.35 mm passes) or hole plus
0.30 mm (0.45 mm: tried, 412 spacing clashes on 127 vias even at 0.40 mm, so a full re-route); 0.10 mm tracks and
gaps; filled and capped vias in pads (77 now sit on or touch a pad); the 0.1 mm
layer 1 to 2 spacing for the antenna track.

## 2026-12-23: parts list for PCB Power (no change to the board)

`factory/totem_board_v1_bom_mpn.csv` lists makers' part numbers for PCB Power's parts tool, one line per number.
Two parts its suppliers do not list are replaced in that file only; the JLCPCB list keeps the originals.

- C12, C13: TDK C1005X5R1A475KTJ00E -> Murata GRM155R61A475MEAAD (4.7 uF, 10 V, X5R, 0402; 20% in place of 10%).
- D1: BrtLed BL-HJC37A-AV-TRB (amber) -> Kingbright APHHS1005SYCK (yellow, 2 V, 0402). The charge light is yellow.

Specs are from DigiKey's listings, read 2026-12-23. Stock in India was not checked.

## 2026-12-23: owner's decision on via covering for the JLCPCB order (no change to the board)

JLCPCB's order form on this date greyed out "Epoxy Filled & Capped" for this board (4 layers, 0.8 mm, ENIG,
0.15 mm vias) and priced "Copper paste Filled & Capped" at 331.42 USD for 5 boards (the 2026-12-18 quote had epoxy
at 16.61 USD). The owner chose "Plugged" (board price 75.31 USD) and accepted the risk: the 77 vias on or touching
part pads stay open, so some solder joints may come out weak, mainly on the 0201 parts and under U1.
`factory/ASSEMBLY_NOTES.md` still states the design's need for filled and capped vias.

## 2026-12-23: JLCPCB order placed; placement preview shows four chips turned wrong (open)

Order W2026122402005741 (5 boards, assembled both sides, plugged vias) is in JLCPCB's file review. All 29 part lines
are selected, none unselected. JLCPCB's placement preview, compared with pad 1 positions read from the board file:

- Correct: U1, U2, MK1, J1, J2, J3, SW1, SW2.
- Wrong in the preview: U3 and U6 a quarter turn off; U4 and U5 half a turn off. The placement file has no per-part
  correction for JLCPCB's library orientations (`make_factory.py` applies only "180 minus KiCad" on the bottom side).
- LEDs D1-D3: polarity could not be read from the preview.

Not yet fixed in `totem_board_v1_cpl_jlc.csv`: the direction JLCPCB counts bottom-side rotation in has not been
confirmed, so the quarter-turn corrections would be a guess. The owner is asking JLCPCB to place these parts by the
board's pin-1 marks and will check JLCPCB's final placement (DFM Analysis) before approving.
