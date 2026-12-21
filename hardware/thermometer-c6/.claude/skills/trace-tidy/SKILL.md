---
name: trace-tidy
description: >-
  Tidying the thermometer-c6 board's routed copper as a repeatable loop —
  straightening wiggles, shortening detours, pulling vias beside what they
  serve and away from the board edge. Covers the mechanical pass
  (generator/straighten.py), the survey (verify/tidy_survey.py), the rules for
  re-planning what one polyline cannot fix, the subagent brief, and the
  attempts log (verify/tidy_log.py) that stops a failed attempt being
  repeated. Use when asked to tidy, simplify, straighten or shorten traces,
  to review detours or via placement, or after any rework that left the
  copper untidy.
---

# Tidying the copper

All commands run from `hardware/thermometer-c6/`. The gate, the geometry
traps and the `verify/` tools are the `pcb-edit` skill: read it first.

## The loop

Run the steps in order and repeat from step 1 until a whole round changes
nothing.

1. **Mechanical pass.** `make tidy` runs `generator/tidy.py`, which repeats
   `generator/straighten.py`'s passes in rounds until a round changes
   nothing: join polylines that meet end to end, pack the signal lanes, then
   shorten the signal tracks, the GND tracks, the stitch vias and the signal
   vias. Each move is gated on both board variants. It works in
   `out/tidy/work/` and copies a pass back once its final gate is clean, so
   a killed run leaves the project's copper as of the last whole pass. Do
   not edit the copper while it runs. It prints one line per pass; full logs are in
   `out/tidy/`. Exit 2 is a loop: a round's copper repeats an earlier one,
   which means a move misbehaves, so read the named rounds' logs. Exit 3 is
   the round cap: rerun if each round's moves and length change shrink,
   read the logs if they do not. Commit, `verify/tidy_rejected.json`
   included.
2. **Survey.** `python3 verify/tidy_survey.py` prints one line per section.
   `--wiggles`, `--detours`, `--vias` and `--spacing` print the tables.
3. **Check the log.** `python3 verify/tidy_log.py check`. An entry that
   STANDS is not worth repeating. An entry marked RETRY lost a blocker and
   is a candidate again. One marked ROOM kept its blockers, but copper left
   the area it wanted.
4. **Pick candidates**: nets 3 mm or more over their floor, vias with copper
   under 1.0 mm from the edge or a long stub to their pad, and whatever
   jogs, micro segments and acute turns the mechanical pass left. Skip what
   STANDS.
5. **Trial each candidate** under the rules below, one commit per net.
6. **Record every trial**, kept or not: `python3 verify/tidy_log.py add`.
7. Go to 1. A re-planned net leaves new corners for the mechanical pass.

## What the mechanical pass cannot do

Every move is judged by one score: total track cost less the depth of the
2-layer variant's B.Cu GND pour (`generator/pour.py`, a model that matches
KiCad's fill to within 0.3 %). Depth counts each point of pour up to 1 mm deep,
so merging narrow gaps into one wide gap scores wherever the room ends up, and
no rule says which way copper moves. A move must also not add a piece to the
pour, nor take its largest piece more than `POUR_TOL` below the best of the run;
the gate checks the same on KiCad's own fill. Every pass uses the same score, so
passes cannot undo each other.

Outside `--pack`, `straighten.py` works on one polyline at a time and never
lengthens it. It replaces a stretch by the shortest 45-degree path, grows a
corner's chamfer, slides a segment sideways along its neighbours, slides a
stitch via along its own stub, and moves a signal via that carries two to
four track arms to where they are shortest together. Lanes nested round a
bend close up on each other, innermost first.

`--pack` works on B.Cu only. It slides a segment either way, or re-lays a
track as its neighbour's parallel at minimum spacing ("hug"), alone or with
the lanes behind it following as a group. A hug may add corners and length
when the pour depth it wins is worth more. It never brings copper nearer
than 1.0 mm to the edge.

`--widen` runs from the second round on. It widens the F.Cu GND tracks that
hold the most resistance to the battery terminal (`verify/gnd_map.py` on the
2-layer variant), as far as neighbours and pads allow. A link boxed in on one
side has to be re-laid by hand first; the map's `weak` list says which.

