#!/usr/bin/env python3
"""Offline self-test of watchdog.py: no Herdr, a fake `herdr` on PATH.

The fake answers `agent get` from a state file and records every other call,
so each scenario sets a state, runs the watchdog until it exits or has made
one pass, and checks what it sent.

Run: python3 watchdog_selftest.py [path/to/watchdog.py]
"""
import json, os, pathlib, subprocess, sys, tempfile, time

WD = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "watchdog.py").resolve()
HOME = pathlib.Path(tempfile.mkdtemp())
LOG = HOME / "Library" / "Logs" / "super-advisor.log"
STATE, CALLS = HOME / "state", HOME / "calls"

FAKE = HOME / "herdr"
FAKE.write_text(f"""#!/bin/sh
echo "$*" >> {CALLS}
case "$1 $2" in
  "agent get") cat {STATE}   # .next: state after this get; .next2, .next3: the ones after that
    [ -f {STATE}.next ] && mv {STATE}.next {STATE}
    [ -f {STATE}.next2 ] && mv {STATE}.next2 {STATE}.next
    [ -f {STATE}.next3 ] && mv {STATE}.next3 {STATE}.next2 ;;
  "agent wait") sleep 0.2 ;;   # the real one blocks; here every wait returns at once
esac
""")
FAKE.chmod(0o755)
ENV = dict(os.environ, HOME=str(HOME), PATH=f"{HOME}:{os.environ['PATH']}",
           PYTHONPATH=str(WD.parent), TERM_PROGRAM="herdr", HERDR_ENV="1",   # wd.py runs from HOME and imports mux
           HERDR_PANE_ID="t:p0")   # mux refuses a Herdr shell with no pane of its own (Q115); the fake knows every pane


def agent(name, status, turn, key="completion_seq"):
    """An `agent get` reply. herdr reports the turn as completion_seq, and omits it until a turn ends."""
    a = {"name": name, "agent_status": status}
    if turn:
        a[key] = turn
    return json.dumps({"result": {"agent": a}})


