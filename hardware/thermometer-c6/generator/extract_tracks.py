#!/usr/bin/env python3
"""Extract tracks/vias from a .kicad_pcb into pcb_layout TRACKS/VIAS lines.

Escape hatch for manual routing: route interactively in KiCad on a COPY of
the board (never the generated one), then either

    python3 generator/extract_tracks.py /path/to/copy.kicad_pcb NET [NET...]

and paste the printed entries into generator/pcb_layout.py, or harvest the
whole board (every net with copper except GND) as a complete pcb_routes.py:

    python3 generator/extract_tracks.py /path/to/copy.kicad_pcb --all \\
        -o generator/pcb_routes.py

(-o writes atomically; NEVER use a shell `>` redirect to pcb_routes.py --
it truncates the file before python imports run.)

Coordinates come out board-relative, matching BOARD["origin"], at the board's
own nm resolution (6 decimals). Rounding them to µm is NOT safe: the GUI's
interactive router lands 45° elbows on half-µm coordinates, and a 0.5µm shift
towards a neighbour turns an exactly-0.2000mm clearance into a DRC error
(EPD_VCC/DBG_TX at (21.63,16.67) did exactly that) and keeps hand_diff from
ever reaching a clean round-trip. In per-net mode net names are the exported
KiCad names (rename anonymous nets to their circuit.py "~" names by hand);
--all renames them automatically via pcb.py's netlist alias map (needs
out/netlist.net, i.e. run `make netlist` first).

Tracks on all four copper layers (F.Cu, In1.Cu, In2.Cu, B.Cu) are harvested.
Vias must be through vias: pcb.py renders through vias only, so a blind,
buried or micro via is refused rather than flattened. A via at
DEFAULT_VIA size comes out as (net, x, y); any other size carries its own
(net, x, y, dia, drill), which pcb.py renders as given.
"""
import os
import sys
from collections import defaultdict

import pcbnew

sys.path.insert(0, __file__.rsplit("/", 1)[0])
# the harvest reads copper from the LoadBoard'd file, never from the
# checked-in routes -- and importing them would break when -o targets
# pcb_routes.py itself (truncate-then-import)
os.environ["PCB_NO_ROUTES"] = "1"
import pcb_layout as pl  # noqa: E402

OX, OY = pl.BOARD["origin"]

HAND_HEADER = '''\
"""Hand-routed copper, harvested wholesale from the KiCad GUI working copy.
Regenerate ONLY with `extract_tracks.py BOARD --all -o generator/pcb_routes.py`
after a GUI editing pass (HAND-ROUTING.md). `make route` refuses to overwrite
this file while HAND_ROUTED is set (FORCE_REROUTE=1 overrides and DESTROYS it)."""

HAND_ROUTED = True
'''


def _mm(nm, origin):
    """Board coordinate nm -> board-relative mm, lossless (1nm == 1e-6mm)."""
    return round(nm / 1e6 - origin, 6)


def main():
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    board = pcbnew.LoadBoard(sys.argv[1])
    layer_name = {pcbnew.F_Cu: "F.Cu", pcbnew.In1_Cu: "In1.Cu",
                  pcbnew.In2_Cu: "In2.Cu", pcbnew.B_Cu: "B.Cu"}
    dflt = (round(pl.DEFAULT_VIA["diameter"], 3), round(pl.DEFAULT_VIA["drill"], 3))

    # --all: every net with copper except GND (the M6 pour owns GND), printed
    # as a complete pcb_routes.py module; anonymous nets are renamed from
    # their exported KiCad names back to circuit.py's "~" names.
    wholesale = sys.argv[2] == "--all"
    if wholesale:
        import pcb
        rename = {exp: name for name, exp in pcb.build_net_maps()[2].items()}
        wanted = {t.GetNetname() for t in board.GetTracks()} - {"GND", ""}
        unknown = wanted - set(rename)
        if unknown:
            raise SystemExit(f"extract_tracks: nets not in the netlist "
                             f"(stale board?): {sorted(unknown)}")
        print(HAND_HEADER)
    else:
        wanted = set(sys.argv[2:])
        rename = {}

    tracks = defaultdict(list)   # (net, layer, width) -> [segments]
    vias = []
    for t in board.GetTracks():
        net = t.GetNetname()
        if net not in wanted:
            continue
        net = rename.get(net, net)
        if t.GetClass() == "PCB_VIA":
            p = t.GetPosition()
            x, y = _mm(p.x, OX), _mm(p.y, OY)
            if t.GetViaType() != pcbnew.VIATYPE_THROUGH:
                raise SystemExit(f"extract_tracks: {net} via at ({x}, {y}) is "
                                 f"not a through via; make it one in the GUI")
            size = (round(t.GetWidth(pcbnew.F_Cu) / 1e6, 3),
                    round(t.GetDrillValue() / 1e6, 3))
            vias.append((net, x, y) + (() if size == dflt else size))
        else:
            s, e = t.GetStart(), t.GetEnd()
            layer = layer_name.get(t.GetLayer())
            if layer is None:
                raise SystemExit(f"extract_tracks: {net} track on unexpected "
                                 f"layer {t.GetLayerName()}")
            key = (net, layer, round(t.GetWidth() / 1e6, 3))
            tracks[key].append(((_mm(s.x, OX), _mm(s.y, OY)),
                                (_mm(e.x, OX), _mm(e.y, OY))))

    if wholesale:
        print("TRACKS = [")
    # chain segments into polylines where endpoints meet
    items = sorted(tracks.items()) if wholesale else list(tracks.items())
    for (net, layer, width), segs in items:
        segs = segs[:]
        while segs:
            chain = list(segs.pop(0))
            grew = True
            while grew:
                grew = False
                for i, (a, b) in enumerate(segs):
                    if a == chain[-1]:
                        chain.append(b)
                    elif b == chain[-1]:
                        chain.append(a)
                    elif a == chain[0]:
                        chain.insert(0, b)
                    elif b == chain[0]:
                        chain.insert(0, a)
                    else:
                        continue
                    segs.pop(i)
                    grew = True
                    break
            pts = ", ".join(f"({x}, {y})" for x, y in chain)
            print(f"    ({net!r}, {layer!r}, {width}, [{pts}]),")
    if wholesale:
        print("]\n\nVIAS = [")
        for v in sorted(vias):
            print(f"    {v!r},")
        print("]")
    else:
        for v in vias:
            print(f"    {v!r},  # via")


if __name__ == "__main__":
    argv = sys.argv[1:]
    outpath = None
    if "-o" in argv:
        i = argv.index("-o")
        outpath = argv[i + 1]
        del argv[i:i + 2]
        sys.argv = sys.argv[:1] + argv
    if outpath:
        # atomic write: never truncate the target (it may be the very
        # pcb_routes.py a failed run would otherwise destroy)
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            main()
        tmp = outpath + ".tmp"
        open(tmp, "w").write(buf.getvalue())
        os.replace(tmp, outpath)
    else:
        main()
