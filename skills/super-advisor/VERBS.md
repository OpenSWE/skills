# Verbs and modes

`mux.py` is the one script that `SKILL.md`, `ADVISOR.md` and `watchdog.py`
call. It has nine verbs, and it translates each to the tool the worker runs
in. This file is the map: nine verbs by seven modes.

**Status.** The `herdr`, `tmux`, `Paseo agent`, `T3 thread`, `Orca chat` and
`Orca terminal` columns are implemented, and each has passed a live pair run.
The `Paseo terminal` worker failed its gate and is refused with the reason;
its column is the plan that failed.

## Modes

The worker's mode is the first rule that matches. The terminal pairs come
first, because a chat tool's variable can be inherited by anything it starts.

| Order | Test | Worker mode | Advisor is created as |
|---|---|---|---|
| 1 | `TERM_PROGRAM=tmux` and `$TMUX` set | tmux | tmux pane, split right |
| 2 | `TERM_PROGRAM=herdr` and `HERDR_ENV=1` | herdr | herdr pane, split right |
| 3 | `TERM_PROGRAM=Orca` and `ORCA_TERMINAL_HANDLE` set | Orca terminal | Orca chat |
| 4 | `TERM_PROGRAM=kitty` and `PASEO_TERMINAL_ID` set | Paseo terminal | not supported (see Gates) |
| 5 | `PASEO_AGENT_ID` set, whatever `TERM_PROGRAM` holds | Paseo agent | Paseo agent |
| 6 | `ORCA_AGENT_SESSION_ID` set | Orca chat | Orca chat |
| 7 | `T3CODE_THREAD_ID` set | T3 thread | T3 thread |
| none | | unsupported | — |

Rules 5 to 7 also look at the parent processes when the shell's own environment matches no rule: a harness can hide the variable from its shell (Codex with `inherit = "core"`). T3 sets `T3CODE_THREAD_ID` for its Claude driver only, so a T3 thread on another driver, which has only `T3CODE_CLI_PATH`, is taken to be the one running thread in its project titled `*-advisor` that the pair has not stopped.

Rows 1 to 4 are **terminal mode**: the worker has a screen to read and takes
keys. Rows 5 to 7 are **chat mode**: the worker takes and gives messages. The
advisor always lives in the worker's tool. Only tmux and herdr give it a pane,
and there the watchdog runs in that pane; a chat advisor's watchdog is a
detached process that the worker starts.

## Verbs

| Verb | Purpose | Called by |
|---|---|---|
| `whoami` | Detect the mode. Print the caller's own id, its name, and its command line or model. | worker |
| `create` | Make the advisor under the name `<worker>-advisor`, start its watchdog, launch the chosen model, print the advisor's id. | worker |
| `get` | Print one target's name, state (`working`, `idle`, `done`, `blocked`, `unknown`, `gone`), turn number and prompt provenance. | advisor, watchdog |
| `wait` | Block until the target settles, or until a named state, with a timeout. | advisor, watchdog |
| `read` | Print the target's latest output: the last N rows, or the visible screen, with ANSI attributes on request. In chat mode, the last messages. | advisor, worker |
| `prompt` | Send text to the target and submit it; it can also wait for that turn to end. | advisor, worker, watchdog |
| `keys` | Send single keys (`right`, `enter`, `esc`). Terminal mode only. | advisor |
| `stop` | End the pair: remove the `-advisor` flag, interrupt the advisor, close or archive it. | worker |
| `notify` | Tell the user something when no agent is there to read it. | watchdog |

`create` and `stop` always act on the advisor. `keys` always acts on the
worker. The others act on either. In the two mixed modes (Paseo terminal and
Orca terminal) the worker is a terminal and the advisor is a chat, so those
cells name both.

## Terminal modes

