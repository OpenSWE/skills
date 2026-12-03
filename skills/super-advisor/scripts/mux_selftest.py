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

# 6. The Orca translation, both modes. `orca agent list` serves the rows; an agent's name is its title.
X = mux.Orca
X.STORE = pathlib.Path(tempfile.mkdtemp())
os.environ["ORCA_AGENT_SESSION_ID"] = "aaaaaaaa-1"
agents = lambda *rows: (0, json.dumps({"result": {"agents": [
    {"orcaSessionId": r[0], "kind": r[1], "state": r[2], "updatedAt": r[3], "paneKey": "pk-" + r[0], "agent": "claude",
     "title": r[4] if len(r) > 4 else ""} for r in rows]}}))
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
replies[:] = [agents(), (0, json.dumps({"result": {"outcome": {"kind": "terminal", "handle": "term_1"}}}))]   # chat refused: a terminal fallback
assert X.create("w-advisor", "claude/sonnet", [], [], "hi")["error"] == "launch"
# create names the chat, and watches it only once the name shows: the name is the pair's live flag
pop, mux.subprocess.Popen = mux.subprocess.Popen, lambda *a, **k: None
calls.clear(); replies[:] = [agents(), (0, json.dumps({"result": {"outcome": {"sessionId": "dddddddd-4"}}})), (0, ""),
                             agents(("dddddddd-4", "chat", "working", 1, "w-advisor"))] + [agents(("dddddddd-4", "chat", "working", 1, "w-advisor"))] * 2
assert X.create("w-advisor", "claude/sonnet", [], [], "hi") == {"id": "dddddddd-4", "state": "working"}, calls
assert calls[2] == "orca chat rename --session dddddddd-4 --name w-advisor", calls
calls.clear(); replies[:] = [agents(), (0, json.dumps({"result": {"outcome": {"sessionId": "dddddddd-4"}}})), (0, ""),
                             named := agents(("dddddddd-4", "chat", "working", 1, "w-advisor")), named, named]
X.create("w-advisor", "claude/claude-fable-5-1[1m]", [], [], "hi")
assert "--model claude-fable-5-1 --surface" in calls[1], calls                  # Orca takes the provider id only
# Orca could not confirm the launch: create adopts the one chat that is new since before it
unknown = (1, json.dumps({"ok": False, "error": {"code": "agent_session_operation_unknown"}}))
named = agents(("ffffffff-6", "chat", "working", 1, "w-advisor"))
calls.clear(); replies[:] = [agents(adv), unknown, agents(adv), agents(adv, ("ffffffff-6", "chat", "working", 1)), (0, ""), named, named]
assert X.create("w-advisor", "claude/sonnet", [], [], "hi") == {"id": "ffffffff-6", "state": "working"}, calls
assert "orca chat rename --session ffffffff-6 --name w-advisor" in calls, calls
calls.clear(); replies[:] = [agents(adv), unknown, agents(adv, ("ffffffff-6", "chat", "working", 1), ("ffffffff-7", "chat", "working", 1))]
assert X.create("w-advisor", "claude/sonnet", [], [], "hi")["error"] == "launch"     # two new chats: no guess
mux.subprocess.Popen = pop

# a chat is prompted by an inter-agent message; a terminal agent has the text typed into its terminal
calls.clear(); replies[:] = [agents(adv, wrk), agents(adv, wrk)]
assert X.prompt("bbbbbbbb-2", "go") == "ok", calls
assert calls[-1] == "orca orchestration send --to orca_session_id:bbbbbbbb-2 --subject super-advisor --body go --json", calls
wrk = ("cccccccc-3", "terminal", "done", 1)
calls.clear(); replies[:] = [agents(adv, wrk), agents(adv, wrk),
                             (0, json.dumps({"result": {"terminals": [{"handle": "term_9", "recordedPaneKey": "pk-cccccccc-3"}]}}))]
assert X.prompt("cccccccc-3", "go") == "ok" and calls[-1] == "orca terminal send --terminal term_9 --text go --enter --json", calls

