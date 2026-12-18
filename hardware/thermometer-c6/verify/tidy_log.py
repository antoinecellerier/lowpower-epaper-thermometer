#!/usr/bin/env python3
"""The record of trace clean-up attempts, and whether each still holds.

Usage: python3 verify/tidy_log.py [list] [ITEM]     the log as a table
       python3 verify/tidy_log.py check [ITEM]      re-test every blocker on the board
       python3 verify/tidy_log.py add               append one entry, JSON on stdin

The log is `verify/tidy_attempts.jsonl`, one JSON object per line, appended
by `add` and never rewritten. An entry says what was tried on one net, via or
pad, what came of it, and which copper stood in the way:

  date      YYYY-MM-DD
  commit    the commit the attempt started from (short hash)
  item      the net, via or pad it concerns, e.g. "LED_STATUS"
  goal      one line: what a success would have been
  tried     one line per attempt, with the coordinates that define it
  outcome   "kept" (applied; `result` names the commit), "forced" (every
            attempt failed and the cause is understood) or "open" (ran out of
            attempts; not understood)
  evidence  the failing check line, verbatim, or the measured gain
  blockers  what a retry would need gone. Each is one of
              {"via": NET, "at": [x, y]}
              {"track": NET, "layer": "B.Cu", "at": [x, y]}   a point on it
              {"part": REF, "at": [x, y]}                     its position
              {"rule": "text"}                                not testable
  wants     optional: where room would have let it fit. A list of
              {"layer": "B.Cu", "rect": [x0, y0, x1, y1], "for": "text"}
            `add` measures the copper in each rect (track length on that
            layer, via count) and stores it as `tracks_mm` and `vias`.

`check` is why the blockers are data and not prose. A forced detour is only
forced while the copper that forces it stays put. `check` looks for each via,
track and part where the entry says it was: all found means the entry STANDS
and the attempt is not worth repeating; any moved or gone means RETRY, and
the line names which. A `rule` blocker always stands; it is there to be read.
An entry followed by a later "kept" entry for the same item reads DONE.
A later entry that is not "kept" replaces the earlier ones for its item:
`check` judges the latest, `list` still prints them all.

`wants` ties a need to the space a later clean-up frees. `check` measures
each wanted rect again and prints what left it. An entry whose wanted area
lost a via or 0.5 mm of track reads ROOM: the reason it was forced may be
gone even though every named blocker is where it was.
Exits 0 always.
"""
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "tidy_attempts.jsonl")
TOL = 0.06   # mm: a blocker within this of its recorded spot is the same one
FIELDS = ("date", "commit", "item", "goal", "tried", "outcome", "evidence",
          "blockers")
OUTCOMES = ("kept", "forced", "open")


def entries():
    if not os.path.exists(LOG):
        return []
    return [json.loads(line) for line in open(LOG) if line.strip()]


def validate(e):
    missing = [f for f in FIELDS if f not in e]
    if missing:
        raise SystemExit(f"tidy_log: entry lacks {', '.join(missing)}")
    if e["outcome"] not in OUTCOMES:
        raise SystemExit(f"tidy_log: outcome must be one of {OUTCOMES}")
    for b in e["blockers"]:
        kind = [k for k in ("via", "track", "part", "rule") if k in b]
        if len(kind) != 1:
            raise SystemExit(f"tidy_log: blocker {b} names no single kind")
        if kind[0] != "rule" and len(b.get("at", ())) != 2:
            raise SystemExit(f"tidy_log: blocker {b} needs \"at\": [x, y]")
        if kind[0] == "track" and b.get("layer") not in ("F.Cu", "B.Cu"):
            raise SystemExit(f"tidy_log: blocker {b} needs a layer")
    for w in e.get("wants", []):
        if w.get("layer") not in ("F.Cu", "B.Cu") or len(w.get("rect", ())) != 4 \
                or "for" not in w:
            raise SystemExit(f"tidy_log: want {w} needs layer, rect and for")


def seg_pt(p, a, c):
    dx, dy = c[0] - a[0], c[1] - a[1]
    ll = dx * dx + dy * dy
    t = 0 if ll == 0 else max(0, min(1, ((p[0] - a[0]) * dx
                                         + (p[1] - a[1]) * dy) / ll))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def board_state():
    import pcbnew
    sys.path.insert(0, HERE)
    from geom import load, rel
    b = load(fill=False)
    vias, segs, parts = [], [], {}
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            vias.append((t.GetNetname(), rel(t.GetPosition())))
        elif t.Type() == pcbnew.PCB_TRACE_T:
            segs.append((t.GetNetname(), b.GetLayerName(t.GetLayer()),
                         rel(t.GetStart()), rel(t.GetEnd())))
    for fp in b.Footprints():
        parts[fp.GetReference()] = rel(fp.GetPosition())
    return vias, segs, parts