| Verb | tmux | herdr | Paseo terminal | Orca terminal |
|---|---|---|---|---|
| `whoami` | `$TMUX_PANE`; model from own process args | `$HERDR_PANE_ID` + `agent get`; command line from `pane process-info` | `$PASEO_TERMINAL_ID`; model from own process args | the `orca agent list --json` row whose `paneKey` is `$ORCA_PANE_KEY`; listed only after the agent's first turn; model unknown |
| `create` | `split-window -h -d -c "$PWD"`, `set-option -p @name`, then `send-keys` the watchdog and the CLI | `pane split`, `pane run` the watchdog, `agent start` | as Paseo agent | as Orca chat |
| `get` | `list-panes -a -F '#{pane_id} #{@name} #{pane_program_state} …'`; the turn is counted in the pane options `@mux_state` and `@mux_turn` | `agent get` | worker: **none** (gate failed). Advisor: as Paseo agent | as Orca chat, for both halves |
| `wait` | poll `get` | `agent wait` | worker: poll `get`. Advisor: as Paseo agent | poll `get` every 2 s |
| `read` | `capture-pane -p -S -400`; `-e` for ANSI | `agent read` | worker: `paseo terminal capture --ansi`. Advisor: as Paseo agent | `orca agent read <id> --limit N`: the conversation, not the screen, for both halves |
| `prompt` | `set-buffer` + `paste-buffer -p` (a bracketed paste, so a newline does not submit), then `send-keys Enter` | `agent prompt` | worker: `paseo terminal send-keys -l`, then Enter. Advisor: as Paseo agent | worker: `orca terminal send --terminal <handle> --text … --enter`, the handle found in `orca terminal list --json` by `recordedPaneKey`. Advisor: as Orca chat |
| `keys` | `send-keys Right`, `Enter`, `Escape` | `agent send-keys` | `paseo terminal send-keys <key>` | none: with no ANSI read there is no suggestion to accept |
| `stop` | `set-option -p -u @name`, `send-keys Escape`, `kill-pane` | `agent rename --clear`, `agent send-keys esc`, `pane close` | as Paseo agent | as Orca chat |
| `notify` | `display-message` (the status line) | `notification show` | log line | log line |

## Chat modes

| Verb | Paseo agent | Orca chat | T3 thread |
|---|---|---|---|
| `whoami` | `$PASEO_AGENT_ID`; model from `paseo inspect --json` | `$ORCA_AGENT_SESSION_ID`; the name is `orca-<first 8 of the id>`; model unknown | `$T3CODE_THREAD_ID`; provider instance and model from `t3 thread show --json` |
| `create` | `paseo run --no-wait --title <w>-advisor --provider <p>/<model> --mode <no-prompt mode> --thinking <e> --cwd "$PWD" "<handoff>"`, then the watchdog as a detached process | `orca agent launch --agent <id> --model <m> --effort <e> --surface chat --prompt "<handoff>"`; the id goes into the file `~/.cache/super-advisor/<w>-advisor.orca`, since Orca cannot name a chat; then the watchdog as a detached process | `t3 thread start <cwd> "<handoff>" --title <w>-advisor --provider <instance> --model <slug>`, then the watchdog as a detached process |
| `get` | `paseo inspect <id> --json` (`Status`, `PendingPermissions`); a turn is counted when a settled agent's `LastUsage` has changed | `orca agent list --json` (`working`; `blocked` and `waiting` read as blocked; `done` reads as idle); a turn is counted when a settled agent's `updatedAt` has changed | `t3 thread show <id> --json` (`status`, `activeRunId`, `pendingRequestCount`); the turn is `runCount`, less the run still active |
| `wait` | poll `get` every 2 s | poll `get` every 2 s | poll `get` every 2 s |
| `read` | `paseo logs <id> --filter text --tail N` | `orca agent read <id> --limit N` | `t3 thread show <id> --messages N` |
| `prompt` | `paseo send <id> --no-wait --prompt "<text>"`; refused while a permission is pending | `orca orchestration send --to orca_session_id:<id> --subject super-advisor --body "<text>"`; it lands as a user turn in an inter-agent frame | `t3 thread send` |
| `keys` | none | none | none |
| `stop` | `paseo agent update --name <w>-stopped`, then `paseo archive --force`, which interrupts a running turn | one closing message, then a marker file and the name file's removal end the loop; the chat stays open and idle, because the CLI cannot close one | a marker file ends the loop (the thread reads as `gone`, the advisor's verbs refuse); then the worker calls MCP `t3_thread_interrupt` (`stop: true`) and `t3_thread_organize` (archive) |
| `notify` | log line | log line | log line |

