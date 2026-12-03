# Verbs and modes

`mux.py` is the one script that `SKILL.md`, `ADVISOR.md` and `watchdog.py`
call. It has eleven verbs and translates each to the tool the worker runs in.
This file is the map: the terms, how the mode is found, and the eleven verbs in
each mode.

## Terms

- **Worker**: the agent doing the user's work. **Advisor**: the read-only
  agent that answers for the user and leads the worker to its next task.
- **Harness**: the coding CLI an agent runs in: Claude Code, Codex, pi and
  the other rows of `HARNESS-CLIS.md`.
- **Terminal multiplexer**: a tool that runs harnesses in terminal panes:
  tmux and Herdr. It has terminal mode only.
- **ADE** (agentic development environment): an app that runs and manages
  agents: Paseo, Orca and T3 Code. Paseo and Orca have both modes; T3 Code
  has agent mode only.
- **Terminal mode**: the harness runs in a terminal pane and draws its own
  screen. How the other half reads and drives it depends on the tool: in
  `tmux` and `herdr` it reads the screen and can send keys; with an
  `orca-terminal` worker it reads the conversation and has no mux keys.
- **Agent mode**: the agent is a session with no screen. The other half
  sends it a message, which lands as a user turn, and reads its reply from the
  tool.
- **Mode names**, as `mux whoami` prints them: `tmux`, `herdr`,
  `orca-terminal` (terminal mode); `paseo-agent`, `orca-chat`, `t3-thread`
  (agent mode). The last two keep the tool's own
  noun: Orca calls an agent-mode session a chat, and T3 Code calls it a
  thread.

Paseo has both modes, but the skill uses its agent mode only: a worker in a
Paseo terminal is refused (*Gates*).

**Status.** The six modes have each passed a live pair run.

## Finding the mode

The worker's mode is the first rule that matches. The terminal-mode rules
come first, because an ADE's variable passes to anything its agent starts.

| Order | Test | Worker mode | Advisor is created as |
|---|---|---|---|
| 1 | `TERM_PROGRAM=tmux` and `$TMUX` set | `tmux` | tmux pane, split right |
| 2 | `TERM_PROGRAM=herdr` and `HERDR_ENV=1` | `herdr` | Herdr pane, split right |
| 3 | `TERM_PROGRAM=Orca` and `ORCA_TERMINAL_HANDLE` set | `orca-terminal` | Orca chat |
| 4 | `TERM_PROGRAM=kitty` and `PASEO_TERMINAL_ID` set | none: a Paseo terminal | refused (*Gates*) |
| 5 | `PASEO_AGENT_ID` set, whatever `TERM_PROGRAM` holds | `paseo-agent` | Paseo agent |
| 6 | `ORCA_AGENT_SESSION_ID` set | `orca-chat` | Orca chat |
| 7 | `T3CODE_THREAD_ID` set | `t3-thread` | T3 thread |
| none | | unsupported | — |

When the shell's own environment matches no rule, rules 5 to 7 also look at
the parent processes, because a harness can hide the variable from its shell
(Codex with `inherit = "core"`). T3 Code sets `T3CODE_THREAD_ID` for its
Claude driver only, so a T3 thread on another driver, which has only
`T3CODE_CLI_PATH`, is taken to be the one running thread in its project
titled `*-advisor` that the pair has not stopped.

The advisor always lives in the worker's tool, and in an ADE it is always in
agent mode: an `orca-terminal` worker gets an Orca chat. Only tmux and Herdr
give the advisor a pane, and there its watchdog runs in that pane. An
agent-mode advisor's watchdog is a detached process that the worker starts.

## Verbs

