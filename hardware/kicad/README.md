# Totem board v1: layout (KiCad 9)

Rebuild and check (needs KiCad 9 and its Python module):

```bash
cd hardware/kicad
/usr/bin/python3 build_pcb.py            # places every part, writes totem_board_v1.kicad_pcb
/usr/bin/python3 check_pcb_netlist.py    # must print NETLIST MATCH
kicad-cli pcb drc totem_board_v1.kicad_pcb
```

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

## State (2026-12-17)

| Item | Result |
|---|---|
| Main board | **25.0 × 11.0 mm**, 4 layers, 0.8 mm thick, parts on both sides |
| Snap-off tail | 16.0 × 11.0 mm: USB-C, BOOT and RESET buttons, CC resistors, test pads |
| Connections | Every pad matches `../totem_board_v1_netlist.csv` (237 pad connections, 55 nets) |
| Design rules check | No errors. 2 cosmetic silkscreen overlaps. 186 connections not yet routed |
| Antenna path U1 pin 1 → R3 → J2 | 4.85 mm in straight lines (limit 5 mm): route it directly |
| Routing | **Not done yet** |
| Pictures and 3D model | `renders/board_top.png`, `board_bottom.png`, `board_angle.png`, `totem_board_v1.step` |

Front: U1, J2 (antenna), U2 (3.3 V), U3 (charger), U6 (amplifier), MK1 (microphone, with its 0.5 mm sound hole), SW3 pads, passives.
Back: J1 (camera, cable leaves over the long edge), U4 and U5 (camera supplies), camera passives,
battery, speaker, touch and charge pads.

Why not 11 × 21 mm: the parts need about 410 mm² of courtyard (J1 alone 18.1 × 7.9 mm) against 231 mm²
on one side. Two-sided placement fits at 25 mm; 23 and 24 mm left parts unplaced.

## Proposed values to confirm before ordering
- Track and spacing 0.1 mm, vias 0.4/0.2 mm, copper to edge 0.2 mm, hole to copper 0.15 mm:
  check against the chosen factory's published capabilities.
- MAX98357A footprint uses a 1.23 mm exposed pad: confirm against the Maxim datasheet land pattern.
- J1 (Hirose FH12-24S-0.5SH) contact side against the OV3660 cable (contacts on the side away from the lens).
- LEDs: the netlist lists the anode as pin 1; KiCad's LED footprint has the anode on pad 2. `pads_for()` maps this.
- The inner ground plane (layer 2) is defined but filled only when the board is opened in KiCad (press B).
