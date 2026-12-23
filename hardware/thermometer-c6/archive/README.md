# Archive

Finished work, sorted by board revision. Nothing here is read by the generator
or the build. Files are kept as they were when the work closed, so a statement
in them can be out of date.

## Rev A, ordered 2026-07-20

| Path | What it is |
|---|---|
| [`order-2026-07-20/`](rev-a/order-2026-07-20/README.md) | The files JLCPCB built the boards from, JLC's previews, X-rays, provenance |
| [`ordering.md`](rev-a/ordering.md) | The rev A order checklist, itemised quote and landed cost |
| [`first-article.md`](rev-a/first-article.md) | Bring-up of board 1, Phases 0 to 2, and Phase 3 items closed since |
| [`rev-a-schematic.pdf`](rev-a/rev-a-schematic.pdf) | The rev A schematic, with its [`.kicad_sch`](rev-a/rev-a-schematic.kicad_sch) |
| [`schematic-verification.md`](rev-a/schematic-verification.md) | Pre-order schematic sign-off, 2026-07-20 |
| [`review-kicad-happy.md`](rev-a/review-kicad-happy.md) | Design review runs 1 and 2, 2026-07-17 and 2026-07-20 |
| [`closed-items.md`](rev-a/closed-items.md) | Sign-off items with their outcome, and the routed-copper census |
| [`layout-plan.md`](rev-a/layout-plan.md) | How the layout was planned and decided |
| [`snapshots/`](rev-a/snapshots/README.md) | Hand-routed board files, 2026-07-12 to 2026-07-20 |
| [`router-notes.md`](rev-a/router-notes.md) | The greedy A* autorouter, retired |
| [`pathfinder-notes.md`](rev-a/pathfinder-notes.md) | Negotiated-congestion router experiment, not adopted |
| [`worktrees/`](rev-a/worktrees/README.md) | Routing-agent patches, 2026-07-11, superseded |

`rev-a-schematic.pdf` and `rev-a-schematic.kicad_sch` are the rev A circuit
drawn with the A3 schematic layout: measured text extents, no overlaps, packed
zones. The circuit is the one at tag `rev-a`. The generator state that drew
them is tag `rev-a-schematic`; regenerate there with `make pdf`.

## Rev B, not ordered

| Path | What it is |
|---|---|
| [`review-kicad-happy.md`](rev-b/review-kicad-happy.md) | Design review run 3, 2026-11-12, before the radio was added |
| [`design-log.md`](rev-b/design-log.md) | Investigations, simulations and decisions behind rev B |
| [`quotes.md`](rev-b/quotes.md) | JLC quotes of 2026-11-13, 2-layer and 4-layer, before the radio was added; screenshots in [`quote-2026-11-13/`](rev-b/quote-2026-11-13/) |
| [`scripts-2026-11-12/`](rev-b/scripts-2026-11-12/README.md) | One-off scripts from the routing session |

## Shared by both revisions

[`proofs/`](proofs/README.md) holds the STEP, drawing and annotated-render
proofs behind footprints and orientations, one directory per claim. Its index
names the revision each proof was made for.
