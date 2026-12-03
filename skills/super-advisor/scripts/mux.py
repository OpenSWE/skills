#!/usr/bin/env python3
"""super-advisor's shared layer: eleven verbs, one translation per tool.

SKILL.md, ADVISOR.md and watchdog.py call only this file, so each tool's
commands are written once. VERBS.md maps every verb to every mode.

    mux.py whoami                                  → {"mode", "id", "name", "cmdline"}
    mux.py name                                    (the caller's registered name, else its tab's label taken as one; an empty line when it has neither)
    mux.py rename <new name>                       → {"name", "advisor", "session"}
    mux.py create <name> <kind> [--env K=V]... [--prompt TEXT] -- <native args>   → {"id", "state"}
    mux.py get <target>                            → {"name", "state", "turn", "provenance"}
    mux.py wait <target> [--until STATE]... [--timeout MS]
    mux.py read <target> [--lines N] [--ansi]      (--lines: recent rows; without it: the visible screen)
    mux.py prompt <target> <text> [--wait] [--timeout MS]
    mux.py keys <target> <key>...
    mux.py stop <target>
    mux.py notify <title> <body>

get's state is working, idle, done, blocked, unknown or gone; its turn rises
each time a turn ends and is -1 before the first. wait, prompt, keys, stop and
notify print one word: ok, timeout, stalled, blocked, gone, or the tool's own
error code; the exit status is 0 only on ok.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path

HERE = Path(__file__).absolute().parent


def mode(env=os.environ):
    """The worker's mode, by the first rule that matches; "" when none does.

    The terminal pairs come first: TERM_PROGRAM names the innermost terminal,
    while a chat tool's variable can be inherited by anything it starts.
    """
    tp = env.get("TERM_PROGRAM", "")
    if tp == "tmux" and env.get("TMUX"):
        return "tmux"
    if tp == "herdr" and env.get("HERDR_ENV") == "1":
        return "herdr"
    if tp == "Orca" and env.get("ORCA_TERMINAL_HANDLE"):
        return "orca-terminal"
    if tp == "kitty" and env.get("PASEO_TERMINAL_ID"):
        return "paseo-terminal"
    if env.get("PASEO_AGENT_ID"):
        return "paseo-agent"
    if env.get("ORCA_AGENT_SESSION_ID"):
        return "orca-chat"
    if env.get("T3CODE_THREAD_ID"):
        return "t3-thread"
    return ""


CHAT_IDS = ("PASEO_AGENT_ID", "ORCA_AGENT_SESSION_ID", "T3CODE_THREAD_ID")


def chat_ids(environ_of, pid, parent_of):
    """The chat tool's id from the nearest parent process that has one, as {name: value}.

    A harness can hide the variable from its own shell (Codex with `inherit = "core"`) while the
    harness process still has it. environ_of(pid) is that process's environment as text.
    """
    for _ in range(8):
        pid = parent_of(pid)
        if pid <= 1:
            break
        found = dict(re.findall(r"(?:^|[\s\0])(%s)=([^\s\0]+)" % "|".join(CHAT_IDS), environ_of(pid)))
        if found:
            return found
    return {}


def proc_environ(pid):
    try:
        return Path(f"/proc/{pid}/environ").read_text(errors="replace")   # Linux
    except OSError:
        return run("ps", "eww", "-o", "command=", "-p", str(pid))[1]      # macOS


def proc_parent(pid):
    try:
        return int(run("ps", "-o", "ppid=", "-p", str(pid))[1].strip())
    except ValueError:
        return 0


def run(*args):
    """(exit status, stdout + stderr) of a command; (1, "") when it cannot start."""
    try:
        p = subprocess.run(args, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
    except OSError:
        return 1, ""


def derived(tool, ident):
    """A name for an unnamed worker, from its id: stable for the pane's or session's life."""
    return (tool + "-" + re.sub(r"[^a-z0-9]+", "-", ident.lower()).strip("-"))[:24].rstrip("-")


NAME = re.compile(r"[a-z][a-z0-9_-]{0,23}")   # Herdr's rule, with room left for "-advisor"


def bad_name(new):
    """Why `rename` refuses this name; "" when it takes it."""
    if not NAME.fullmatch(new):
        return "a name starts with a lowercase letter and has at most 24 lowercase letters, digits, _ or -"
    return "a name that ends in -advisor reads as an advisor" if new.endswith("-advisor") else ""


def draft(screen):
    """"draft" when the CLI's input row holds typed text, "empty" when it holds none or only a dim
    suggestion, "unknown" when no input row is on the screen. screen is the visible screen with ANSI.
    shortcut: the input row is the last row that starts with ❯, › or >, or OpenCode's, three rows above its box's
    bottom edge; upgrade per CLI when one draws its box otherwise."""
    rows = [re.sub(r"\x1b\[[0-9;]*m", "", r) for r in screen.splitlines()]
    edge = [i for i, r in enumerate(rows) if r.lstrip().startswith("╹▀")]
    if edge and edge[-1] >= 3:   # OpenCode: its box has no prompt mark, and its placeholder is grey text
        text = rows[edge[-1] - 3].strip().lstrip("┃").strip()
        return "empty" if not text or text.startswith("Ask anything") else "draft"
    for row in reversed(screen.splitlines()):
        m = re.match(r"\s*[│|]?\s*[❯›>][\s\xa0]?(.*)", re.sub(r"\x1b\[[0-9;]*m", "", row))
        if m:
            text = m.group(1).strip(" \xa0│|")
            return "empty" if not text or re.search(r"\x1b\[(?:[0-9;]*;)?2m", row) else "draft"
    return "unknown"


def session_commands(table=HERE.parent / "references" / "HARNESS-CLIS.md"):
    """{Herdr kind: the CLI's own rename command} from the Rename column of HARNESS-CLIS.md."""
    cmds, cols = {}, None
    for line in table.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if "Herdr kind" in cells and "Rename" in cells:
            cols = cells.index("Herdr kind"), cells.index("Rename")
        elif cols and line.startswith("|") and len(cells) > max(cols):
            kind, cmd = (re.sub(r"[`§†‡ ]", "", cells[i]) for i in cols)   # a dialog's ▭ stays on the command
            if cmd.startswith("/"):
                cmds[kind] = cmd
        elif cols and not line.startswith("|"):
            cols = None
    return cmds


def own_harness(kinds, pid=None):
    """The Herdr kind of the CLI this script runs under: the nearest parent whose program is one of kinds."""
    pid = pid or os.getpid()
    for _ in range(8):
        pid = proc_parent(pid)
        if pid <= 1:
            break
        for word in run("ps", "-o", "args=", "-p", str(pid))[1].split()[:2]:
            base = os.path.basename(word)
            kind = next((k for k in kinds if base == k or base.startswith(k + "-")), "")   # cursor-agent, kiro-cli
            if kind:
                return kind
    return ""


def cline_session(ancestors, rows):
    """The sessionId of the Cline session this script runs in, or "". ancestors is [(pid, args)] from the
    nearest parent up; rows are `cline history --json` rows. Only a local backend (`--data-dir`) runs
    commands in the session's own process; under the shared hub many rows share the hub's pid, so none count."""
    pids = {p for p, args in ancestors if "--cline-hub-daemon" not in args}
    hits = [r["sessionId"] for r in rows if r.get("pid") in pids and r.get("sessionId")]
    return hits[0] if len(hits) == 1 else ""


def own_cline_session():
    ancestors, pid = [], os.getpid()
    for _ in range(8):
        pid = proc_parent(pid)
        if pid <= 1:
            break
        ancestors.append((pid, run("ps", "-o", "args=", "-p", str(pid))[1]))
    if not any(os.path.basename(a.split()[0]) in ("cline", ".cline") for _, a in ancestors if a.split()):
        return ""
    data = parse_any(run("cline", "history", "--limit", "200", "--json")[1])
    return cline_session(ancestors, data if isinstance(data, list) else data.get("sessions", []))


def parse_any(out):
    try:
        return json.loads(out[min(i for i in (out.find("["), out.find("{")) if i >= 0):])
    except ValueError:
        return {}


def parse(out):
    try:
        return json.loads(out[out.index("{"):])   # herdr prefixes a terminal-title escape
    except ValueError:
        return {}


class Herdr:
    CODES = {"agent_prompt_stalled": "stalled", "agent_blocked": "blocked",
             "agent_not_running": "gone", "agent_not_found": "gone"}

    @classmethod
    def word(cls, rc, out):
        if rc == 0:
            return "ok"
        code = parse(out).get("error", {}).get("code", "gone")
        return cls.CODES.get(code, code)

    @classmethod
    def own_name(cls):
        return parse(run("herdr", "agent", "get", os.environ.get("HERDR_PANE_ID", ""))[1]).get(
            "result", {}).get("agent", {}).get("name") or ""

    @classmethod
    def whoami(cls):
        name = cls.own_name()
        pane = os.environ.get("HERDR_PANE_ID", "")
        a = parse(run("herdr", "agent", "get", pane)[1]).get("result", {}).get("agent", {})
        info = parse(run("herdr", "pane", "process-info", "--pane", pane)[1]).get("result", {}).get("process_info", {})
        mine = [p["cmdline"] for p in info.get("foreground_processes", [])
                if p.get("cmdline") and os.path.basename(p.get("argv0") or "") == a.get("agent")]
        return {"mode": "herdr", "id": pane, "name": name or derived("herdr", pane), "cmdline": mine[0] if mine else "unknown"}

    @classmethod
    def tab_label(cls):
        """The tab's label when the user set one (a new tab's label is its number) and the caller is its only agent."""
        tab = parse(run("herdr", "agent", "get", os.environ.get("HERDR_PANE_ID", ""))[1]).get(
            "result", {}).get("agent", {}).get("tab_id", "")
        t = parse(run("herdr", "tab", "get", tab)[1]).get("result", {}).get("tab", {})
        agents = parse(run("herdr", "agent", "list")[1]).get("result", {}).get("agents", [])
        label = t.get("label") or ""
        return label if tab and label != str(t.get("number")) and [a.get("tab_id") for a in agents].count(tab) == 1 else ""

    @classmethod
    def get(cls, target):
        a = parse(run("herdr", "agent", "get", target)[1]).get("result", {}).get("agent")
        if a is None:
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        turn = a.get("completion_seq", a.get("turn"))   # `turn` on a herdr that predates completion_seq
        return {"name": a.get("name") or "", "state": a.get("agent_status") or "unknown",
                "turn": -1 if turn is None else turn,
                "provenance": a.get("composer", {}).get("evidence", {}).get("provenance"),
                **({"id": a["pane_id"]} if a.get("pane_id") else {})}

    @classmethod
    def wait(cls, target, until=(), timeout=None):
        args = [x for u in until for x in ("--until", u)] + (["--timeout", str(timeout)] if timeout else [])
        return cls.word(*run("herdr", "agent", "wait", target, *args))

    @classmethod
    def read(cls, target, lines=None, ansi=False):
        args = ["--source", "recent", "--lines", str(lines)] if lines else ["--source", "visible"]
        return run("herdr", "agent", "read", target, *args, *(["--format", "ansi"] if ansi else []))[1]

    @classmethod
    def prompt(cls, target, text, wait=False, timeout=None):
        args = (["--wait"] if wait else []) + (["--timeout", str(timeout)] if timeout else [])
        return cls.word(*run("herdr", "agent", "prompt", target, text, *args))

    @classmethod
    def keys(cls, target, *keys):
        return cls.word(*run("herdr", "agent", "send-keys", target, *keys))

    @classmethod
    def stop(cls, target):
        """By pane id: the name is gone after the first command. The first two still end the loop if the close fails."""
        pane = parse(run("herdr", "agent", "get", target)[1]).get("result", {}).get("agent", {}).get("pane_id", target)
        run("herdr", "agent", "rename", pane, "--clear")
        run("herdr", "agent", "send-keys", pane, "esc")
        return cls.word(*run("herdr", "pane", "close", pane))

    @classmethod
    def notify(cls, title, body):
        return cls.word(*run("herdr", "notification", "show", title, "--body", body))

    @classmethod
    def rename(cls, target, new):
        return cls.word(*run("herdr", "agent", "rename", target, new))

    @classmethod
    def type_self(cls, text):
        pane = os.environ.get("HERDR_PANE_ID", "")
        run("herdr", "pane", "send-text", pane, text)
        time.sleep(1)   # Kimi Code takes an Enter right after typed text as a new line
        return cls.word(*run("herdr", "pane", "send-keys", pane, "enter"))

    @classmethod
    def create(cls, name, kind, envs, native):
        """Split right, plant the watchdog, start the agent, check the name and the watchdog."""
        split = ["herdr", "pane", "split", "--current", "--direction", "right", "--cwd", os.getcwd(), "--no-focus"]
        pane = parse(run(*split, *(x for e in envs for x in ("--env", e)))[1]).get("result", {}).get("pane", {}).get("pane_id")
        if not pane:
            return {"error": "split"}
        run("herdr", "pane", "run", pane, f"python3 {HERE}/watchdog.py {pane} &")   # before the agent starts
        time.sleep(3)
        for _ in range(15):
            rc, out = run("herdr", "agent", "start", name, "--kind", kind, "--pane", pane, "--", *native)
            if cls.word(rc, out) != "agent_pane_busy":   # transient: the shell's ownership check
                break
            time.sleep(2)
        got = cls.get(pane)
        # The -advisor name is the pair's one flag, and only a watched advisor keeps its loop.
        if got["name"] != name or run("pgrep", "-f", f"watchdog.py {pane}")[0] != 0:
            run("herdr", "pane", "close", pane)
            return {"error": cls.word(rc, out) if rc else "unwatched"}
        return {"id": pane, "state": got["state"]}


class Tmux:
    """tmux has no agent registry: the name is the pane option @name, the state is OSC 7501
    program status (#{pane_program_state}), and the turn number is counted here."""
    SETTLED = ("idle", "done", "blocked", "error")
    KEYS = {"right": "Right", "left": "Left", "up": "Up", "down": "Down", "enter": "Enter", "esc": "Escape", "tab": "Tab"}
    FMT = "#{pane_id}\t#{@name}\t#{pane_program_state}\t#{@mux_state}\t#{@mux_turn}"
    UNSUPPORTED = ("super-advisor: not supported here: tmux shows no program status for this pane. It needs a tmux "
                   "that has pane_program_state (newer than 3.8) and an agent that reports OSC 7501 "
                   "(Claude Code, Codex or pi)")

    @classmethod
    def observe(cls):
        """{pane id: (name, state, turn)} from one snapshot, counting a turn for each tracked pane that
        went from working to settled since the last snapshot. A pane is tracked from its first `get`.

        shortcut: a turn that starts and ends between two snapshots is not counted; the watchdog polls
        every second, so that takes a sub-second turn. Upgrade when tmux gets a hook on program status.
        """
        panes = {}
        for line in run("tmux", "list-panes", "-a", "-F", cls.FMT)[1].splitlines():
            f = line.split("\t")
            if len(f) != 5:
                continue
            pane, name, state, last, turn = f[0], f[1], f[2] or "unknown", f[3], int(f[4] or 0)
            if last and state != last:
                turn += last == "working" and state in cls.SETTLED
                run("tmux", "set-option", "-p", "-t", pane, "@mux_state", state, ";",
                    "set-option", "-p", "-t", pane, "@mux_turn", str(turn))
            panes[pane] = (name, state, turn, bool(last))
        return panes

    @classmethod
    def pane(cls, target, panes):
        return target if target in panes else next((p for p, v in panes.items() if v[0] and v[0] == target), "")

    @classmethod
    def get(cls, target):
        panes = cls.observe()
        pane = cls.pane(target, panes)
        if not pane:
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        name, state, turn, tracked = panes[pane]
        if not tracked:
            run("tmux", "set-option", "-p", "-t", pane, "@mux_state", state)
        return {"name": name, "state": state, "turn": turn or -1, "provenance": None, "id": pane}

    @classmethod
    def own_name(cls):
        g = cls.get(os.environ.get("TMUX_PANE", ""))
        if g["state"] in ("unknown", "gone"):
            sys.exit(cls.UNSUPPORTED)
        return g["name"]

    @classmethod
    def whoami(cls):
        name = cls.own_name()
        pane = os.environ.get("TMUX_PANE", "")
        tty = run("tmux", "display-message", "-p", "-t", pane, "#{pane_tty}")[1].strip()
        fg = [l.split(None, 1)[1] for l in run("ps", "-t", tty, "-o", "stat=,args=")[1].splitlines()
              if "+" in l.split(None, 1)[0] and len(l.split(None, 1)) == 2]
        return {"mode": "tmux", "id": pane, "name": name or derived("tmux", pane), "cmdline": fg[0] if fg else "unknown"}

    @classmethod
    def tab_label(cls):
        """The window's name when the user set it (renaming a window turns automatic-rename off) and the
        caller's pane is the window's only pane: tmux keeps no agent list."""
        f = run("tmux", "display-message", "-p", "-t", os.environ.get("TMUX_PANE", ""),
                "#{window_name}\t#{automatic-rename}\t#{window_panes}")[1].rstrip("\n").split("\t")
        return f[0] if len(f) == 3 and f[1] == "0" and f[2] == "1" else ""

    @classmethod
    def wait(cls, target, until=(), timeout=None):
        end = time.time() + timeout / 1000 if timeout else None
        while True:
            state = cls.get(target)["state"]
            if state == "gone":
                return "gone"
            if state in (until or cls.SETTLED):
                return "ok"
            if end and time.time() >= end:
                return "timeout"
            time.sleep(1)

    @classmethod
    def read(cls, target, lines=None, ansi=False):
        pane = cls.get(target).get("id", target)
        return run("tmux", "capture-pane", "-p", "-t", pane, *(["-S", f"-{lines}"] if lines else []), *(["-e"] if ansi else []))[1]

    @classmethod
    def prompt(cls, target, text, wait=False, timeout=None):
        g = cls.get(target)
        if g["state"] in ("gone", "blocked"):   # never type into a dialog
            return g["state"]
        # A bracketed paste, so a newline in the text does not submit it early.
        run("tmux", "set-buffer", "-b", "mux", "--", text)
        run("tmux", "paste-buffer", "-p", "-d", "-b", "mux", "-t", g["id"])
        time.sleep(0.5)
        run("tmux", "send-keys", "-t", g["id"], "Enter")
        if not wait:
            return "ok"
        if g["state"] != "working" and cls.wait(target, ("working", "blocked"), 5000) != "ok":
            return "stalled"
        return cls.wait(target, (), timeout)

    @classmethod
    def keys(cls, target, *keys):
        g = cls.get(target)
        if g["state"] == "gone":
            return "gone"
        return "ok" if run("tmux", "send-keys", "-t", g["id"], *(cls.KEYS.get(k, k) for k in keys))[0] == 0 else "gone"

    @classmethod
    def stop(cls, target):
        pane = cls.get(target).get("id", target)
        run("tmux", "set-option", "-p", "-u", "-t", pane, "@name")
        run("tmux", "send-keys", "-t", pane, "Escape")
        return "ok" if run("tmux", "kill-pane", "-t", pane)[0] == 0 else "gone"

    @classmethod
    def notify(cls, title, body):
        return "ok" if run("tmux", "display-message", "-d", "10000", f"{title}: {body}")[0] == 0 else "gone"

    @classmethod
    def rename(cls, target, new):
        return "ok" if run("tmux", "set-option", "-p", "-t", target, "@name", new)[0] == 0 else "gone"

    @classmethod
    def type_self(cls, text):
        pane = os.environ.get("TMUX_PANE", "")
        run("tmux", "send-keys", "-t", pane, "-l", text)
        time.sleep(1)   # Kimi Code takes an Enter right after typed text as a new line
        return "ok" if run("tmux", "send-keys", "-t", pane, "Enter")[0] == 0 else "gone"

    @classmethod
    def create(cls, name, kind, envs, native):
        """Split right, name the pane, plant the watchdog, start the CLI, check that it reports and is watched."""
        pane = run("tmux", "split-window", "-h", "-d", "-t", os.environ.get("TMUX_PANE", ""), "-c", os.getcwd(),
                   *(x for e in envs for x in ("-e", e)), "-P", "-F", "#{pane_id}")[1].strip()
        if not pane.startswith("%"):
            return {"error": "split"}
        run("tmux", "set-option", "-p", "-t", pane, "@name", name)
        cls.get(pane)   # track it from the start
        for line in (f"python3 {HERE}/watchdog.py '{pane}' &", shlex.join([kind, *native])):   # the watchdog first
            run("tmux", "send-keys", "-t", pane, "-l", line)
            run("tmux", "send-keys", "-t", pane, "Enter")
            time.sleep(1)
        for _ in range(30):
            if cls.get(pane)["state"] != "unknown":
                break
            time.sleep(1)
        got = cls.get(pane)
        watched = run("pgrep", "-f", f"watchdog.py {pane}")[0] == 0
        if got["state"] in ("unknown", "gone") or not watched:
            run("tmux", "kill-pane", "-t", pane)
            return {"error": "unwatched" if got["state"] not in ("unknown", "gone") else "no-status"}
        return {"id": pane, "state": got["state"]}


class PaseoAgent:
    """Chat mode: a Paseo agent takes and gives messages, so there is no screen and there are no keys.
    The advisor is a second Paseo agent, and its watchdog is a detached process."""
    CHAT = True
    STATES = {"running": "working", "initializing": "working", "idle": "idle", "error": "error", "closed": "gone"}
    SETTLED = ("idle", "blocked", "error")
    STORE = Path.home() / ".cache" / "super-advisor"

    @classmethod
    def inspect(cls, target):
        """The agent's record by id, id prefix or name; {} when there is none."""
        a = parse(run("paseo", "inspect", target, "--json")[1])
        if "Id" not in a:
            try:
                rows = json.loads(run("paseo", "ls", "--json")[1])
            except ValueError:
                rows = []
            ids = [r["id"] for r in rows if r.get("name") == target]
            a = parse(run("paseo", "inspect", ids[0], "--json")[1]) if ids else {}
        return a if "Id" in a and not a.get("Archived") else {}

    @classmethod
    def get(cls, target):
        a = cls.inspect(target)
        state = cls.STATES.get(a.get("Status"), "unknown") if a else "gone"
        if state == "gone":
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        if a.get("PendingPermissions"):
            state = "blocked"
        # Paseo counts no turns. A settled agent whose last-usage record changed has ended a turn
        # since the last look, whoever was looking; the count is kept in a file both halves share.
        f = cls.STORE / a["Id"]
        try:
            old: dict = json.loads(f.read_text())
        except (OSError, ValueError):
            old = {"sig": None, "turn": 0}
        sig = json.dumps(a.get("LastUsage") or a.get("UpdatedAt"), sort_keys=True)
        if state in cls.SETTLED and a.get("LastUsage") and sig != old["sig"]:
            old = {"sig": sig, "turn": old["turn"] + 1}
            cls.STORE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(old))
        return {"name": a.get("Name") or "", "state": state, "turn": old["turn"] or -1, "provenance": None, "id": a["Id"]}

    @classmethod
    def own_name(cls):
        a = cls.inspect(os.environ.get("PASEO_AGENT_ID", ""))
        if not a:
            sys.exit("super-advisor: not supported here: Paseo does not know this agent")
        return a.get("Name") or ""

    @classmethod
    def whoami(cls):
        name = cls.own_name()
        a = cls.inspect(os.environ.get("PASEO_AGENT_ID", ""))
        return {"mode": "paseo-agent", "id": a["Id"], "name": name or derived("paseo", a["Id"][:8]),
                "cmdline": f"{a.get('Provider')}/{a.get('Model')} thinking={a.get('Thinking')} mode={a.get('Mode')}"}

    @classmethod
    def wait(cls, target, until=(), timeout=None):
        end = time.time() + timeout / 1000 if timeout else None
        while True:
            state = cls.get(target)["state"]
            if state == "gone":
                return "gone"
            if state in (until or cls.SETTLED):
                return "ok"
            if end and time.time() >= end:
                return "timeout"
            time.sleep(2)

    @classmethod
    def read(cls, target, lines=None, ansi=False):
        return run("paseo", "logs", cls.get(target).get("id", target), "--filter", "text", "--tail", str(lines or 20))[1]

    @classmethod
    def prompt(cls, target, text, wait=False, timeout=None):
        g = cls.get(target)
        if g["state"] in ("gone", "blocked"):
            return g["state"]
        if run("paseo", "send", g["id"], "--no-wait", "--prompt", text)[0] != 0:
            return "gone"
        if not wait:
            return "ok"
        if g["state"] != "working" and cls.wait(target, ("working", "blocked"), 10000) != "ok":
            return "stalled"
        return cls.wait(target, (), timeout)

    @classmethod
    def keys(cls, target, *keys):
        return "unsupported"   # a chat has no keys

    @classmethod
    def stop(cls, target):
        """Drop the -advisor suffix (Paseo cannot clear a name), then archive, which interrupts a running turn."""
        g = cls.get(target)
        if g["state"] == "gone":
            return "gone"
        run("paseo", "agent", "update", g["id"], "--name", g["name"].removesuffix("-advisor") + "-stopped")
        return "ok" if run("paseo", "archive", g["id"], "--force")[0] == 0 else "gone"

    @classmethod
    def notify(cls, title, body):
        return "ok"   # Paseo has no notify command; the watchdog's log line is the record

    @classmethod
    def rename(cls, target, new):
        return "ok" if run("paseo", "agent", "update", target, "--name", new)[0] == 0 else "gone"

    @classmethod
    def create(cls, name, kind, envs, native, prompt=None):
        """`paseo run` a second agent titled <name>, with the handoff as its first prompt, and watch it."""
        if not prompt:
            return {"error": "prompt-required"}
        rc, out = run("paseo", "run", "--no-wait", "-q", "--title", name, "--provider", kind, "--cwd", os.getcwd(),
                      *(x for e in envs for x in ("--env", e)), *native, prompt)
        agent = out.strip().splitlines()[-1].strip() if rc == 0 and out.strip() else ""
        if not cls.inspect(agent):
            return {"error": "run"}
        subprocess.Popen([sys.executable, str(HERE / "watchdog.py"), agent], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"id": agent, "state": cls.get(agent)["state"]}


