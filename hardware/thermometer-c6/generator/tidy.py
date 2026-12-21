#!/usr/bin/env python3
"""Run the trace tidier's passes in rounds until a round changes nothing.

    python3 generator/tidy.py [--rounds N]

One round is: join the signal polylines that meet end to end, pack the
signal lanes, shorten the signal tracks, the GND tracks, the stitch vias and
the signal vias (generator/straighten.py); from the second round on, widen the F.Cu GND
tracks that hold the most resistance. The passes run in a scratch copy,
out/tidy/work/; copper comes back to the project after each pass that ends
on a clean gate, the rendered boards at the end. Each pass prints one line as it ends; its full
output is in out/tidy/round<R>-<pass>.log.

Exit status:
  0  every pass of a round changed nothing (converged)
  1  a pass failed or ran past PASS_TIMEOUT; its log says why
  2  loop: a pass changed the copper back to a state seen earlier
  3  the round cap was reached while copper was still changing

Every accepted move lowers one score (straighten.py: track cost less pour
depth), so a loop means a bug in one of the moves. Read the logs of the
rounds it names.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)
LOGS = os.path.join(PROJECT, "out", "tidy")
WORK = os.path.join(LOGS, "work")
BEST = os.path.join(LOGS, "pour_best.json")
COPPER = ("generator/pcb_routes.py", "generator/pcb_layout.py")
SOURCES = COPPER + ("verify/tidy_rejected.json",)
BOARDS = ("thermometer-c6.kicad_pcb", "out/2layer/thermometer-c6.kicad_pcb")
PASSES = [("join", ["--join"]), ("pack", ["--pack"]), ("signal", []),
          ("gnd", ["--layout"]),
          ("stitch", ["--vias"]), ("sigvias", ["--sigvias"])]
LAST = [("widen", ["--widen"])]     # once the shorter tracks have settled
PASS_TIMEOUT = 3600   # s; a pass is a few minutes, a hung one is a bug
# summary lines worth one line on the console
SUMMARY = re.compile(r"^(moves:|track length:|moved \d+ vias)")


def state():
    h = hashlib.sha1()
    for f in COPPER:
        h.update(open(os.path.join(WORK, f), "rb").read())
    return h.hexdigest()[:12]


def make_work():
    """A scratch copy of what the passes read and write, so a run that is
    killed or fails leaves the project as it was."""
    shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK)
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "*.tmp")
    for sub in ("generator", "verify", "local.pretty"):
        shutil.copytree(os.path.join(PROJECT, sub), os.path.join(WORK, sub),
                        ignore=skip)
    for sub in ("", "out", os.path.join("out", "2layer")):
        top = os.path.join(PROJECT, sub)
        os.makedirs(os.path.join(WORK, sub), exist_ok=True)
        for name in os.listdir(top) if os.path.isdir(top) else ():
            f = os.path.join(top, name)
            if os.path.isfile(f) and not name.startswith("~") and (
                    sub == "out" or name in ("Makefile", "fp-lib-table",
                                             "sym-lib-table")
                    or name.startswith("thermometer-c6.kicad_")):
                shutil.copy2(f, os.path.join(WORK, sub, name))


def read(top, names):
    return {n: open(os.path.join(top, n), "rb").read() for n in names
            if os.path.exists(os.path.join(top, n))}


def copy_back(names, had):
    """Take the working copy's files into the project, each whole or not at
    all, unless a source changed there since the run read it."""
    if read(PROJECT, SOURCES) != had:
        print("tidy: the project's copper sources changed while this ran; "
              f"nothing copied back, the result is in "
              f"{os.path.relpath(WORK, PROJECT)}")
        sys.exit(1)
    for n, data in read(WORK, names).items():
        tmp = os.path.join(PROJECT, n) + ".tmp"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, os.path.join(PROJECT, n))
    return read(PROJECT, SOURCES)


def main():
    rounds = 5
    if "--rounds" in sys.argv:
        rounds = int(sys.argv[sys.argv.index("--rounds") + 1])
    os.makedirs(LOGS, exist_ok=True)
    had = read(PROJECT, SOURCES)
    make_work()
    if os.path.exists(BEST):
        os.remove(BEST)
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", TIDY_POUR_BEST=BEST)
    history = [(state(), "start")]
    code = 3
    for r in range(1, rounds + 1):
        changed = False
        for name, args in PASSES + (LAST if r > 1 or rounds == 1 else []):
            log = os.path.join(LOGS, f"round{r}-{name}.log")
            t0 = time.time()
            try:
                with open(log, "w") as f:
                    p = subprocess.run(
                        [sys.executable,
                         os.path.join(WORK, "generator", "straighten.py"),
                         *args], cwd=WORK, env=env, stdout=f,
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
                  f" {time.time() - t0:4.0f} s | " + " | ".join(lines),
                  flush=True)
            if status:
                print(f"tidy: pass {name} failed ({status}), "
                      f"see {os.path.relpath(log, PROJECT)}")
                sys.exit(1)
            had = copy_back(SOURCES, had)       # the pass ended on a gate
            if moved and any(now == h for h, _ in history):
                first = next(lab for h, lab in history if h == now)
                print(f"tidy: LOOP, round {r} {name} put the copper back to "
                      f"its state after {first}; logs in out/tidy/")
                sys.exit(2)
            history.append((now, f"round {r} {name}"))
        if not changed:
            print(f"tidy: converged, round {r} changed nothing")
            code = 0
            break
    else:
        print(f"tidy: still changing after {rounds} rounds; rerun or raise "
              f"--rounds after reading out/tidy/")
    copy_back(BOARDS, had)
    print("tidy: both rendered boards replaced; reload them if KiCad has "
          "them open")
    sys.exit(code)


if __name__ == "__main__":
    main()
