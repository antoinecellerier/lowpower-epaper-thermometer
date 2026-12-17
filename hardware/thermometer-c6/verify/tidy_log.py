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

`check` is why the blockers are data and not prose. A forced detour is only
forced while the copper that forces it stays put. `check` looks for each via,
track and part where the entry says it was: all found means the entry STANDS
and the attempt is not worth repeating; any moved or gone means RETRY, and
the line names which. A `rule` blocker always stands; it is there to be read.
An entry followed by a later "kept" entry for the same item reads DONE.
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
        res = [stands(b, state) for b in e["blockers"]]
        gone = [d for ok, d in res if not ok]
        testable = [b for b in e["blockers"] if "rule" not in b]
        if gone:
            verdict = "RETRY"
        elif testable or e["blockers"]:
            verdict = "STANDS"
        else:
            verdict = "RETRY"    # nothing recorded to stand on
        print(f"{verdict:6} {e['item']:14} ({e['date']}, {e['commit']}) "
              f"{e['goal']}")
        for d in gone:
            print(f"       moved or gone: {d}")
        if not e["blockers"]:
            print("       no blocker recorded")


if __name__ == "__main__":
    main()