def websocket(port, path, headers, hello, request, done):
    """One request over a local websocket (T3's server), stdlib only: send hello (if any) and wait for the server's
    first message, send request, and return the first done(message) that is truthy; None on failure."""
    import base64, socket, struct

    def frame(text):   # a client frame is masked
        data, mask = text.encode(), os.urandom(4)
        n = len(data)
        size = bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n)
        return bytes([0x81]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))

    def exact(n):
        b = b""
        while len(b) < n:
            c = sock.recv(n - len(b))
            if not c:
                raise EOFError
            b += c
        return b

    def receive():
        buf = b""
        while True:
            h = exact(2)
            n = h[1] & 0x7F
            n = struct.unpack(">H", exact(2))[0] if n == 126 else struct.unpack(">Q", exact(8))[0] if n == 127 else n
            data, op = exact(n), h[0] & 0x0F
            if op == 8:
                raise EOFError
            if op == 9:   # a ping wants a pong
                sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                continue
            buf += data
            if h[0] & 0x80:
                m = json.loads(buf) if op == 1 else {}
                return m if isinstance(m, list) else [m]   # T3 batches messages in an array

    try:
        sock = socket.create_connection(("127.0.0.1", port), timeout=15)
    except OSError:
        return None
    try:
        extra = "".join(f"{k}: {v}\r\n" for k, v in headers.items())
        sock.sendall(f"GET {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     f"Sec-WebSocket-Key: {base64.b64encode(os.urandom(16)).decode()}\r\nSec-WebSocket-Version: 13\r\n"
                     f"{extra}\r\n".encode())
        resp = b""
        while b"\r\n\r\n" not in resp:
            resp += exact(1)
        if b" 101 " not in resp.split(b"\r\n")[0]:
            return None
        if hello:
            sock.sendall(frame(json.dumps(hello)))
            receive()   # the server's first message: from here it takes requests
        sock.sendall(frame(json.dumps(request)))
        for _ in range(500):
            for m in receive():
                if m.get("_tag") == "Ping":
                    sock.sendall(frame(json.dumps({"_tag": "Pong"})))
                found = done(m)
                if found:
                    return found
        return None
    except (OSError, ValueError, EOFError):
        return None
    finally:
        sock.close()


