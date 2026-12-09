# ADR 0059. Queue prompts sent during a turn, and send one into the turn on request

Status: Accepted

An operator away from the keyboard could not send a message while an agent
worked. The capability `prompt_while_busy` refused it for every agent except
Codex, which steered it into the running turn. The native terminals do more:
in Codex and Claude Code, a message typed during a turn waits for the turn to
end, and the user can also add it to the running turn. This decision gives
Android and Web the same choice and replaces `prompt_while_busy`.
[Protocol v2](../../protocol/deskhelm-v2.md) · [One user message per prompt](0042-one-user-message-per-prompt.md) ·
[Start a turn when steer has no active turn](0041-vendor-thread-follow.md)

## Decision

The Bridge holds a bounded queue for each session, at most eight prompts, in
memory only. A `submit_prompt` waits in it while the session cannot start a
turn: a turn runs, an approval, a blocking question or attention holds the
agent, the session is starting, or another prompt is on its way. The client
is answered `queued` at once. When the session can start a turn, the Bridge
sends the oldest waiting prompt as a `submit` effect under the prompt's own
`command_id`, one at a time, so the host publishes its user message as for any
other prompt.

The Bridge's view of a turn can lag the vendor's, so a host answers
`undelivered` when its vendor cannot take a prompt after all. Nothing reached
the vendor, so the prompt waits again. A queued prompt is tried again after
2, 4, 8, 16 and 30 seconds, at most six times in a row while no turn starts;
a turn that starts explains the refusal and resets the count. A prompt sent
directly and refused this way joins the head of the queue, and its client is
answered `queued`. `unsupported` ends a queued prompt as `unsupported`. A
queued prompt without a receipt may have reached the vendor; it ends as
`unknown` and is never sent again. When a host leaves, its waiting prompts end
as `undelivered`.

The capability `steer` says the vendor can take a prompt into the turn it is
running. A `submit_prompt` with `"steer": true` skips the queue and its effect
carries `"steer": true`; with no turn running, the host starts one, as
ADR 0041 does for Codex. `steer_prompt` sends a waiting prompt into the
running turn, and `withdraw_prompt` takes it out of the queue; both name the
prompt's `command_id` and come only from the operator tier. A prompt already
on its way can do neither (`prompt_not_queued`). A voice prompt waits in the
same queue.

The operator interaction stream announces a waiting prompt with
`prompt_queued` (its text, and whether it carries an attachment) and its end
with `prompt_unqueued` (`delivered`, `steered`, `withdrawn`, `undelivered`,
`unsupported` or `unknown`). A subscriber that arrives later still receives
every waiting prompt. The console view counts waiting prompts as `queued`;
it carries no text.

Hosts:

- Codex steers with `turn/steer` and answers a prompt without `steer`
  `undelivered` while a turn runs or a turn submission is pending.
- The Claude foreground mod holds one prompt sent now for the running turn.
  After the next tool batch of the main loop (`classic.PostToolBatch`) it
  appends the prompt as a user row with `$.session.append`, where Claude Code
  puts a message typed during a turn, and the terminal shows a toast that
  names it. If the turn ends without another tool batch, the mod submits the
  prompt as the next turn. A second prompt sent now while one is held is
  `undelivered` and waits in the queue.
- Claude stream-json and Grok ACP do not steer; a prompt during a turn is
  `undelivered` and waits.

Web and Android send while a turn runs. Send queues the prompt, and
**立即发送** (send now) appears while a turn runs on a session with `steer`.
Waiting prompts sit by the composer with send now and withdraw. A withdrawn
prompt returns to the composer. A prompt that was not sent says why and can be
put back.

## Consequences

The capability matrix and the command set change, so every DeskHelm process
and the Android app are upgraded together (ADR 0045). An older Android build
cannot send prompts to a new Bridge.

Approvals and answers are never retried. Only a queued prompt that nothing
reached is sent again, and the Bridge does that itself; surfaces still never
retry a command.

Claude Code 2.1.312 shows the appended row to the model but not in the
terminal transcript, so the terminal learns of it from the toast and the
operator surfaces from the user message the host publishes. A prompt that
joins after the turn's last tool batch arrives as the next turn instead.

## Evidence

Bridge tests cover queueing, order, backoff, refusal at the head of the
queue, withdrawal, steering, the bound, replay to a late subscriber, voice,
and a host that leaves. Driver tests cover Codex, Claude stream-json, the
Claude foreground host and the simulated session, and Chrome drove the Web
page through queueing, send now and withdrawal.

An isolated Claude Code 2.1.312 TUI with a scripted Messages fixture ran
twice through `deskhelm agent claude` and a private Bridge. During a turn's
second step, a prompt was `queued`, a prompt sent now was `dispatched`, and a
third was queued and withdrawn. The prompt sent now appeared in the next
request as text after the tool result, and the toast named it. When the turn
ended, the queued prompt started the next turn under its own command id. The
withdrawn prompt reached no request, and the queue was empty at the end.
