"""Hand-routed copper, harvested wholesale from the KiCad GUI working copy.
Regenerate ONLY with `extract_tracks.py BOARD --all -o generator/pcb_routes.py`
after a GUI editing pass (HAND-ROUTING.md). `make route` refuses to overwrite
this file while HAND_ROUTED is set (FORCE_REROUTE=1 overrides and DESTROYS it)."""

HAND_ROUTED = True

# Empty: the board is placed on the crossing metric before any copper is
# routed (.claude/skills/pcb-edit/placement.md).
TRACKS = [
]

VIAS = [
]
