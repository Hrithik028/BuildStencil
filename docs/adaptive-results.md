# Adaptive release results

15 December 2026 · Local technical preview

## Workshop agenda experiment

An organizer must fit talks into one room without overlapping times and maximize the sum of their priorities. Adjacent talks can touch. Equal scores use the lexicographically smallest sequence of IDs. This problem was new to the project. The live run used synthetic workflow notes and a supplied benchmark. It did not query a public search provider or enroll people.

| Intervention | Implementation | Independent test |
| --- | --- | --- |
| A-2 | A concise list of selected IDs with a copy control | 36/36 optimal schedules and 6/6 invalid inputs |
| B-2 | The same answer plus an expandable chronological explanation of exclusions and ties | 36/36 optimal schedules and 6/6 invalid inputs |

The [brief](examples/workshop.json) expressed a JavaScript preference and excluded external packages. The coordinator selected Node.js, used an analyst, researcher and critic, and assigned separate logic, interface and HTTP work in isolated Git worktrees. Both arms received the same public example and blank-input rule. Three additional benchmark examples stayed outside builder briefs. The original drafts came from live Codex workers.

**Decision.** Keep both previews. The two releases tied on the independently generated cases. There is no field winner. Test whether first-time organizers can verify an exclusion more accurately without slowing their decision. Counterbalance both the order and the assignment of cases to formats. The study exercises embedded in B are demonstrations and can confound example difficulty with format. Neither their results nor automated timings authorize a recommendation.

### Execution and failures

The scheduler recorded four iterations and charged 16 agent calls against a limit of 32, including interrupted attempts. The first build lost one server worker and a reviewer. Recovery reused the existing commits and completed the missing tasks. A passed. B failed independent review, so the original B draft stayed unreleased. The initial review exception did not preserve the full rationale. New review failures now retain the objection on the private mission timeline.

On Windows, an interrupted builder left a temporary result file locked. The runner now prefers the native Codex executable and allows longer for a repair. An interrupted repair also lacked a source digest. The resumed check now compares the actual files. The final B repair was recovered from a direct successor Git commit after checkpoint failure, then independently reviewed and replayed against the same frozen checks. This run required operator intervention. It does not establish unattended recovery from every error.

Each released ZIP passed startup, five API checks, browser verification, independent review and exact ZIP replay. A separate [exhaustive solver](../tests/qa/workshop.py) enumerated compatible subsets for 36 new schedules with two to nine talks. It compared the exact optimum and tie-break answer and checked six invalid requests per app. Seed 639202 is reproducible. These small cases establish neither large-input throughput nor human preference.

### Browser and deployment checks

The [browser exercise](../tests/qa/workshop_browser.py) ran both ZIPs through monitored local deployments. At 1,320 and 390 pixels, both marked duplicate IDs invalid, returned HTTP 400 on a separate API request and recovered to display `B C D` without horizontal overflow. Both passed health checks and stopped cleanly. Inspect [A on desktop](../artifacts/adaptive/629370d4d78d/A-2-desktop.png), [A on phone](../artifacts/adaptive/629370d4d78d/A-2-phone.png), [B on desktop](../artifacts/adaptive/629370d4d78d/B-2-desktop.png) and [B on phone](../artifacts/adaptive/629370d4d78d/B-2-phone.png). The phone checks used browser viewport emulation.

In a separate hands-on browser check, both forms flagged reversed times in `Y 1420 1390 10` on line one. After replacing that row with the following unsorted requests, both returned `X K W`. Expanding B showed three talks, priority 12 and an alternative `X Y` worth 12. K comes before Y at the first differing position. Both apps accepted a talk ending at midnight.

~~~text
Y 1390 1440 10
W 1410 1440 6
K 1390 1410 4
X 1310 1390 2
~~~

These are engineering checks on invented schedules. The original [study group trial](pilot-results.md) still has zero eligible human observations. The full suite with `BUILDSTENCIL_LIVE_SMOKE=1` passed 230 tests and 23 subtests. The earlier overnight receipt predates the adaptive scheduler changes.

## Run and inspect

The adaptive preview ZIP includes nine releases, two additional runtime test fixtures and a SHA-256 manifest. To check its contents and evidence bindings from the project root, run `python -m fieldkit.adaptive_handoff --verify artifacts/BuildStencil-adaptive-preview.zip` with the path to the archive. Compare the printed archive digest with a separately trusted copy. The original integrated preview remains a separate historical release.

From the repository root, prepare [the runtime](deployments.md). Preview the strategy without spending model calls. Add `--live` to run a fresh experiment using the signed-in Codex account. Each live run creates a private folder with an independent SQLite database and Git repositories.

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m docs.examples.adaptive
& $python -m docs.examples.adaptive --live
~~~

The following commands use the exported files from this run and need no model. The shared package excludes the private mission database. Either ZIP can be replayed with its adjacent JSON evidence. Use the local checkout with the original mission database for monitored deployments.

~~~powershell
$folder = 'artifacts/adaptive/629370d4d78d'
& $python -m buildstencil.replay "$folder/A-2.zip" --evidence "$folder/A-2.json"
& $python -m buildstencil.replay "$folder/B-2.zip" --evidence "$folder/B-2.json"
& $python -m tests.qa.workshop $folder --seed 639202
~~~

For the original checkout set the variables below. Use [deployment instructions](deployments.md) to select the preview or recommendation gate and inspect health and observed outcomes. The new builds remain previews.

~~~powershell
$db = "$folder/missions.db"
$mid = (Get-Content "$folder/report.json" -Raw | ConvertFrom-Json).id
$version = 'B-2'
& $python -m buildstencil.deployments run --db $db --mission $mid --version $version --mode preview
~~~

## Continuous evaluation

The adaptive profile reads provided evidence and optional public research. A successful initial plan freezes the case bank for follow-ups. A fresh owner note, a changed source at a scheduled refresh or a completed signed observation series can trigger a new iteration. An unchanged snapshot reuses its research. A newly locked observed series waits for the missing observations. A guardrail violation blocks further work. Synthetic trial events cannot trigger a promotion.

A follow-up can use an explicitly identified parent or the verified incumbent. Otherwise each arm starts from its own latest verified release, with Git contents checked against the saved archive. Independent verification replays inherited checks. A bounded correction can run on a failed draft if time and call allowances permit. The technical comparison records releases, failures and checksum integrity. A separate authorized experiment determines whether a change helps real people.

The [strategy guide](strategy.md) covers routing and budget rules. Authenticated GET requests to `/missions/{id}/strategy`, `/missions/{id}/deliverable` and `/missions/{id}/evaluation` return the latest available output and producing revision. An absent output returns 404. Review the private timeline for earlier decisions. The [handover example](../artifacts/qa/shift-handover.md) shows a process mission that produced a printable procedure with zero agent calls.

