#!/usr/bin/env python3
"""Offline self-test of mux.py: mode detection, and each tool's translation against a fake `run`.

Run: python3 mux_selftest.py
"""
import json
import pathlib
import tempfile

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
assert "paseo-terminal" in mux.REASONS and "paseo-terminal" not in mux.BACKENDS   # detected, and refused with its reason
# A harness that hides the id from its shell: the nearest parent process that has one supplies it.
envs = {5: "zsh -c x HOME=/h", 4: "codex app-server HOME=/h PASEO_AGENT_ID=abc-1 TERM=x", 3: "paseo T3CODE_THREAD_ID=far"}
assert mux.chat_ids(lambda p: envs.get(p, ""), 6, lambda p: p - 1) == {"PASEO_AGENT_ID": "abc-1"}
assert mux.chat_ids(lambda p: "a=b\0ORCA_AGENT_SESSION_ID=s9\0c=d", 3, lambda p: p - 1) == {"ORCA_AGENT_SESSION_ID": "s9"}   # Linux /proc form
assert mux.chat_ids(lambda p: "NOT_PASEO_AGENT_ID=x", 6, lambda p: p - 1) == {}
# A T3 thread with no id of its own: the one running *-advisor thread in the project is the caller.
rows = [{"threadId": "w", "status": "running", "title": "w"}, {"threadId": "a", "status": "running", "title": "w-advisor"},
        {"threadId": "b", "status": "completed", "title": "x-advisor"}]
assert mux.t3_self(rows) == "a"
assert mux.t3_self(rows + [{"threadId": "c", "status": "running", "title": "y-advisor"}]) == ""   # two: cannot tell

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

# 3. The tmux translation. list-panes serves: pane id, @name, program state, last seen state, turn.
T = mux.Tmux
panes = lambda *rows: (0, "\n".join("\t".join(r) for r in rows) + "\n")

calls.clear(); replies[:] = [panes(("%1", "w-advisor", "idle", "working", "3"), ("%0", "", "working", "", ""))]
assert T.get("w-advisor") == {"name": "w-advisor", "state": "idle", "turn": 4, "provenance": None, "id": "%1"}   # working → idle: one turn
assert calls[1] == "tmux set-option -p -t %1 @mux_state idle ; set-option -p -t %1 @mux_turn 4", calls
assert len(calls) == 2, calls                                             # the untracked pane %0 is left alone

calls.clear(); replies[:] = [panes(("%0", "", "working", "", ""))]        # first get: tracked from now on, no turn yet
assert T.get("%0")["turn"] == -1 and calls[1] == "tmux set-option -p -t %0 @mux_state working", calls
replies[:] = [panes(("%0", "", "idle", "idle", "2"))]                     # no change: nothing counted, nothing written
calls.clear(); assert T.get("%0")["turn"] == 2 and len(calls) == 1, calls
replies[:] = [panes(("%0", "", "working", "idle", "2"))]                  # idle → working is no turn end
assert T.get("%0")["turn"] == 2
replies[:] = [panes(("%0", "", "", "idle", "2"))]                         # no report: unknown
assert T.get("%0")["state"] == "unknown"
replies[:] = [panes(("%0", "", "idle", "idle", "2"))]
assert T.get("%9")["state"] == "gone"
replies[:] = [panes(("%0", "", "idle", "idle", "2"))]
assert T.get("nobody")["state"] == "gone"

calls.clear(); replies[:] = [panes(("%1", "w", "blocked", "blocked", "1"))]   # never type into a dialog
assert T.prompt("%1", "go") == "blocked" and len(calls) == 1, calls

calls.clear(); replies[:] = [panes(("%1", "w", "idle", "idle", "1"))]
assert T.prompt("w", "one\ntwo") == "ok"
assert calls[1:] == ["tmux set-buffer -b mux -- one\ntwo", "tmux paste-buffer -p -d -b mux -t %1", "tmux send-keys -t %1 Enter"], calls

calls.clear(); replies[:] = [panes(("%1", "w", "idle", "idle", "1"))]
assert T.keys("w", "right", "enter", "esc") == "ok" and calls[1] == "tmux send-keys -t %1 Right Enter Escape", calls

calls.clear(); replies[:] = [panes(("%1", "w-advisor", "working", "working", "1"))]
assert T.stop("w-advisor") == "ok"
assert calls[1:] == ["tmux set-option -p -u -t %1 @name", "tmux send-keys -t %1 Escape", "tmux kill-pane -t %1"], calls

