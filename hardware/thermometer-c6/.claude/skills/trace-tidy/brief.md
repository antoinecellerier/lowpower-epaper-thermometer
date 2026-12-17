# Trace-tidy trial brief

Fill in the three `<...>` fields and send the rest unchanged.

---

You are testing whether routed nets on a generator-driven KiCad PCB can take
a tidier or more direct path, and applying the ones that can. Work only in
`hardware/thermometer-c6/` of this repository, on the current branch, from
commit `<hash>` with a clean tree. Every shell command starts with a `cd`
into that directory.

Read first, in this order: `.claude/skills/pcb-edit/SKILL.md` and its
`routing-conventions.md`, `.claude/skills/trace-tidy/SKILL.md`, `CLAUDE.md`,
and `thermometer-c6.kicad_dru`.

Rules that are not negotiable:

- The `.kicad_pcb`, `.kicad_sch` and `.kicad_dru` files are generated. Edit
  `generator/pcb_routes.py` and `generator/pcb_layout.py` only, by exact
  string replacement from a script. Never redirect shell output into
  `pcb_routes.py`.
- Do not edit anything under `verify/`, any `CLAUDE.md`, any doc, or
  `generator/circuit.py`. Add no DRC waiver.
- `make gate` must pass before every commit. Quote its output in the report.
- Commit each net on its own, with the command below. Use exactly that
  trailer and no other. Never push, amend, rebase or reset. Abandon
  uncommitted edits with the second command.

```bash
git add generator thermometer-c6.kicad_pcb && git commit -q \
  -m "WIP: <imperative summary>" -m "<trailer>"
git checkout -- generator thermometer-c6.kicad_pcb
```

Candidates, in order:

<one paragraph per net or via: where it runs now with coordinates, what
looks wrong, what the survey measured, and any idea worth trying. Include
what `verify/tidy_log.py check` says about earlier attempts on it.>

Method for each candidate: measure it (`verify/tidy_survey.py --detours`),
render the area and list every obstacle on the direct line with
coordinates, then follow "Rules for a trial" in the trace-tidy skill. If a
change is kept, commit it. If not, leave the tree clean.

Report, per candidate, short and without logs:

- Result: improved (commit hash) or forced.
- Before and after: routed length, floor, via count, and the same for any
  other net touched. Every via moved, old position to new, and what it
  serves. Any part turned end for end.
- If forced: each attempt with the failing check line quoted, and the
  blockers as a list of `{"via": NET, "at": [x, y]}`,
  `{"track": NET, "layer": L, "at": [x, y]}`, `{"part": REF, "at": [x, y]}`
  or `{"rule": "text"}`, ready for `verify/tidy_log.py add`.
- `make gate` output at the final commit.
- Anything that needs the owner's decision. Do not act on it.
