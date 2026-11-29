#!/usr/bin/env python3
"""super-advisor's shared layer: nine verbs, one translation per tool.

SKILL.md, ADVISOR.md and watchdog.py call only this file, so each tool's
commands are written once. VERBS.md maps every verb to every mode.

    mux.py whoami                                  → {"mode", "id", "name", "cmdline"}
    mux.py create <name> <kind> [--env K=V]... -- <native args>   → {"id", "state"}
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
import subprocess
import sys
import time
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


def run(*args):
    """(exit status, stdout + stderr) of a command; (1, "") when it cannot start."""
    try:
        p = subprocess.run(args, capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
    except OSError:
        return 1, ""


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
    def whoami(cls):
        pane = os.environ.get("HERDR_PANE_ID", "")
        a = parse(run("herdr", "agent", "get", pane)[1]).get("result", {}).get("agent", {})
        info = parse(run("herdr", "pane", "process-info", "--pane", pane)[1]).get("result", {}).get("process_info", {})
        mine = [p["cmdline"] for p in info.get("foreground_processes", [])
                if p.get("cmdline") and os.path.basename(p.get("argv0") or "") == a.get("agent")]
        return {"mode": "herdr", "id": pane, "name": a.get("name") or "", "cmdline": mine[0] if mine else "unknown"}

    @classmethod
    def get(cls, target):
        a = parse(run("herdr", "agent", "get", target)[1]).get("result", {}).get("agent")
        if a is None:
            return {"name": "", "state": "gone", "turn": -1, "provenance": None}
        turn = a.get("completion_seq", a.get("turn"))   # `turn` on a herdr that predates completion_seq
        return {"name": a.get("name") or "", "state": a.get("agent_status") or "unknown",
                "turn": -1 if turn is None else turn,
                "provenance": a.get("composer", {}).get("evidence", {}).get("provenance")}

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


BACKENDS = {"herdr": Herdr}


def backend():
    m = mode()
    if m not in BACKENDS:
        sys.exit(f"super-advisor: {m} is not supported yet" if m else
                 "super-advisor: not supported here (no tmux, Herdr, Paseo, Orca or T3 Code session found)")
    return BACKENDS[m]


def main(argv):
    p = argparse.ArgumentParser(prog="mux.py")
    sub = p.add_subparsers(dest="verb", required=True)
    sub.add_parser("whoami")
    c = sub.add_parser("create")
    c.add_argument("name"), c.add_argument("kind"), c.add_argument("--env", action="append", default=[])
    c.add_argument("native", nargs=argparse.REMAINDER)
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
    a = p.parse_args(argv)
    b = backend()
    if a.verb == "whoami":
        out = b.whoami()
    elif a.verb == "create":
        out = b.create(a.name, a.kind, a.env, a.native[1:] if a.native[:1] == ["--"] else a.native)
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
    return 0 if isinstance(out, dict) and "error" not in out or out == "ok" or a.verb == "read" else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
