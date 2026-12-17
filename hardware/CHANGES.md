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
