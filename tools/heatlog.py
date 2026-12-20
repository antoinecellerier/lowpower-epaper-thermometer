#!/usr/bin/env python3
"""Decode the heating log, and replay it through the real controller.

`history.py backup` saves the log next to the archive, as <name>-heat.bin. The
format is src/heat/HeatLog.h, which must change with this file.

    heatlog.py show FILE                 # what happened, per run between power losses
    heatlog.py days FILE                 # hours of heat per day, as on the panel
    heatlog.py csv FILE > out.csv        # one row per decision or event
    heatlog.py replay FILE               # the same decisions again?
    heatlog.py replay FILE band_c=2.0    # what another setting would have decided

A replay with other settings is fed the recorded temperatures, which those settings
would have changed. It shows how they react, not how warm the room would have been.
It starts where the controller did, with a power-on: decisions whose beginning is
missing, overwritten or lost to a restart loop, are left out and counted.
"""
import argparse
import collections
import csv
import datetime as dt
import os
import struct
import subprocess
import sys

import history

SECTOR, SLOT = 4096, 16
MAGIC, FORMAT = 0x474C5448, 2
T_SECTOR, T_DECISION, T_EVENT = 1, 2, 3
HEAD = struct.Struct("<BBIIIH")
DECISION = struct.Struct("<BBIhHHBBH")
EVENT = struct.Struct("<BBI8sH")

# heat_order_name(), heat_order_heats() and radio_result_name() in src/heat.
ORDERS = ("none", "on", "off", "level", "off again", "on keep-alive", "off keep-alive")
HEATS = ("on", "level", "on keep-alive")
RESULTS = ("ok", "no radio", "bad request", "registers wrong", "duty limit", "buffer not loaded", "not sent",
           "stuck in transmit")
# HEAT_ORDER_HOLDS_S: how long a receiver follows an order when no other comes.
ORDER_HOLDS_S = 3600
# GAP_S in HeatHistory.cpp: decisions are at most a cycle apart, so a longer
# silence is a gap in the log.
GAP_S = 3600
LIMITS = ("", "holding eco", "retrying", "?")
WAKES = ("reset", "temperature", "timer", "gpio")  # WakeCode in include/Display.h
EVENTS = {1: "restart", 2: "build", 3: "targets", 4: "schedule", 5: "setting", 6: "clock", 7: "target",
          8: "sensor", 9: "shutdown", 10: "resumed"}
# pi_config_fields() in src/heat/PiController.h: the same names in the same order.
PI_SETTINGS = ("cycle_s", "min_on_s", "min_off_s", "band_c", "integral_s", "full_percent", "max_full_s",
               "progress_c", "max_total_s", "retry_s", "cooled_c", "eco_percent")
# esp_reset_reason_t
RESETS = {1: "power-on", 3: "software", 4: "panic", 5: "interrupt watchdog", 6: "task watchdog",
          7: "watchdog", 9: "brownout", 11: "usb", 12: "jtag"}


def _name(table, i):
    if isinstance(table, dict):
        return table.get(i, f"#{i}")
    return table[i] if i < len(table) else f"#{i}"


def _event_fields(kind, d):
    """The settings keep the controller's own units, for the replay."""
    if kind == "restart":
        return dict(reason=_name(RESETS, d[0]), stage=d[1], state_kept=d[2],
                    pc=f"0x{struct.unpack_from('<I', d, 4)[0]:08x}")
    if kind == "build":
        return dict(git_hash=history.cstr(d))
    if kind == "targets":
        c, e, m, period = struct.unpack("<hhhH", d)
        return dict(comfort=c / 100, eco=e / 100, max=m / 100, sample_s=period)
    if kind == "schedule":
        start, end, real = struct.unpack_from("<HHB", d)
        return dict(start_min=start, end_min=end, real_address=real)
    if kind == "setting":
        value = struct.unpack_from("<f", d, 4)[0]
        return {_name(PI_SETTINGS, d[0]): int(value) if value.is_integer() else float(f"{value:.7g}")}
    if kind == "clock":
        return dict(offset_ms=struct.unpack("<q", d)[0])
    if kind == "target":
        target, held = struct.unpack_from("<hh", d)
        return dict(target=target / 100, held=held / 100)
    if kind == "sensor":
        return dict(chip_id=f"0x{d[0]:02x}")
    return {}


