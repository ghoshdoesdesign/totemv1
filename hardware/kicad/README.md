# Totem board v1: layout (KiCad 9)

Rebuild, route and check (needs KiCad 9 with its Python module, Java 21, Freerouting 2.1.0):

```bash
cd hardware/kicad
FREEROUTING_JAR=/path/freerouting-2.1.0.jar /usr/bin/python3 route_pcb.py   # placement + routing, ~20 min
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

## State (2026-12-18): routing in progress, NOT FOR ORDER

| Item | Result |
|---|---|
| Main board | **27.0 × 11.0 mm** (was 25: see floor plan B), 4 layers, 0.8 mm, parts on both sides |
| Snap-off tail | 16.0 × 11.0 mm: USB-C, BOOT and RESET buttons, CC resistors, test pads |
| Connections | Every pad matches the netlist file (237 pad connections, 55 nets) |
| Routing | **51 connections still open** after Freerouting (best runs 37-58). Open: VSYS 9, CAM_2V8 5, VBUS 4, EN 3, CAM_1V5 3, and about 27 single signals |
| Design rules check | 10 starved thermal spokes, 5 copper-to-edge, plus the 51 open connections |
| Layout rules (`check_layout_rules.py`) | 12 pass, 2 fail, 6 notes (below) |

Layers: 1 parts and signals, 2 unbroken ground plane, 3 a 3.3 V plane, 4 parts and signals.

**Floor plan B.** U1 is turned so that its camera pins 15-24 sit directly over J1's pins 13-22, which
come in the same order. Each of those nine lines is one via between the two pin rows: 1.89-1.94 mm long.
The antenna connector moved to the top-left corner beside U1 pin 1. With U1 shifted right, the
regulators and amplifier needed 2 more mm: the main board is 27 mm.

**Layout rules, measured**

| Rule | Result |
|---|---|
| 4 layers, 0.8 mm; layer 2 unbroken ground | pass |
| Espressif LGA-56 footprint, centre pad vias | pass: 6 vias (3 more would hit J1's pins on the back) |
| Antenna U1.1 → R3 → J2 under 5 mm | pass: 3.58 mm |
| Antenna at the factory's 50 ohm width | **open**: 0.2 mm placeholder until the stack-up is chosen |
| Nothing routed beneath the antenna | pass (keep-out on layers 3-4) |
| Ground on both sides of the antenna | **fail**: top-layer ground at 7 of 24 sample points |
| Decoupling within 2 mm of its chip pin | pass: 17 of 17 (pairs in `build_pcb.py` DECAP; needs change 2, 0201 parts) |
| J1 along a long edge; XCLK, PCLK away from the antenna | pass (4.2 and 4.8 mm) |
| 8 camera data lines within 5 mm | **fail**: Y2-Y8 2.7 mm each, Y9 9.2 mm (GPIO48 is on the far side of U1) |
| Microphone hole; speaker ≥ 0.3 mm; VSYS ≥ 0.4 mm | pass (VSYS only where routed) |
| Touch pad 6-8 mm on the outer face | note: the board has a wire pad; the plate is on the shell |
| Antenna matching pad C11 | note: 1.6 mm stub from J2 |

## Proposed values to confirm before ordering
- Track and spacing 0.1 mm, vias 0.4/0.2 mm, copper to edge 0.2 mm, hole to copper 0.15 mm:
  check against the chosen factory's published capabilities.
- MAX98357A footprint uses a 1.23 mm exposed pad: confirm against the Maxim datasheet land pattern.
- J1 (Hirose FH12-24S-0.5SH) contact side against the OV3660 cable (contacts on the side away from the lens).
- LEDs: the netlist lists the anode as pin 1; KiCad's LED footprint has the anode on pad 2. `pads_for()` maps this.
- Via in pad: U1's and U6's centre-pad vias need the factory's filled-and-capped via option.
- Antenna track width 0.2 mm is a placeholder for the factory's 50 ohm width (`ROUTE` in `route_pcb.py`).
- Net classes (`ROUTE['classes']`): VSYS 0.4 mm, speaker 0.3 mm, supplies 0.2 mm, signals 0.1 mm.

### 2026-12-18 (later): routing still incomplete, NOT FOR ORDER
- Layer 3 now carries signals, with a 3V3 pour in the gaps (layer 2 stays the unbroken ground plane).
- Placement keeps a 1 mm routing band round U1 (only U1's decoupling capacitors may sit in it) and
  0.15 mm between other parts. U1 and U6 signal pins get fixed escape vias before autorouting.
- `finish_routes.py`: a maze router with rip-up, used after Freerouting.
- Best result so far: 28 connections open (Freerouting with layer 3 as a signal layer). Neither router
  completes the 27 x 11 mm board: on all three signal layers the vias, the camera connector's pad row
  on the back and the parts on both sides leave too little room.

### 2026-12-18 (30 mm trial): routing still incomplete, NOT FOR ORDER
- Main board 30 x 11 mm (owner's decision), U2/U3 column at x 19.5, 1.8 mm routing band round U1.
- Pin escapes are placed in a staggered pattern, then best-first; 3 U1 pins are left to the router.
- Freerouting leaves 17 connections open (KiCad's check counts 32 after rule-breaking tracks are removed).
- `finish_routes.py` now negotiates (nets may overlap at a rising cost, conflicting nets are redone each
  round; search in `astar.c`). It does not settle: about 30 nets stay in conflict after 29 rounds.
- Cause measured: only about 21 % of the main board can take a via (clear of pads on both sides), and
  almost none round U1 and the camera connector J1.
