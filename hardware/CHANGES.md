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
