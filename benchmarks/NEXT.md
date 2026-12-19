# Proposed v1.3 experiment

When does a pre-read check reduce total agent usage while preserving correctness?
The [v1.2 replay](README.md#v12-line-fitting) checks file budgets. It cannot
answer this question because an agent may need extra turns to recover context.

## First comparison

Start with three public, frozen code tasks. Keep answer keys out of the agent's
workspace. Use a clean checkout and fresh conversation for every run.

| Task | Independent acceptance check | What it tests |
| --- | --- | --- |
| Locate the default single-file size limit and cite the enforcing function | Check the value and function against the pinned scanner source | Whether a small lookup justifies an extra call |
| Explain the handling of a skipped path under a budget | Validate the decision, remaining capacity and plan against the service tests | Whether coordinating several files adds value |
| Add a regression test for resuming across CRLF and Unicode lines | Require a passing test on the snapshot and a failure with a deliberately shifted next line | Whether short reads preserve enough context to edit correctly |

Compare the same agent using its normal search and range reads with TokenScope
disabled, v1.1 compact checks, and v1.2 compact checks with fitting available.
Allow ordinary partial reads in every arm. Keep model snapshot, tools outside
TokenScope, reasoning settings, time limit and prompt fixed. Rotate arm order
and repeat each task at least three times as a pilot. Record actual tool use
even when the agent declines to call TokenScope.

## What to record

Keep one local record per run with the task ID, snapshot, arm, repeat number,
pass/fail, elapsed time, tool and retry counts, provider-reported input and
output usage, and cached input if available. Record missing usage as unknown.
A cached input subtotal must not be added to a total that already includes it.
Store no raw conversations, file contents, paths or credentials. Keep synthetic
token estimates separate from provider usage.

Report completion counts first. Pair usage deltas by task and repeat, show
failures alongside successful pairs, and check whether fewer file tokens
caused more calls. If a task loses correctness, investigate its missing context
before recommending that mode. Use the pilot to select the next experiment,
not to advertise a general savings percentage.

## Follow-up decisions

- If lookup overhead dominates, try a smaller response for single-file checks.
- If ranges cut functions and trigger rereads, compare optional Python syntax
  boundaries with whole-line fitting at the same budget.
- If repeated fitting dominates local latency, profile repeated reads of the
  same file before considering a cache. Preserve a single snapshot per result.