class HeatLog:
    """Records in the order they were written, each a dict with `run`, `clock_s`,
    `kind` and `time` (unix seconds, None before the clock was first set)."""

    def __init__(self, blob):
        self.records, self.bad, self.other_formats = [], 0, 0
        sectors = []
        for s in range(0, len(blob) - SECTOR + 1, SECTOR):
            t, fmt, magic, seq, _, crc = HEAD.unpack_from(blob, s)
            if t != T_SECTOR or magic != MAGIC or crc != history.crc16(blob[s:s + SLOT - 2]):
                continue
            if fmt != FORMAT:
                self.other_formats += 1
                continue
            sectors.append((seq, s))
        for _, s in sorted(sectors):
            for off in range(s + SLOT, s + SECTOR, SLOT):
                self._record(blob[off:off + SLOT])
        self._runs()
        self._times()

    def _record(self, raw):
        if raw == b"\xff" * SLOT:
            return
        if struct.unpack_from("<H", raw, SLOT - 2)[0] != history.crc16(raw[:SLOT - 2]):
            self.bad += 1
            return
        if raw[0] == T_DECISION:
            _, f, clock, centi, on_s, integral, awake, order, _ = DECISION.unpack(raw)
            self.records.append(dict(
                kind="decision", clock_s=clock, temp=centi / 100 if f & 4 else None, on=f & 1, cycle=f >> 1 & 1,
                limit=f >> 3 & 3, redraw_before=f >> 5 & 1, wake=f >> 6 & 3, on_s=on_s, integral=integral / 65535,
                awake_before_s=awake / 10, order_before=order >> 4, result_before=order & 15))
        elif raw[0] == T_EVENT:
            _, k, clock, data, _ = EVENT.unpack(raw)
            kind = _name(EVENTS, k)
            self.records.append(dict(kind=kind, clock_s=clock, **_event_fields(kind, data)))

    def _runs(self):
        """The clock restarts with each power loss, and with nothing else. A pause of the log
        may hide one. The settings and the clock, if set, are logged again after it."""
        run, last = 0, None
        for r in self.records:
            if last is not None and (r["clock_s"] < last or r.get("reason") == "power-on" or r["kind"] == "resumed"):
                run += 1
            r["run"], last = run, r["clock_s"]

    def _times(self):
        """From the last clock offset, or for records before any, the first one."""
        for run in {r["run"] for r in self.records}:
            rows = [r for r in self.records if r["run"] == run]
            offset = next((r["offset_ms"] for r in rows if r["kind"] == "clock"), None)
            for r in rows:
                offset = r["offset_ms"] if r["kind"] == "clock" else offset
                r["time"] = None if offset is None else r["clock_s"] + offset / 1000


def _fields(r):
    """What a record says, without where it is."""
    return {k: v for k, v in r.items() if k not in ("kind", "clock_s", "run", "time")}


def load(path):
    with open(path, "rb") as f:
        return HeatLog(f.read())


def _iso(t):
    return "" if t is None else dt.datetime.fromtimestamp(t).isoformat(" ", "seconds")


# --- commands ----------------------------------------------------------------

