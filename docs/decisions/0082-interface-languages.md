# ADR 0082: Interface languages

- Status: Accepted
- Date: 2026-12-30

## Context

The app, the Web page, the desktop manager and the terminal menu were written in
Chinese only. The computer also words results for its surfaces, so one
process-wide choice would mix languages between a computer and a phone.

## Decision

1. Every surface offers Simplified Chinese (`zh`) and English (`en`). The choice is
   system, 简体中文 or English. System is the default: any `zh` locale shows
   Chinese and every other locale shows English. The choice belongs to that device
   or browser and takes effect without losing the selected session or drafts.
   The language names themselves are never translated.
2. An HTTP client sends its resolved language as `Accept-Language: zh` or `en`
   on every request. The server words `message` and a snapshot's shared tables
   for that request. Without the header it uses the computer's language. The
   Web page's `fetch` calls send it; an `EventSource` cannot set headers, so
   the event stream also accepts `?lang=zh|en`, which takes precedence.
3. The computer's own language is `DESKHELM_LANGUAGE` when it is `zh` or `en`,
   otherwise the first of `LC_ALL`, `LC_MESSAGES` and `LANG` that is set.
   Terminal output and notices a host writes into a session use it.
4. The desktop manager starts its backend with `DESKHELM_LANGUAGE` and adds
   `"language": "zh"|"en"` to every `_manager` request, because a running
   connection service may have been started in another language.
5. Python and the Web page use the Chinese text as the key of an English
   catalog; so does the Go manager. Android uses resources: `values` holds
   English and `values-zh` Chinese. Tests fail when a user-visible text has no
   translation or its placeholders differ.
6. Agent content, commands, paths, project names and vendor errors are never
   translated. Protocol codes and stored settings do not depend on language.
   Voice phrases stay as they are.

## Consequences

- New user-visible text needs both languages in the same change.
- Notices already written into a session keep the language they were written in.