class T3Thread:
    """Chat mode: T3 threads talk through the T3 server. A message sent to a thread lands there as a
    user turn, and the sender reads the reply from the server. The `t3` CLI can start, send and show;
    interrupt and archive are MCP tools only, so `stop` ends the pair with a marker file, and the worker
    then closes the thread with its own tools (SKILL.md). `rename` sends the app's own command over the
    server's websocket."""
    CHAT = True
    SETTLED = ("idle", "blocked", "error")
    WORKING = ("queued", "running", "starting", "pending")
    END = "super-advisor: this pair has ended: the worker stopped you. End your turn and run nothing more."

    @classmethod
    def t3(cls, *args):
        return run(os.environ.get("T3CODE_CLI_PATH", "t3"), "thread", *args)

    @classmethod
    def marker(cls, thread):
        return PaseoAgent.STORE / (thread.replace(":", "_").replace("/", "_") + ".stopped")

    @classmethod
    def ended(cls):
        """True once the worker has stopped the calling thread: every verb the advisor runs then tells it so."""
        return cls.marker(os.environ.get("T3CODE_THREAD_ID", "-")).exists()

    @classmethod
    def show(cls, target):
        """The thread's record by id or title; {} when there is none, it is archived, or the pair stopped it."""
        t = parse(cls.t3("show", target, "--json")[1]).get("thread")
        if not t:
            try:
                rows = json.loads(cls.t3("list", "--json")[1])
            except ValueError:
                rows = []
            ids = [r["threadId"] for r in rows if isinstance(r, dict) and r.get("title") == target]
            t = parse(cls.t3("show", ids[0], "--json")[1]).get("thread") if ids else None
        return t if t and not t.get("archived") and not cls.marker(t["threadId"]).exists() else {}

    @classmethod
    def get(cls, target):
        t = cls.show(target)
        if not t:
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        active = bool(t.get("activeRunId")) or t.get("status") in cls.WORKING
        state = ("blocked" if t.get("pendingRequestCount") or t.get("status") == "waiting" else
                 "working" if active else "error" if t.get("status") == "failed" else "idle")
        turn = (t.get("runCount") or 0) - (1 if active else 0)   # runCount counts started runs
        return {"name": t.get("title") or "", "state": state, "turn": turn if turn > 0 else -1, "provenance": None,
                "id": t["threadId"]}

    @classmethod
    def own_name(cls):
        t = cls.show(os.environ.get("T3CODE_THREAD_ID", ""))
        if not t:
            sys.exit("super-advisor: not supported here: the T3 server does not know this thread")
        return t.get("title") or ""

    @classmethod
    def whoami(cls):
        name = cls.own_name()
        t = cls.show(os.environ.get("T3CODE_THREAD_ID", ""))
        return {"mode": "t3-thread", "id": t["threadId"], "name": name or derived("t3", t["threadId"][:8]),
                "cmdline": f"{t.get('providerInstanceId')}/{t.get('model')} runtime={t.get('runtimeMode')}"}

    @classmethod
    def wait(cls, target, until=(), timeout=None):
        end = time.time() + timeout / 1000 if timeout else None
        while True:
            if cls.ended():
                sys.exit(cls.END)
            state = cls.get(target)["state"]
            if state == "gone":
                return "gone"
            if state in (until or cls.SETTLED):
                return "ok"
            if end and time.time() >= end:
                return "timeout"
            time.sleep(2)

    @classmethod
    def read(cls, target, lines=None, ansi=False):
        return cls.t3("show", cls.get(target).get("id", target), "--messages", str(lines or 6))[1]

    @classmethod
    def prompt(cls, target, text, wait=False, timeout=None):
        g = cls.get(target)
        if g["state"] in ("gone", "blocked"):
            return g["state"]
        if cls.t3("send", g["id"], text)[0] != 0:   # a busy thread gets it as its next turn
            return "gone"
        if not wait:
            return "ok"
        if g["state"] != "working" and cls.wait(target, ("working", "blocked"), 10000) != "ok":
            return "stalled"
        return cls.wait(target, (), timeout)

    @classmethod
    def keys(cls, target, *keys):
        return "unsupported"

    @classmethod
    def stop(cls, target):
        g = cls.get(target)
        if g["state"] == "gone":
            return "gone"
        m = cls.marker(g["id"])
        m.parent.mkdir(parents=True, exist_ok=True)
        m.write_text(g["name"])   # from here on the thread reads as gone: the watchdog exits, the advisor's verbs refuse
        cls.t3("send", g["id"], cls.END)
        return "ok"

    @classmethod
    def notify(cls, title, body):
        return "ok"

    @classmethod
    def rename(cls, target, new):
        """thread.metadata.update, the command the app's Rename thread sends, over the server's own websocket
        with a 5-minute key revoked after. Not its MCP tool: a key from `t3 auth session issue` carries no
        runtime-mode ceiling, so the tool refuses to change a thread that runs broader than approval-required."""
        cli = os.environ.get("T3CODE_CLI_PATH", "t3")
        key = parse(run(cli, "auth", "session", "issue", "--scope", "orchestration:read", "--scope", "orchestration:operate",
                        "--ttl", "5m", "--label", "super-advisor", "--json")[1])
        if not key.get("token"):
            return "no-key"
        try:
            home = Path(os.environ.get("T3CODE_HOME") or Path.home() / ".t3")
            port = json.loads((home / "userdata" / "server-runtime.json").read_text())["port"]
            command = {"type": "thread.metadata.update", "commandId": str(uuid.uuid4()), "threadId": target, "title": new}
            done = websocket(port, "/ws?orchestrationProtocol=2", {"Authorization": "Bearer " + key["token"]}, None,
                             {"_tag": "Request", "id": "1", "tag": "orchestration.dispatchCommand", "payload": command,
                              "headers": []},
                             lambda m: m.get("_tag") == "Exit" and str(m.get("requestId")) == "1" and m.get("exit"))
            return "ok" if done and done.get("_tag") == "Success" else "refused"
        except (OSError, ValueError, KeyError):
            return "gone"
        finally:
            run(cli, "auth", "session", "revoke", key.get("sessionId", ""))

    @classmethod
    def create(cls, name, kind, envs, native, prompt=None):
        """`t3 thread start` a second thread titled <name>, with the handoff as its first message, and watch it."""
        if not prompt:
            return {"error": "prompt-required"}
        provider, _, model = kind.partition("/")
        out = cls.t3("start", os.getcwd(), prompt, "--title", name, "--provider", provider, "--model", model, "--json", *native)[1]
        thread = parse(out).get("threadId")
        if not thread:
            return {"error": "start", "detail": out.strip()[:200]}
        subprocess.Popen([sys.executable, str(HERE / "watchdog.py"), thread], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"id": thread, "state": cls.get(thread)["state"]}


