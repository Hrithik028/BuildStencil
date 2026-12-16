# Running bounded autonomy

Use the [operating guide](operating-guide.md) to keep the scheduler running. Supply the [parcel brief](examples/ranges.json) with a unique request_id to the mission creation endpoint, then schedule its returned ID. For a single live checkpoint from the repository root use the following command. It can spend up to 14 model calls.

~~~powershell
python -m docs.examples.adaptive --input docs/examples/ranges.json --live
~~~

## Controls

| Setting | Behavior |
| --- | --- |
| auto_recover | Opt in at creation for Studio, discovery or adaptive missions. Restart the service with the same DB and products directory. After lease expiry the scheduler can retry while the attempt, deadline and budget checks pass. A per-mission SQLite lock prevents concurrent coordinators. A still-running owner at lease expiry causes a pause. |
| delegate | Enable in Studio with a positive repair_limit. A first worker may request a specialist instead of submitting edits. The coordinator dispatches one replacement with a new worktree and the same paths and dependencies. This uses the retry allowance, preserves the review reserve and never permits nested delegation. |
| challenge | Supply a separate ordered array of two to eight HTTP checks, for example the [desk cases](examples/desk-challenge.json) for the workshop. Each verification uses a fresh container. Failure blocks release and enters ordinary bounded repair. Replay verifies the second sequence again. Use synthetic values as the checks ship in the archive. |
| deep | Set true on individual public_sources entries with research_mode set to provided_and_public. For GitHub search it fetches the top repository README on the same API host, reserving another download. Crossref requests available abstracts. Documentation retrieval includes up to 32,000 characters. Retrieved text remains untrusted. |
| learn_from | Select up to twelve prior missions in the same database. Only approved aggregate counts reach the organizer. |

Recovery is opt-in because an interrupted call may have run before its result was saved. The scheduler retains reservations. It can repeat a model call or approved download. It does not retry public deployments. Use a single local filesystem with SQLite locking. A crash after a call can consume budget without producing a result. Application errors still pause the scheduler.

The coordinator checks each registered checkout against Git metadata, branch, ancestry and file hashes. It removes clean managed checkouts and preserves branches. Local changes stay in place, outside future tasks. Check the recovery field on the private checkpoint for directory IDs. Unknown trees, inconsistent identity, excessive registry growth and missing paths stop automated cleanup. This covers a process restart with intact storage. Destruction of the disk still requires a backup.

## Run persistent jobs

Use a reviewed release ZIP with its matching JSON evidence. The example below uses a generated library and no new model calls. Start each command in the project environment. The worker can run separately from submission.

~~~powershell
$release = 'artifacts/range-pair/unaided/release.zip'
'5 9 10 12' | python -m buildstencil.jobs artifacts/parcel.sqlite $release --submit gap01
python -m buildstencil.jobs artifacts/parcel.sqlite $release --work 10
python -m buildstencil.jobs artifacts/parcel.sqlite $release --status gap01
~~~

The test returned `6-8,11` in one attempt. Each invocation of --work drains up to the specified number of attempts and exits when idle. The worker replays the release and checks a fresh isolated container before executing each job. The queue uses a dedicated private SQLite file. Keep it outside Git. Inputs and outputs remain on disk. Version 2 adds an error class and index. Reusing an ID requires identical input and digest. An expired 240-second lease permits another attempt. Stale completions are ignored. The third failure ends the job. This design assumes pure text transformations that may execute more than once.

## Select a deployment from observed outcomes

~~~powershell
python -m buildstencil.deployments run --db $db --mission $mid --mode observed --interval 30
~~~

This local mode selects an eligible winner automatically. No version or fallback is permitted. It checks observed scores, digest, recommendation and mission state before serving. Outstanding feedback, failed replay or lost eligibility stop serving. It has no public endpoint. Use the [field protocol](pilot-protocol.md) to collect consented observations. No real participant results were available for this run.

## Reproduce the paired experiment

~~~powershell
python -m buildstencil.benchmark tests/qa/parcel.json
python -m docs.examples.paired --live
~~~

The first command tests the saved builds. The second starts two new budgeted missions and randomizes order. It seeds each database with the same verified duration release. Only the aided organizer gets historical counts. Inspect results.json under the printed run directory. An incomplete pair cannot establish an advantage.

In the original rehearsal the unaided arm ran first and the aided arm second, each against a private copy of the same synthetic duration mission. Only the aided arm saw one verified Python API and zero recommendations. Both used seven calls and passed the same six extra cases. The additional cases were written during the build and were never passed to either team. The [recorded comparison](examples/parcel-results.json) is a single tie. See the [independent benchmark](benchmark.md) for the separate seven-problem evaluation.