def run(name, status, turn, grace=0, seconds=3, cap=8, window=3600, key="completion_seq"):
    """Run the watchdog against one fixed state for a few seconds; return its
    calls (excluding get/wait and the pane check), its log actions, and whether it exited."""
    STATE.write_text(agent(name, status, turn, key))
    CALLS.write_text("")
    src = WD.read_text()
    marker = "MAX_BLOCKS, WINDOW_S, GRACE_S, START_S = 8, 3600, 10, 300"   # retuned by text: a rename must fail here, not run at production timings
    assert marker in src, f"constants line not found in {WD}"
    script = src.replace(marker, f"MAX_BLOCKS, WINDOW_S, GRACE_S, START_S = {cap}, {window}, {grace}, 2")
    (HOME / "wd.py").write_text(script)
    p = subprocess.Popen([sys.executable, str(HOME / "wd.py"), "t:p1"], env=ENV,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        p.wait(timeout=seconds); exited = True
    except subprocess.TimeoutExpired:
        p.kill(); exited = False
    calls = [l for l in CALLS.read_text().splitlines() if not l.startswith(("agent get", "agent wait", "pane get"))]
    return calls, exited


def actions():
    return [json.loads(l)["action"] for l in LOG.read_text().splitlines()] if LOG.exists() else []


def advisor_state(status, turn):
    return agent("pair-advisor", status, turn)


# 1. Planted before `agent start`: no agent yet, then an advisor registers
#    (the fake serves it from the second get onward) → the loop runs and
#    re-prompts its ended turn.
(STATE.parent / "state.next").write_text(advisor_state("idle", 1))
calls, exited = run("", "idle", 0, seconds=4)
assert not exited and any(c.startswith("agent prompt") for c in calls), calls
STATE.write_text("")   # never registers: gives up after START_S, no prompt, and tells the user
calls, exited = run("", "idle", 0, seconds=5)
assert exited and len(calls) == 1 and calls[0].startswith("notification show") and actions()[-1] == "no-advisor", (calls, actions())

# 2. Name cleared (the end signal) once running: exits without prompting.
(STATE.parent / "state.next").write_text(agent("", "idle", 3))
calls, exited = run("pair-advisor", "idle", 3)
assert exited and calls == [] and actions()[-1] == "allowed-end", (calls, actions())

# 3. Renamed to a worker's name (no -advisor suffix): same exit, no prompt.
(STATE.parent / "state.next").write_text(agent("pair", "idle", 3))
calls, exited = run("pair-advisor", "idle", 3)
assert exited and calls == [] and actions()[-1] == "allowed-end"

# 4. Advisor idle at a new turn: one re-prompt per turn, never two for the same
#    turn, logged as blocked. No turn ended yet (handoff not yet answered): no
#    re-prompt. An older herdr's `turn` field counts the same way.
LOG.unlink()
calls, exited = run("pair-advisor", "idle", 0)
assert not exited and not [c for c in calls if c.startswith("agent prompt")], calls
calls, exited = run("pair-advisor", "idle", 1, seconds=4)
sent = [c for c in calls if c.startswith("agent prompt")]
assert not exited and len(sent) == 1 and "mux.py get" in sent[0], calls
assert actions() == ["blocked"], actions()
calls, exited = run("pair-advisor", "idle", 1, key="turn")
assert not exited and len([c for c in calls if c.startswith("agent prompt")]) == 1, calls

# 5. Blocked (a dialog): never prompts.
calls, exited = run("pair-advisor", "blocked", 2)
assert not exited and not [c for c in calls if c.startswith("agent prompt")], calls

# 6. Cap: the count lives in the watchdog's memory. With the cap retuned to 1,
#    turn 1 is re-prompted and turn 2 is released with a notification; a window
#    of 0 forgets turn 1's block, so turn 2 is re-prompted too; and the cap
#    still fires when no log can be written.
def two_turns():
    """Gets: registration and pass 1's two → idle 1; every later one → idle 2."""
    for suffix in (".next", ".next2"):
        (STATE.parent / f"state{suffix}").write_text(advisor_state("idle", 1))
    (STATE.parent / "state.next3").write_text(advisor_state("idle", 2))

def prompts(calls):
    return [c for c in calls if c.startswith("agent prompt")]

LOG.write_text(""); two_turns()
calls, exited = run("pair-advisor", "idle", 1, cap=1)
assert exited and len(prompts(calls)) == 1 and any(c.startswith("notification show") for c in calls), calls
assert actions() == ["blocked", "allowed-cap"], actions()

LOG.write_text(""); two_turns()
calls, exited = run("pair-advisor", "idle", 1, cap=1, window=0)
assert not exited and len(prompts(calls)) == 2, calls

LOG.unlink(); LOG.parent.rmdir(); LOG.parent.write_text(""); two_turns()   # a file where the log folder goes: every write fails
calls, exited = run("pair-advisor", "idle", 1, cap=1)
assert exited and len(prompts(calls)) == 1 and any(c.startswith("notification show") for c in calls), calls
LOG.parent.unlink(); LOG.parent.mkdir()

# 7. Grace: a turn that moves on during the grace period is not re-prompted.
#    Gets: registration → idle 8, pass → idle 8, after grace and ever after →
#    working 9, which no pass can re-prompt.
LOG.write_text("")
(STATE.parent / "state.next").write_text(advisor_state("idle", 8))
(STATE.parent / "state.next2").write_text(advisor_state("working", 9))
calls, exited = run("pair-advisor", "idle", 8, grace=1)
assert not exited and not [c for c in calls if c.startswith("agent prompt")], calls
assert actions() == [], actions()

# 8. A stop that lands inside the grace (name cleared after the pass's get):
#    exit, no re-prompt.
(STATE.parent / "state.next").write_text(advisor_state("idle", 5))
(STATE.parent / "state.next2").write_text(agent("", "idle", 5))
calls, exited = run("pair-advisor", "idle", 5, grace=1)
assert exited and calls == [] and actions() == ["allowed-end"], (calls, actions())

print("ok")
