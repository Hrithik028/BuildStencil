# Equipment loan experiment

Two Studio missions received the same [Node brief](examples/loan.json), a cap of 12 model calls each, a single candidate and an identical public contract. The [eight additional cases](../tests/qa/loan.json) were fixed before the builds. Randomization selected the aided arm first. The arms used separate copies of one stopped synthetic Node mission. Only the aided organizer received prior release counts and a fixed reminder to check requirements and concurrency, derived from a past independent review rejection followed by successful repair. A legacy error string had previously prevented the rejection from being counted. The original mission contents stayed private.

| Measure | Aided | Unaided |
| --- | ---: | ---: |
| Model calls | 7 | 7 |
| Held-out cases passed | 8/8 | 8/8 |
| Concurrent loans accepted | 1 | 1 |
| Correct duplicate responses | 29 | 29 |

Both releases passed [independent replay and scoring](examples/loan-results.json). A separate [concurrency drill](examples/loan-race-results.json) sent 30 alternating case variants of one key through ten worker threads per release. Both kept the outstanding count at one. That drill was added after construction. The earlier parcel and room comparisons used counts only. All three comparisons tied. There is no measured improvement from historical guidance yet.

## Reproduce locally

Use the prepared Node and Python Docker runtimes from the operating guide.

~~~powershell
python -m buildstencil.benchmark tests/qa/loan.json
python -m docs.examples.loan_race
python -m docs.examples.stress artifacts/new-stress.json
~~~

The [seeded stress run](examples/stress-results.json) generated 32 valid inputs for each of four tasks, with matching inputs across variants. Six archived releases passed 192 executions. Independent expectations use seconds arithmetic, adjacent parcel differences, merged time intervals and a dynamic program over contiguous freight trips. These are robustness checks on existing releases, not independent new builds.

To commission two more builds, supply an idle private database containing one Node mission with a verified repair. The runner copies the database locally and disables scheduling of the historical mission in each copy. Use a synthetic source and keep all copies private. This command can consume up to 24 model calls.

~~~powershell
python -m docs.examples.paired --case loan --prior $historyDatabase --live
~~~
