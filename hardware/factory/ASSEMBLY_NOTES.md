# Totem board v1: order and assembly notes (JLCPCB)

Status: see STATUS.txt. Do not order while it says ON HOLD or NOT FOR ORDER.

## Board order
- 4 layers, 0.8 mm thick, 1 oz outer copper. Layer 2 is a solid ground plane.
- Surface finish: ENIG (needed for the 0.4 mm pitch chip and for vias in pads).
- Vias: 189 in all, sizes (pad / hole, mm) [(0.35, 0.15)]. Holes of 0.15 mm are below JLCPCB's
  preferred 0.2 mm: pick the matching "min via hole size / diameter" option. It costs more.
- **Via in pad: 77 vias sit on or touch a part's pad. Order the via-in-pad process
  (epoxy filled and capped).** Without it solder runs down the holes.
- Smallest track 0.10 mm, smallest spacing 0.10 mm, copper to edge 0.2 mm.
- Antenna track: [0.15] mm wide. This is the 50 ohm width from JLCPCB's impedance calculator for
  stack-up **JLC04081H-3313** (read 2026-12-18): 0.151 mm with no copper beside the track, 0.142 mm with ground 0.18 mm away on both sides; this board has ground on one side, so 0.15 mm. Top layer over layer 2 through 0.0994 mm of 3313 prepreg; 1 oz outer, 0.5 oz inner copper. The default stack-up JLC04081H-7628 would need 0.36 mm, which does not fit beside U1's pins.
  Order with "Specify Stackup: Yes" and pick JLC04081H-3313. With the default stack-up the track would be about 68 ohm.
- Outline: main board plus a snap-off tail joined by a bridge; the tail (USB-C, two buttons, test
  pads) is cut off after bring-up.

## Assembly order
- Standard assembly (not Economic), both sides.
- X-ray inspection of U1 (the ESP32-S3 chip): its pads are under the body.
- Files: totem_board_v1_bom_jlc.csv, totem_board_v1_cpl_jlc.csv. The JLCPCB part numbers are filled in
  from hardware/jlc_parts.json (picked from JLCPCB's stock on the date in that file; all are
  extended-library parts). Check stock again on the day. Lines without a number: none.
  - 1uF: C5209398 second choice C181054 Murata GRM033R61A105ME15D
  - LED green 0402: C160479 emerald-green 0402 parts need 2.6-3.6 V, too high for a 3.3 V drive
  - 24-pin 0.5 mm pitch FPC connector: C506794 Top contact (JLCPCB listing, read 2026-12-18). The bottom-contact FH12-24S-0.5SH (C202112) would mirror all 24 camera pins. Land pattern: KiCad's FH12-24S-0.5SH. Checked 2026-12-19 against Hirose's FH12 catalog page 10: one land drawing for bottom- and top-contact types, and the footprint matches it (A 11.5, B 17.1, C 13.5 mm).
  - LP5907MFX-2.8/NOPB: C2861774 The plain LP5907MFX-2.8/NOPB (C186700) had 16 in stock against a minimum buy of 28 on 2026-12-18, so it cannot be ordered. Go back to C186700 if it is restocked.
- R16 is not fitted (DNP).
- Rotation: bottom-side rotations in the placement file follow JLCPCB's rule (180 minus KiCad's).
  JLCPCB's own zero position for each part number is only visible in its placement preview after
  the files are uploaded to a signed-in account, so it was NOT checked here. In the preview look at:
  U1 (pin-1 dot), U2 U3 U4 U5 (five-pin parts, the usual ones to come out turned), U6, MK1, J1, J3,
  D1 D2 D3 (polarity), SW1 SW2. Also choose "Confirm Parts Placement: Yes" so JLCPCB's engineers
  send a picture to approve before they build.
- Battery, speaker, camera cable, antenna and touch wire are soldered or plugged by hand afterwards.

## Price check (2026-12-18, JLCPCB quote page, not signed in)
**This quote was for the earlier 47 x 11 mm outline. The reshaped board is 39.4 x 18.3 mm overall and has not been re-quoted; expect a similar total, since the charges below do not depend on size.**

Bare boards only, 5 pieces, 47 x 11 mm, 4 layers, 0.8 mm, normal build time (3-4 days), before shipping, tax and coupons:

| Item | USD |
|---|---|
| 4-layer base price (special offer) | 2.00 |
| ENIG gold finish on a 0.8 mm board | 16.70 |
| Min via hole 0.15 mm | 33.21 |
| 4-wire Kelvin test (added automatically with 0.15 mm vias) | 16.58 |
| FR-4 TG155 material (added automatically with 0.15 mm vias) | 3.32 |
| Via covering: epoxy filled and capped | 16.61 |
| Via plating method (added automatically with filled vias) | 3.31 |
| Deburring / edge rounding | 0.20 |
| Stack-up JLC04081H-3313 | 0.00 |
| **Total** | **91.93** |

For comparison: 0.2 mm via holes cost 16.61 instead of 33.21 (the board would need re-routing and did not
fit with them); copper-paste filling costs the same as epoxy; the rush build adds 66.20.
The small vias and filling together are 73.03 of the 91.93.
Not priced here: assembly (parts about 18 USD a board at single-piece prices, plus JLCPCB's set-up, stencil and
extended-part fees, which appear only after the BOM is uploaded to a signed-in account), the
"Impedance Control" tick-box if chosen, and shipping.

## Before ordering
- Print totem_board_v1_print_1to1.pdf at 100 %, measure the 10 mm bar, and lay the real camera
  cable on J1 to check the contact side.
- Read STATUS.txt: the layout rules marked FAIL need the owner's decision.
