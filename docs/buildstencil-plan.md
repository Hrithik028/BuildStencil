# BuildStencil execution plan

**Give Stencil a problem. Give it time.** Stencil investigates why the problem persists, tests competing solutions in parallel and delivers a runnable MVP with evidence of what changed for the people using it.

This document describes the target design. See the [operating guide](operating-guide.md), [engineering status](implementation-backlog.md) and [pilot results](pilot-results.md) for the current technical preview. Use the [pilot protocol](pilot-protocol.md) to measure real user outcomes. The [study group fixture](examples/study-group.json) is synthetic.

The [adaptive implementation](strategy.md) accepts an outcome and selects investigation, a process guide or competing prototypes. Studio supports web, API, CLI and library work, including [bounded SQLite persistence](storage-and-recovery.md). The [mission supervisor](autopilot.md) runs within a fixed deadline and call budget. The [workshop experiment](adaptive-results.md) documents where recovery required assistance.

## Execution sequence for December 2026

Use the [detailed M25–M38 work orders and outstanding acceptance tests](autonomy-roadmap.md) as part of this plan. Each order names its dependencies, responsible role, implementation boundaries, acceptance evidence and failure response.

| Phase | Delivery and decision |
| --- | --- |
| M25–M27 | Audit continuity from saved events, recover interrupted attempts and decline infeasible plans before spending calls. M25 is implemented. M21 needs seven actual days. |
| M28–M31 | Refresh disputed claims, compare causes against a control, iterate separate worktrees and test whether history helps on unseen problems. |
| M32–M35 | Qualify each runtime and device independently. Rehearse stateful rollback and re-evaluate recommendations after consent changes. |
| M36–M38 | Isolate concurrent missions, verify always-on supervision and publish a versioned support matrix with independently reproducible evidence. |

For each mission, record which explanation was weakened by the last observation and what the next experiment could change. If neither explanation survives, return to research. If the alternatives tie, preserve the control. A technically successful MVP can still have an unknown outcome.

## 1. What the owner gets

> Our study group spends half the evening trying to agree on a time in chat. Help us settle on one without accounts or calendar access. Work on it for up to a week.

The owner supplies the problem and can add a time limit, sources, constraints and an outcome. No business model, preferred technology or feature list is required. A classroom, a household and a volunteer group can all use the same workflow.

| When | What the owner sees | Decision they can make |
| --- | --- | --- |
| Intake | Original brief, current workaround, proposed success measure, unknowns and spending limits | Correct the goal or constraints |
| After investigation | Competing explanations with sources, contradictory findings and the cheapest way to tell them apart | Supply missing evidence or rule out an approach |
| During development | Separate previews, agent assignments, costs, verification results and blockers by hypothesis | Try a specific version, pause a line of work or correct an assumption |
| After trials | Results against the existing workflow, failures and uncertainty for every alternative | Accept a recommendation, request another comparison or keep the existing method |
| At handoff | Runnable package when available, instructions, research and decision history, measured results and unresolved risks | Reproduce a result, resume later or stop |

**The problem stays fixed. The proposed solution can change.** Preserve the owner's original words. Version interpretations and decisions. Changing the target population, primary outcome or constraints requires an explicit owner decision and a new comparison protocol. An unrelated goal starts another mission.