class Orca:
    """Both Orca modes. The worker is a chat or a terminal agent; the advisor is always a chat, so the
    manuals take the chat path. An agent's name is its Orca title (`orca chat rename`, `orca terminal
    rename`); a manual title held through later turns in a live check. Orca cannot interrupt or close a
    chat from its CLI, so `stop` renames the advisor <name>-stopped, which every verb then reads as gone.
    The chat itself stays open and idle."""
    CHAT = True
    # `waiting` is a chat held at a question or a dialog for the user: live-tested with a pending question.
    STATES = {"working": "working", "blocked": "blocked", "waiting": "blocked", "done": "idle"}
    SETTLED = ("idle", "blocked")
    END = T3Thread.END
    STORE = PaseoAgent.STORE

    @classmethod
    def me(cls):
        """This agent's id: its terminal handle in an Orca terminal, else its chat session id."""
        if mode() == "orca-terminal":
            return os.environ["ORCA_TERMINAL_HANDLE"]
        return os.environ.get("ORCA_AGENT_SESSION_ID", "-")

    @classmethod
    def ended(cls):
        return cls.stopped(cls.by_id(cls.me()) or {})

    @classmethod
    def stopped(cls, r):
        return str(r.get("title") or "").endswith("-stopped")

    @classmethod
    def rows(cls):
        return parse(run("orca", "agent", "list", "--json")[1]).get("result", {}).get("agents", [])

    @classmethod
    def row(cls, target):
        """The agent's record by session id, terminal handle, title or whoami name; {} when there is none or the pair stopped it."""
        sid = target.removeprefix("orca_session_id:")
        short = sid.removeprefix("orca-")   # whoami's own name for an untitled agent: orca-<first 8 of its id>
        r = next((r for r in cls.rows() if r.get("orcaSessionId") == sid or r.get("title") == target
                     or len(short) == 8 and r.get("orcaSessionId", "").startswith(short)), None)
        if r is None and target.startswith("term_"):
            r = cls.by_id(target)
        r = r or {}
        return {} if r and cls.stopped(r) else r

    @classmethod
    def by_id(cls, i):
        """A row by session id or terminal handle. A terminal whose agent has not reported yet gets a bare row."""
        if not i.startswith("term_"):
            return next((r for r in cls.rows() if r.get("orcaSessionId") == i), None)
        t = parse(run("orca", "terminal", "show", "--terminal", i, "--json")[1]).get("result", {}).get("terminal")
        if not t:
            return None
        key = f"{t.get('tabId')}:{t.get('leafId')}"
        r = next((r for r in cls.rows() if r.get("paneKey") == key), {})
        # The row keeps the name; Claude Code overwrites the terminal's own title (Q15 check).
        return {"kind": "terminal", **r, "handle": i, "title": r.get("title") or t.get("title") or ""}

    @classmethod
    def name(cls, r):
        return r.get("title") or "orca-" + (r.get("orcaSessionId") or r["handle"].removeprefix("term_"))[:8]

    @classmethod
    def handle(cls, r):
        """A terminal agent's terminal handle; "" for a chat."""
        if r.get("handle"):
            return r["handle"]
        terms = parse(run("orca", "terminal", "list", "--json")[1]).get("result", {}).get("terminals", [])
        # Orca 1.4.281 lists no recordedPaneKey; the agent's paneKey is the terminal's <tabId>:<leafId>.
        return next((t["handle"] for t in terms if r.get("paneKey") in (t.get("recordedPaneKey"),
                                                                        f"{t.get('tabId')}:{t.get('leafId')}")), "")

    @classmethod
    def get(cls, target):
        r = cls.row(target)
        if not r:
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        # Orca 1.4.281 lists a terminal agent with orcaSessionId null, so its handle is its id.
        i = r.get("orcaSessionId") or r["handle"]
        if "state" not in r:   # an Orca terminal whose agent has not reported its first turn
            return {"name": cls.name(r), "state": "unknown", "turn": -1, "provenance": None, "id": i}
        state = cls.STATES.get(r.get("state"), "unknown")
        # Orca counts no turns. A settled agent whose updatedAt changed has ended a turn since the last look.
        f = cls.STORE / i
        try:
            old: dict = json.loads(f.read_text())
        except (OSError, ValueError):
            old = {"sig": None, "turn": 0}
        sig = str(r.get("updatedAt"))
        if state in cls.SETTLED and sig != old["sig"]:
            old = {"sig": sig, "turn": old["turn"] + 1}
            cls.STORE.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(old))
        return {"name": cls.name(r), "state": state, "turn": old["turn"] or -1, "provenance": None, "id": i}

    @classmethod
    def own_row(cls):
        r = cls.by_id(cls.me())
        if not r:
            sys.exit("super-advisor: not supported here: Orca knows no agent or terminal by this id")
        return r

    @classmethod
    def own_name(cls):
        return cls.own_row().get("title") or ""

    @classmethod
    def whoami(cls):
        r = cls.own_row()
        return {"mode": mode(), "id": r.get("handle") or r["orcaSessionId"], "name": cls.name(r),
                "cmdline": f"{r.get('agent') or 'unknown'} (model unknown)"}

    @classmethod
    def wait(cls, target, until=(), timeout=None):
        end = time.time() + timeout / 1000 if timeout else None
        while True:
            if cls.ended():
                sys.exit(cls.END)
            state = cls.get(target)["state"]
            if state == "gone":
                return "gone"
            if state in (until or cls.SETTLED):
                return "ok"
            if end and time.time() >= end:
                return "timeout"
            time.sleep(2)

    @classmethod
    def read(cls, target, lines=None, ansi=False):
        r = cls.row(target)
        if r.get("handle") and ansi:   # the screen, as `rename` reads it for a draft (plain text: Orca sends no ANSI)
            return run("orca", "terminal", "read", "--terminal", r["handle"])[1]
        if r.get("orcaSessionId"):
            # Orca refuses --limit above 100; ADVISOR.md reads 400 rows
            return run("orca", "agent", "read", r["orcaSessionId"], "--limit", str(min(lines or 6, 100)))[1]
        if r.get("handle"):   # no conversation yet: the terminal's own text
            return run("orca", "terminal", "read", "--terminal", r["handle"], "--limit", str(lines or 6))[1]
        return ""

    @classmethod
    def type_self(cls, text):
        """Orca terminal only: --text alone writes to the PTY verbatim, as typed keys, control bytes included."""
        h = os.environ.get("ORCA_TERMINAL_HANDLE", "")
        run("orca", "terminal", "send", "--terminal", h, "--text", text)
        time.sleep(1)   # Kimi Code takes an Enter right after typed text as a new line
        return "ok" if run("orca", "terminal", "send", "--terminal", h, "--enter")[0] == 0 else "gone"

    @classmethod
    def prompt(cls, target, text, wait=False, timeout=None):
        r, g = cls.row(target), cls.get(target)
        if g["state"] in ("gone", "blocked"):
            return g["state"]
        if r.get("kind") == "terminal":
            # Orca's guide says never to type into another agent; the user started this pair on purpose (Q15).
            rc = run("orca", "terminal", "send", "--terminal", cls.handle(r), "--text", text, "--enter", "--json")[0]
        else:
            rc = run("orca", "orchestration", "send", "--to", "orca_session_id:" + g["id"],
                     "--subject", "super-advisor", "--body", text, "--json")[0]
        if rc != 0:
            return "gone"
        if not wait:
            return "ok"
        if g["state"] != "working" and cls.wait(target, ("working", "blocked"), 10000) != "ok":
            return "stalled"
        return cls.wait(target, (), timeout)

    @classmethod
    def keys(cls, target, *keys):
        return "unsupported"   # no ANSI read in Orca, so there is no suggestion to accept

    @classmethod
    def stop(cls, target):
        g = cls.get(target)
        if g["state"] == "gone":
            return "gone"
        cls.prompt(target, cls.END)
        return cls.rename(g["id"], g["name"].removesuffix("-advisor") + "-stopped")   # from here on it reads as gone

    @classmethod
    def rename(cls, target, new):
        r = cls.row(target) or cls.by_id(target) or {}
        if not r:
            return "gone"
        if r.get("kind") == "terminal":
            return "ok" if run("orca", "terminal", "rename", "--terminal", cls.handle(r), "--title", new)[0] == 0 else "gone"
        return "ok" if run("orca", "chat", "rename", "--session", r["orcaSessionId"], "--name", new)[0] == 0 else "gone"

    @classmethod
    def notify(cls, title, body):
        return "ok"

    @classmethod
    def create(cls, name, kind, envs, native, prompt=None):
        """`orca agent launch` a chat with the handoff as its first prompt, record its id under <name>, and watch it."""
        if not prompt:
            return {"error": "prompt-required"}
        agent, _, model = kind.partition("/")
        model = model.split("[")[0]   # Claude Code's context suffix ([1m]) is no provider model id
        chats = lambda: {r.get("orcaSessionId") for r in cls.rows() if r.get("kind") == "chat"}
        before = chats()
        out = run("orca", "agent", "launch", "--agent", agent, *(("--model", model) if model else ()),
                  "--surface", "chat", "--prompt", prompt, "--json", *native)[1]
        o = parse(out).get("result", {}).get("outcome", {})
        sid = o.get("sessionId")
        if not sid and parse(out).get("error", {}).get("code") == "agent_session_operation_unknown":
            # Orca could not confirm the launch, though the chat may run: adopt the one chat that is new.
            for _ in range(30):
                new = chats() - before - {None}
                if len(new) == 1:
                    sid = new.pop()
                    break
                if len(new) > 1:
                    return {"error": "launch", "detail": "Orca could not confirm the launch, and more than one chat is new"}
                time.sleep(2)
        if not sid:   # a terminal fallback has a handle and no session id
            return {"error": "launch", "detail": out.strip()[:200]}
        for _ in range(30):   # a chat is listed after its first turn starts; the name is the pair's live flag
            run("orca", "chat", "rename", "--session", sid, "--name", name)
            if cls.get(sid)["name"] == name:
                break
            time.sleep(2)
        else:
            return {"error": "unnamed", "id": sid}
        subprocess.Popen([sys.executable, str(HERE / "watchdog.py"), sid], start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"id": sid, "state": cls.get(sid)["state"]}


