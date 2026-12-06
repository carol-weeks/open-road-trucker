#!/usr/bin/env python3
# Read Open Road Trucker's window through AT-SPI, the way Linda does, and
# play a little: new game, job board, take a job, drive with the keys.
# Run by tests/atspi_check.sh on a hidden screen with a private bus.
import os, subprocess, sys, time
import pyatspi

problems = []
LOG = os.environ["OPEN_ROAD_TRUCKER_SPEECH_LOG"]


def app():
    for _ in range(60):
        d = pyatspi.Registry.getDesktop(0)
        for a in d:
            if a and a.name in ("open-road-trucker", "Open Road Trucker"):
                return a
        time.sleep(0.5)
    sys.exit("The game never appeared on the accessibility bus")


def walk(acc, role):
    out = []
    try:
        if acc.getRoleName() == role and acc.getState().contains(pyatspi.STATE_SHOWING):
            out.append(acc)
        for c in acc:
            out += walk(c, role)
    except Exception:  # noqa: BLE001
        pass
    return out


def names(a, role):
    return [x.name for x in walk(a, role)]


def press(a, start):
    for b in walk(a, "button"):
        n = b.name
        if n.startswith(start):
            b.queryAction().doAction(0)
            time.sleep(1)
            return n
    problems.append(f"no button starting {start!r}; buttons: {names(a, 'button')}")
    return None


def key(*args):
    subprocess.run(["xdotool"] + list(args), check=False)


def said():
    try:
        return open(LOG).read().splitlines()
    except OSError:
        return []


a = app()
print("Title: headings", names(a, "heading"), "buttons", names(a, "button"))
press(a, "New game")
print("Town: headings", names(a, "heading"))
print("  buttons", names(a, "button"))
press(a, "Job board")
jobs = names(a, "button")
print("Job board:", jobs[:2], "...")
for j in walk(a, "button"):
    if "too heavy" not in j.name and j.name != "Back to town":
        j.queryAction().doAction(0)
        break
time.sleep(1)
print("Job:", names(a, "heading"), [x for x in names(a, "label") if "gallons" in x])
press(a, "Take this job")
time.sleep(1)
print("Driving: headings", names(a, "heading"))
focused = [x for x in walk(a, "button") if x.getState().contains(pyatspi.STATE_FOCUSED)]
print("  focused:", [f.name for f in focused])
if not focused:
    problems.append("nothing focused on the driving screen")
key("keydown", "Up"); time.sleep(8); key("keyup", "Up")
key("key", "s"); time.sleep(0.5)
key("key", "i"); time.sleep(0.5)
key("key", "Left"); time.sleep(0.5)
key("key", "c"); time.sleep(0.5)
status = [x for x in names(a, "label") if "mph" in x]
print("  status:", status)
lines = said()
print("  last spoken:", lines[-5:])
if not any("miles per hour" in l and not l.startswith("0 ") for l in lines):
    problems.append("speed was never reported above 0")
if not any(l == "Left lane." for l in lines):
    problems.append("the lane change was not spoken")
key("key", "Escape"); time.sleep(1)
print("Pause: headings", names(a, "heading"), "buttons", names(a, "button"))
press(a, "Give up this job")
print("Back in town:", names(a, "heading")[:1])
press(a, "Save and go to the title screen")
press(a, "Quit")
if problems:
    print("PROBLEMS:\n - " + "\n - ".join(problems)); sys.exit(1)
print("SCREEN READER CHECK PASSED")
