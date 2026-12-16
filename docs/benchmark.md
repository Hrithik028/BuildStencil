# Independent release benchmark

From the repository root, prepare the Python, Node and Flask runtimes and Chrome as in the [operating guide](operating-guide.md). Run the following in the project environment.

~~~powershell
python -m buildstencil.benchmark tests/qa/benchmark.json
~~~

The [suite](../tests/qa/benchmark.json) pairs each ZIP with its sibling evidence JSON under the artifacts directory. It checks the archive digest and original HTTP and browser evidence through release replay. Each release then gets a fresh isolated container for the same ordered requests as other versions of its problem. The report includes each archive digest and each check sequence digest. A nonzero exit signals at least one failed release or invalid input. A missing release stays in the denominator. Review failures individually.

A problem counts as solved if at least one release passes all gates. Report both counts because this rule can hide differences between versions. The sample combines live generated and fixture releases. It tests previously built programs on additional synthetic cases. It does not measure greenfield build probability, participant benefit or general-purpose autonomy.

## Recorded result

The [Docker and browser run](examples/benchmark-results.json) replayed all 11 original releases. Ten passed the additional checks. Each of seven problems had at least one passing solution across duration summation, inventory, talk scheduling, reading lists, availability, recipe scaling and workshop admissions. The command therefore exits with status 1 for this suite.

Reading-list A-4 preserved the first title's surrounding spaces, consistent with its original browser journey. The fresh trial-0 and trial-2 required trimmed titles. B-4 passed both. This distinguishes two plausible interpretations of “keep first spelling” and “ignore surrounding whitespace.” Preserve this difference until users confirm which output they want.

## Compare history-assisted runs

Freeze the tests before exposing a new problem to either team. Give both arms the same original brief, model, runtime, deadline, call budget, inputs and base snapshot. Randomize execution order per problem. Only the aided mission should receive the preselected prior mission IDs via learn_from. Exclude missions containing the new problem or evaluation inputs. Save each ZIP with matching evidence under a private directory. Copy the suite structure and replace each releases mapping with exactly two labels, for example:

~~~json
{"unaided":"case01/base.zip","aided":"case01/history.zip"}
~~~

Run the same command with your private suite and append --root followed by the private directory. The paired counts distinguish aided-only wins, unaided-only wins, both passing and neither passing. A broken replay blocks the paired analysis. Keep the original denominator and record incomplete builds separately. The runner relies on the experimenter to supply accurate arm labels and matched conditions. The seven-problem suite contains zero history pairs. The separate [paired experiment](autonomy.md) recorded one tie.