BACKENDS = {"herdr": Herdr, "tmux": Tmux, "paseo-agent": PaseoAgent, "t3-thread": T3Thread,
            "orca-terminal": Orca, "orca-chat": Orca}
REASONS = {"paseo-terminal": "a Paseo terminal reports no agent state to the CLI; start the worker as a Paseo agent"}


def t3_self(rows):
    """A T3 thread's own id when T3 gave it none (it sets T3CODE_THREAD_ID for its Claude driver only).
    shortcut: the caller is taken to be the one running thread titled *-advisor in this project; with
    two such advisors in one project it cannot tell, and returns "". Upgrade when T3 sets the id."""
    ids = [r["threadId"] for r in rows if isinstance(r, dict) and r.get("status") in T3Thread.WORKING
           and str(r.get("title", "")).endswith("-advisor") and not T3Thread.marker(r["threadId"]).exists()]
    return ids[0] if len(ids) == 1 else ""


def rename(b, new):
    """Rename the caller, its live advisor to <new>-advisor, and in terminal mode the CLI's own session."""
    why = bad_name(new)
    if why:
        return {"error": "name", "detail": why}
    me = b.whoami()
    taken = b.get(new)
    if taken["state"] != "gone" and taken.get("id") != me["id"]:
        return {"error": "taken", "detail": f"a live agent is already named {new}"}
    adv = b.get(me["name"] + "-advisor")
    word = b.rename(me["id"], new)
    if word != "ok":
        return {"error": word}
    out = {"name": new, "advisor": None, "session": None}
    if adv["state"] != "gone":
        out["advisor"] = new + "-advisor" if b.rename(adv["id"], new + "-advisor") == "ok" else "not renamed"
    typing = hasattr(b, "type_self") and mode() != "orca-chat"   # terminal mode: the CLI has an input box
    cline = typing and own_cline_session()
    if cline:   # Cline has no rename inside its session; it renames from outside, by session id
        out["session"] = ("set with cline history update" if run("cline", "history", "update", "--session-id", cline,
                                                                  "--title", new)[0] == 0 else "not set: cline history update failed")
    elif typing:   # the CLI keeps a session name of its own
        cmds = session_commands()
        kind = own_harness(cmds)
        box = draft(b.read(me["id"], None, True)) if kind else ""
        cmd = cmds.get(kind, "").removesuffix("▭")
        out["session"] = ("not set: no rename command known for this CLI" if not kind else
                          "not set: a draft in the input box" if box == "draft" else
                          "not set: no input box on the screen" if box != "empty" else
                          f"set with {cmd}" if type_rename(b, cmd, new, cmds[kind].endswith("▭")) else "not set: send failed")
    return out