# stop: Orca cannot close a chat, so stop renames it <name>-stopped, which reads as gone
adv = ("bbbbbbbb-2", "chat", "done", 1, "w-advisor")
replies[:] = [agents(adv, wrk)]
assert X.get("w-advisor")["name"] == "w-advisor"
calls.clear(); replies[:] = [agents(adv, wrk)] * 3 + [(0, "")] + [agents(adv, wrk)]
assert X.stop("w-advisor") == "ok", calls
assert "this pair has ended" in calls[-3] and calls[-1] == "orca chat rename --session bbbbbbbb-2 --name w-stopped", calls
stopped = ("bbbbbbbb-2", "chat", "done", 1, "w-stopped")
replies[:] = [agents(stopped, wrk)]
assert X.get("bbbbbbbb-2")["state"] == "gone"
replies[:] = [agents(stopped, wrk)]
assert not X.ended()
os.environ["ORCA_AGENT_SESSION_ID"] = "bbbbbbbb-2"
replies[:] = [agents(stopped, wrk)]
assert X.ended()
# rename: a chat by `orca chat rename`, a terminal agent by `orca terminal rename` on its handle
calls.clear(); replies[:] = [agents(adv, wrk), (0, "")]
assert X.rename("bbbbbbbb-2", "v-advisor") == "ok" and calls[-1] == "orca chat rename --session bbbbbbbb-2 --name v-advisor"
calls.clear(); replies[:] = [agents(adv, wrk), (0, json.dumps({"result": {"terminals": [{"handle": "term_9", "recordedPaneKey": "pk-cccccccc-3"}]}})), (0, "")]
assert X.rename("cccccccc-3", "v") == "ok" and calls[-1] == "orca terminal rename --terminal term_9 --title v", calls
row = {"orcaSessionId": "cccccccc-3", "kind": "terminal", "state": "done", "paneKey": "tab1:leaf1", "title": "w"}
calls.clear(); replies[:] = [(0, json.dumps({"result": {"agents": [row]}})), (0, json.dumps({"result": {"terminals": [
    {"handle": "term_8", "tabId": "tab1", "leafId": "leaf1"}]}})), (0, "")]                      # no recordedPaneKey: tabId:leafId
assert X.rename("cccccccc-3", "v") == "ok" and calls[-1] == "orca terminal rename --terminal term_8 --title v", calls
# name is Orca's own title as it stands, a slug or not; only rename's input must be a slug
replies[:] = [agents(adv, ("cccccccc-3", "terminal", "done", 1, "Fix the login bug"))]
os.environ["ORCA_AGENT_SESSION_ID"], sid0 = "cccccccc-3", os.environ.get("ORCA_AGENT_SESSION_ID")
assert X.own_name() == "Fix the login bug" and mux.bad_name("Fix the login bug")
if sid0 is None:
    del os.environ["ORCA_AGENT_SESSION_ID"]
else:
    os.environ["ORCA_AGENT_SESSION_ID"] = sid0

# An Orca terminal is known by $ORCA_TERMINAL_HANDLE from the start; its agent row appears only after the first report.
env0 = dict(os.environ)
os.environ.update({"TERM_PROGRAM": "Orca", "ORCA_TERMINAL_HANDLE": "term_ab12cd34-9"})
for k in ("TMUX", "HERDR_ENV", "PASEO_TERMINAL_ID"):
    os.environ.pop(k, None)
show = lambda title: (0, json.dumps({"result": {"terminal": {"tabId": "t1", "leafId": "l1", "title": title}}}))
listed = lambda st, title: (0, json.dumps({"result": {"agents": [{"orcaSessionId": None, "kind": "terminal", "state": st,
    "updatedAt": 1, "paneKey": "t1:l1", "agent": "claude", "title": title}]}}))
