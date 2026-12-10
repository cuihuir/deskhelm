# ADR 0060. Keep a foreground Claude approval open while its dialog waits, and show visible thinking text

Status: Accepted

ADR 0057 offered an operator decision for a native `PermissionRequest` within
one HTTP exchange of the session mod, which Claude Code 2.1.312 limits to 30
seconds a call. The host gave the card 25 seconds and then marked it expired
while the terminal dialog kept waiting. On 2026-12-10 the phone showed an Edit
approval in NovaSlicer as expired while its terminal still asked.

The same route published a main-loop response's text blocks and skipped
thinking. Through the Magpie gateway, the agent's notes between tool calls
reach the local Claude Code as thinking blocks that carry visible text. On
2026-12-10 three sessions held 126 such blocks today, every sampled one a note
written to the user, and Android and Web showed only tool rows between
replies. [Foreground Claude Code integration](0057-claude-native-terminal-bridge.md)

## Decision

The host keeps an approval open while the terminal dialog waits, up to 30
minutes. One exchange lasts at most 20 seconds. When nothing has decided the
request by then, the host answers `wait`, and the mod asks again while its
`PermissionRequest` hook still holds the request. Time spent in an awaited mod
API call does not count against the hook's budget. A request the mod stops
asking about for 10 seconds is cancelled. A terminal answer still retires the
card when its tool or turn ends, as ADR 0057 observed.

The mod publishes the visible text of a main-loop thinking block with the
replies, as it publishes a text block. Empty or redacted thinking and
signatures stay with Claude. Through Magpie that text is the agent's notes;
from Anthropic's API it is the summary Claude Code asked for. Like a reply, it
reaches only the operator interaction stream.

## Alternatives

- One long exchange: the mod's HTTP call ends after 30 seconds.
- Moving the Bridge ticket's expiry with each exchange: it needs a protocol
  change, while a fixed limit and prompt cancellation leave the same card.
- Showing thinking text only where the terminal shows it: the mod cannot read
  how the terminal draws a block.
- A separate style for thinking text on the surfaces: it needs a new message
  field, and the notes read as ordinary replies.

## Consequences

- The mod API reports no event when the terminal answers a dialog, so a card
  answered there stays open until its tool finishes. A decision sent from the
  operator in that time reaches Claude after the terminal's and changes
  nothing, but the card then reports it.
- After 30 minutes the card expires and the terminal keeps the dialog.
- The stream-json route still skips thinking.
- A terminal started before this change keeps the old host and mod until it
  restarts.

## Evidence

Host tests cover repeated exchanges, a request the mod stops asking about and
the 30-minute limit. An isolated Claude Code 2.1.312 TUI with a scripted
Messages fixture ran through `deskhelm agent claude` and a private Bridge. An
approval held for 50 seconds was approved from the operator and its command
ran once. One held for 30 seconds was answered in the terminal; its card
closed as native when the command finished 12 seconds later. Thinking text
before and after a tool call reached the Bridge as assistant messages, and an
empty thinking block did not. That fixture's terminal collapsed thinking into
"Thought for 1s" with or without `showThinkingSummaries`; the user reports
that their terminal shows the Magpie notes.