def adopt_label(b):
    """An unnamed worker's name from its tab (Herdr) or window (tmux) label, taken through rename, which
    refuses a label that breaks the name rule or names another live agent; "" when there is none to take.
    A refused label goes to stderr with its reason, so the chooser can say why it asks for a name."""
    label = b.tab_label() if hasattr(b, "tab_label") else ""
    out = rename(b, label) if label else {}
    if "error" in out:
        print(f"label {label!r} not taken: {out.get('detail', out['error'])}", file=sys.stderr)
    return label if label and "error" not in out else ""


def type_rename(b, cmd, new, dialog):
    """Type the CLI's rename. A dialog (OpenCode) opens holding the old name: Ctrl-U clears it, then the name goes in."""
    if not dialog:
        return b.type_self(f"{cmd} {new}") == "ok"
    if b.type_self(cmd) != "ok":
        return False
    time.sleep(1)   # let the dialog open
    return b.type_self("\x15" + new) == "ok"


def pane_alive(m, pane):
    """False when this shell names a pane that no longer exists: a harness that runs commands in a
    shared daemon (Codex's code mode) hands them the daemon's variables, from the pane that started it."""
    # shortcut: catches a dead pane only, not another live one; upgrade if that case is seen live
    if m == "herdr":
        return bool(pane) and run("herdr", "pane", "get", pane)[0] == 0
    return pane in run("tmux", "list-panes", "-a", "-F", "#{pane_id}")[1].split()


