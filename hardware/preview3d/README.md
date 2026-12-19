# 3-D preview of the board

`index.html` + `data.js` are an interactive 3-D model of `../kicad/totem_board_v1.kicad_pcb`: drag to rotate,
pinch or scroll to zoom, tap a part for its name, part number, size and position.

    python3 build.py      # rebuilds data.js from the routed board and from ../mech

What is drawn from what:

- Board outline, pads, tracks, vias, copper fills: read from the board file by `dump_board.py`.
- 60 part shapes: KiCad's own 3-D models, taken from `kicad-cli pcb export glb`. That export carries no colour
  for most of them, so they are coloured by kind of part.
- 4 parts KiCad has no model for are sized blocks; the source of each size is in `BODIES` in `build.py`
  (processor U1, amplifier U6, microphone MK1, USB socket J3).
- Camera, cable, battery, speaker and shell: the proposals in `../mech` (`build_fit.py`). Not final positions.
  The USB tail is hidden in that view because it is snapped off before the board goes into the shell.

Not drawn: printed lettering (silkscreen), the solid ground layer (layer 2) and the 3.3 V fill on layer 3.
Layer 3's tracks appear in blue in the see-through view.

`build.py` stops if a part's model does not sit on its footprint or is on the wrong side of the board.
KiCad's generic SOT-23-5 model is 1.55 mm tall; the fit study uses the datasheets' 1.45 mm maximum.
