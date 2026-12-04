# Totem v1

A wearable worn at the temple: it sees, hears, offers in the ear, and acts on a spoken yes.
The full brief is confidential and is kept outside this repository (see `docs/README.md`).

| Folder | Holds |
|---|---|
| `hardware/` | Board netlist, parts list and the `design.py` check script; later the KiCad schematic, layout and shell CAD |
| `firmware/` | ESP32-S3 firmware (bring-up and product) |
| `server/` | Python FastAPI server |
| `phone/` | Totem phone app |
| `laptop/` | Totem laptop app |
| `docs/` | Product requirements and supporting documents |

## Board check (work plan step 1)

```bash
cd hardware
python3 design.py lib/Espressif.kicad_sym
```

A clean run prints `ERRORS: none` and writes `out/totem_board_v1_netlist.csv` and
`out/totem_board_v1_parts.csv`, which must equal the committed copies:

```bash
diff out/totem_board_v1_netlist.csv totem_board_v1_netlist.csv
diff out/totem_board_v1_parts.csv totem_board_v1_parts.csv
```

`design.py` is the source of truth. Any board change is made there, re-run, and listed.