replies[:] = [show("sa-oth"), agents()]
assert X.whoami() == {"mode": "orca-terminal", "id": "term_ab12cd34-9", "name": "sa-oth", "cmdline": "unknown (model unknown)"}
replies[:] = [agents(), show("sa-oth"), agents()]                       # before the first report: unknown, never gone
assert X.get("term_ab12cd34-9") == {"name": "sa-oth", "state": "unknown", "turn": -1, "provenance": None, "id": "term_ab12cd34-9"}
replies[:] = [show(""), agents()]
assert X.whoami()["name"] == "orca-ab12cd34"                            # untitled: derived from the handle
replies[:] = [agents(), show("One"), listed("done", "w")]               # listed: the row's title wins over Claude's terminal title
g = X.get("term_ab12cd34-9")
assert (g["state"], g["name"], g["id"]) == ("idle", "w", "term_ab12cd34-9"), g      # Orca 1.4.281: orcaSessionId null
calls.clear(); replies[:] = [agents(), show("w"), listed("done", "w"), (0, "screen")]
assert X.read("term_ab12cd34-9") == "screen" and calls[-1] == "orca terminal read --terminal term_ab12cd34-9 --limit 6", calls
calls.clear(); replies[:] = [agents(), show("sa-oth"), agents(), (0, "")]
assert X.rename("term_ab12cd34-9", "v") == "ok" and calls[-1] == "orca terminal rename --terminal term_ab12cd34-9 --title v", calls
replies[:] = [show("v"), agents()]
assert X.own_name() == "v"
os.environ.clear(); os.environ.update(env0)

# An unnamed worker: whoami derives its name from its id, so the advisor is always <name>-advisor.
assert [mux.derived(t, i) for t, i in [("herdr", "w8S:p2"), ("tmux", "%12"), ("paseo", "4a074d57"), ("t3", "0017a257")]] == \
    ["herdr-w8s-p2", "tmux-12", "paseo-4a074d57", "t3-0017a257"]
# `name` prints only the registered name, "" when there is none; whoami derives one from that "".
# A shared daemon's stale variables: the pane they name no longer exists.
replies[:] = [(1, "{}")]
assert not mux.pane_alive("herdr", "w8C:p9S") and calls[-1] == "herdr pane get w8C:p9S"
replies[:] = [(0, "{}")]
assert mux.pane_alive("herdr", "w8S:p2")
replies[:] = [(0, "%0\n%3\n")]
assert mux.pane_alive("tmux", "%3") and calls[-1] == "tmux list-panes -a -F #{pane_id}"
replies[:] = [(0, "%0\n%3\n")]
assert not mux.pane_alive("tmux", "%99")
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
os.environ["ORCA_AGENT_SESSION_ID"] = "cccccccc-3"                           # an untitled worker
replies[:] = [agents(adv, wrk)]
assert mux.Orca.own_name() == ""
replies[:] = [agents(adv, wrk)]
assert mux.Orca.whoami()["name"] == "orca-cccccccc"
replies[:] = [agents(adv, ("cccccccc-3", "terminal", "done", 1, "w"))]
assert mux.Orca.own_name() == "w"
# the verb: one line, exit 0 even when empty
import contextlib, io
mb, mux.backend = mux.backend, lambda: mux.Tmux
tg, mux.Tmux.get = mux.Tmux.get, classmethod(lambda cls, t: {"name": "", "state": "idle"})
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    assert mux.main(["name"]) == 0
assert buf.getvalue() == "\n", buf.getvalue()
mux.Tmux.get, mux.backend = tg, mb

