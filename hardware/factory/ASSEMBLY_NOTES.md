# Totem board v1: order and assembly notes (JLCPCB)

Status: see STATUS.txt. Do not order while it says ON HOLD or NOT FOR ORDER.

## Board order
- 4 layers, 0.8 mm thick, 1 oz outer copper. Layer 2 is a solid ground plane.
- Surface finish: ENIG (needed for the 0.4 mm pitch chip and for vias in pads).
- Vias: 272 in all, sizes (pad / hole, mm) [(0.35, 0.15)]. Holes of 0.15 mm are below JLCPCB's
  preferred 0.2 mm: pick the matching "min via hole size / diameter" option. It costs more.
- **Via in pad: 99 vias sit on or touch a part's pad. Order the via-in-pad process
  (epoxy filled and capped).** Without it solder runs down the holes.
- Smallest track 0.10 mm, smallest spacing 0.10 mm, copper to edge 0.2 mm.
- Antenna track: [0.2] mm wide is a placeholder. Ask for controlled impedance, take the 50 ohm width
  for the chosen stack-up from JLCPCB's impedance calculator, and change it in route_pcb.py first.
- Outline: main board plus a snap-off tail joined by a bridge; the tail (USB-C, two buttons, test
  pads) is cut off after bring-up.

## Assembly order
- Standard assembly (not Economic), both sides.
- X-ray inspection of U1 (the ESP32-S3 chip): its pads are under the body.
- Files: totem_board_v1_bom_jlc.csv, totem_board_v1_cpl_jlc.csv. JLCPCB part numbers are blank:
  pick each from stock and check the footprint matches (most passives are 0201).
- R16 is not fitted (DNP).
- Check every part's rotation in JLCPCB's placement preview before paying; watch U1 pin 1,
  the three regulators, the microphone and the two lights.
- Battery, speaker, camera cable, antenna and touch wire are soldered or plugged by hand afterwards.

## Before ordering
- Print totem_board_v1_print_1to1.pdf at 100 %, measure the 10 mm bar, and lay the real camera
  cable on J1 to check the contact side.
- Read STATUS.txt: the layout rules marked FAIL need the owner's decision.
