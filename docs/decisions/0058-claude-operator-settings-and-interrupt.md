# ADR 0058. Change the model, effort and turn of a foreground Claude terminal from the operator

Status: Accepted

ADR 0057 kept model configuration and interrupt in the native terminal. An
operator away from the keyboard could follow a Claude Code turn but could not
stop it or choose the model for the next one, while Codex sessions offered
both on Android and Web. This decision replaces that part of ADR 0057. Slash
commands stay in the terminal. ADR 0057 now covers operator attachments.
[ADR 0063](0063-claude-operator-questions.md)
later added support for answering Claude's questions.
[Foreground Claude Code integration](0057-claude-native-terminal-bridge.md) ·
[Session catalog and model selection](0037-session-catalog-and-model-selection.md)

Claude Code 2.1.312 gives a mod no session-only model setter. The `/config`
model row (`$.config.set`), `/model` and `/effort` each apply to the whole
running session and save the choice as the default for new sessions; `/effort`
keeps a level per model. After a turn, `/model` from the terminal asks before
giving up the cached conversation, and that dialog waits for the keyboard. The
`/config` row switched without asking. Rewriting each request in `turn.step`
would send another model than the terminal and `$.session.model()` report, so
it is not used. A remote choice therefore does what the same choice does in
the terminal, and Web and Android say so before it is applied.

The mod declares its controls when it selects a session: `model` when the
`/config` model row exists and policy does not lock it, `effort` when the
built-in `/effort` exists, and `interrupt`. With `CLAUDE_CODE_EFFORT_LEVEL`
set, `/effort` only saves the default and the session keeps the pinned level,
so such a session offers no effort control and shows the pinned level. The
`--model` and `--effort` launch options do not pin: a later `/model` or
`/effort` applied.

The catalog lists the row's choices as Claude names them, such as `sonnet` or
`opus[1m]`, plus a full model id the session already uses. The choice in use
also names the model it resolves to, and every model offers the five
`/effort` levels. `settings_scope: vendor_default` tells a surface that the
agent keeps the choice. After a model switch the effort in use is unknown
until a turn ends; the main loop's `Stop` hook reports the level that turn
used, after the environment and any downgrade for the model. Claude's
`PostModelSwitch` hook, which also covers a fallback or a resume, republishes
the catalog.

A settings change reaches only an idle session, ahead of a queued prompt, so
the next turn uses it; a change during a turn is undelivered. An interrupt
names the turn running when it was accepted and reaches the mod during that
turn, which calls `$.turn.abort`. Restoring the agent's setting selects the
row's `default` and runs `/effort auto`. A client names only the settings the
session declares, so a model choice for a pinned session carries no effort.

An isolated Claude Code 2.1.312 TUI with a scripted Messages fixture ran
through `deskhelm agent claude` and a private Bridge. Switching to Sonnet with
low effort from the operator changed the next request to `claude-sonnet-5-5`
at `low`, and restoring the default returned to `claude-opus-5-5`. Terminal
`/model` and `/effort` updated the operator catalog. A remote interrupt was
dispatched in 0.28 s and ended the running turn, and a change during a turn
was undelivered. With `CLAUDE_CODE_EFFORT_LEVEL=high`, only model choices were
offered and requests stayed at `high`. Each catalog's effort matched the next
request the fixture recorded. Chrome drove the Web menu against both sessions.
Attaching, reading catalogs and using the menu made no model requests.
