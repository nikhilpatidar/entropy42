# Relay metadata investigation (documented fields only)

**Scope.** This file uses only the metadata the harness already stores per trial — the
OpenAI-route response fields the client records in `meta` — plus the attempt log. It does not
decode, prompt for, or attempt to extract any hidden system prompt or instruction, and it
does not read credentials.

## What the harness records

`src/entropy42/models/openai_compat.py::_validate` keeps a small, deliberate subset of each
response:

    finish_reason, protocol, usage_reported, cached_input_tokens, cache_usage_reported,
    truncated, message_keys, reasoning_chars

`message_keys` is the *sorted list of names of the keys present in `choices[0].message`*, not
their contents. `provider_specific_fields` therefore appears only as a key name; its body is
never stored.

## Observed across E24-A, E24-B and the selector run

| field | observation |
|---|---|
| `protocol` | `openai` on every trial (`/v1/chat/completions` route) |
| `finish_reason` | `stop`, `length`, or absent on schema errors; `length` drives the truncation flag |
| `usage_reported` | true on every non-error trial in all three runs |
| `cached_input_tokens` | present and non-zero on 347/416 E24-B trials and 96/128 selector trials (the relay exposes prompt-cache counters) |
| `message_keys` | two shapes, with or without `reasoning_content`; the key names are identical for both endpoints |
| `reasoning_chars` | non-zero where `reasoning_content` is present; the text itself is never stored |
| response `model` field | not recorded; the client labels each trial with the requested model id and never copies a served-model string |

A repo-wide scan of every `results/live/*.json` artifact for `served_model`, `model_id`,
`system_fingerprint`, `resolved_model` and the contents of `provider_specific_fields` found
**no stored values**: the only occurrences are key *names* inside `message_keys`. The relay
therefore exposes no documented identity signal that the harness kept.

## What this does and does not establish

- **Establishes:** both endpoints are served over the OpenAI-compatible chat route; both
  report usage and prompt-cache counters; both sometimes emit `reasoning_content`; the
  harness has no record of which upstream model actually served a request, only the model id
  it asked for (`deepseek-v4.1-flash-1017` and `qwen3.8-flash`).
- **Does not establish:** that the served model matches the requested id. The relay could
  route to any backend. Earlier work noted a probe whose answer mentioned a "system
  message" (suggesting a serving prompt may differ across models); that remains unexplained
  and is not investigation material here.
- **Does not claim:** any vendor identity, any hidden instruction, or any prompt-injection
  surface. None of those were tested, and it would not be appropriate to test them.

## Implications for the results

Every E24 conclusion is conditional on "two relay endpoints configured as
deepseek-v4.1-flash-1017 and qwen3.8-flash". The models are never pooled; each is reported
separately precisely because their true identity is unverified. If the relay re-routes, the
absolute cost figures could change, though the within-run paired comparisons (same endpoint,
same cases) remain valid.

## Follow-up (operator, not model)

If identity matters for publication, the relay's `/v1/models` response and any `X-*` headers
in the raw HTTP response are the documented places to look. The harness does not store them,
and obtaining them would require an operator-side probe, not a change to the experiments. No
request was made for this investigation.