# 7. rename: the name rule, the draft check, the Rename column, and the order of the writes.
assert mux.bad_name("w2_x-y") == "" and all(mux.bad_name(n) for n in ["", "W", "2w", "w x", "a" * 25, "w-advisor"])
claude = lambda box: "\x1b[38;2;1;2;3m────\x1b[0m\n\x1b[0m\x1b[38;2;135;140;165m❯\xa0" + box + "\x1b[0m\n  ⏵⏵ bypass"
assert mux.draft(claude("")) == "empty" and mux.draft(claude("fix the bug")) == "draft"
assert mux.draft(claude("\x1b[2mtry the tests\x1b[0m")) == "empty"                  # a dim suggestion is no draft
assert mux.draft("no input row here") == "unknown"
oc = lambda box: "  ┃  > a quoted reply\n  ┃\n  ┃  " + box + "\n  ┃\n  ┃  Build · DeepSeek\n  ╹▀▀▀▀\n   /tmp  ctrl+p"
assert mux.draft(oc("")) == "empty" and mux.draft(oc('Ask anything… "Fix broken tests"')) == "empty"
assert mux.draft(oc("my draft")) == "draft"
cmds = mux.session_commands()
assert cmds["claude"] == "/rename" and cmds["pi"] == "/name" and cmds["kimi"] == "/title", cmds
assert "kiro" not in cmds and cmds["opencode"] == "/rename▭", cmds    # none ¶; ▭ a dialog
tree = {9: (8, "zsh -c x"), 8: (7, "/usr/local/bin/cursor-agent --x"), 7: (1, "launchd")}
pp, mux.proc_parent = mux.proc_parent, lambda p: tree.get(p, (0,))[0]
calls.clear(); replies[:] = [(0, tree[8][1])]
assert mux.own_harness({"cursor": "/rename"}, 9) == "cursor"
mux.proc_parent = pp


class Fake:
    """A terminal-mode backend: a worker w (id p1) with a live advisor w-advisor (id p2)."""
    names, sent, screen = {"p1": "w", "p2": "w-advisor"}, [], claude("")

    @classmethod
    def whoami(cls):
        return {"id": "p1", "name": cls.names["p1"]}

    @classmethod
    def get(cls, target):
        i = next((i for i, n in cls.names.items() if target in (i, n)), "")
        return {"id": i, "name": cls.names[i], "state": "idle"} if i else {"name": "", "state": "gone"}

    @classmethod
    def rename(cls, target, new):
        cls.names[target] = new
        return "ok"

    @classmethod
    def read(cls, target, lines, ansi):
        return cls.screen

    @classmethod
    def type_self(cls, text):
        cls.sent.append(text)
        return "ok"


env1 = dict(os.environ)   # rename types outside an Orca chat only: keep the earlier sections' and the caller's mode out
for k in ("TERM_PROGRAM", "ORCA_AGENT_SESSION_ID"):
    os.environ.pop(k, None)
oh, mux.own_harness = mux.own_harness, lambda kinds, pid=None: "claude"
ocs, mux.own_cline_session = mux.own_cline_session, lambda: ""
assert mux.rename(Fake, "w-advisor")["error"] == "name"
assert "error" not in mux.rename(Fake, "w")                                          # its own name is not taken
Fake.sent.clear()
Fake.names = {"p1": "w", "p2": "w-advisor", "p3": "v"}
assert mux.rename(Fake, "v")["error"] == "taken"
Fake.names = {"p1": "w", "p2": "w-advisor"}
assert mux.rename(Fake, "v") == {"name": "v", "advisor": "v-advisor", "session": "set with /rename"}
assert Fake.names == {"p1": "v", "p2": "v-advisor"} and Fake.sent == ["/rename v"]
Fake.screen = claude("my draft")
assert mux.rename(Fake, "u")["session"] == "not set: a draft in the input box" and Fake.sent == ["/rename v"]
Fake.screen = claude("")
del Fake.type_self                                                                    # agent mode: no session step
assert mux.rename(Fake, "t") == {"name": "t", "advisor": "t-advisor", "session": None}
Fake.type_self = classmethod(lambda cls, text: cls.sent.append(text) or "ok")
mux.own_harness, Fake.sent = (lambda kinds, pid=None: "opencode"), []                 # a dialog: command, then Ctrl-U and the name
sl, mux.time.sleep = mux.time.sleep, lambda s: None
Fake.screen = oc("")
assert mux.rename(Fake, "o")["session"] == "set with /rename" and Fake.sent == ["/rename", "\x15o"], Fake.sent
os.environ["ORCA_AGENT_SESSION_ID"] = "x"                                             # an Orca chat has no input box to type into
assert mux.rename(Fake, "n")["session"] is None and Fake.sent == ["/rename", "\x15o"], Fake.sent
del os.environ["ORCA_AGENT_SESSION_ID"]
mux.time.sleep, Fake.screen = sl, claude("")
mux.own_cline_session = lambda: "s1"                                                  # Cline: renamed from outside, by id
calls.clear(); Fake.sent.clear()
assert mux.rename(Fake, "r")["session"] == "set with cline history update" and not Fake.sent
assert calls == ["cline history update --session-id s1 --title r"], calls
# an unnamed worker takes its tab's label through rename, which refuses a bad or taken name (Q126)
class Tabbed(Fake):
    label = ""

    @classmethod
    def tab_label(cls):
        return cls.label