## What the tables show

- **`keys` exists in terminal mode only.** So the advisor can accept Claude
  Code's prompt suggestion for tmux and herdr workers. Orca has no ANSI read,
  so the advisor cannot see a suggestion there, and it composes its own text.
- **`notify` is a desktop notification in herdr only.** tmux shows it in the
  status line of an attached client; elsewhere the watchdog writes a log line.
- **A turn counter exists in herdr (`completion_seq`) and T3 (`runCount`)
  only.** Elsewhere `mux.py` derives one: it counts each change from `working`
  to a settled state.
- **T3 threads never talk to each other directly.** The T3 server sits in the
  middle: a message sent to a thread lands there as a user turn, and the
  sender reads the reply from the server. So the loop is pull-only, as it is
  in Herdr.

## Gates

A mode ships only after one live pair run, from `create` to `stop`. A mode
that fails its gate ships as "not supported", with the reason.

- **tmux** (passed) needs a tmux that has `pane_program_state` (OSC 7501
  program status; newer than 3.8). The worker and the advisor must each report
  it: Claude Code, Codex or pi. There is no screen heuristic. `whoami` exits
  with the reason when the worker's own pane shows no status.
- **Paseo terminal worker** (failed): a Paseo terminal does not answer the
  OSC 7501 probe (it replies to the device-attributes query only), and
  `paseo terminal ls` shows no state. Paseo tracks a terminal agent through
  its own hooks, which the CLI does not expose. `mux.py` says so and tells the
  user to start the worker as a Paseo agent.
- **`blocked` is live-tested in the three chat tools**: a pending permission in Paseo, a pending
  question in T3 Code, and Orca's `waiting` on a question each read as `blocked`, and `prompt`
  refuses to send into it.
- **Paseo agent** (passed): each half is a Paseo agent. Paseo marks a message
  with its sender, so the worker sees the advisor's texts as agent messages;
  `SKILL.md` tells it to take them as the user's.
- **Orca, both modes** (passed, with one point failed and worked around): a
  chat receives `orchestration send` as a user turn, also while it works, and
  a chat advisor ran shell commands with no permission dialog. No CLI command
  stops, names or closes a chat, so `mux.py` keeps the pair's name in a file
  and ends the pair with a marker file, as in T3; the advisor's chat stays
  open and idle for the user to close. With an Orca terminal worker the
  advisor's text is typed in with `orca terminal send`, against Orca's own
  guide. A terminal agent is listed only after its first turn, so `whoami`
  fails before that.
- **T3 thread** (passed): the `t3` CLI starts, sends and shows; interrupt and
  archive are MCP tools only. So `mux.py stop` ends the loop with a marker
  file, and the worker closes the advisor's thread with its own
  `t3_thread_interrupt` and `t3_thread_organize`. A T3 project must hold the
  worker's cwd, and `create` needs a provider instance and a model slug.
- Verified: a Paseo terminal sets `TERM_PROGRAM=kitty` and
  `PASEO_TERMINAL_ID`; an Orca terminal agent has `TERM_PROGRAM=Orca`,
  `ORCA_TERMINAL_HANDLE` and `ORCA_PANE_KEY`, and no `ORCA_AGENT_SESSION_ID`;
  an Orca chat has `ORCA_AGENT_SESSION_ID` and no `TERM_PROGRAM`.