| Verb | Purpose | Called by |
|---|---|---|
| `whoami` | Detect the mode. Print the caller's own id, its name, and its command line or model. An unnamed caller gets `<tool>-<id>` as its name. | worker |
| `name` | Print the caller's own registered name on one line, or an empty line when it has none; `whoami` derives its `<tool>-<id>` name from that empty answer. In `tmux` and `herdr` mode an unnamed caller first takes its tab's (Herdr) or window's (tmux) label through `rename`, when the user set the label and the tab holds exactly one live agent (Herdr) or the window exactly one pane (tmux, so a second shell pane counts); a label that `rename` refuses leaves it unnamed, and prints `label '<label>' not taken: <reason>` on stderr. | worker |
| `rename` | Rename the caller, and its live advisor to `<new>-advisor` in the same call, so `name` prints the new name. In terminal mode it then types the CLI's own rename command (the *Rename* column of `HARNESS-CLIS.md`; per CLI in *The CLI's own session name* below) into the CLI's input box, unless the box holds a draft. A new name starts with a lowercase letter, has at most 24 lowercase letters, digits, `_` or `-`, does not end in `-advisor`, and no other live agent has it; `rename` refuses any other, and never converts one. | worker, user |
| `create` | Make the advisor under the name `<worker>-advisor`, start its watchdog, launch the chosen model, print the advisor's id. | worker |
| `get` | Print one target's name, state (`working`, `idle`, `done`, `blocked`, `unknown`, `gone`), turn number and prompt provenance. | advisor, watchdog |
| `wait` | Block until the target settles, or until a named state, with a timeout. | advisor, watchdog |
| `read` | Print the target's latest output: the last N rows, or the visible screen with ANSI attributes on request. In agent mode, the last messages. | advisor, worker |
| `prompt` | Send text to the target and submit it; it can also wait for that turn to end. | advisor, worker, watchdog |
| `keys` | Send single keys (`right`, `enter`, `esc`). Terminal mode only. | advisor |
| `stop` | End the pair: remove the `-advisor` flag, interrupt the advisor, close or archive it. | worker |
| `notify` | Tell the user something when no agent is there to read it. | watchdog |

`create` and `stop` always act on the advisor, and `keys` always acts on the
worker. The others act on either. With an `orca-terminal` worker,
the worker is in terminal mode and the advisor in agent mode, so those cells
name both halves.

## Terminal mode