for label, names, want in [("build", {"p1": ""}, "build"), ("Build Server", {"p1": ""}, ""),
                           ("v", {"p1": "", "p3": "v"}, ""), ("", {"p1": ""}, "")]:
    Tabbed.names, Tabbed.label = dict(names), label
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        assert mux.adopt_label(Tabbed) == want and Tabbed.names["p1"] == want, (label, Tabbed.names)
    assert bool(err.getvalue()) == (label != "" and want == ""), err.getvalue()   # a refused label says why (Q129)
assert mux.adopt_label(Fake) == ""                                                    # no tabs in this mode
mux.own_harness, mux.own_cline_session = oh, ocs
os.environ.clear(); os.environ.update(env1)
# the label counts only when the user set it and the caller is alone in the tab or window
tab = lambda label, number: (0, json.dumps({"result": {"tab": {"label": label, "number": number}}}))
alist = lambda *tabs: (0, json.dumps({"result": {"agents": [{"tab_id": t} for t in tabs]}}))
for label, number, tabs, want in [("build", 343, ["w1:t3", "w1:t4"], "build"),
                                  ("3", 3, ["w1:t3"], ""),                            # a new tab's label is its number
                                  ("build", 343, ["w1:t3", "w1:t3"], "")]:            # two agents in the tab
    replies[:] = [ok({"tab_id": "w1:t3"}), tab(label, number), alist(*tabs)]
    assert mux.Herdr.tab_label() == want, (label, tabs)
for out, want in [("build\t0\t1\n", "build"), ("zsh\t1\t1\n", ""), ("build\t0\t2\n", "")]:   # set by hand; automatic; two panes
    replies[:] = [(0, out)]
    assert mux.Tmux.tab_label() == want, out
# a Cline session is found only by its own process (local backend), never by the shared hub's
hub = (57632, "/x/.cline --cline-hub-daemon --cwd /tmp")
rows = [{"sessionId": "a", "pid": 57632}, {"sessionId": "b", "pid": 57632}, {"sessionId": "c", "pid": 5270}]
assert mux.cline_session([(9, "zsh"), (5270, "/x/.cline --data-dir /h/.cline/data"), (5262, "node /x/cline")], rows) == "c"
assert mux.cline_session([(9, "zsh"), hub], rows) == ""
assert mux.cline_session([(9, "zsh"), hub], [{"sessionId": "a", "pid": 57632}]) == ""          # even one hub row
assert mux.cline_session([(5270, "/x/.cline"), (1234, "x")], rows + [{"sessionId": "d", "pid": 1234}]) == ""   # two rows: no guess
# each tool's own rename command
calls.clear(); replies[:] = [(0, "{}"), (0, ""), (0, "")]
assert [mux.Herdr.rename("w8S:p2", "v"), mux.Tmux.rename("%12", "v"), mux.PaseoAgent.rename("a1", "v")] == ["ok"] * 3
assert calls == ["herdr agent rename w8S:p2 v", "tmux set-option -p -t %12 @name v", "paseo agent update a1 --name v"], calls
calls.clear()
mux.Herdr.type_self("/rename v")
assert calls == ["herdr pane send-text w8S:p2 /rename v", "herdr pane send-keys w8S:p2 enter"], calls
calls.clear(); os.environ["ORCA_TERMINAL_HANDLE"] = "term_1"
mux.Orca.type_self("/rename v")
assert calls == ["orca terminal send --terminal term_1 --text /rename v", "orca terminal send --terminal term_1 --enter"], calls

print("ok")
