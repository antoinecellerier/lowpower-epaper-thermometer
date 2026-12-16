# Scripting the board (pcbnew, KiCad 10)

Prefer the `verify/` tools indexed in `SKILL.md`; write ad-hoc pcbnew only for one-off geometry —
and start from the shared helper (board origin is (100,100); pcbnew coords are
nm):

```python
import sys; sys.path.insert(0, "verify")
from geom import load, rel, vi, seg_width
b = load()                       # committed board; load("out/hand/...", fill=False)
x, y = rel(pad.GetPosition())    # nm -> board-mm, origin removed
```

- **Track vs via width differ**: `track.GetWidth()` takes no argument;
  `via.GetWidth(pcbnew.F_Cu)` does. Calling `GetWidth()` on a via spams
  `PCB_VIA::GetWidth called without a layer` to stderr — harmless, drop with
  `2>/dev/null`.
- Element type: `t.Type() == pcbnew.PCB_VIA_T` / `PCB_TRACE_T` / `PCB_ARC_T`.
- To import a `verify/` or `generator/` module, `sys.path.insert(0, "verify")`
  then `import gnd_islands`; run with `PYTHONDONTWRITEBYTECODE=1`.

`generator/pcb.py` env interface: `PCB_NO_ROUTES=1` (authored copper only),
`PCB_OUT_DIR=<dir>` (render target), `FAB_STAMP="<hash> <date>"` (silk stamp).

Toolchain present: `kicad-cli` 10.x, the `pcbnew` python module, `inkscape`,
`convert`/`magick`, `freecad`/`freecadcmd` (lowercase), `pdftoppm`, `gs`.
Absent: `rsvg-convert`, `openscad`, `zip` (use `python3 -m zipfile`).
