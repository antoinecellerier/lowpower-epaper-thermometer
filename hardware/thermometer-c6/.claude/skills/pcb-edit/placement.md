# Placing before routing

Settle placement and orientation on the metrics before laying a track. Copy
this checklist and tick each step; do not start a step with the one before
it open.

- [ ] **1. Constraints.** Fab minimums, vendor placement rules and the layer
      decision are in `REV-B.md` ("Layout constraints") and `REV-B-STATUS.md`
      before any part moves.
- [ ] **2. Anchors.** Outline, module, connectors, buttons, mounting holes,
      sensor island. Unrouted; DRC shows nothing but open connections.
- [ ] **3. Regroup small parts per area**, scored with `verify/crossings.py`:
      crossings first, airwire length second. Reserve a lane for any bus
      that must cross the board (the six panel lines).
- [ ] **4. Adjacency audit** with `verify/adjacency.py`: every non-anchor
      part against its nearest same-net pad, GND and long-haul nets left
      out. Split a block by function when its halves serve different pins.
      Turn parts so signal pads face their partners. Make nets leave a pin
      row in pin order.
- [ ] **5. Seed** GND vias with their pad stubs, then the short links between
      pads that sit beside their partner. A GND pad left without a via gets
      a comment in `generator/pcb_layout.py` naming the lane or decision it
      waits for.
- [ ] **6. Route by priority**: the booster loop, the reserved bus, the
      supply trunk, then region by region. A crossing placement could not
      remove is where a via hop goes. Try B.Cu before In2: every signal on
      In2 is a net the 2-layer variant (`make drc2`) cannot connect.

## Loop for steps 3 and 4

Repeat until no move improves the score:

- Keep a copy of the board as the baseline.
- Move or turn parts in `generator/pcb_layout.py`, then `make pcb`.
- Run `python3 verify/crossings.py --vs BASELINE` and
  `python3 verify/adjacency.py`.
- Keep the change only if crossings or airwire length drop for the nets
  being placed. Otherwise revert it and try the next one.

## Moving a part once routing has started

Record the move in its commit: old and new position, the reason, and the
`crossings.py --vs` and `adjacency.py` deltas. Trading airwire length for via
access is legitimate when the message says so.

## Briefing a routing subagent

Give it authority to rework seeding, move stitch vias and nudge or turn small
passives before it reports a net open. Anchors stay fixed unless the user
agrees.

## Density

No part-density target is recorded. The limits are courtyard overlap (DRC),
the fab minimums in `REV-B.md` and the screw-head circles
`verify/check_pcb.py` enforces.
