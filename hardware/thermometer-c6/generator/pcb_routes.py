"""Hand-routed copper, harvested wholesale from the KiCad GUI working copy.
Regenerate ONLY with `extract_tracks.py BOARD --all -o generator/pcb_routes.py`
after a GUI editing pass (HAND-ROUTING.md). `make route` refuses to overwrite
this file while HAND_ROUTED is set (FORCE_REROUTE=1 overrides and DESTROYS it).

Rev B is placed and not yet routed: the lists are empty until the first GUI
routing pass is harvested."""

HAND_ROUTED = True

TRACKS = [
]

VIAS = [
]