calls.clear(); replies[:] = [panes(("%1", "w", "idle", "idle", "1"))]
T.read("w", lines=400)
assert calls[1] == "tmux capture-pane -p -t %1 -S -400", calls

# 4. The Paseo agent translation. inspect serves the agent's record; the turn count is kept in a file.
P = mux.PaseoAgent
P.STORE = pathlib.Path(tempfile.mkdtemp())
rec = lambda **kw: (0, json.dumps({"Id": "a1", "Name": "w-advisor", "Status": "idle", "PendingPermissions": [], **kw}))

replies[:] = [rec(Status="running")]                                      # no usage yet: no turn has ended
assert P.get("a1") == {"name": "w-advisor", "state": "working", "turn": -1, "provenance": None, "id": "a1"}
replies[:] = [rec(LastUsage={"OutputTokens": 5})]                         # settled with a usage record: turn 1
assert P.get("a1")["turn"] == 1
replies[:] = [rec(LastUsage={"OutputTokens": 5})]                         # the same record: no new turn
assert P.get("a1")["turn"] == 1
replies[:] = [rec(Status="running", LastUsage={"OutputTokens": 9})]       # mid-turn: not counted until it settles
assert P.get("a1")["turn"] == 1
replies[:] = [rec(LastUsage={"OutputTokens": 9})]
assert P.get("a1")["turn"] == 2
replies[:] = [rec(PendingPermissions=[{"id": "p"}], LastUsage={"OutputTokens": 9})]
assert P.get("a1")["state"] == "blocked"
replies[:] = [rec(Archived=True)]
assert P.get("a1")["state"] == "gone"
replies[:] = [(1, json.dumps({"error": {"code": "AGENT_NOT_FOUND"}})), (0, json.dumps([{"id": "a1", "name": "w-advisor"}])), rec()]
assert P.get("w-advisor")["id"] == "a1"                                   # by name, through `paseo ls`

assert P.keys("a1", "right") == "unsupported"
assert P.create("w-advisor", "claude/sonnet", [], []) == {"error": "prompt-required"}

calls.clear(); replies[:] = [rec(PendingPermissions=[{"id": "p"}])]       # never answer for a pending permission
assert P.prompt("a1", "go") == "blocked" and len(calls) == 1, calls
calls.clear(); replies[:] = [rec()]
assert P.prompt("a1", "go") == "ok" and calls[1] == "paseo send a1 --no-wait --prompt go", calls

calls.clear(); replies[:] = [rec()]
assert P.stop("a1") == "ok"
assert calls[1:] == ["paseo agent update a1 --name w-stopped", "paseo archive a1 --force"], calls

# 5. The T3 thread translation. `t3 thread show` serves the record; runCount is a real counter.
X = mux.T3Thread
thr = lambda **kw: (0, json.dumps({"thread": {"threadId": "mcp:t1", "title": "w-advisor", "status": "completed",
                                              "activeRunId": None, "runCount": 3, "pendingRequestCount": 0, **kw}}))
import os
os.environ.pop("T3CODE_CLI_PATH", None); os.environ["T3CODE_THREAD_ID"] = "mcp:me"

replies[:] = [thr()]
assert X.get("mcp:t1") == {"name": "w-advisor", "state": "idle", "turn": 3, "provenance": None, "id": "mcp:t1"}
replies[:] = [thr(status="running", activeRunId="r4", runCount=4)]        # the running run has not ended
assert X.get("mcp:t1")["state"] == "working" and X.get("mcp:t1")["turn"] == -1   # second get: no reply left → gone
replies[:] = [thr(status="running", activeRunId="r4", runCount=4)]
assert X.get("mcp:t1")["turn"] == 3
replies[:] = [thr(status="running", activeRunId="r1", runCount=1)]        # first run still going: no turn yet
assert X.get("mcp:t1")["turn"] == -1
replies[:] = [thr(pendingRequestCount=1)]
assert X.get("mcp:t1")["state"] == "blocked"
replies[:] = [thr(status="failed")]
assert X.get("mcp:t1")["state"] == "error"
replies[:] = [thr(archived=True)]
assert X.get("mcp:t1")["state"] == "gone"
replies[:] = [(0, "Thread w-advisor is no longer available."), (0, json.dumps([{"threadId": "mcp:t1", "title": "w-advisor"}])), thr()]
assert X.get("w-advisor")["id"] == "mcp:t1"                               # by title, through `t3 thread list`