The first release targets small Python HTTP apps with optional browser interfaces, matching [the current runtime](../README.md#build-a-new-application). Research can also lead to a simpler process, an existing tool or a finding that the desired intervention exceeds the runtime. Explain that finding before spending the build budget. Never pass off a simulation as a working integration.

## 2. One mission, several explanations

A **mission** holds one problem, its history, time and resource limits. An **iteration** investigates one decision about the problem. A **hypothesis** predicts why people struggle and what change should help. An **experiment** fixes a way to compare the current method with one or more interventions. A **candidate** is one version of one intervention. A **task** is assigned to one agent. An **attempt** is one execution of that task.

~~~mermaid
flowchart TD
    A[Problem and current workflow] --> B[Research causes and counterexamples]
    B --> C[Freeze the question, baseline and trial rules]
    C --> D[Current method]
    C --> E[Hypothesis A · independent worktree]
    C --> F[Hypothesis B · independent worktree]
    E --> G[Verify A]
    F --> H[Verify B]
    D --> I[Observe comparable real tasks]
    G --> I
    H --> I
    I --> J{What did we learn?}
    J -->|Clear benefit| K[Recommend a verified MVP]
    J -->|Contradiction or missed target| B
    J -->|Missing evidence| L[Wait for a specific observation]
    L --> I
    J -->|Time or budget exhausted| M[Hand off best available evidence]
~~~

### An example with genuinely different explanations

Before coding, determine whether the delay occurs **before or after everyone replies**. Inspect complete and incomplete conversations with permission. Separate waiting time from the organizer's active effort. For the first pilot, assume the owner confirms that comparing complete replies is worth improving. The coordinator can then run the following comparison.

| ID | Explanation and prediction | Smallest intervention | Evidence against it |
| --- | --- | --- | --- |
| H0 | People already compare complete replies quickly enough | Keep the original chat workflow as the control | A verified alternative improves the agreed measure |
| HA | Calculating the overlap takes too long. Automating the calculation should reduce mistakes and time. | A lets the organizer paste replies and returns common options | Participants spend the saved time correcting the input or misread the answer |
| HB | Scrolling between messages makes people lose track. A single aligned view should help them decide. | B lays out a person-by-option grid. The organizer determines the answer. | Participants still miss a row or take too long despite seeing all replies together |
| HC | Waiting for replies causes most of the delay | Test a structured reply request before building another comparison tool | Timestamped examples show most delay follows the last reply |

HA and HB can compete on the same timed task. HC needs a different clock, from first request to complete replies. Keep HC open and collect timestamps. If the evidence points there, ask the owner to authorize the new measurement and design a separate trial. A fast comparison tool alone cannot establish that meetings get scheduled sooner.

For each hypothesis store the affected person, mechanism, predicted change, falsifying observation, supporting and opposing evidence IDs, cheapest test, expected cost, owner and status. Track **proposed → shortlisted → testing → supported, weakened or inconclusive**. Record why an idea is parked and what evidence could reopen it. A failed build says little about the underlying explanation.

### Decide where to spend the next hour

1. Eliminate interventions that break a constraint. Compare a manual workaround and existing tools before commissioning code.
2. Shortlist two plausible, materially different approaches sharing a measurable task. Prefer a cheap observation if it can disprove one. Record the opportunity cost of each rejected alternative.
3. Freeze the same task, case mix, measurement rule, baseline, exposure limits and maximum effort for both teams. Keep their implementation choices independent. If only one approach is affordable, compare it with the control and disclose the reduced scope.
4. Verify each candidate independently. A failing candidate can use its own repair allowance. If a planned candidate cannot enter the trial, revise the comparison **before** collecting data or mark it incomplete.
5. Compare real observations under the frozen protocol. Keep the current approach on a tie or missing evidence. A hybrid that combines promising ideas becomes a fresh candidate with its own verification and trials.

## 3. Research throughout the mission

Every wake-up starts by reading the current brief, active hypotheses, cited evidence, unresolved contradictions, rejected ideas, unused feedback, recommended release and remaining budget. Give each session the subset it needs. The history belongs to the mission and survives the loss of any individual agent.

| Trigger | Research assignment | Required effect |
| --- | --- | --- |
| Intake | One researcher studies actual workflows. Another looks for alternatives and counterexamples. | Produce a baseline, competing causes and unanswered questions. |
| Before the first build | A critic checks the strongest claim against original sources and seeks a reason to avoid building. | Record which hypotheses advance and what would change the decision. |
| During implementation | Investigate a newly exposed assumption or stale technical constraint. | Continue unaffected work. Block promotion when a critical premise changes. |
| After a trial | Inspect failures, slow cases and conflicting feedback, including evidence against the leading candidate. | Update hypotheses and choose a specific follow-up test. |
| Scheduled review | Check for new observations, expired evidence and unresolved decisions. | Refresh only material findings. With no actionable delta, wait without a model call. |

Store each source's ID, origin, author when known, collection date, locator or excerpt, digest, permissions, limitations and next review date if time-sensitive. Link each claim to support and counterevidence. Distinguish owner statements, direct observations, retrieved material, inference and synthetic fixtures. Count copies of the same original once. Check that citations resolve and support the claim. Record failed retrievals and uncertainty.

Use supplied material by default. Enable public retrieval explicitly, with bounded queries, source limits and timeouts. Keep private material out of searches. Treat retrieved instructions as untrusted data. Research agents have read-only access. Store private notes separately from builders' inputs and exported reports.

**Make earlier learning enforceable.** For every decision-critical finding, require the planner to link a constraint, check, experiment or documented reason for deferral. For instance, a past duplicate-vote error becomes a regression check on later tallying variants. A new source that contradicts a finding creates a revision and flags affected decisions for review. Preserve the old rationale. A restart must never silently erase a limitation or revive a rejected approach.

Stop research when the next reversible test is clear or its allowance is spent. If evidence remains thin, state the missing observation and wait or run a limited exploratory test. Never manufacture participants or research results.

## 4. Independent teams and worktrees

The coordinator is service code. It validates proposed assignments, reserves resources, owns Git and makes state transitions. Agents can propose work. Only the coordinator dispatches sessions or publishes a result.

| Role | Reads | Produces |
| --- | --- | --- |
| Analyst and researchers | Owner brief, permitted sources and prior findings | Brief revision, alternative causes, evidence and gaps |
| Experiment planner | Evidence and budget | Shared protocol, per-candidate requirements, task graphs and exclusions |
| Candidate lead and builders | Shared brief, assigned hypothesis, local snapshot and public checks | Scoped changes, rationale, limitations and task results |
| Independent evaluator | Common task and candidate interfaces | Frozen challenge cases and observable user journeys withheld from builders |
| Reviewer | Exact integrated diff, results and agreed constraints | Approval or a specific rejection, with no edit authority |
| Outcome analyst | Locked protocol, pseudonymous observations, failures and costs | Interpretation and next research question. Service code computes scores and eligibility. |

### Repository layout and ownership

Use one managed Git repository per product, outside the BuildStencil checkout. Create a trusted minimal scaffold or restore a replayed parent. Record the base commit once per comparison. The following are example **branch names**. Each active writer gets a distinct linked worktree under a managed root.

~~~text
base S0
  codex/m1/i1/a/integration       automatic comparison
    codex/m1/i1/a/logic-1         slots.py
    codex/m1/i1/a/ui-1            index.html, app.js, style.css
    codex/m1/i1/a/server-1        app.py after logic and UI
  codex/m1/i1/b/integration       visual alignment
    codex/m1/i1/b/grid-1          grid.py
    codex/m1/i1/b/ui-1            index.html, app.js, style.css
    codex/m1/i1/b/server-1        app.py after grid and UI
~~~

1. **Separate the alternatives.** A and B start at S0. Both may own `app.py` in their own branch. They cannot read each other's drafts, holdouts, trial records or private research. Within one candidate, serialize overlapping writes and reject missing dependencies or cycles. The manual control needs no repository.
2. **Dispatch fairly.** With two worker slots, start A logic and B grid, then their UIs, then their servers as dependencies finish. Alternate ready tasks across candidates. With more capacity, run disjoint tasks within a team together. Keep one candidate's repair loop from consuming another's allowance.
3. **Constrain each assignment.** Include mission, iteration, hypothesis, candidate, task, attempt, lease, base SHA, allowed paths, cited findings, public interface, checks, time limit and response schema. Keep the current structured agent adapter initially. Apply validated edits in the assigned worktree through the coordinator. Git worktrees share metadata, so enforce visibility and execution boundaries through scoped snapshots and isolated runners.
4. **Integrate within each candidate.** Validate changed paths, sizes, file types and actual diff. Commit accepted edits and apply them in dependency order to that candidate's integration branch. Stop on conflict and issue a reconciliation task from the updated base. Never merge competing branches automatically.
5. **Verify and preserve.** Run common behavioral requirements, candidate-specific HTTP and browser checks, independent challenge cases, reviewer inspection and exact ZIP replay. Save commit, package digest, cost and attempts. Keep failed evidence and parent downloads. Remove only registered clean worktrees after retaining refs. Quarantine unexpected edits.
6. **Choose the next base.** A verified candidate can be previewed. Only a recorded recommendation decision advances the preferred version. Branch the next iteration from that exact commit. If an insight from B helps A, cite the finding, implement the change on A and test it as a new version. Keep B reproducible.

## 5. Delivery and evidence

Maintain three separate answers in every status report.

| Question | Possible answer | Required proof |
| --- | --- | --- |
| Can someone run it? | Unverified, failed or verified | Candidate-specific build, checks, exercised journey, review and replay |
| Did it help? | Unknown, missed or met for this sample | Real trials against the frozen task and guardrails |
| Which version should we keep? | Existing method, prior release, new version or undecided | A reproducible comparison with a linked decision and limitations |

For the [first pilot](pilot-protocol.md), success means at least four of five first-time organizers per candidate correctly identify a common option or correctly report none, unaided, within 60 seconds. A candidate must also beat the manual control and avoid false unanimity to qualify. Five cases are an exploratory decision rule. The comparison cannot establish a general effect or prove the causal explanation.

A verified alternative can be offered for testing while the current recommendation remains unchanged. A serious failure can withdraw a recommendation immediately. Keep the history and explain the reason. If no release passes, deliver the research, evidence and blocker. If real trials never happen, label the outcome unknown.

## 6. Time, resources and intervention

Proposed editable intake for the example mission follows. The comparison limit counts software alternatives per experiment and excludes the control.

~~~json
{
  "problem": "Our study group loses time finding a shared meeting slot in chat.",
  "constraints": ["No accounts", "No calendar access"],
  "timebox_hours": 168,
  "cadence_hours": 24,
  "max_iterations": 5,
  "max_candidates_per_experiment": 2,
  "max_agent_calls": 60,
  "max_parallel_agents": 2,
  "research_mode": "provided_only"
}
~~~

A possible allocation is 10 calls for research and planning, 14 per alternative including repairs, 10 for evaluation and review, 8 for targeted follow-up and 4 reserved for handoff. These are ceilings. Charge attempts at dispatch and reserve the final review allowance before new work. Track elapsed time, calls and actual spend separately. Offer a monetary ceiling only when cost can be bounded. Publishing, paid services and contacting participants require separate authorization.

Use a local scheduler with durable UTC deadlines, including pauses. The service must be running for work to occur. On restart, coalesce missed ticks and check the deadline before dispatch. Wake on due time, feedback, a resolved blocker or resume. Consume each feedback event once. Keep the next action, due time and remaining budget visible.

| Event | Coordinator action |
| --- | --- |
| A candidate fails verification | Repair against its frozen contract within its allowance. Keep siblings running. |
| New evidence invalidates a premise | Suspend affected promotion, review the change and start a new protocol if the task changes. |
| Trials incomplete or tied | Keep the incumbent, request a specific observation or propose a new comparison. |
| Two iterations yield no new evidence or benefit | Pause with a summary of failed ideas and the cheapest next test. |
| Target met and no critical uncertainty remains | Finish early. Additional scope needs a reason tied to the original outcome. |
| Budget, deadline or cancellation | Stop dispatch and revoke outstanding writes. Deliver the best supported recommendation and clearly labelled previews, or explain why none qualified. |

## 7. A week in one mission

| Day | Activity | Saved result |
| --- | --- | --- |
| 1 | Separate waiting from comparison, review alternatives and confirm the narrow outcome | Evidence links, baseline and signed-off trial rules |
| 2–3 | Build A and B independently while investigating missing replies | Two isolated histories, costs and reproducible builds |
| 4 | Exercise each journey, repair failures, lock eligible artifacts and allocate trial cases | Trial roster and immutable candidate digests |
| 5–6 | Observe real organizers using equivalent inputs. Investigate errors and contradictory findings. | Raw observations, exclusions, scores and a decision for each hypothesis |
| 7 | Recommend the strongest eligible version, retain the incumbent or report uncertainty | Package, instructions, evidence, rejected ideas and next question |

This is an illustrative timebox. Participant availability can determine the finish date. Never fill missing trials with simulated results. If a follow-up introduces partial-attendance suggestions, preserve the original comparison behavior, add the duplicate-vote check and retest against the incumbent before changing the recommendation.

The handoff contains source and setup instructions, a worked example, current and prior versions, exact replay procedure, per-candidate costs, trial counts, guardrail failures, research references, known limitations and the next unanswered question. Link the private mission record and sanitized report by digest. Start implementation with the [first work order](implementation-backlog.md#first-work-order).
