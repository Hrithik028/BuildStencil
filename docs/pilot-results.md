# BuildStencil pilot results

14–15 December 2026 · Local technical preview · No human participants

**Seven runnable packages passed clean-directory replay.** The scheduling A/B test found equal accuracy for both variants and the automated control. The recipe variants also tied. Keep both available for evaluation. No observed benefit or human preference has been established.

## Comparison results

### Integrated field rehearsal

On 14 December 2026 the [field kit](../fieldkit/README.md) ran the original V1 and B1 ZIPs in separate Docker containers. It compared both with an automated reader of the manual chat on desktop and an emulated phone. Each viewport used a fresh temporary mission with a locked allocation and five matched cases per method. Seed 872318 generated the tasks. The user-facing flow included reading, clipboard input, partial-paste correction and final submission.

| Browser environment | Manual simulation | V1 | B1 | Ledger after restart |
| --- | ---: | ---: | ---: | --- |
| Desktop | 5/5 | 5/5 | 5/5 | Retain control |
| Emulated phone | 5/5 | 5/5 | 5/5 | Retain control |

All 30 scripted submissions were correct. Six additional withdrawal checks confirmed removal of answers and durations. The decision was identical after reopening each ledger. Neither alternative gained a success over the control. Automation times cannot establish how fast a person would work. The supervised comparison has **0 of 15 eligible participant sessions** and its outcome remains unknown.

The integrated run exposed a browser-origin issue in the embedded tools and a test that interpreted the grid's person numbers as option headings. Both were repaired. The scorer now accepts a withdrawn record with a redacted duration. The combined suite passed 154 tests and 23 subtests with live Docker and Chrome checks.

The handoff includes `artifacts/qa/field-comparison.json` for this comparison. Two earlier practice runs, `browser-results.json` and `browser-final.json`, exercised 60 tasks and 12 withdrawals against simplified HTML versions. They are separate from the release comparison.

On 19 December a [fresh synthetic comparison](../artifacts/qa/field-comparison-261219.json) with seed 261219 ran 15 sessions per layout. Desktop and emulated phone both retained the control. Neither alternative met the improvement criterion. The run added zero human observations.

### Original scheduling and cooking benchmarks

| Scheduling method | Correct cases | False unanimity | Median UI latency | 95th percentile |
| --- | ---: | ---: | ---: | ---: |
| A · Automatic comparison | 42/42 | 0 | 45.66 ms | 58.56 ms |
| B · Availability grid | 42/42 | 0 | 41.11 ms | 56.99 ms |
| Automated text scan | 42/42 | 0 | N/A | N/A |

The independent organizer script generated 42 matched cases across seven input patterns with seed 71390289. It alternated presentation order and exercised 390- and 1366-pixel viewports in Chrome. The test read each rendered response or reconstructed common labels from the visible grid. The control scanned the text programmatically. UI latency runs from the automated button click to visible output and includes Playwright synchronization. The control has no UI. These measurements exclude input preparation, human reading and decision time. No statistical claim about people follows.

The study-group example also exercises a separate **scripted** trial ledger. Its assumed timings give the control 2/5, A 4/5 and B 3/5. A wins that deliberately constructed test of the decision rules. It has no authority to recommend a release. The independent 42-case comparison above uses newly generated inputs.

| Recipe method | Before fixes | After fixes |
| --- | ---: | ---: |
| A · Automatic scaling | 20/26 | 26/26 |
| B · Per-serving table | 20/26 | 26/26 |

Each recipe suite includes seven matched recipe calculations plus validation, error recovery, reset and mobile layout checks. The corrected versions accept ordinary fractions, mixed numbers and common fraction glyphs. They operate on quantities in the original units. They do not parse ingredient names or convert units.

## Hands-on checks and decisions

The assistant interacted with the running local forms directly in a separate browser session. Independent agents also ran automated browser tests. These were engineering checks with invented schedules and amounts.