def cmd_show(args):
    log = load(args.file)
    note = [f"{len(log.records)} records"]
    note += [f"{log.bad} damaged"] if log.bad else []
    note += [f"{log.other_formats} sectors of another format"] if log.other_formats else []
    print(", ".join(note))
    for run in sorted({r["run"] for r in log.records}):
        rows = [r for r in log.records if r["run"] == run]
        steps = [r for r in rows if r["kind"] == "decision"]
        span = rows[-1]["clock_s"] - rows[0]["clock_s"]
        print(f"\nrun {run}: {_iso(rows[0]['time']) or '(no clock)'} .. {_iso(rows[-1]['time'])}, {span / 86400:.1f} days")
        seen, settings = {}, {}
        for i, r in enumerate(rows):
            if r["kind"] in ("decision", "clock", "target"):
                continue
            if r["kind"] == "setting":
                settings.update(_fields(r))
                nxt = rows[i + 1] if i + 1 < len(rows) else None
                if nxt and nxt["kind"] == "setting" and nxt["clock_s"] == r["clock_s"]:
                    continue  # one line for those logged together
                r, detail = dict(r, kind="control"), " ".join(f"{k}={v}" for k, v in settings.items())
            else:
                detail = " ".join(f"{k}={v}" for k, v in _fields(r).items())
            if r["kind"] in ("restart", "sensor", "shutdown", "resumed") or seen.get(r["kind"]) != detail:
                print(f"  {_iso(r['time']) or '+%ds' % r['clock_s']:19}  {r['kind']}: {detail}")
            seen[r["kind"]] = detail
        if not steps or not span:
            continue
        # A rate only from a day or more; otherwise the plain counts.
        days = max(span / 86400, 1)
        heated = sum(heat_per_day(rows).values()) * 3600
        sent = [r for r in steps if r["order_before"]]
        failed = collections.Counter(_name(RESULTS, r["result_before"]) for r in sent if r["result_before"])
        temps = [r["temp"] for r in steps if r["temp"] is not None]
        heat = f"heat sent {100 * heated / span:.0f} % of the time" if rows[-1]["time"] else "no clock for the heat"
        print(f"  {heat}; "
              + (f"{min(temps):.2f} to {max(temps):.2f} C" if temps else "no good reading"))
        print(f"  {'per day' if span >= 86400 else 'in all'}: {len(steps) / days:.0f} decisions, {sum(r['redraw_before'] for r in steps) / days:.0f} redraws, "
              f"{len(sent) / days:.0f} orders, {sum(r['awake_before_s'] for r in steps) / days:.0f} s awake")
        if failed:
            print("  orders not sent: " + ", ".join(f"{n} {k}" for k, n in failed.items()))


def heat_per_day(records, until=None, last_order=("none", 0)):
    """{date: hours} of heat by local day, from the orders the radio did send. `until`
    and `last_order`: unix time of the reading and what was sent after the last record,
    which no record holds. Days without any record are left out."""
    steps = [r for r in records if r["kind"] in ("decision", "restart", "resumed", "shutdown")]
    hours, on, told = {}, False, 0
    for i, r in enumerate(steps):
        a, b = steps[i - 1] if i else None, steps[i + 1] if i + 1 < len(steps) else None
        if a and a["run"] != r["run"]:
            on = False
        if r["kind"] != "decision" or r["time"] is None:
            continue
        if a and a["kind"] == "resumed" and r["order_before"] and r["result_before"] == 0:
            # Sent during the pause, at this time at the latest.
            on, told = _name(ORDERS, r["order_before"]) in HEATS, r["time"]
        if b is None:
            if until is None:
                continue
            end, (order, result) = until, last_order
        elif b["run"] != r["run"]:
            continue  # nobody knows what the heater did since
        elif b["kind"] == "decision":
            end, order, result = b["time"], _name(ORDERS, b["order_before"]), b["result_before"]
        else:
            end, order, result = b["time"], "none", 0
        if order != "none" and result == 0:
            on, told = order in HEATS, r["time"]
        end = min(end, r["time"] + GAP_S)
        heated = min(end, told + ORDER_HOLDS_S) if on else r["time"]
        at = r["time"]
        while at < end:  # cut at midnight
            day = dt.datetime.fromtimestamp(at)
            midnight = dt.datetime.combine(day.date() + dt.timedelta(days=1), dt.time()).timestamp()
            stop = min(end, midnight)
            hours[day.date()] = hours.get(day.date(), 0) + max(0, min(stop, heated) - at) / 3600
            at = stop
    return hours


def cmd_days(args):
    for day, h in sorted(heat_per_day(load(args.file).records).items()):
        print(f"{day}  {h:5.2f} h")


CSV = ["run", "clock_s", "time", "kind", "temp_c", "target_c", "held_c", "on", "cycle_start", "on_s", "integral", "limit",
       "wake", "order_before", "result_before", "redraw_before", "awake_before_s", "detail"]


