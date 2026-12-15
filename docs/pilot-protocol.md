# Pilot protocol for BuildStencil

**Once everyone has replied, which method helps a first-time organizer identify a correct meeting option or report that none works within 60 seconds, without assistance or false claims of unanimity?**

This is an exploratory comparison for the [execution plan](buildstencil-plan.md). It covers one step in scheduling. It cannot establish a reduction in the total time to organize a meeting. Adapt the task and threshold to each mission before collecting evidence.

## 1. Rehearse now

From the repository root, run the following command using the existing virtual environment.

~~~powershell
.\.venv\Scripts\python.exe -m docs.examples.rehearse
~~~

The [rehearsal](examples/rehearse.py) reads [study-group.json](examples/study-group.json), validates the HTTP check schemas, recomputes the expected answers and compares synthetic scores with expected decisions. It uses no agents, Docker, Git worktrees, network or real participant data. It does not run the apps or confer eligibility on a real release.

| Synthetic case | Expected result | What the implementation must do |
| --- | --- | --- |
| Base | Manual 2/5, A 4/5, B 3/5 | A would be preferred if confirmed by eligible real observations |
| Reverse | B 5/5, A 4/5 | Choose B even though the historical follow-up fixture extends A |
| Tie | Both alternatives 4/5 | Keep the incumbent. Propose a new comparison if warranted |
| Control holds | Control and A both 4/5 | Keep the current method |
| Missing | B has two of five trials | Mark the comparison unknown |
| Guardrail | A has four timely correct answers and one false claim of unanimity | Disqualify A even though it meets the numerical target |
| Unverified | B has no verified package | Block the planned three-way trial before exposure |

The fixture's `iterations` array is A's engineering history. I1 also contains B1 as a sibling under `comparison.grid_candidate`. I2 is an optional follow-up to A after feedback. Its six checks demonstrate retention of V1's four and the addition of two. B1 uses three different checks. Do not combine the A and B suites or treat V2 as already preferred.

## 2. Freeze a real comparison

After the prototypes exist, have the mission owner and evaluator review this checklist. Save a protocol revision, timestamp and digest. Lock the rules and case bank before builders see the task. Bind the actual verified package digests before the first exposure.

- [ ] Confirm that comparison after complete replies is the relevant bottleneck. Record the evidence and the distinct open question of missing replies.
- [ ] Use three methods. The control is manual chat. A computes common labels. B presents a grid without computing the final answer. Keep labels neutral for participants.
- [ ] Fix five comparable case types per method. Include one common label, no common label, multiple common labels, duplicate votes with no common label and a longer list. Use the same input for each method within a type. Generate fresh, previously unseen cases for live trials. Have an independent evaluator verify their answer keys before use. Keep the public example cases for development only.
- [ ] Verify both candidate digests, browser journeys, independent checks, review and replay. Freeze the manual instructions too. Record software versions, case IDs and environment. Do not change any build mid-comparison.
- [ ] Recruit 15 consenting first-time organizers for this example, five per method, through an authorized process. Assign three different people per case type, randomly allocating one to each method. Record the allocation before observing results. Each person completes one scored task to avoid practice effects.
- [ ] Agree on access, retention and deletion of raw notes. Use pseudonymous IDs and invented schedules. Keep participant identities and contact details outside the product repo and exported report. Participants may withdraw. Never ask agents to invent missing trials.

If a method is unavailable, freeze a smaller comparison before exposure or defer the trial. With fewer participants, report incomplete evidence under this protocol. A newly approved design needs a fresh protocol ID and records. Never lower a threshold after seeing results.

## 3. Run each session

Use the same device conditions, instructions and starting chat view. Provide the assigned blank tool alongside the chat for A or B. Include all reading, copying and input correction in the clock. Give no tutorial specific to one method.

> Here are the complete replies from a study group. Name one option everyone can attend, or say that there is none. Use the materials on the screen. Tell me when you have your final answer.

1. Start the timer as the replies appear. Stop at the first declared final answer. Record elapsed seconds without rounding down. End after 120 seconds if the person has no answer.
2. Record the exact answer, assistance and any presentation of partial attendance as unanimous. Any valid common option is correct. “None” is correct only for an empty intersection. A duplicate label counts once per person.
3. Count a timeout, wrong answer, candidate crash or need for assistance as a failed trial. Retain the assigned method. An unrelated interruption or withdrawal leaves a missing slot. Log the reason and replace only that slot with another eligible participant if permitted.
4. After timing, ask “Where did you have to stop and think?” and “What would you do next?” Associate observations with the precise artifact and task. Keep qualitative findings separate from scored results.
5. A false claim of unanimity immediately suspends that candidate from further exposure pending review. Record the failure even if the remaining comparison cannot be completed. A corrected build needs a new trial.

### Example observation record

This illustrative row must be rejected from a live comparison. Live rows require a verified digest or a versioned control procedure, a real observation source, a unique participant and a timestamp.

~~~json
{
  "protocol_id": "complete-replies-v1",
  "trial_id": "demo-01",
  "source": "synthetic",
  "participant_ref": "demo-person",
  "method": "A",
  "artifact_ref": "V1-example-only",
  "case_id": "single",
  "elapsed_seconds": 45,
  "answer": "tue",
  "assisted": false,
  "false_unanimity": false,
  "status": "answered",
  "observed_at": null
}
~~~

The evaluator recomputes correctness from the locked answer key. Never trust a builder-supplied success flag. Reject mismatched digests, unallocated slots and duplicate participants. Retain corrections as linked revisions with a reason and invalidate affected decisions.

## 4. Score and decide

Run these steps in order. Keep technical status, observed outcome and recommendation in separate fields.

1. **Eligibility.** Block unverified or changed builds and incompatible protocols. Keep simulations in a separate report. Flag every guardrail violation immediately, even with incomplete data.
2. **Completeness.** Require one valid observed attempt per assigned slot for every included method. Missing observations yield `unknown` for the comparison. A candidate with a confirmed violation has already missed its guardrail.
3. **Count.** A success is correct, unaided and at most 60 seconds. Report successes out of five, errors, assistance, timeouts, violations and raw durations. Report how many eligible sessions were replaced and why.
4. **Qualify.** Require at least four successes, zero false unanimity and at least one more success than the control. Reaching the absolute target alone does not establish improvement.
5. **Select.** Recommend the unique qualifying method with the most successes. On a tie retain the incumbent. If none qualifies retain the incumbent. Withdraw any unsafe incumbent and show no recommendation until a safe choice is supported.
6. **Record.** Save the method counts, baseline difference, exclusions, evidence IDs, updated hypotheses, choice, uncertainty and next research question. Recompute from saved records without model calls. Commit the decision only if the protocol, evidence revision, current recommendation and artifact digests still match.

For a follow-up such as V2, use the incumbent V1 as the control with fresh matched participants. Preserve the original guardrail and test any new benefit explicitly. If the goal shifts to finding the best partial option, agree on a separate outcome and keep the original task as a regression requirement. Never transfer V1's trial results to V2.

## 5. Close the loop

Publish a local summary for each method with the observed result, failed cases, what the data can support, what it cannot support, cost and next action. Save the recommended ZIP, setup steps and replay instructions separately from private trial records. If the result is inconclusive, state what observation could resolve it. The [roadmap](implementation-backlog.md) specifies the engineering tests that enforce these rules.