| Input or action | Observed result and change |
| --- | --- |
| Two different times, “Mon 9am” and “Mon 3pm” | Initially returned a false Monday match. Reproduced by hand. All three revised versions rejected the ambiguous input and explained how to join day and time. |
| Three rows sharing `mon-15:00` | Both answer views identified the shared option. The grid had one column with three Yes entries. |
| `tue tue`, `tue thu`, `thu` on separate lines | No unanimous option. The grid contained one vote per person per option. V2 labelled the tie as partial, two of three for each option. Clear removed both the old input and result. |
| Scale `1 1/2`, `1/3` and `0.75` from 4 servings to 6 | Both forms returned `9/4`, `1/2` and `9/8`. The table also showed per-serving values. |
| Enter `2/0`, then change target to 8 and enter `1½` and `1/4` | Both rejected the zero denominator and recovered with `3` and `1/2`. |

A separate mobile check of five valid cases and six ambiguous or invalid entries per scheduling version showed the original forms rejected only one of the six bad entries. After repair all six were rejected by each version. Scheduling still requires consistent option labels and complete replies.

## Release inventory

| ZIP | Source and scope | HTTP checks including startup | Browser assertions |
| --- | --- | ---: | ---: |
| V1 | Reviewed study template, common times | 5 | 4 |
| B1 | Reviewed study template, grid | 4 | 3 |
| V2 | V1 follow-up with explicitly partial results | 7 | 8 |
| S1 | Reviewed recipe template, scaled amounts | 3 | 3 |
| T1 | Reviewed recipe template, ratio table | 3 | 3 |
| A-4 | Live Codex, copyable reading list | 5 | 1 |
| B-4 | Live Codex, optional dropped-line review | 6 | 1 |

The first five use separate Git worktrees with controlled template builders. The last two used live, isolated Codex research, planning, scoped builder and reviewer sessions on a synthetic third problem. A-4 retains the first line's spacing. B-4 trims its result and skips blank lines. They have different edge-case contracts. Agree on blank-line and whitespace behavior before comparing them for adoption. Clipboard permissions were not independently exercised.

All seven packages were rebuilt from saved ZIPs in an isolated Docker runtime. Each companion JSON records the release digest, source commit, review and browser journey. The separate portability run copied the runtime into a fresh directory with no working repository or router fixtures and repeated 33 HTTP checks including startup and 23 visible-result assertions.

## M6 overnight recovery

**Passed on 15 December 2026.** The scheduler saved a checkpoint at 10:30:05 on 14 December and a fresh process verified the same SQLite mission at 00:05:44 on 15 December, Sydney time. The measured gap was 48,938.94 seconds. All four pinned source hashes matched. The original checkpoint survived unchanged.

Thirteen hourly runs came due during the gap. The scheduler claimed a fresh lease, ran one catch-up iteration and recorded the second checkpoint. An immediate second poll dispatched nothing. The next wake was an hour later. There were zero model calls and no promotion. This demonstrates recovery after downtime. Continuous service availability was outside the test.

The integrated ZIP includes the sanitized receipt at `artifacts/qa/overnight.json`. Private probe state stays in the original checkout.

## Failure testing and remaining work

- The earlier pre-integration run passed 124 tests with Docker and Chrome fault injection enabled. It included a child-process cancellation check and a recovery check that preserved unexpected worktree contents.
- Deliberately stalled submission passed the HTTP suite and failed the browser test. A reviewer veto, duplicate-vote bug and inherited empty-row regression also blocked delivery.
- The first V2 build skipped a necessary UI task. Template review rejected it. The corrected worktree plan assigned both UI and logic tasks before verification.
- The first live research attempt stopped on unsupported evidence. Stricter citation instructions preserved the validation rule. The browser verifier then needed to wait for form updates and read textarea values. Both existing commits passed after rechecking them without regeneration.
- The scheduler was tested with seven simulated days, duplicate events, deadlines, cancellation, restart and a real process boundary. The separate overnight recovery check also passed.
- The next product question is whether first-time organizers can reach a correct decision faster unaided. The [pilot protocol](pilot-protocol.md) requires fresh cases and consenting participants. Treat the current result as unknown. Do not promote either method from simulations.

See the [operating guide](operating-guide.md) for replay and trial procedures. The local handoff includes the ZIPs, companion evidence, test summaries and sanitized reports. Private SQLite files, raw model sessions and working repositories are excluded.