It takes one improving move at a time, so it does not find a layout that
needs lanes reordered, or lanes and their end vias moved together. F.Cu gets
no grouping. The score does not price coupling between close lanes or the
distance from a signal via to a ground via. No move takes a via out of a
pad, and a via whose better place is blocked by another net's track stays
put.

That leaves three kinds of trial:

- **Topology.** Reordering lanes, moving a via past another net, changing
  which side a pad is entered from, re-planning a detour.
- **Packing that re-lays lanes.** The pass never lengthens a track nor
  adds a corner, so it will not re-lay a bundle to hand its slack to the far
  side, nor add the corners that let a lane follow its neighbour round a
  bend and close up beyond it. Do that as a trial when a logged entry
  wants the room, and pin the result with the via or track that uses it, or
  the next pass slides the lanes back.
- **Its variant-only rejections.** A row in `verify/tidy_rejected.json`
  whose reason starts with `2L` passed on the 4-layer board and failed only
  on the 2-layer variant. The fix is to re-lay the variant's own copper
  (`TRACKS_2L`, `STITCH_2L`), not to give up the move, unless the copper in
  the way is one the variant cannot lose (`pcb-edit`, "The 2-layer
  variant").

The pass skips a recorded rejection while the copper around it stands.
`--retry` tests them all again.

## Rules for a trial

- **Vias and neighbours move; parts do not.** Every via is movable, signal
  or stitch, on any net, and a neighbouring lane may shift to open a path.
  The one placement change allowed is turning a two-pad passive end for end
  in place. It changes the fab placement file, so say so in the commit.
- **Only a check pins copper.** A via or lane is fixed when
  `verify/via_rules.py`, `verify/check_pcb.py` or DRC says so, and for no
  other reason. Do not report a path as blocked by a via or a lane without
  having tried to move it.
- **Find the cause before routing.** List each obstacle on the direct line
  with its coordinates and what it is (`verify/who.py`, `verify/pads.py`).
  A detour whose cause is a pad boxed in on three sides needs a different
  fix from one whose cause is lane order.
- **Three materially different attempts** before calling a detour forced.
  Moving the same lane by another 0.1 mm is not a different attempt.
- **Keep a change only if** the net loses 3 mm or a via, no neighbour grows
  by more than the saving, no copper comes nearer than 1.0 mm to the board
  edge that was not already there, and it leaves no new jog, micro segment
  or acute turn.
- **Gate both variants** with `make gate` before every commit. A change can
  pass on 4 layers and fail on the 2-layer variant (`pcb-edit`).
- **Style** is `routing-conventions.md` in the `pcb-edit` skill.

## What the survey does not say

- The detour floor is the shortest tree over pad centres with nothing in
  the way. Extra over the floor ranks where to look. It is not a defect
  count: a bus that must go round the module is over its floor by design.
- A via's stub length means something for a ground via beside a pad. For a
  signal via it is only the run to the next pad on that layer.
- `straighten.py` skips the nets in its `SKIP_NETS` (the USB pair and the
  32 kHz crystal). Tidy those two tracks together, by hand.

## Delegating

Trials are gate-bound grind and suit a subagent. Run **one at a time**:
every trial edits `generator/pcb_routes.py` and the gate renders the board
in place, so two agents corrupt each other's results. `brief.md` in this
directory is the brief; fill in the candidates and the commit to start from.
Verify the result yourself (`make gate`, then look at a render) before
reporting it, and write the log entries from the agent's report.

## Log entries

`verify/tidy_log.py`'s docstring has the fields. Two things make an entry
useful later:

- **Blockers are coordinates, not prose.** `check` can only re-test a via,
  a track point or a part position. Put the reasoning in `tried` and
  `evidence`, and the copper that stood in the way in `blockers`.
- **Quote the failing line.** "DRC failed" cannot be told from a typo. The
  check's own line, with its coordinates, can.
- **Say where room would have helped.** A forced entry's `wants` names the
  area and layer. `check` then reports what a later pass freed there, which
  ties a clean-up to the trial it serves.
- **A re-check is an entry too.** After a RETRY or ROOM that changes
  nothing, add a forced entry that says so. The latest entry for an item is
  the one `check` judges.