def backend():
    m = mode()
    if not m:
        os.environ.update(chat_ids(proc_environ, os.getpid(), proc_parent))
        m = mode()
    if not m and os.environ.get("T3CODE_CLI_PATH"):
        try:
            me = t3_self(json.loads(T3Thread.t3("list", "--json")[1]))
        except ValueError:
            me = ""
        if me:
            os.environ["T3CODE_THREAD_ID"] = me
            m = mode()
    if m not in BACKENDS:
        sys.exit(f"super-advisor: not supported here: {REASONS[m]}" if m in REASONS else
                 f"super-advisor: {m} is not supported yet" if m else
                 "super-advisor: not supported here (no tmux, Herdr, Paseo, Orca or T3 Code session found)")
    pane = os.environ.get({"herdr": "HERDR_PANE_ID", "tmux": "TMUX_PANE"}.get(m, ""), "")
    if m in ("herdr", "tmux") and not pane_alive(m, pane):
        sys.exit(f"super-advisor: not supported here: this shell names {m} pane {pane or '(none)'}, which does not "
                 "exist; its variables belong to another pane (Codex runs commands in a shared daemon). "
                 "Start the CLI with its own pane's variables")
    if getattr(BACKENDS[m], "ended", lambda: False)():
        sys.exit(T3Thread.END)
    return BACKENDS[m]


