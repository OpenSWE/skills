# Harness CLIs

How to launch an advisor in each coding-agent CLI. A row exists for every CLI
that Herdr can start (`herdr agent start --kind`) and that was installed on the
reference host when the table was written; check `command -v` before
launching. Which model to run is a separate choice: `MODELS.md`.

Every row aims at the same eight capabilities: never ask (nobody watches the
pane, so a prompt is a hang); never write; read files; run `herdr` and the
skill's `mux.py` and nothing else; reach the web; think at `<effort>`; pin `<model-id>`; carry no MCP tools.
Never ask comes first: a row takes the narrowest configuration that never
prompts, a workspace-trust dialog included, keeping a silent refusal of writes
where the CLI has one and taking its approve-all mode where it has none.
Where a CLI's flags cannot deliver a capability, the **Gaps** list says so;
the row is still launchable, and the worker chooses knowing it.

`<model-id>` is the id from `MODELS.md` in the CLI's own spelling. `<effort>`
is the row's effort, or the CLI's top rung when it ends lower; the Effort
column names that rung, `id` when the CLI bakes effort into the model id
(`claude-opus-5-xhigh`), `mode` when the CLI's own knob is not a rung ladder,
`none` when it has no knob. `<provider>` is the CLI's own name for the
model's provider; both spellings are in the closing *Model spellings*
paragraph. `†` marks a row not yet launched from this skill (copilot: its
launch test has not run; it starts only through the gateway shim); the launch is `scripts/launch-test.sh`,
one live row per run. `‡` marks a top rung the CLI's docs do not state. `§`
marks a row whose `mux.py` allow rule, added with the shared script, has not
passed a launch: Qoder's account was out of credit. `✗` marks a CLI that is
not supported: the chooser never offers it, for the worker or the advisor.

