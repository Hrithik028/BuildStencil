# BuildStencil

**BuildStencil is a prototype AI software development factory that turns a plain-English business request into a tested code change for human review.** A reviewer agrees on the expected behavior, a coding agent proposes an implementation, and an independent verifier checks the proposed change against that agreement. Each completed run produces a Git diff and a test report.

**Project status.** v0.1 implements the independent verifier for a Python operations router. v0.2 and v0.3 describe the planned agent workflow and replay.

## Run the v0.1 demo

From the repository root, install the test dependency in a Python virtual environment and run the verifier:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m buildstencil
```

On macOS or Linux, use `.venv/bin/python` for the last two commands.

Pytest runs the same ten examples against each of the three local router fixtures. The baseline passes six examples, the correct candidate passes all ten, and the deliberately faulty candidate passes eight. Pytest shows the six expected failures. The demo command exits successfully when it observes that exact pattern.

Open `artifacts/v0.1/report.md` for side-by-side comparisons and `artifacts/v0.1/results.json` for the individual results. Use `--output-dir <path>` to write the reports elsewhere. The [approved contract](demo/contract.json) defines the behavior, and the [independent examples](demo/independent_examples.json) exercise the same rules with different inputs.

## What a run looks like

Suppose an operations team asks for this change:

> Route billing requests to Finance and access requests to IT. Send requests with a missing or unrecognized category to manual review.

1. **Capture the requirement.** BuildStencil keeps the original wording and drafts concrete input/output examples. The request names the teams, but leaves open how to handle an input such as `" Billing "`.
2. **Agree on the behavior.** The reviewer can edit the examples and settle open questions. In this demo, the reviewer approves ignoring case and surrounding spaces and treating null or blank categories as missing. BuildStencil saves these decisions in an acceptance contract.
3. **Generate a scoped change.** The coding agent receives the approved contract, the current router source, and its public interface. It proposes a replacement for the router module. The controller writes that proposal into a disposable checkout and records the diff against the starting commit.
4. **Verify the change.** A separately maintained pytest harness runs the same checks against the original router and the candidate. Expected destinations come from the approved contract. The verifier can also exercise a rule with fresh inputs, such as `" ACCESS "`, to check that the implementation handles the rule beyond its first example.
5. **Review the evidence.** The report shows which behaviors changed, which existing checks still pass, and where the candidate failed. A person reads the patch and decides whether to apply it.

### Acceptance criteria for the first demo

The router accepts a request object and returns a destination identifier. Its starting implementation returns `manual_review` for every request.

| Rule | Example request | Expected destination |
| --- | --- | --- |
| R1 · Route billing to Finance | `{"category":"billing"}` | `finance` |
| R2 · Route access to IT | `{"category":"access"}` | `it` |
| R3 · Ignore case and surrounding spaces | `{"category":" Billing "}` | `finance` |
| R4 · Send an unknown category to manual review | `{"category":"facilities"}` | `manual_review` |
| R5 · Send a missing or blank category to manual review | `{}`, `{"category":null}`, `{"category":""}`, `{"category":"   "}` | `manual_review` |

The baseline already satisfies R4 and R5. If a candidate adds both requested routes but accidentally sends unknown categories to Finance, its report should show that R1 and R2 improved while R4 regressed. The reviewer can then inspect the fallback branch in the patch.

## Versions

### v0.1 — Prove the verifier

The verifier checks whether a router change satisfies an agreed requirement. The demo uses a hand-authored contract and known implementations so every expected result can be checked by inspection.

- Define the router interface as `route_request(request) -> str`. Use the [baseline fixture](demo/router_baseline.py) as the comparison point.
- Represent each business rule with a stable ID, a description, and one or more examples containing an input request and an expected destination.
- Run the baseline, a correct fixture, and a deliberately faulty fixture through the same parameterized pytest suite. Save results per example so a null-input failure can be distinguished from a blank-string failure under R5.
- Produce a readable comparison showing the rule, input, expected destination, and observed outcome.

**Version milestone:** The correct fixture passes the agreed scenarios. The faulty fixture routes known categories correctly but sends `facilities` to Finance, and the verifier identifies R4 as the regression.

### v0.2 — Generate a change from a business request

Connect the verifier to a local CLI and an existing coding agent. This version delivers the first complete request-to-review workflow.

- Accept a text request and a target router repository. Record the baseline commit and create a separate folder for the run.
- Use the Codex CLI to draft structured criteria. Let the reviewer approve, edit, or cancel. An edit refreshes the displayed examples before approval. Cancellation ends the run before code generation.
- Give the coding agent the approved contract and baseline source. The BuildStencil controller selects the destination file and captures the Git patch.
- Execute the baseline and candidate checks in disposable containers with a timeout. Report an assertion failure, an invalid agent response, and a test environment that could not start as distinct outcomes.
- Save the approved contract, patch, per-example results, and review report together.

**Version milestone:** A reviewer can enter the operations request, resolve the normalization question, and inspect a real agent-produced patch alongside independent test results.

### v0.3 — Verify follow-up changes and replay a run

Use an accepted implementation from v0.2 as the starting point for a second request:

> Route payroll requests to People Operations. Preserve the existing routing and manual-review behavior.

- Carry forward R1–R5 and add R6 for payroll. Check that both `"payroll"` and `" PAYROLL "` resolve to `people_ops`. Show the new examples alongside the inherited regression checks.
- Exercise a candidate that implements payroll correctly but breaks access routing. Its report should show R6 passing and R2 failing, with the affected request and destination.
- Add a verification-only command that reconstructs a saved candidate from its baseline and patch, then reruns the recorded checks without invoking the coding agent.
- Save replay results separately so a reviewer can compare them with the original outcome. Identify the baseline, verifier version, and test image used for the comparison.

**Version milestone:** A reviewer can see whether the payroll change preserves the earlier contract and reproduce a recorded result from the saved change.

## What a reviewer receives

| Run artifact | Purpose |
| --- | --- |
| `request.txt` | Preserves the business request as submitted. |
| `contract.json` | Records approved rules, clarifications, and examples. |
| `candidate.patch` | Shows the proposed change relative to the recorded baseline. |
| `results.json` | Records expected, baseline, and candidate outcomes for each example. |
| `report.md` | Summarizes the verdict and puts failing or regressed behaviors first. |
| `run.json` | Identifies the baseline commit, tools, execution stage, and final status. |

For example, a review report could contain the following entry:

| Criterion | Input | Expected | Baseline | Candidate | Result |
| --- | --- | --- | --- | --- | --- |
| R4 · Unknown category | `{"category":"facilities"}` | `manual_review` | `manual_review` | `finance` | Regression |

This is an illustrative result. In a completed run, the accompanying patch would let the reviewer inspect the code responsible. If a run ends before the agent produces a patch, the report will identify the stage reached and explain why verification could not proceed.
