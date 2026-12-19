# Totem board v1: layout (KiCad 9)

Rebuild, route and check (needs KiCad 9 with its Python module, Java 21, Freerouting 2.1.0):

```bash
cd hardware/kicad
FREEROUTING_JAR=/path/freerouting-2.1.0.jar /usr/bin/python3 route_pcb.py   # placement + routing, ~20 min
/usr/bin/python3 finish_routes.py 4      # finishes what Freerouting leaves open, ~30 min (needs gcc)
/usr/bin/python3 fix_thermals.py         # solid ground connection where the pour left a single spoke
/usr/bin/python3 check_pcb_netlist.py    # must print NETLIST MATCH
/usr/bin/python3 check_layout_rules.py   # the requirements' layout rules, measured
/usr/bin/python3 make_factory.py         # ../factory: Gerbers, drill, JLCPCB BOM and placement, 1:1 print
```

`route_pcb.py` runs `build_pcb.py` itself, so every run starts from the same placement.

## Schematic (work-plan step 2)

```bash
/usr/bin/python3 sch/gen_schematic.py                     # writes totem_board_v1.kicad_sch
kicad-cli sch erc totem_board_v1.kicad_sch
kicad-cli sch export netlist --format kicadsexpr -o /tmp/sch.net totem_board_v1.kicad_sch
python3 sch/compare_netlist.py /tmp/sch.net               # must print NETLIST MATCH
```

- **The schematic's netlist equals `totem_board_v1_netlist.csv`**: 237 pin connections, 55 nets. That is step 2's pass condition.
- Electrical rules check: no errors. One warning: the amplifier's exposed pad (pin 17, type unspecified) is tied to ground,
  which is intended. KiCad also warns that this machine has no library tables and that names such as `BAT+` and
  `TP_3V3` are not in its usual letter-plus-number style; neither affects the netlist.
- Style: every pin carries a net label (no drawn wires), grouped in four blocks: power, processor, camera, sound.
- `renders/totem_board_v1_schematic.pdf` is the whole sheet; `renders/schematic_*.png` are close-ups of each block.
- Espressif's symbol library is saved by KiCad 10. The generator strips four KiCad 10 display settings and splits the
  two combined pins (`[2,3]` VDD3P3 and `[55,56]` VDDA) into stacked pins so KiCad 9 can read it.

## State (2026-12-19): reshaped to the shell, routed, design rules clean, three layout rules not met

| Item | Result |
|---|---|
| Main board | **22.5 x 18.2 mm overall, 327 mm2, shaped to the inside of the shell** (`../mech`), 4 layers, 0.8 mm, parts on both sides |
| Snap-off tail | 16.0 x 11.0 mm at the speaker end: USB-C, BOOT and RESET buttons, CC resistors, test pads |
| Connections | Every pad matches the netlist file (237 pad connections, 55 nets): `NETLIST MATCH` |
| Routing | **0 connections open** |
| Design rules check | **0 errors**; warnings: 11 dangling vias, 16 "footprint library not configured" |
| Layout rules (`check_layout_rules.py`) | 12 pass, **3 fail**, 5 notes. See `../REVIEW_SHEET.md` |

Layers: 1 parts and signals, 2 unbroken ground plane (one piece), 3 signals with a 3.3 V fill, 4 parts and signals.
Front (layer 1) faces the shell's open face and carries U1, the camera connector J1, the antenna parts and the
wire pads; everything else is on the back, towards the battery.

**Not met; the owner has not yet decided** (`../accepted_departures.json` is empty: the acceptances given for
the 30 x 11 mm board do not carry over):
1. Camera data lines within 5 mm of each other: spread is 13.7 mm (Y2-Y8 1.9 to 2.1 mm, Y9 15.6 mm).
2. Ground on both sides of the antenna track: found at 5 of 24 sample points.
3. "J1 runs along one long edge": J1 lies along the 18.2 mm camera-end edge, not the 22.5 mm side.

**How this board was made.** `route_pcb.py` (placement from `build_pcb.py`, fixed fan-out, Freerouting), then
`finish_routes.py 4`, then `fix_thermals.py` (one capacitor ground pad given a solid connection to the pour).
Freerouting is not repeatable from run to run and the finishing passes do not always reach zero. The board
file in this folder is the checked result. Rerunning `route_pcb.py` overwrites it.

**What made the shaped board routable** (the first two placements left 18 and then 4 connections open):
- U1 and J1 both on the front, U1's camera pins facing J1's contacts: nine camera lines are straight
  layer-1 tracks 1.9 to 2.1 mm long with no vias (`camera_fan()`);
- the way from the board to the tail kept clear of wire pads on the front;
- charger U3 under the battery pads next to the tail's USB power; amplifier U6 below U1 beside the sound pins,
  turned so its speaker pins face away from J1's via rows;
- no parts on the back under the antenna track (their pads could only be reached beneath the antenna);
- the touch resistor R18 on the front directly below U1's touch pin.

## Proposed values to confirm before ordering
- Track and spacing 0.1 mm, copper to edge 0.2 mm, hole to copper 0.15 mm.
- Vias 0.35 mm pad / 0.15 mm hole, hole to hole 0.2 mm. JLCPCB's page gives 0.15 / 0.25 mm as the
  multilayer minimum, 0.2 mm via hole to track, and says holes under 0.2 mm cost more.
- Via in pad: 78 of 190 vias sit on or touch a pad. The board must be ordered with JLCPCB's
  via-in-pad process (filled and capped). Its price was not checked.
- MAX98357A footprint uses a 1.23 mm exposed pad: confirm against the Maxim datasheet land pattern.
- J1 is ordered as the top-contact Hirose FH12A-24S-0.5SH(55) (JLCPCB C506794); the footprint is KiCad's FH12-24S land
  pattern, which matches Hirose's catalog drawing for both contact types (`../REVIEW_SHEET.md`). Contact side to be confirmed with the real cable.
- LEDs: the netlist lists the anode as pin 1; KiCad's LED footprint has the anode on pad 2. `pads_for()` maps this.
- Antenna track width 0.15 mm: JLCPCB's calculator for 50 ohm on stack-up JLC04081H-3313 (`ROUTE` in `route_pcb.py`).
  `set_antenna.py` applies a new width to the finished board without re-routing it.
- JLCPCB part numbers and the stock seen on 2026-12-18 are in `../jlc_parts.json`; `make_factory.py` writes them into the BOM.
- Net classes (`ROUTE['classes']`): VSYS 0.4 mm, speaker 0.3 mm, supplies 0.15 mm, signals 0.1 mm.