def main(argv):
    p = argparse.ArgumentParser(prog="mux.py")
    sub = p.add_subparsers(dest="verb", required=True)
    sub.add_parser("whoami")
    sub.add_parser("name")
    sub.add_parser("rename").add_argument("new")
    c = sub.add_parser("create")
    c.add_argument("name"), c.add_argument("kind"), c.add_argument("--env", action="append", default=[])
    c.add_argument("--prompt")
    sub.add_parser("get").add_argument("target")
    w = sub.add_parser("wait")
    w.add_argument("target"), w.add_argument("--until", action="append", default=[]), w.add_argument("--timeout", type=int)
    r = sub.add_parser("read")
    r.add_argument("target"), r.add_argument("--lines", type=int), r.add_argument("--ansi", action="store_true")
    s = sub.add_parser("prompt")
    s.add_argument("target"), s.add_argument("text"), s.add_argument("--wait", action="store_true")
    s.add_argument("--timeout", type=int)
    k = sub.add_parser("keys")
    k.add_argument("target"), k.add_argument("keys", nargs="+")
    sub.add_parser("stop").add_argument("target")
    n = sub.add_parser("notify")
    n.add_argument("title"), n.add_argument("body")
    cut = argv.index("--") if "--" in argv else len(argv)   # all after a bare -- is the CLI's own
    a, native = p.parse_args(argv[:cut]), argv[cut + 1:]
    b = backend()
    if a.verb == "whoami":
        out = b.whoami()
    elif a.verb == "name":
        out = b.own_name() or adopt_label(b)
    elif a.verb == "rename":
        out = rename(b, a.new)
    elif a.verb == "create":
        if getattr(b, "CHAT", False):   # a chat starts on its first prompt
            out = b.create(a.name, a.kind, a.env, native, a.prompt)
        else:
            out = b.create(a.name, a.kind, a.env, native)
            if a.prompt and "id" in out:
                b.prompt(out["id"], a.prompt)
    elif a.verb == "get":
        out = b.get(a.target)
    elif a.verb == "wait":
        out = b.wait(a.target, a.until, a.timeout)
    elif a.verb == "read":
        out = b.read(a.target, a.lines, a.ansi)
    elif a.verb == "prompt":
        out = b.prompt(a.target, a.text, a.wait, a.timeout)
    elif a.verb == "keys":
        out = b.keys(a.target, *a.keys)
    elif a.verb == "stop":
        out = b.stop(a.target)
    else:
        out = b.notify(a.title, a.body)
    print(json.dumps(out) if isinstance(out, dict) else out)
    return 0 if isinstance(out, dict) and "error" not in out or out == "ok" or a.verb in ("read", "name") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
