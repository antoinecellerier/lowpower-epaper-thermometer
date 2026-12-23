# Hand placing & routing workflow (KiCad GUI → generator harvest)

**Rev A was routed this way. Rev B was not:** Claude routed all of it by editing
the track data in `generator/pcb_routes.py`, with DRC as the gate. This procedure
still works on rev B, for anyone who wants to change its copper in the GUI.

The generated `thermometer-c6.kicad_pcb` is never hand-edited. All GUI work
happens on a copy; results flow back into `generator/pcb_layout.py` and are
re-rendered. Worklist: whatever `make gate` and `verify/hand_diff.py` report.

**Division of labour:** steps 1–2 (and 4's GUI half) are the human part.
Steps 3, 5, 6 and the PLACE mirroring are mechanical — tell Claude which
nets you routed / which refs you moved and where the copy lives (default
`out/hand/`), and it ports everything back, gates, and commits.

## 0. Preconditions

```bash
make check          # must be fully green
make pcb            # fresh render of placement + checked-in routes
```

## 1. Make the working copy

```bash
make hand
```

Open `out/hand/thermometer-c6.kicad_pcb`. Same basenames = the GUI DRC
enforces the real rules (0.2mm netclass clearance, HV 0.3mm, 0.18mm inside
the `fpc-fanout` area, 0.5mm power widths). `out/` is gitignored.

The target copies the `.kicad_dru` along — **do not skip it.** Without it the
GUI, and any `kicad-cli pcb drc` run from that directory, silently drops every
scoped rule and reports violations the real board does not have (68 vs
7, observed 2026-07-20).

It also symlinks `local.3dmodels/` into the copy, so the local STEP models
(MINI-1, USB-C, FPC, JST, the Bosch LGA, the switches) render in the GUI's 3D
viewer. The board stores model paths as `${KIPRJMOD}/local.3dmodels/…`, and
`KIPRJMOD` resolves to whatever directory holds the `.kicad_pro` — so without
the link those parts show as bare pads in `out/hand/` while looking fine at
the top level.

`make hand` refuses if the existing copy is newer than the generated board,
since that means un-harvested GUI edits; `make hand FORCE=1` discards them.

## 2. Route in the GUI

- Targets: whatever the gate reports unrouted.
- Layers: F.Cu carries parts and signals. B.Cu is the second signal layer, with
  GND pour in the rest. In1.Cu and In2.Cu are GND planes and take no tracks. A
  GND pad reaches the planes through its own via, which harvests as a `STITCH`
  via (step 3.5).
- Through vias only: `extract_tracks.py` refuses a blind, buried or micro
  via. A signal via may differ from the 0.6/0.3 default; its size is
  harvested with it.
- `verify/via_rules.py` (run by `check_pcb.py`) bars vias in pads except the
  ground pads under U1 and U7, under the bodies of J3, SW1 to SW5, L1, Y1 and
  Y2, within 0.35mm of a pad mask opening, and on or under the 32k crystal.
- You may move any existing copper, but nothing regenerates it: `pcb_routes.py`
  is the copper, so anything you rip has to come back through the step 3
  harvest. `verify/net.py NET` lists the copper authored in `pcb_layout.py`,
  with line numbers.

## 3. Harvest tracks/vias back into the generator

`pcb_routes.py` is the source of truth for signal copper, so harvest wholesale.
Tracks on all four copper layers come back:

```bash
python3 generator/extract_tracks.py out/hand/thermometer-c6.kicad_pcb --all \
    -o generator/pcb_routes.py
python3 generator/pcb.py     # re-render, then gate (step 5)
```

Always use `-o` (atomic write) — **never a shell `>` redirect**, which
truncates `pcb_routes.py` before the harvester's own imports run.
Anonymous nets are renamed to their `~` names automatically (needs
`out/netlist.net`; run `make netlist` once if missing). Per-net mode
(`... NET [NET ...]`, prints entries for pasting) still exists for
surgical work.

## 3.5. Audit unharvested edits

`extract_tracks.py` mirrors only signal copper (GND excluded). Everything
else — placement, GND vias/tracks, silk, copper graphics, outline — is
hand-mirrored and easy to forget. Audit the whole round-trip:

```bash
python3 verify/hand_diff.py            # must exit 0 before the gate
python3 verify/hand_diff.py --apply    # mirror placement + STITCH vias
```

`--apply` writes the moved-footprint `PLACE` tuples and added/removed GND
`STITCH` vias into `pcb_layout.py` (unique line match required, atomic
write), then tells you to regenerate. GND tracks, silk, copper graphics and
signal-copper sync are report-only — harvest them per the report's hints.
hand_diff must exit 0 (fully mirrored) before step 5's gate.

## 4. Placement tweaks (two traps)

- Nothing harvests placement automatically. `hand_diff` catches this — its
  A section reports every moved/rotated/flipped footprint and `--apply`
  writes the `pcb_layout.PLACE` tuple for you. By hand the entries are
  `(x, y, rot[, "B"])` in **board-relative mm, origin (100,100)** — subtract
  100 from each KiCad-shown absolute coordinate; rotation is
  `SetOrientationDegrees` semantics (what the GUI shows).
- Authored TRACKS/VIAS are absolute coordinates and do **not** follow a
  moved component. hand_diff catches this too: its A section WARNs when a
  move orphans authored copper (a TRACKS vertex, VIA or STITCH via) inside
  the old courtyard. That copper must be re-authored.

## 5. Gate every iteration

```bash
python3 verify/hand_diff.py   # exit 0 = every GUI edit mirrored
make gate                     # every check, on both board variants
```

`make gate` reruns DRC itself. Don't run `verify/drc_summary.py --gate` alone:
it reads `out/drc.json`, which may be from an earlier board. A change can pass on
4 layers and fail on the 2-layer variant; the `pcb-edit` skill says how to fix
that.

## 6. Commit

Commit `pcb_layout.py` + regenerated `pcb_routes.py` + board file together
(one cluster per commit, imperative message). If a pass leaves dangling
authored copper on a *routed* net, the router bypassed your stub — delete it.

Then refresh the working copy from the freshly rendered board (`make hand`
again) so the next GUI session starts from the generator's truth. Do it only
once hand_diff has nothing left to report but differences the harvest is *meant*
to absorb — pcb.py drops copper the GUI left redundant (a segment lying wholly
inside a longer collinear one on the same net/layer) and carries any
generator-side geometry fix you made on top of the harvest, and those two are
the only reasons the round-trip legitimately does not close.

## Debugging a stubborn net

`verify/reach.py NET W out.png` first (flood fill from the seed island — shows
exactly where it is walled in), then `who.py`/`gap.py`/`occupancy.py` (the
`pcb-edit` skill indexes them). Rev A's corridor survey is in
`archive/rev-a/layout-plan.md` (M5), and router semantics (seeding, ordering,
boxes) in `archive/rev-a/router-notes.md`.
