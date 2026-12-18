# Totem board v1: layout (KiCad 9)

Rebuild, route and check (needs KiCad 9 with its Python module, Java 21, Freerouting 2.1.0):

```bash
cd hardware/kicad
FREEROUTING_JAR=/path/freerouting-2.1.0.jar /usr/bin/python3 route_pcb.py   # placement + routing, ~20 min
/usr/bin/python3 finish_routes.py 4      # finishes what Freerouting leaves open, ~30 min (needs gcc)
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

## State (2026-12-18): routed, design rules clean, two layout departures accepted by the owner

| Item | Result |
|---|---|
| Main board | **30.0 x 11.0 mm**, 4 layers, 0.8 mm, parts on both sides |
| Snap-off tail | 16.0 x 11.0 mm: USB-C, BOOT and RESET buttons, CC resistors, test pads |
| Connections | Every pad matches the netlist file (237 pad connections, 55 nets): `NETLIST MATCH` |
| Routing | **0 connections open** |
| Design rules check | **0 errors**; warnings: 12 dangling vias, 1 copper sliver, 16 "footprint library not configured" |
| Layout rules (`check_layout_rules.py`) | 12 pass, **2 fail**, 6 notes. See `../REVIEW_SHEET.md` |

Layers: 1 parts and signals, 2 unbroken ground plane (one piece), 3 signals with a 3.3 V fill, 4 parts and signals.

**Not met, accepted by the owner on 2026-12-18 for the first sample** (`../accepted_departures.json`; numbers in `../REVIEW_SHEET.md`):
1. Camera data lines within 5 mm of each other: spread is 7.6 mm (Y2-Y8 2.7 mm, Y9 10.3 mm).
2. Ground on both sides of the antenna track: continuous on one side only.

**How this board was made.** `route_pcb.py` (placement, fixed fan-out, Freerouting), then
`finish_routes.py` (wide nets and CAM_Y9 first and fixed; then negotiated routing; then a no-overlap
pass). Freerouting is not repeatable from run to run, and the finishing passes do not always reach
zero: of the runs on this placement one did. Three repairs were then made by hand on that result
and are now in the scripts for the next run, which has not been repeated end to end:
- a 3V3 via 0.05 mm from the microphone's ground ring was moved (`checker()` now uses the ring's outline);
- U6's battery and speaker pin stubs were 0.1 mm: now 0.3 / 0.4 mm (`pin_escape()` uses the class width);
- CAM_Y9 was rerouted first and direct: 24 mm down to 8.7 mm (`SHORT` in `finish_routes.py`).
The board file in this folder is the checked result. Rerunning `route_pcb.py` overwrites it.

**What made it routable** (after the 27 mm and first 30 mm attempts failed):
- vias 0.35 / 0.15 mm and vias inside pads (JLCPCB capabilities page, read 2026-12-18);
- the layer 2 plane's clearance to vias was 0.5 mm, which cut the plane into pieces: now 0.1 mm;
- camera pull-ups, ferrite, mic straps, R8 and R6 placed next to the part they serve (`NEAR` in `build_pcb.py`);
- the corner where U1's left pins sit over J1's contacts is planned by rule (`corner_fan()`);
- `finish_routes.py`: wide nets first, the layer 3 fill added last, a no-overlap pass.

## Proposed values to confirm before ordering
- Track and spacing 0.1 mm, copper to edge 0.2 mm, hole to copper 0.15 mm.
- Vias 0.35 mm pad / 0.15 mm hole, hole to hole 0.2 mm. JLCPCB's page gives 0.15 / 0.25 mm as the
  multilayer minimum, 0.2 mm via hole to track, and says holes under 0.2 mm cost more.
- Via in pad: 99 of 272 vias sit on or touch a pad. The board must be ordered with JLCPCB's
  via-in-pad process (filled and capped). Its price was not checked.
- MAX98357A footprint uses a 1.23 mm exposed pad: confirm against the Maxim datasheet land pattern.
- J1 (Hirose FH12-24S-0.5SH) contact side against the OV3660 cable (contacts on the side away from the lens).
- LEDs: the netlist lists the anode as pin 1; KiCad's LED footprint has the anode on pad 2. `pads_for()` maps this.
- Antenna track width 0.15 mm: JLCPCB's calculator for 50 ohm on stack-up JLC04081H-3313 (`ROUTE` in `route_pcb.py`).
  `set_antenna.py` applies a new width to the finished board without re-routing it.
- JLCPCB part numbers and the stock seen on 2026-12-18 are in `../jlc_parts.json`; `make_factory.py` writes them into the BOM.
- Net classes (`ROUTE['classes']`): VSYS 0.4 mm, speaker 0.3 mm, supplies 0.15 mm, signals 0.1 mm.