| Verb | `tmux` | `herdr` | `orca-terminal` |
|---|---|---|---|
| `whoami` | `$TMUX_PANE`; model from own process args | `$HERDR_PANE_ID` + `agent get`; command line from `pane process-info` | `$ORCA_TERMINAL_HANDLE`, which is also its `id` (Orca 1.4.281 lists a terminal agent with `orcaSessionId` null); works before the first turn; model unknown |
| `name` | `#{@name}` of `$TMUX_PANE`; refused as `whoami` is without program status. Unnamed: `#{window_name}` when `#{automatic-rename}` is `0` (the user renamed the window) and `#{window_panes}` is `1` | `agent get $HERDR_PANE_ID` → `result.agent.name`. Unnamed: `tab get <its tab_id>` → `label`, when the label is not the tab's `number` (a new tab's label) and `agent list` has one agent in that tab | the `title` of its row in `orca agent list --json` (the row whose `paneKey` is the terminal's `tabId:leafId`, from `orca terminal show --terminal $ORCA_TERMINAL_HANDLE`); before the agent's first report, the terminal's own `title` |
| `rename` | `set-option -p @name` on `$TMUX_PANE` | `agent rename $HERDR_PANE_ID <name>` | `orca terminal rename --terminal $ORCA_TERMINAL_HANDLE --title <name>` |
| `create` | `split-window -h -d -c "$PWD"`, `set-option -p @name`, then `send-keys` the watchdog and the CLI | `pane split`, `pane run` the watchdog, `agent start` | as `orca-chat` |
| `get` | `list-panes -a -F '#{pane_id} #{@name} #{pane_program_state} …'`; the turn is counted in the pane options `@mux_state` and `@mux_turn` | `agent get` | worker: its row, found by handle as for `name`; `unknown` before the agent's first report, never `gone`. Advisor: as `orca-chat` |
| `wait` | poll `get` | `agent wait` | poll `get` every 2 s |
| `read` | `capture-pane -p -S -400`; `-e` for ANSI | `agent read` | `orca agent read <id> --limit N`: the conversation, when the row has a session id; else `orca terminal read --terminal <handle>` |
| `prompt` | `set-buffer` + `paste-buffer -p` (a bracketed paste, so a newline does not submit), then `send-keys Enter` | `agent prompt` | worker: `orca terminal send --terminal <handle> --text … --enter`, on the target's handle. Advisor: as `orca-chat` |
| `keys` | `send-keys Right`, `Enter`, `Escape` | `agent send-keys` | none: with no ANSI read there is no suggestion to accept |
| `stop` | `set-option -p -u @name`, `send-keys Escape`, `kill-pane` | `agent rename --clear`, `agent send-keys esc`, `pane close` | as `orca-chat` |
| `notify` | `display-message` (the status line) | `notification show` | log line |

## The CLI's own session name

In terminal mode (tmux, Herdr), `mux rename <name>` sets the tool's name first,
then the coding CLI's own session name. It types the CLI's command into the
CLI's own input box and waits 1 s before Enter. It skips this step when the box
holds a draft. In an Orca terminal it types the same way, with `orca terminal
send --text` and then `--enter`. In agent mode the tool's name is the only
name.

`mux` reads the commands from the *Rename* column of
`HARNESS-CLIS.md`, which is the source of truth; this table
is a summary of it, with each live result.

| CLI | What `rename` does | Live result |
|---|---|---|
| Claude Code | types `/rename <name>` | passed, also during a turn under `mux rename`, in Herdr and tmux |
| Kimi Code | types `/title <name>` | passed during a turn under `mux rename` in Herdr; saved in the session's `state.json` |
| Copilot | types `/rename <name>` | passed |
| Codex | types `/rename <name>` | passed |
| Antigravity | types `/rename <name>` | passed |
| Cursor | types `/rename <name>` | passed |
| Grok Build | types `/rename <name>` | passed |
| oh-my-pi | types `/rename <name>` | passed (its `/title` goes to the model) |
| Qoder | types `/rename <name>` | passed |
| Devin | types `/rename-session <name>` | passed |
| pi | types `/name <name>` | passed |
| Hermes | types `/title <name>` | passed; saved on the first message |
| OpenCode | types `/rename` and Enter; in the dialog that opens, Ctrl-U (it holds the old title), then `<name>` and Enter | passed by hand in tmux, Herdr and an Orca terminal; under `mux rename` in Herdr and an Orca terminal (Q122). Needs a session: OpenCode starts one on the first message |
| Cline | runs `cline history update --session-id <id> --title <name>` from outside; the id is the `cline history` row whose `pid` is one of its parent processes | passed during a turn in Herdr; needs `cline --data-dir ~/.cline/data` (Q117), and Cline cannot pair in tmux |

Unless noted, a command was tested with the CLI idle in a new session. Kiro has
no command `mux` can type (`none ¶` in `HARNESS-CLIS.md`), so it gets the tool's
name only.

## Agent mode

| Verb | `paseo-agent` | `orca-chat` | `t3-thread` |
|---|---|---|---|
| `whoami` | `$PASEO_AGENT_ID`; model from `paseo inspect --json` | `$ORCA_AGENT_SESSION_ID`; the name is the chat's title, or `orca-<first 8 of the id>` untitled; model unknown | `$T3CODE_THREAD_ID`; provider instance and model from `t3 thread show --json` |
| `name` | `paseo inspect $PASEO_AGENT_ID --json` → `Name` | the `title` of its own row in `orca agent list --json` | `t3 thread show $T3CODE_THREAD_ID --json` → `thread.title` |
| `rename` | `paseo agent update <id> --name <name>` | `orca chat rename --session <id> --name <name>` | `thread.metadata.update`, the command the app's Rename thread sends, over the server's websocket (`/ws?orchestrationProtocol=2`) with a 5-minute key from `t3 auth session issue`, revoked after |
| `create` | `paseo run --no-wait --title <w>-advisor --provider <p>/<model> --mode <no-prompt mode> --thinking <e> --cwd "$PWD" "<handoff>"`, then the watchdog as a detached process | `orca agent launch --agent <id> --model <m> --effort <e> --surface chat --prompt "<handoff>"`, then `orca chat rename --session <id> --name <w>-advisor`, retried until the chat is listed with that title; then the watchdog as a detached process | `t3 thread start <cwd> "<handoff>" --title <w>-advisor --provider <instance> --model <slug>`, then the watchdog as a detached process |
| `get` | `paseo inspect <id> --json` (`Status`, `PendingPermissions`); a turn is counted when a settled agent's `LastUsage` has changed | `orca agent list --json` (`working`; `blocked` and `waiting` read as blocked; `done` reads as idle); a turn is counted when a settled agent's `updatedAt` has changed | `t3 thread show <id> --json` (`status`, `activeRunId`, `pendingRequestCount`); the turn is `runCount`, less the run still active |
| `wait` | poll `get` every 2 s | poll `get` every 2 s | poll `get` every 2 s |
| `read` | `paseo logs <id> --filter text --tail N` | `orca agent read <id> --limit N` | `t3 thread show <id> --messages N` |
| `prompt` | `paseo send <id> --no-wait --prompt "<text>"`; refused while a permission is pending | `orca orchestration send --to orca_session_id:<id> --subject super-advisor --body "<text>"`; it lands as a user turn in an inter-agent frame | `t3 thread send` |
| `keys` | none | none | none |
| `stop` | `paseo agent update --name <w>-stopped`, then `paseo archive --force`, which interrupts a running turn | one closing message, then `orca chat rename` to `<w>-stopped`, which every verb reads as `gone`; the chat stays open and idle, because the CLI cannot close one | a marker file ends the loop (the thread reads as `gone`, the advisor's verbs refuse); then the worker calls MCP `t3_thread_interrupt` (`stop: true`) and `t3_thread_organize` (archive) |
| `notify` | log line | log line | log line |

## What the tables show

- **`keys` exists in terminal mode only.** So the advisor can accept Claude
  Code's prompt suggestion for tmux and Herdr workers. Orca has no ANSI read,
  so the advisor cannot see a suggestion there, and it composes its own text.
- **`notify` is a desktop notification in Herdr only.** tmux shows it in the
  status line of an attached client; elsewhere the watchdog writes a log line.
- **A turn counter exists in Herdr (`completion_seq`) and T3 Code
  (`runCount`) only.** Elsewhere `mux.py` derives one: it counts each change
  from `working` to a settled state.
- **T3 threads never talk to each other directly.** The T3 server sits in the
  middle: a message sent to a thread lands there as a user turn, and the
  sender reads the reply from the server. So the loop is pull-only, as it is
  in Herdr.

## Gates

A mode ships only after one live pair run, from `create` to `stop`. A mode
that fails its gate ships as "not supported", with the reason.

- **`tmux`** (passed) needs a tmux that has `pane_program_state` (OSC 7501
  program status; newer than 3.8). The worker and the advisor must each report
  it: Claude Code, Codex or pi. There is no screen heuristic. `whoami` exits
  with the reason when the worker's own pane shows no status.
- **A Paseo terminal** is not supported: it reports no agent state to the
  CLI, and a CLI running in it overwrites a renamed title. `mux.py` refuses
  it and tells the user to start the worker as a Paseo agent (Q102, Q112).
- **`blocked` is live-tested in the three ADEs**: a pending permission in
  Paseo, a pending question in T3 Code, and Orca's `waiting` on a question
  each read as `blocked`, and `prompt` refuses to send into it.
- **`paseo-agent`** (passed): each half is a Paseo agent. Paseo marks a
  message with its sender, so the worker sees the advisor's texts as agent
  messages; `SKILL.md` tells it to take them as the user's.
- **`orca-chat` and `orca-terminal`** (passed, with one point failed and
  worked around): a chat receives `orchestration send` as a user turn, also
  while it works, and a chat advisor ran shell commands with no permission
  dialog. An agent's name is its Orca title (`orca chat rename`, `orca
  terminal rename`); a manual title held through two later turns, for a chat
  and for a terminal agent running Claude Code, and a rename does not move
  `updatedAt`, so it is no turn. No CLI command stops or closes a chat, so
  `stop` renames the advisor `<w>-stopped`, which reads as gone; the chat
  stays open and idle for the user to close. With an
  `orca-terminal` worker, the advisor's text is typed in with `orca terminal
  send`, against Orca's own guide. A terminal agent is listed only after its
  first turn, so `whoami` fails before that.
- **`t3-thread`** (passed): the `t3` CLI starts, sends and shows; interrupt
  and archive are MCP tools only. So `mux.py stop` ends the loop with a marker
  file, and the worker closes the advisor's thread with its own
  `t3_thread_interrupt` and `t3_thread_organize`. A T3 project must hold the
  worker's cwd, and `create` needs a provider instance and a model slug.
  `rename` does not use the MCP tool `t3_thread_update`: a key from `t3 auth
  session issue` carries no runtime-mode ceiling, so the tool refuses to
  change a thread that runs broader than `approval-required`.
- Verified: a Paseo terminal sets `TERM_PROGRAM=kitty` and
  `PASEO_TERMINAL_ID`; an Orca terminal agent has `TERM_PROGRAM=Orca`,
  `ORCA_TERMINAL_HANDLE` and `ORCA_PANE_KEY`, and no `ORCA_AGENT_SESSION_ID`;
  an Orca chat has `ORCA_AGENT_SESSION_ID` and no `TERM_PROGRAM`.
