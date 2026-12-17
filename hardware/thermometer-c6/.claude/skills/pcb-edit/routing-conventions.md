# Routing conventions

`verify/track_rules.py` and `verify/via_rules.py` enforce pad-centre ends,
slivers, necks and the via rules. Nothing fails when the conventions below
slip.

- **Trial before seed.** Lay a planned path or via field as trial copper
  with its obstacles in place. Seed it only once DRC passes, and put the
  verified coordinates in the plan comment in `generator/pcb_layout.py`.
- **Reserve via spots.** Do not seed a GND via on a spot a net still to be
  routed needs. Leave the pad open and name the path it waits for in
  `generator/pcb_layout.py`.
- **Widths.** Plain signals 0.2 mm. Supply trunks and the booster switch node
  0.5 mm. 0.3 mm only for the links into J4's 0.5 mm pitch, inside the
  `fpc-fanout` area. A net keeps one width.
- **Angles.** 45 and 90 degree segments only, right-angle corners chamfered,
  no acute corner at a via.
- **Return path.** A signal that changes layer gets a GND via beside its
  via. GND pads that sit close may share one via; the comment at the GND
  block of `generator/pcb_layout.py` says which pads may not.
- **Grid.** Vias and track vertices sit on a 0.01 mm grid, the grid
  `verify/hand_diff.py` compares on.
- **Layer choice.** B.Cu is the second signal layer: a trace there can be
  probed and reworked. In2 stays GND, the reference under B.Cu.
- **A pad whose centre lies in a keep-out** takes its stub from a point
  inside the pad and outside the keep-out.
- **Nothing routed is fixed.** When a path is blocked, the via or lane in
  the way is a candidate to move, on any net. Earlier placement picks are
  not constraints. Only a rule check pins copper: `verify/via_rules.py`,
  `verify/check_pcb.py` or DRC.
- **Vias sit beside what they serve.** A ground via goes at the mask-dam
  minimum from its pad, on the pad's axis. No via nearer the board edge than
  its lane needs.
- **Double-backs.** When a new approach reaches a pad from another side,
  re-lay the seeded link at that pad so no track runs back over its own pad.
