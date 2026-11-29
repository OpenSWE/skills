#!/usr/bin/env python3
"""Keep an advisor's loop alive from outside its harness.

ADVISOR.md makes the advisor's whole life one turn. Models end turns early
anyway, and of the sixteen harnesses the skill launches, three cannot gate a
turn end at all and the rest each do it differently, so this runs beside the
advisor instead: planted in its pane before the agent starts, it watches the
advisor through mux.py and re-prompts every turn that ends while the advisor
still holds an `*-advisor` name. The worker ends the advisor by clearing that
name (`mux.py stop <advisor>`), and so can the user.

Usage: python3 watchdog.py <advisor-id>    (from the advisor pane's own shell, backgrounded)
"""
import json
import sys
import time
from pathlib import Path

import mux

LOG = Path.home() / "Library/Logs/super-advisor.log"
SKILL = Path(__file__).absolute().parent.parent / "ADVISOR.md"   # the skill root, one level above scripts/, wherever the skill is installed
MAX_BLOCKS, WINDOW_S, GRACE_S, START_S = 8, 3600, 10, 300
REASON = (f"Re-read {SKILL} first, then resume. Your loop has not met its end condition, "
          "so this turn may not end: start the next pass from `mux.py get` and continue.")


def state(pane):
    """(name, status, turn) of the advisor; ("", "gone", -1) once it is gone. turn rises each time a turn ends."""
    try:
        g = mux.backend().get(pane)
        return g["name"], g["state"], g["turn"]
    except Exception:   # nothing here may raise
        return "", "gone", -1


def log(pane, action, blocks=0):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as fh:
            fh.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "unix": int(time.time()),
                                 "pane": pane, "action": action, "blocks": blocks},
                                separators=(",", ":")) + "\n")
    except OSError:
        pass


def main(pane):
    m = mux.backend()
    def advisor(name):
        """Exit once the pane no longer holds an advisor's name: the end signal."""
        if not name.endswith("-advisor"):
            log(pane, "allowed-end")
            raise SystemExit(0)

    # Planted before the agent starts, so the pane holds no agent yet and every
    # call errors at once; give the advisor START_S seconds to register.
    for _ in range(START_S):
        if state(pane)[0].endswith("-advisor"):
            break
        time.sleep(1)
    else:
        log(pane, "no-advisor")
        m.notify("Advisor unwatched", f"Pane {pane} held no *-advisor name after {START_S} s; its loop has no watchdog.")
        return

    last = 0   # no turn has ended yet: the tool reports nothing (-1), or 0
    blocks = []   # times of this process's re-prompts: the cap counts these, so it holds when the log cannot be written
    while True:
        m.wait(pane, ("working", "blocked"), 60000)
        m.wait(pane, (), 60000)
        name, status, turn = state(pane)
        advisor(name)
        if status == "blocked":          # a dialog is the user's; wait it out
            time.sleep(5)
            continue
        if turn <= last:                 # nothing new since the last pass
            continue
        time.sleep(GRACE_S)              # a user may be typing, or stopping it, after an Esc
        name, status2, turn2 = state(pane)
        advisor(name)
        if turn2 != turn or status2 == "working":
            continue
        last = turn
        blocks = [t for t in blocks if t > time.time() - WINDOW_S]
        n = len(blocks)
        if n >= MAX_BLOCKS:
            log(pane, "allowed-cap", n)
            m.notify("Advisor released", f"{name} ended early {n}x in an hour; its worker is now unwatched.")
            return
        blocks.append(time.time())
        log(pane, "blocked", n + 1)
        m.prompt(pane, REASON)


if __name__ == "__main__":
    main(sys.argv[1])
