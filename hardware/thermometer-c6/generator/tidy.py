#!/usr/bin/env python3
"""Run the trace tidier's passes in rounds until a round changes nothing.

    python3 generator/tidy.py [--rounds N]

One round is: pack the signal lanes, shorten the signal tracks, the GND
tracks, the stitch vias and the signal vias, then the signal tracks again
(generator/straighten.py). Each pass prints one line as it ends; its full
output is in out/tidy/round<R>-<pass>.log.

Exit status:
  0  every pass of a round changed nothing (converged)
  1  a pass failed or ran past PASS_TIMEOUT; its log says why
  2  loop: a pass changed the copper back to a state seen earlier
  3  the round cap was reached while copper was still changing

Every accepted move lowers the cost (length plus a price per corner) or, for
a pack move, keeps the cost and moves a run away from the board centre, so a
loop means a bug in one of the moves. Read the logs of the rounds it names.
"""
import hashlib
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
FILES = [os.path.join(HERE, f) for f in ("pcb_routes.py", "pcb_layout.py")]
LOGS = os.path.join(PROJECT, "out", "tidy")
PASSES = [("pack", ["--pack"]), ("signal", []), ("gnd", ["--layout"]),
          ("stitch", ["--vias"]), ("sigvias", ["--sigvias"]),
          ("signal2", [])]
PASS_TIMEOUT = 3600   # s; a pass is a few minutes, a hung one is a bug
# summary lines worth one line on the console
SUMMARY = re.compile(r"^(moves:|track length:|moved \d+ vias)")


def state():
    h = hashlib.sha1()
    for f in FILES:
        h.update(open(f, "rb").read())
    return h.hexdigest()[:12]


def main():
    rounds = 5
    if "--rounds" in sys.argv:
        rounds = int(sys.argv[sys.argv.index("--rounds") + 1])
    os.makedirs(LOGS, exist_ok=True)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    history = [(state(), "start")]
    for r in range(1, rounds + 1):
        changed = False
        for name, args in PASSES:
            log = os.path.join(LOGS, f"round{r}-{name}.log")
            try:
                with open(log, "w") as f:
                    p = subprocess.run(
                        [sys.executable, os.path.join(HERE, "straighten.py"),
                         *args], cwd=PROJECT, env=env, stdout=f,
                        stderr=subprocess.STDOUT, timeout=PASS_TIMEOUT)
                status = p.returncode
            except subprocess.TimeoutExpired:
                status = "timeout"
            lines = [ln.strip() for ln in open(log)
                     if SUMMARY.match(ln.strip())]
            now = state()
            moved = now != history[-1][0]
            changed |= moved
            print(f"round {r} {name:8} {'changed' if moved else 'no change':9}"
                  " | " + " | ".join(lines), flush=True)
            if status:
                print(f"tidy: pass {name} failed ({status}), "
                      f"see {os.path.relpath(log, PROJECT)}")
                sys.exit(1)
            if moved and any(now == h for h, _ in history):
                first = next(lab for h, lab in history if h == now)
                print(f"tidy: LOOP, round {r} {name} put the copper back to "
                      f"its state after {first}; logs in out/tidy/")
                sys.exit(2)
            history.append((now, f"round {r} {name}"))
        if not changed:
            print(f"tidy: converged, round {r} changed nothing")
            return
    print(f"tidy: still changing after {rounds} rounds; rerun or raise "
          f"--rounds after reading out/tidy/")
    sys.exit(3)


if __name__ == "__main__":
    main()