assert X.keys("mcp:t1", "enter") == "unsupported"
assert X.create("w-advisor", "claudeAgent/sonnet", [], []) == {"error": "prompt-required"}
calls.clear(); replies[:] = [thr()]
assert X.prompt("mcp:t1", "go") == "ok" and calls[1] == "t3 thread send mcp:t1 go", calls

# stop: the CLI cannot rename or archive, so a marker ends the pair: the thread then reads as gone
# (the watchdog exits), and every verb the stopped advisor runs tells it to end its turn.
calls.clear(); replies[:] = [thr()]
assert X.stop("mcp:t1") == "ok" and calls[1].startswith("t3 thread send mcp:t1 super-advisor: this pair has ended"), calls
replies[:] = [thr()]
assert X.get("mcp:t1")["state"] == "gone"
assert not X.ended()
os.environ["T3CODE_THREAD_ID"] = "mcp:t1"
assert X.ended()

# 6. The Orca translation, both modes. `orca agent list` serves the rows; the pair's name is a file.
X = mux.Orca
X.STORE = pathlib.Path(tempfile.mkdtemp())
os.environ["ORCA_AGENT_SESSION_ID"] = "aaaaaaaa-1"
agents = lambda *rows: (0, json.dumps({"result": {"agents": [
    {"orcaSessionId": i, "kind": k, "state": st, "updatedAt": u, "paneKey": "pk-" + i, "agent": "claude"} for i, k, st, u in rows]}}))
adv, wrk = ("bbbbbbbb-2", "chat", "done", 1), ("cccccccc-3", "terminal", "working", 1)

replies[:] = [agents(adv, wrk)]
assert X.get("bbbbbbbb-2") == {"name": "orca-bbbbbbbb", "state": "idle", "turn": 1, "provenance": None, "id": "bbbbbbbb-2"}
replies[:] = [agents(adv, wrk)]
assert X.get("orca-bbbbbbbb")["turn"] == 1                                # by whoami's name; an unchanged updatedAt is no new turn
replies[:] = [agents(("bbbbbbbb-2", "chat", "working", 2), wrk)]
assert X.get("bbbbbbbb-2")["state"] == "working" and X.get("x")["state"] == "gone"
replies[:] = [agents(("bbbbbbbb-2", "chat", "done", 3), wrk)]
assert X.get("bbbbbbbb-2")["turn"] == 2                                   # settled again with a new updatedAt
replies[:] = [agents(("bbbbbbbb-2", "chat", "waiting", 4), wrk)] * 3     # held at a question for the user
assert X.get("bbbbbbbb-2")["state"] == "blocked" and X.prompt("bbbbbbbb-2", "go") == "blocked"
assert X.keys("bbbbbbbb-2", "enter") == "unsupported"
assert X.create("w-advisor", "claude/sonnet", [], []) == {"error": "prompt-required"}
replies[:] = [(0, json.dumps({"result": {"outcome": {"kind": "terminal", "handle": "term_1"}}}))]   # chat refused: a terminal fallback
assert X.create("w-advisor", "claude/sonnet", [], [], "hi")["error"] == "launch"

# a chat is prompted by an inter-agent message; a terminal agent has the text typed into its terminal
calls.clear(); replies[:] = [agents(adv, wrk), agents(adv, wrk)]
assert X.prompt("bbbbbbbb-2", "go") == "ok", calls
assert calls[-1] == "orca orchestration send --to orca_session_id:bbbbbbbb-2 --subject super-advisor --body go --json", calls
wrk = ("cccccccc-3", "terminal", "done", 1)
calls.clear(); replies[:] = [agents(adv, wrk), agents(adv, wrk),
                             (0, json.dumps({"result": {"terminals": [{"handle": "term_9", "recordedPaneKey": "pk-cccccccc-3"}]}}))]
assert X.prompt("cccccccc-3", "go") == "ok" and calls[-1] == "orca terminal send --terminal term_9 --text go --enter --json", calls