def cmd_csv(args):
    w = csv.writer(sys.stdout)
    w.writerow(CSV)
    target = held = ""
    for r in load(args.file).records:
        head = [r["run"], r["clock_s"], _iso(r["time"]), r["kind"]]
        if r["kind"] == "decision":
            w.writerow(head + ["" if r["temp"] is None else f"{r['temp']:.2f}", target, held, r["on"], r["cycle"], r["on_s"],
                               f"{r['integral']:.4f}", LIMITS[r["limit"]], WAKES[r["wake"]],
                               _name(ORDERS, r["order_before"]), _name(RESULTS, r["result_before"]),
                               r["redraw_before"], r["awake_before_s"], ""])
            continue
        target, held = r.get("target", target), r.get("held", held)
        w.writerow(head + [""] * 13 + [" ".join(f"{k}={v}" for k, v in _fields(r).items())])


# The targets a replay may change besides the controller's settings.
TARGETS = ("comfort", "eco", "max")


def replay(log, override, program):
    """(decisions, different, first different record, logged and replayed cycle on-time)."""
    unknown = set(override) - set(PI_SETTINGS) - set(TARGETS)
    if unknown:
        raise SystemExit(f"no such setting: {', '.join(sorted(unknown))}; there are "
                         + ", ".join(PI_SETTINGS + TARGETS))
    lines, steps, cfg, target, known = [], [], {}, None, False
    for r in log.records:
        k = r["kind"]
        if k == "restart" and not r["state_kept"]:
            lines.append("reset")
            known = True
        elif k == "resumed":
            known = False
        elif k in ("targets", "schedule", "setting"):
            got = _fields(r)
            cfg.update(got)
            if k == "setting":
                (name, value), = got.items()
                if name in PI_SETTINGS:
                    lines.append(f"set {name} {override.get(name, value)!r}")
        elif k == "target":
            target = r["target"]
        elif k == "decision" and known and target is not None and all(n in cfg for n in PI_SETTINGS + ("eco",)):
            use = {**cfg, **override}
            # The schedule's own target at the time, with another value if one is given.
            asked = use["comfort"] if target == cfg["comfort"] else use["eco"] if target == cfg["eco"] else target
            temp = "nan" if r["temp"] is None else f"{r['temp']:.2f}"
            lines.append(f"step {r['clock_s']} {temp} {asked:.2f} {use['eco']:.2f} {use['max']:.2f} "
                         f"{max(use['comfort'], use['eco']):.2f}")
            steps.append(r)
    out = subprocess.run([program], input="\n".join(lines) + "\n", capture_output=True, text=True, check=True).stdout
    got = [line.split() for line in out.splitlines()]
    if len(got) != len(steps):
        raise SystemExit(f"replay gave {len(got)} decisions for {len(steps)}")
    different, first, logged, replayed = 0, None, 0, 0
    for r, (on, cycle, on_s, limit, integral) in zip(steps, got):
        same = ((int(on), int(cycle), int(on_s), int(limit)) == (r["on"], r["cycle"], r["on_s"], r["limit"])
                and abs(float(integral) - r["integral"]) < 2e-5)
        if not same:
            different += 1
            first = first or r
        logged += r["on_s"] if r["cycle"] else 0
        replayed += int(on_s) if int(cycle) else 0
    return len(steps), different, first, logged, replayed


def cmd_replay(args):
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "heattest")
    subprocess.run(["make", "-s", "-C", here, "build/replay"], check=True)
    override = {k: float(v) if "." in v else int(v) for k, v in (a.split("=", 1) for a in args.setting)}
    log = load(args.file)
    n, different, first, logged, replayed = replay(log, override, os.path.join(here, "build", "replay"))
    print(f"{n} decisions, {different} different"
          + (f", the first at {_iso(first['time']) or first['clock_s']}" if first else ""))
    left_out = sum(r["kind"] == "decision" for r in log.records) - n
    if left_out:
        print(f"{left_out} decisions left out: the log does not hold the start of that run")
    print(f"heat decided: {logged / 3600:.1f} h logged, {replayed / 3600:.1f} h replayed")
    return 1 if different and not override else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name, func in (("show", cmd_show), ("days", cmd_days), ("csv", cmd_csv), ("replay", cmd_replay)):
        s = sub.add_parser(name)
        s.add_argument("file")
        s.set_defaults(func=func)
        if name == "replay":
            s.add_argument("setting", nargs="*", help="name=value, " + ", ".join(PI_SETTINGS + TARGETS))
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
