# super-advisor

Pair a worker agent with one **advisor** — a stronger model, running beside it, that answers the
worker's questions on the user's behalf to unblock it and leads it to its next task.

It runs in two kinds of tool. In a **terminal multiplexer** (tmux, [Herdr](https://github.com/herdrdev/herdr)),
both halves are panes in **terminal mode**: the advisor reads the worker's screen and types. In an
**ADE**, an agentic development environment (Paseo, Orca, T3 Code), the advisor is in **agent mode**:
it sends messages and reads replies, and the worker may be in either mode, except that a Paseo
terminal worker is refused. [`references/VERBS.md`](references/VERBS.md) defines the terms and holds the map and each
mode's gate.
Until 2.0.0 this skill was named `herdr-advisor`.

The worker does all the work and makes every change. The advisor is a **read-only leaf**: it never
edits, it tells the worker what to change. A worker that stops with *"still waiting on your go"*
gets `go` and keeps moving — which is the point. The pair runs while you are away.

Invoked by the user (`/super-advisor`); the agent invokes it itself in one case only: a grilling
session ends, the user confirms a plan for it to execute, and no advisor pair is live.

## Install

### Universal (any skills-compatible agent)

```text
npx skills add OpenSWE/skills --skill super-advisor
```

### Claude Code (plugin)

```text
/plugin marketplace add OpenSWE/skills
/plugin install skills@openswe   # all four OpenSWE skills
```

### Any install path works

The watchdog's launch line, the advisor's handoff prompt and five harness rows name files by
`<skill-dir>`, the folder that holds `SKILL.md`, and `scripts/watchdog.py` finds `ADVISOR.md` one level above itself.
So the skill runs wherever it lands: `~/.agents/skills/super-advisor/` from `npx skills add`, a
folder under `~/.claude/plugins/` from the plugin, or a git clone you `agent-sync adopt`.

## Requirements

| | |
|---|---|
| [Herdr](https://github.com/herdrdev/herdr), tmux, Paseo, T3 Code or Orca | The supported tools; elsewhere the skill says so and stops. In Paseo the worker must be a Paseo agent, not a Paseo terminal. tmux must have `pane_program_state` (OSC 7501 program status, newer than 3.8), and the worker and the advisor must each be Claude Code, Codex or pi. |
| The `herdr` skill | A **separate** skill this one reads before operating on agents: `npx skills add herdrdev/herdr`. Not bundled here. |
| `python3` | The shared script, the watchdog and their self-tests. Standard library only — no packages to install. |
| macOS | Only for the watchdog log at `~/Library/Logs/super-advisor.log`. Everything else is portable. |
| A second CLI, logged in | The advisor runs in its own harness. 16 CLIs are mapped in `references/HARNESS-CLIS.md`. |

## What's in it

All in this folder:

| File | Reader | Purpose |
|---|---|---|
| `SKILL.md` | the **worker** | Choose the advisor, create it, hand off, stop the pair. |
| `ADVISOR.md` | the **advisor** | Read-only rules, the ping-pong loop and its state, the AFK and next-task stages, next-task sources, end conditions. |
| `references/MODELS.md` | worker | 29 models ranked by DeepSWE v1.1 Pass@1, plus who is eligible to advise whom. |
| `references/HARNESS-CLIS.md` | worker | 16 coding-agent CLIs: Herdr `kind`, effort rung, exact launch arguments, each CLI's own session-rename command, and per-CLI gaps. |
| `scripts/mux.py` | — | The shared layer: eleven verbs (`whoami`, `name`, `rename`, `create`, `get`, `wait`, `read`, `prompt`, `keys`, `stop`, `notify`) that both manuals and the watchdog call, translated per tool, plus the `paseo-terminal-rename` utility. |
| `references/VERBS.md` | — | The map of eleven verbs by seven modes, and each mode's gate. |
| `scripts/watchdog.py` | — | Keeps the advisor's loop alive from *outside* its harness: re-prompts any turn that ends while the pane still holds an advisor name. 8 blocks/hour cap; exits when the name is cleared. |
| `scripts/watchdog_selftest.py` | — | 8 offline scenarios against a fake `herdr` on `PATH`. No Herdr needed. |
| `scripts/mux_selftest.py` | — | Mode detection, and the Herdr, tmux, Paseo agent, T3 thread and Orca translations against a fake runner. |
| `harness/` | — | Per-CLI read-only permission configs (Devin, Kimi, Kiro, oh-my-pi, OpenCode). `scripts/launch-test.sh` launches a row live. |

## Testing

Offline, no Herdr required — this is the regression gate:

```sh
cd skills/super-advisor/scripts && python3 watchdog_selftest.py && python3 mux_selftest.py   # prints: ok, twice
```

The first takes the path to `watchdog.py` as an optional argument, defaulting to the current directory.

Live, one `references/HARNESS-CLIS.md` row end to end (needs a running Herdr session and that CLI logged in) —
it splits a pane, plants the watchdog, starts the agent, verifies a re-prompt, clears the name,
verifies the watchdog exits, then closes the pane:

```sh
sh scripts/launch-test.sh <root-pane> <kind> [--env K=V ...] -- <native args>
```

A row in `references/HARNESS-CLIS.md` without a `†` is one this has passed.

## Why the rules are what they are

[`DECISIONS.md`](DECISIONS.md) — Q22 onward, recording every consequential call behind
this skill, kept per the [`log-decisions`](https://github.com/OpenSWE/skills) skill. Start
there before changing a rule; most of them are load-bearing in a way that is not obvious.

## Provenance

Extracted from [`soulmachine/skills`](https://github.com/soulmachine/skills) with its full commit
history, then kept in `OpenSWE/herdr-advisor` until 2026-10-14, when it moved here, history included.
Configs ship with placeholders (`<model-id>`, `<your-devin-org-id>`) — fill them in before
first use.

## License

MIT