# stop: Orca cannot close a chat, so the name file goes and a marker makes the chat read as gone
(X.STORE / "w-advisor.orca").write_text("bbbbbbbb-2")
replies[:] = [agents(adv, wrk)]
assert X.get("w-advisor")["name"] == "w-advisor"
calls.clear(); replies[:] = [agents(adv, wrk)] * 3
assert X.stop("w-advisor") == "ok" and "this pair has ended" in calls[-1], calls
replies[:] = [agents(adv, wrk)]
assert X.get("bbbbbbbb-2")["state"] == "gone" and not (X.STORE / "w-advisor.orca").exists()
assert not X.ended()
os.environ["ORCA_AGENT_SESSION_ID"] = "bbbbbbbb-2"
assert X.ended()

# An unnamed worker: whoami derives its name from its id, so the advisor is always <name>-advisor.
assert [mux.derived(t, i) for t, i in [("herdr", "w8S:p2"), ("tmux", "%12"), ("paseo", "4a074d57"), ("t3", "0017a257")]] == \
    ["herdr-w8s-p2", "tmux-12", "paseo-4a074d57", "t3-0017a257"]
# `name` prints only the registered name, "" when there is none; whoami derives one from that "".
os.environ["HERDR_PANE_ID"] = "w8S:p2"
unnamed = ok({"agent": "claude", "agent_status": "idle"})
replies[:] = [unnamed]
assert mux.Herdr.own_name() == ""
replies[:] = [unnamed, unnamed, (0, "{}")]
assert mux.Herdr.whoami()["name"] == "herdr-w8s-p2"
replies[:] = [ok({"name": "kept", "agent": "claude"})]
assert mux.Herdr.own_name() == "kept"
replies[:] = [ok({"name": "kept", "agent": "claude"})] * 2 + [(0, "{}")]
assert mux.Herdr.whoami()["name"] == "kept"                                   # a registered name is kept
os.environ["TMUX_PANE"] = "%12"
tg, mux.Tmux.get = mux.Tmux.get, classmethod(lambda cls, t: {"name": "", "state": "idle"})
assert mux.Tmux.own_name() == "" and mux.Tmux.whoami()["name"] == "tmux-12"
mux.Tmux.get = classmethod(lambda cls, t: {"name": "w", "state": "idle"})
assert mux.Tmux.own_name() == "w"
mux.Tmux.get = classmethod(lambda cls, t: {"name": "w", "state": "unknown"})
try:
    mux.Tmux.own_name(); assert False
except SystemExit as e:
    assert e.code == mux.Tmux.UNSUPPORTED                                      # the refusal lives in own_name
mux.Tmux.get = tg
pi, mux.PaseoAgent.inspect = mux.PaseoAgent.inspect, classmethod(lambda cls, i: {"Id": "4a074d57-9f", "Name": ""})
assert mux.PaseoAgent.own_name() == "" and mux.PaseoAgent.whoami()["name"] == "paseo-4a074d57"
mux.PaseoAgent.inspect = classmethod(lambda cls, i: {"Id": "4a074d57-9f", "Name": "w"})
assert mux.PaseoAgent.own_name() == "w"
mux.PaseoAgent.inspect = pi
ts, mux.T3Thread.show = mux.T3Thread.show, classmethod(lambda cls, i: {"threadId": "0017a257-9f", "title": ""})
assert mux.T3Thread.own_name() == "" and mux.T3Thread.whoami()["name"] == "t3-0017a257"
mux.T3Thread.show = classmethod(lambda cls, i: {"threadId": "0017a257-9f", "title": "w"})
assert mux.T3Thread.own_name() == "w"
mux.T3Thread.show = ts
os.environ["ORCA_AGENT_SESSION_ID"] = "cccccccc-3"                           # no .orca file holds the worker's id
replies[:] = [agents(adv, wrk)]
assert mux.Orca.own_name() == ""
replies[:] = [agents(adv, wrk)] * 2
assert mux.Orca.whoami()["name"] == "orca-cccccccc"
(X.STORE / "w-advisor.orca").write_text("cccccccc-3")
replies[:] = [agents(adv, wrk)]
assert mux.Orca.own_name() == "w-advisor"
# the verb: one line, exit 0 even when empty
import contextlib, io
mb, mux.backend = mux.backend, lambda: mux.Tmux
tg, mux.Tmux.get = mux.Tmux.get, classmethod(lambda cls, t: {"name": "", "state": "idle"})
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    assert mux.main(["name"]) == 0
assert buf.getvalue() == "\n", buf.getvalue()
mux.Tmux.get, mux.backend = tg, mb

print("ok")
