# Rehearsal room history experiment

On 17 December 2026, two Studio missions built Python libraries to count booked minutes in a shared room. Each received the same [synthetic brief](examples/room.json), four examples, one candidate and up to 14 calls. A random shuffle selected the aided mission first. Both started with the same verified duration tool in separate databases. Only the aided planner received historical counts of one verified Python API release and zero recommendations.

The [eight additional checks](../tests/qa/room.json) were saved before the first model call. They cover nested, overlapping, duplicate and adjacent appointments, padded whitespace, invalid day boundaries, missing zero padding, non-ASCII digits, internal spaces and reversed intervals. The evaluator replays each original release before applying the separate suite. Passing requires all eight checks. An incomplete pair cannot establish an advantage.

The original UTF-8 brief had SHA-256 `8e5ba8fb83385424a6e09e097face5799e950394f1045469cd63fa56c5e5876c`. The test file had SHA-256 `42b892b527e1b9e2c3fe896797515368ac7bab217330159d3a51296c4900220c`. These hashes refer to the original file bytes, including line endings.

Both releases passed their original checks and [all eight additional cases](examples/room-results.json). Each used seven calls. Both used a minute-by-minute occupancy array. This is a second tie, with no measurable history advantage on this task.

## Replay

From the project root, use the Docker environment in the [operating guide](operating-guide.md). The first command scores the archived pair. The second spends up to 28 model calls on two fresh builds and randomizes order again.

~~~powershell
python -m buildstencil.benchmark tests/qa/room.json
python -m docs.examples.paired --case room --live
~~~