def copper_in(want, state):
    """(track mm on the layer inside the rect, vias inside it)."""
    vias, segs, _parts = state
    x0, y0, x1, y1 = want["rect"]
    total = 0.0
    for _n, layer, a, c in segs:
        if layer != want["layer"]:
            continue
        # Liang-Barsky clip of a-c to the rect
        t0, t1 = 0.0, 1.0
        dx, dy = c[0] - a[0], c[1] - a[1]
        for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]),
                     (-dy, a[1] - y0), (dy, y1 - a[1])):
            if abs(p) < 1e-12:
                if q < 0:
                    t0, t1 = 1.0, 0.0
                continue
            r = q / p
            if p < 0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
        if t1 > t0:
            total += (t1 - t0) * math.hypot(dx, dy)
    nv = sum(1 for _n, p in vias if x0 <= p[0] <= x1 and y0 <= p[1] <= y1)
    return round(total, 2), nv


def stands(b, state):
    """(still there, description) for one blocker."""
    vias, segs, parts = state
    if "rule" in b:
        return True, f"rule: {b['rule']}"
    at = tuple(b["at"])
    if "via" in b:
        ok = any(n == b["via"] and math.hypot(p[0] - at[0], p[1] - at[1]) <= TOL
                 for n, p in vias)
        return ok, f"{b['via']} via at {at}"
    if "track" in b:
        ok = any(n == b["track"] and l == b["layer"] and seg_pt(at, a, c) <= TOL
                 for n, l, a, c in segs)
        return ok, f"{b['track']} on {b['layer']} through {at}"
    p = parts.get(b["part"])
    ok = p is not None and math.hypot(p[0] - at[0], p[1] - at[1]) <= TOL
    return ok, f"{b['part']} at {at}"


def main():
    args = sys.argv[1:]
    cmd = args[0] if args and args[0] in ("list", "check", "add") else "list"
    rest = [a for a in args if a not in ("list", "check", "add")]
    if cmd == "add":
        e = json.load(sys.stdin)
        validate(e)
        if any("tracks_mm" not in w for w in e.get("wants", [])):
            state = board_state()
            for w in e["wants"]:
                w["tracks_mm"], w["vias"] = copper_in(w, state)
        with open(LOG, "a") as f:
            f.write(json.dumps(e, ensure_ascii=False) + "\n")
        print(f"tidy_log: recorded {e['item']} ({e['outcome']})")
        return
    es = [e for e in entries() if not rest or e["item"] in rest]
    if cmd == "list":
        for e in es:
            print(f"{e['date']} {e['commit']}  {e['item']:14} {e['outcome']:7} "
                  f"{e['goal']}")
            for t in e["tried"]:
                print(f"    tried: {t}")
            print(f"    evidence: {e['evidence']}")
        print(f"{len(es)} entries")
        return
    state = board_state()
    done = {}
    for e in es:
        if e["outcome"] == "kept":
            done[e["item"]] = e.get("result", "?")
    for k, e in enumerate(es):
        if e["outcome"] == "kept":
            continue
        if any(x["item"] == e["item"] and x["outcome"] == "kept"
               for x in es[k + 1:]):
            print(f"DONE   {e['item']:14} ({e['date']}, {e['commit']}) "
                  f"solved later in {done[e['item']]}")
            continue
        if any(x["item"] == e["item"] for x in es[k + 1:]):
            continue
        res = [stands(b, state) for b in e["blockers"]]
        gone = [d for ok, d in res if not ok]
        room = []
        for w in e.get("wants", []):
            mm, nv = copper_in(w, state)
            freed = (w["tracks_mm"] - mm >= 0.5) or nv < w["vias"]
            room.append((freed, f"{w['layer']} {tuple(w['rect'])}: tracks "
                         f"{w['tracks_mm']} -> {mm} mm, vias {w['vias']} -> "
                         f"{nv}  ({w['for']})"))
        if gone:
            verdict = "RETRY"
        elif any(f for f, _ in room):
            verdict = "ROOM"
        elif e["blockers"]:
            verdict = "STANDS"
        else:
            verdict = "RETRY"    # nothing recorded to stand on
        print(f"{verdict:6} {e['item']:14} ({e['date']}, {e['commit']}) "
              f"{e['goal']}")
        for d in gone:
            print(f"       moved or gone: {d}")
        for _f, line in room:
            print(f"       wants {line}")
        if not e["blockers"]:
            print("       no blocker recorded")


if __name__ == "__main__":
    main()
