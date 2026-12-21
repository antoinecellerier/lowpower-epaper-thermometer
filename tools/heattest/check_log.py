#!/usr/bin/env python3
"""Assert that tools/heatlog.py reads what the firmware's writer wrote, and that the
controller decides the same again from it. Usage: check_log.py IMAGE TRUTH REPLAY
Or only that it counts the same hours of heat per day: check_log.py --days IMAGE DAYS
Or only how many in all: check_log.py --hours IMAGE HOURS
Or that every setting is read back whole: check_log.py --settings IMAGE TRUTH REPLAY"""
import csv
import datetime as dt
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
import heatlog  # noqa: E402
import history  # noqa: E402

START = 1797764400  # wall0 in test_log.cpp


def check(ok, what):
    if not ok:
        raise SystemExit("FAIL check_log.py: " + what)


def table(name):
    with open(os.path.join(HERE, "..", "..", name)) as f:
        rows = [[c.strip() for c in line.split(",")] for line in f if line.strip() and not line.startswith("#")]
    return {r[0]: r[1:] for r in rows}


def check_days(image, path):
    """`path`: days ago, hours x 10, as the firmware read them at the end of the run."""
    os.environ["TZ"] = "CET-1"
    time.tzset()
    log = heatlog.load(image)
    mine = heatlog.heat_per_day(log.records)
    today = max(mine)
    rows = [(today - dt.timedelta(days=int(ago)), int(tenths) / 10) for ago, tenths in csv.reader(open(path))]
    check(len(rows) >= 6, f"{len(rows)} days")
    for day, hours in rows:
        # The last record's own order is in no record yet: up to a cycle today.
        slack = 0.3 if day == today else 0.051
        check(day in mine and abs(mine[day] - hours) <= slack, f"{day}: {hours} h on the panel, {mine.get(day)} here")
    print(f"days       {len(rows)} days, the same heat on the panel as from heatlog.py, {sum(h for _, h in rows):.1f} h in all")


def check_hours(image, hours):
    got = sum(heatlog.heat_per_day(heatlog.load(image).records).values())
    check(abs(got - float(hours)) < 0.01, f"{image}: {got:.2f} hours of heat, not {hours}")


def check_settings(image, truth, program):
    """`truth`: name and value of each setting the firmware's writer was given."""
    want = [(n, float(v)) for n, v in (line.split() for line in open(truth))]
    run = lambda text: subprocess.run([program], input=text, capture_output=True, text=True, check=True).stdout
    check(tuple(run("fields\n").split()) == heatlog.PI_SETTINGS, "heatlog.PI_SETTINGS is not pi_config_fields()")
    got = {}
    for r in heatlog.load(image).records:
        if r["kind"] == "setting":
            got.update(heatlog._fields(r))
    check(list(got) == [n for n, _ in want], f"settings {list(got)}")
    for n, v in want:
        check(abs(got[n] - v) <= abs(v) * 1e-6, f"{n}: {got[n]} read back, {v} written")
    # And the replay is given them whole.
    fed = run("".join(f"set {n} {got[n]!r}\n" for n, _ in want) + "config\n").split("\n")
    check([(n, float(v)) for n, v in (line.split() for line in fed if line)] == want, f"replay: {fed}")
    print(f"settings   {len(want)} read back whole, by the decoder and the replay")


def main(image, truth, program):
    log = heatlog.load(image)
    restarts = {(r["run"], r["clock_s"]) for r in log.records if r["kind"] == "restart"}
    steps = {(r["run"], r["clock_s"]): r for r in log.records if r["kind"] == "decision"}
    check(not log.bad, "damaged")
    run, last, logged, logged_at, pending = 0, -1, 0, 0, ("none", 0)
    for t, wall, ok, centi, on, on_s, limit, integral, order, result in csv.reader(open(truth)):
        t = int(t)
        run += t < last
        last = t
        if (run, t) in restarts:  # what was sent just before is forgotten
            pending = ("none", 0)
        r = steps.get((run, t))
        if r is None:  # nothing new within a minute: left out, its order goes to the next
            check(0 <= t - logged_at < 60 and pending == ("none", 0), f"no record at {t}")
            pending = (order, int(result))
            continue
        logged_at = t
        logged += 1
        want = (int(on), int(on_s), int(limit), int(centi) if ok == "1" else None)
        got = (r["on"], r["on_s"], r["limit"], None if r["temp"] is None else round(r["temp"] * 100))
        check(got == want, f"at {t}: {got}, not {want}")
        check(abs(r["integral"] - float(integral)) < 1e-5, f"integral at {t}")
        sent = (heatlog.ORDERS[r["order_before"]], r["result_before"])
        check(sent == pending, f"order before {t}: {sent}, not {pending}")
        pending = (order, int(result))
        if wall != "-1":
            # Off by as much as the clock may drift before it is logged again
            # (HEAT_LOG_CLOCK_MS), and the rounding to whole seconds.
            check(abs(r["time"] - START - int(wall)) <= 31.5, f"dated {r['time'] - START - int(wall)} s off at {t}")
    check(logged == len(steps) and logged > 2000, f"{logged} of {len(steps)} decisions matched")

    kinds = [r["kind"] for r in log.records]
    check(kinds.count("restart") == 3 and log.records[-1]["run"] == 1, "two power-ons and a panic")
    check([r["reason"] for r in log.records if r["kind"] == "restart"] == ["power-on", "panic", "power-on"], "reasons")
    check([r["state_kept"] for r in log.records if r["kind"] == "restart"] == [0, 1, 0], "state kept")
    check({r["chip_id"] for r in log.records if r["kind"] == "sensor"} == {"0x3b"}, "chip identity")
    check({r["git_hash"] for r in log.records if r["kind"] == "build"} == {"0123456+"}, "build")
    check(kinds.count("targets") >= 14, "settings every day")

    check_days(image, truth + ".days")

    n, different, first, _, _ = heatlog.replay(log, {}, program)
    check(n == logged and different == 0, f"replay: {different} of {n} decisions differ, first {first}")
    check(heatlog.replay(log, {"band_c": 3.0}, program)[1] > 100, "another setting changes nothing")
    for target in ("comfort", "eco"):
        check(heatlog.replay(log, {target: 12.0}, program)[1] > 100, f"another {target} target changes nothing")

    # Both firmwares must find the archive, and no app may reach the heating log.
    plain, heat = table("partitions.csv"), table("partitions-heat.csv")
    for name in ("nvs", "phy_init", "history", "coredump"):
        check(plain[name] == heat[name], f"{name} moved between the partition tables")
    check(plain["factory"][2] == heat["factory"][2], "factory moved between the partition tables")
    check(history.history_partition()[0] == 0x10000, "history moved")
    print(f"log        {logged} decisions read back, {len(log.records) - logged} events; replay: 0 different")


if __name__ == "__main__":
    {"--days": check_days, "--hours": check_hours, "--settings": check_settings}.get(sys.argv[1], lambda *_: main(*sys.argv[1:]))(*sys.argv[2:])
