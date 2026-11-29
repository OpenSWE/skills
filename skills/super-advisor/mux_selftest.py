#!/usr/bin/env python3
"""Offline self-test of mux.py: mode detection, and the Herdr translation against a fake `run`.

Run: python3 mux_selftest.py
"""
import json

import mux

# 1. Detection: terminal pairs first, then the chat variables whatever TERM_PROGRAM holds.
for env, want in [
    ({"TERM_PROGRAM": "herdr", "HERDR_ENV": "1"}, "herdr"),
    ({"TERM_PROGRAM": "tmux", "TMUX": "/tmp/s,1,0", "HERDR_ENV": "1"}, "tmux"),              # tmux inside Herdr: the innermost wins
    ({"TERM_PROGRAM": "herdr", "HERDR_ENV": "1", "TMUX": "/tmp/s,1,0"}, "herdr"),            # Herdr inside tmux
    ({"TERM_PROGRAM": "Orca", "ORCA_TERMINAL_HANDLE": "h"}, "orca-terminal"),
    ({"TERM_PROGRAM": "kitty", "PASEO_TERMINAL_ID": "t"}, "paseo-terminal"),
    ({"PASEO_AGENT_ID": "a"}, "paseo-agent"),
    ({"TERM_PROGRAM": "ghostty", "PASEO_AGENT_ID": "a"}, "paseo-agent"),                     # a leaked TERM_PROGRAM
    ({"TERM_PROGRAM": "ghostty", "TMUX": "/tmp/s,1,0", "T3CODE_THREAD_ID": "t"}, "t3-thread"),   # a leaked $TMUX is no tmux pane
    ({"ORCA_AGENT_SESSION_ID": "s"}, "orca-chat"),
    ({"TERM_PROGRAM": "ghostty"}, ""),
    ({"TERM_PROGRAM": "kitty"}, ""),
]:
    assert mux.mode(env) == want, (env, mux.mode(env), want)

# 2. The Herdr translation. `run` is replaced: it records the command and serves the next reply.
calls, replies = [], []


def fake(*args):
    calls.append(" ".join(args))
    return replies.pop(0) if replies else (0, "{}")


mux.run = fake
H = mux.Herdr
ok = lambda agent: (0, "\x1b]0;herdr host\x07" + json.dumps({"result": {"agent": agent}}))
err = lambda code: (1, json.dumps({"error": {"code": code}}))

replies[:] = [ok({"name": "w-advisor", "agent_status": "idle", "completion_seq": 7,
                  "composer": {"evidence": {"provenance": "agent_prompt"}}})]
assert H.get("p") == {"name": "w-advisor", "state": "idle", "turn": 7, "provenance": "agent_prompt"}
replies[:] = [ok({"name": "w", "agent_status": "working"})]            # no turn has ended yet
assert H.get("p")["turn"] == -1
replies[:] = [ok({"agent_status": "idle", "turn": 2})]                 # an older herdr
assert H.get("p") == {"name": "", "state": "idle", "turn": 2, "provenance": None}
replies[:] = [err("agent_not_found")]
assert H.get("p")["state"] == "gone"

for code, word in [("timeout", "timeout"), ("agent_prompt_stalled", "stalled"), ("agent_blocked", "blocked"),
                   ("agent_not_running", "gone"), ("agent_pane_busy", "agent_pane_busy")]:
    replies[:] = [err(code)]
    assert H.prompt("p", "go", wait=True, timeout=5) == word, code
assert calls[-1] == "herdr agent prompt p go --wait --timeout 5", calls[-1]

calls.clear()
assert H.wait("p", ("working", "blocked"), 60000) == "ok" and H.wait("p") == "ok"
assert calls == ["herdr agent wait p --until working --until blocked --timeout 60000", "herdr agent wait p"], calls

calls.clear()
H.read("p", lines=400), H.read("p", ansi=True), H.keys("p", "right", "enter")
assert calls == ["herdr agent read p --source recent --lines 400", "herdr agent read p --source visible --format ansi",
                 "herdr agent send-keys p right enter"], calls

# stop: by pane id, since the name is gone after the rename; clear, Esc, close, in that order.
calls.clear(); replies[:] = [ok({"name": "w-advisor", "pane_id": "w1:p9"})]
assert H.stop("w-advisor") == "ok"
assert calls[1:] == ["herdr agent rename w1:p9 --clear", "herdr agent send-keys w1:p9 esc", "herdr pane close w1:p9"], calls

print("ok")