The launch recipe is in `SKILL.md`; a row supplies its `<kind>` and `<native
arguments>`. *Rename* is the CLI's own command that names its session, which
`mux.py rename` types into the CLI's input box in terminal mode; a `§` there
marks a command read from the CLI's help or binary and never run; every
command now in the column passed a live test in an idle session (Q108, Q109,
Q114). `mux.py` waits 1 s between the command and its Enter: Kimi Code takes
an Enter that follows typed text at once as a new line.
`¶` marks a CLI whose rename `mux.py` cannot type: Kiro's `/title` sets only
the terminal title. `▭` marks a command that opens a dialog holding the old
name: `mux.py` types the command and Enter, then Ctrl-U (`\x15`) and the name
and Enter (OpenCode's `/rename <name>` on one line reaches the model; Q122). Cline has no rename command in its session: `mux.py` runs
`cline history update` from outside, for the session whose own process is its parent. `<skill-dir>` is the skill's own folder, as `SKILL.md` defines it.

| CLI | Herdr kind | Effort | Native arguments | Rename |
|---|---|---|---|---|
| [Antigravity](https://antigravity.google/docs/cli/overview/) | `agy` | `high` | `--dangerously-skip-permissions --effort <effort> --model <model-id>` | `/rename` |
| [Claude Code](https://code.claude.com/docs/en/overview) | `claude` | `max` | `--permission-mode dontAsk --disallowedTools Edit,Write,NotebookEdit --allowedTools "Bash(herdr:*) Bash(python3 <skill-dir>/scripts/mux.py:*) Read Grep Glob WebSearch WebFetch" --effort <effort> --model '<model-id>' --strict-mcp-config` | `/rename` |
| [Cline](https://cline.bot/cli) | `cline` | `xhigh` | `--data-dir ~/.cline/data --auto-approve true -m <model-id> -P <provider> --thinking <effort>` with `CLINE_COMMAND_PERMISSIONS='{"allow":["herdr *","python3 <skill-dir>/scripts/mux.py *"]}'` in the pane's environment | `cline history update` |
| [Codex](https://github.com/openai/codex) | `codex` | `max` | `-a never -c default_permissions="super-advisor" -c 'permissions.super-advisor.extends=":read-only"' -c 'permissions.super-advisor.network.enabled=true' -c "permissions.super-advisor.network.unix_sockets={\"$HERDR_SOCKET_PATH\"=\"allow\"}" -c 'shell_environment_policy.set.HERDR_ENV="1"' -c 'shell_environment_policy.set.TERM_PROGRAM="herdr"' -c "shell_environment_policy.set.HERDR_SOCKET_PATH=\"$HERDR_SOCKET_PATH\"" --search -c "projects={\"<repo-root>\"={trust_level=\"trusted\"}}" -c model_reasoning_effort=<effort> -m <model-id>` plus one `-c mcp_servers.<name>.enabled=false` per server in `~/.codex/config.toml` (see below) | `/rename` |
| [Copilot](https://github.com/features/copilot/cli) † | `copilot` | `max` | `--allow-all-tools --deny-tool write --deny-tool memory --excluded-tools task --no-ask-user --disable-builtin-mcps --reasoning-effort <effort> --model <model-id>` | `/rename` |
| [Cursor](https://cursor.com/cli) | `cursor` | id | `--mode=ask -f --trust --model <model-id>` | `/rename` |
| [Devin](https://devin.ai/cli) | `devin` | id | `--config <skill-dir>/harness/devin.json --permission-mode bypass --respect-workspace-trust false --model <model-id>` | `/rename-session` |
| [Grok Build](https://x.ai/build) | `grok` | `high` ‡ | `--permission-mode dontAsk --allow 'Bash(herdr *)' --allow 'Bash(python3 <skill-dir>/scripts/mux.py *)' --allow Read --allow Grep --allow WebSearch --allow WebFetch --deny Edit --deny MCPTool --disallowed-tools write,search_replace --reasoning-effort <effort> -m <model-id>` | `/rename` |
| [Hermes](https://hermes-agent.nousresearch.com/docs/user-guide/cli) | `hermes` | `ultra` | `--reasoning <effort> chat --yolo -t terminal,web --provider <provider> -m <model-id>` | `/title` |
| [Kimi Code](https://github.com/MoonshotAI/kimi-code) | `kimi` | config | `--auto --agent-file <skill-dir>/harness/kimi.md -m <model-id>` | `/title` |
| [Kiro](https://kiro.dev/cli/) | `kiro` | `max` | `chat --agent super-advisor --effort <effort>`, after copying `<skill-dir>/harness/kiro.json` to `~/.kiro/agents/super-advisor.json` with its `model` field set to `<model-id>` (no model flag; the agent file carries it) | none ¶ |
| [oh-my-pi](https://github.com/can1357/oh-my-pi) | `omp` | `max` | `--approval-mode write --config <skill-dir>/harness/omp.yml --tools read,grep,glob,bash,web_search --no-extensions -e ~/.omp/agent/extensions/herdr-omp-agent-state.ts --thinking=<effort> --model <model-id>` | `/rename` |
| [OpenCode](https://github.com/anomalyco/opencode) | `opencode` | none | `-m <provider>/<model-id>` with `OPENCODE_CONFIG=<skill-dir>/harness/opencode.json` in the pane's environment | `/rename` ▭ |
| [pi](https://github.com/earendil-works/pi) | `pi` | `max` | `--tools read,grep,find,ls,bash --no-extensions --thinking <effort> --model <provider>/<model-id>` | `/name` |
| [Qoder](https://qoder.com/en/cli) § | `qodercli` | `max` | `--permission-mode dont_ask --tools Read,Grep,Glob,Bash,WebSearch,WebFetch --allowed-tools 'Bash(herdr:*)' --allowed-tools 'Bash(python3 <skill-dir>/scripts/mux.py:*)' --strict-mcp-config --reasoning-effort <effort> -m <model-id>` | `/rename` |

zcode (<https://zcode.z.ai/cn>) has no row: Herdr has no `--kind` for it yet.

Environment for a row: `herdr pane split ... --env KEY=VALUE` (repeatable)
reaches the launched shell, so the CLI inherits it.

## Launch notes

**Codex MCP servers.** Name only the servers this host declares; naming one it
does not aborts config loading with `invalid transport`. Put this command
substitution, unquoted, after `-m <model-id>` on the `agent start` line:

```bash
$(grep -oE '^\[mcp_servers\.[A-Za-z0-9_-]+\]$' ~/.codex/config.toml \
  | sed 's/\[mcp_servers\.//; s/\]//; s/^/-c mcp_servers./; s/$/.enabled=false/')
```

An unquoted `$(…)` splits into words in bash and zsh alike. Do not park the
flags in a variable first: in zsh `$MCP` is one word, and Codex then fails
with `expected a boolean in mcp_servers.<name>.enabled`.

**Codex environment.** A `shell_environment_policy` with `inherit = "core"`
in `~/.codex/config.toml` hands the advisor's shell no `HERDR_*` variables,
so the Herdr skill's `HERDR_ENV` check fails and the advisor stops on its
first step without prompting the worker. The three `shell_environment_policy.set`
overrides put back `HERDR_ENV`, the session socket and `TERM_PROGRAM` (which
`mux.py` reads to find its mode) under any `inherit`,
and merge with the user's own `set` table rather than replace it. They do not
widen `inherit`, which would hand the model's shell every other variable.
A Codex **worker** in Herdr or tmux needs the same: Codex 0.172 runs commands
in a shared daemon (`codex app-server --managed-daemon`) that keeps the
variables of the pane that started it. Start it with
`-c shell_environment_policy.set.<VAR>="<value>"` for `TERM_PROGRAM`, the
`HERDR_*` variables, `TMUX` and `TMUX_PANE` of its own pane; the provisioning
repos' `codex` shell function does this. Without it, `mux` refuses with "names
… pane …, which does not exist" when that daemon's pane is gone (Q115).
In agent mode there are no native arguments to carry such an override, so
`mux.py` reads the ADE's id for the agent (`PASEO_AGENT_ID`, `ORCA_AGENT_SESSION_ID`,
`T3CODE_THREAD_ID`) from its nearest parent process when its own environment
has none: the Codex process keeps the variable its shell loses.

**Codex folder trust.** In a repository it has not seen, Codex opens with a
"Trust this folder?" dialog, which nobody answers. The `projects` override
marks `<repo-root>` (`git rev-parse --show-toplevel`, or the cwd outside a
repository) as trusted for this run only; it writes nothing to
`~/.codex/config.toml`. A second dialog, "Hooks need review", appears while
the user's own hooks are new or changed: only the user clears that one, so
take another row until they have.

Leave out `--disable plugins` (drops every plugin skill and hook), `-s
read-only` (severs the herdr socket) and `--approve-for-me` (a reviewer swap).
Keep the socket path as an inline TOML table: the dotted form splits on the
dots in the path.

**Claude Code.** Keep `'<model-id>'` quoted: zsh globs the `[1m]` suffix.

**Cline** must start with `--data-dir ~/.cline/data`, worker and advisor alike
(Q117). By default its TUI runs every session's commands in one shared
background process, `cline --cline-hub-daemon`, which keeps the environment of
the pane that first started it, so `mux whoami` gets another pane (Q110).
`CLINE_SESSION_BACKEND_MODE=local` does not help: the TUI sets its backend to
`auto` itself. `--data-dir` turns on Cline's sandbox, which forces a local
backend; at Cline's default folder it keeps the login, settings and history.
The commands then run in the session's own process, whose pid its
`cline history` row records, and `mux rename` finds the session by it. The
provisioning repos' `cline` shell function adds the flag to a TUI start.
In tmux it cannot be the worker or the advisor: it sends no OSC 7501 status.

Its first run on a host shows a one-time "Cline Desktop" notice
that holds the start until a key is pressed (`agent start` times out); any
interactive run dismisses it for good
(`~/.cline/data/settings/cli-notices.json`).

**Copilot.** On the reference host, `~/.local/bin/copilot` (the gateway shim)
starts it; the GitHub login does not: with a classic
`GITHUB_TOKEN` (`ghp_`) it refuses the token, and without one the organization's Copilot policy denies access.

**Cursor.** On a free plan every named model, the config's default included,
fails with `Named models unavailable`, so `<model-id>` there is `auto`.

**Devin.** `--model` needs a paid plan: on a free account every listed id,
even `swe-1-6`, exits with `Upgrade to Pro to access this model`, so drop the
flag there and take the account's default.

**Kimi Code and oh-my-pi** need their Herdr integration (`herdr integration
install kimi`, `… omp`, a one-time per-host setup the user runs; `herdr
integration status` shows it). Without it they stay `idle` with no
`completion_seq` in `herdr agent get` however much they work, so the watchdog
sees no turn end and never re-prompts: the loop ends at the advisor's first
early turn end.
omp's integration is an extension, and the row's `--no-extensions` drops it
with the rest, hence the explicit `-e` path. Both verified on the reference
host.

**OpenCode** still loads the user's global plugins under `OPENCODE_CONFIG`;
on the reference host oh-my-openagent drops an `.omo/` directory and a
`.codegraph` symlink into the advisor's cwd. Delete them before committing.

## tmux

In `tmux` mode a pane's state is what its agent reports through OSC 7501, so
only a CLI that reports can be a worker or an advisor. `mux.py create` runs
`<kind>` as the command, and it fails with `no-status` when nothing is
reported within 30 s.

| CLI | Reports | As a tmux advisor |
|---|---|---|
| Claude Code | yes, 2.1.332 | Its row, unchanged. Passed a full pair run (create to `stop the advisor`). |
| pi | yes, 1.7.0 | Its row, unchanged. Passed create, prompt and stop; no full pair run. |
| Codex | yes, 0.172.0 | Passed a full pair run (create to `stop the advisor`) once the user had cleared "Hooks need review". In its row, replace the three `HERDR_*` and socket settings: allow the tmux socket (`network.unix_sockets={"<first field of $TMUX>"="allow"}`), and set `TMUX` and `TERM_PROGRAM="tmux"` under `shell_environment_policy.set`. |

Every other row is unproven in tmux: a CLI that reports no status cannot be
started there.

## Gaps

- **Never-ask over never-write**: agy, cline, devin and kimi have no silent
  deny, so their advisor is kept from asking, not from writing.
- **Antigravity** approves everything: it has no silent deny short of the
  user's `~/.gemini/antigravity-cli/settings.json`, which this skill never
  edits, and without `--dangerously-skip-permissions` three things ask and
  hang: a file read outside the workspace ("Allow access to this file?"),
  which the manual's first step, reading the Herdr skill under `~/.agents`,
  triggers at once (2026-09-18: an advisor died on its first pass); a
  `read_url`; and a command outside its sandbox. With the flag, the probe's
  outside read, both commands and the write ran unprompted in an untrusted
  directory with `allowNonWorkspaceAccess` off, and no diff review held the
  write.
- **Cline**'s shell is open as well as its writes on 3.0.76: under
  `--auto-approve true` the `CLINE_COMMAND_PERMISSIONS` rule let `date` run,
  and the write ran too. `mux.py` runs, so the row works as an advisor
  (launched 2026-11-29 through the gateway, `-P openai-compatible`, from an
  isolated `--data-dir`, since the host's Cline account login had expired).
- **Copilot** cannot confine the shell to `herdr`: a deny rule beats every
  allow, so the shell is open (`--allow-all-tools`) and only writes are denied.
- **Cursor**'s shell is open: `-f` force-allows every command, and without
  it any command other than `herdr` prompts and hangs. `--mode=ask` still
  refuses writes silently under it ("Ask mode blocks file edits", verified
  2026-09-18, the outside read and both commands unprompted), and `--trust`
  skips the workspace prompt, so the row asks for nothing.
- **Devin** approves everything: `--permission-mode bypass` is its only
  never-ask mode, and a `deny` in a `--config` file neither refuses silently
  outside it (a write under `deny: ["edit"]` stopped at `Writing
  ./advisor-probe.txt` with `1 Yes (Approve once) … 4 No`, verified
  2026-09-18) nor survives it (under bypass the probe wrote the file), so
  `harness/devin.json` carries no rules, only the org id and the finished
  shell setup; `--respect-workspace-trust false` skips the trust check. Set
  its `org_id` to your own before first use — the committed value is a
  `<your-devin-org-id>` placeholder.
- **Grok Build**'s interactive screen ignores `--deny Edit` on 1.0.92: under
  `--permission-mode dontAsk` the rule stops a write in `grok -p` but not in
  the TUI. So the row also removes both write tools with `--disallowed-tools
  write,search_replace`; with them gone the deny still refuses a shell
  redirect (verified 2026-11-28). `date` and Grok's other built-in read-only
  commands run in every mode, by design.
- **Hermes**'s shell is open: the row drops the `file` toolset, so it keeps
  never-write by tool, but the terminal runs any command, redirection
  included, and `--yolo` skips the dangerous-command prompt, which would
  otherwise hang.
- **Kimi Code** `--auto` approves everything the agent file leaves enabled, so
  the shell is open; effort is config-only (`[thinking] effort`), not a flag.
- **Kiro** has no Herdr integration to install, so `harness/kiro.json`
  carries its own: a `userPromptSubmit` and a `stop` hook that report each
  turn's start and end with `herdr pane report-agent`. Keep both hooks in the
  copy under `~/.kiro/agents/`; without them Herdr sees no turn end and the
  watchdog never re-prompts. The file must be that global copy: Kiro asks
  before an agent file inside the workspace reads outside it.
- **oh-my-pi** judges a shell call as a whole: one call that holds `mux.py`
  and any other command matches only the catch-all deny in `harness/omp.yml`
  and is refused entire ("Blocked by bash pattern: *"). Run alone, `mux.py`
  and `herdr` pass (launched 2026-11-28, 19.2.1). Without the deny, every
  other command prompts and hangs.
- **OpenCode** has no effort knob in its interactive command: `--variant` is
  `opencode run` only, and passing it at the top level prints the help and
  exits (`agent_kind_mismatch`).
- **pi**'s shell is open: its `bash` tool takes no command filter, so the
  advisor can run anything; and it has no web tool, so it cannot reach the
  web. It never prompts and has no MCP, by design.

## Aliases and wrappers

A shell alias or wrapper is a launch recipe (environment plus arguments) and
belongs here, under the CLI it wraps; MODELS.md stays a rank table. To use
one, resolve it to its CLI and arguments, drop the wrapper's own permission
flags (`--dangerously-skip-permissions`, `--yolo`, `--auto-approve`,
`--approve`, `--trust-all-tools`), since the row supplies the mode, keep its
environment through `pane split --env`, and append the row's arguments. An
alias that sets only permission flags and effort (`claude-yolo`,
`codex-yolo`, `pi-yolo`, …) is its bare CLI row. The table below is the
reference host's own set, kept as a worked
example of the shape — yours will differ. Read it for *how* to resolve a
wrapper into a CLI plus arguments, not as a setup to reproduce; `cliproxy`
there is one machine's local gateway, not a requirement of this skill:

| Alias / wrapper | CLI | Sets | Model |
|---|---|---|---|
| `claude-gw` | Claude Code | `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` → cliproxy | inherits |
| `codex-gw` | Codex | `-p cliproxy` profile | `claude-opus-5` via cliproxy |
| `kimi-gw` | Kimi Code | `-m cliproxy/opus5` | `claude-opus-5` via cliproxy |
| `omp-yolo-gpt` | oh-my-pi | `--thinking=max --model gpt-6-astra` | `gpt-6-astra` |
| `omp-yolo-kimi` | oh-my-pi | `--thinking=max --model k3` | `kimi-k3` |
| `pi-yolo-kimi` | pi | `--thinking max --model k3` | `kimi-k3` |

Model spellings per CLI: pi and omp take `provider/id` or a fuzzy id (`k3`,
`opus`), but through the cliproxy gateway spell Claude ids out in full
(`claude-haiku-4-5-20251001`): a fuzzy `haiku` resolves to the undated alias,
which the gateway rejects with `unknown provider for model`; kimi takes a
`[models."..."]` alias from `~/.kimi-code/config.toml`; opencode takes
`provider/model`; hermes a `--provider` plus the provider's id; kiro's go in
the agent file's `model` field; cursor, agy and devin list theirs with
`--list-models`, `agy models`, `devin models list`, all after a login, and
cursor's carry the effort (`claude-sonnet-5-max`; the bracket form
`'<id>[effort=high]'` is for the few listed without one).
