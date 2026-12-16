# Discovery and studio guide

Follow [local setup](operating-guide.md) from the repository root. Discovery requires a signed-in Codex CLI. Live studio builds also use Git, Linux Docker and a local browser for web projects. To inspect the already generated work without spending calls, start with [the results and replay commands](studio-results.md).

## Investigate a problem

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m docs.examples.discovery --live --audit "I keep forgetting what I learned from books. How can I improve over the next month?"
~~~

The first agent cites observations, identifies assumptions, gives two possible causes and ways to disprove them, and proposes a baseline and two experiments. The optional second session independently reviews the evidence and proposes concrete checks. A critical objection or missing source can hold back a proposed web or process intervention. An unsupported result records a limitation. Discovery never starts implementation.

For a persistent mission, submit the following body to the [authenticated service](operating-guide.md), then schedule it with the returned revision. Keep the timeline and discovery response private. Mission evidence is shared with model sessions. Use anonymized examples.

~~~json
{
  "request_id": "reading-01",
  "profile": "discovery",
  "problem": "I forget the main ideas of books after a week.",
  "audit": true,
  "documents": [{"title": "Practice log", "text": "Synthetic example. I reread passages on the day I finish a chapter."}],
  "budget": {"max_iterations": 3, "max_agent_calls": 6}
}
~~~

Read `GET /missions/{id}/discovery` after the checkpoint. Add new observations through the feedback endpoint to trigger reassessment. Unchanged evidence reuses the previous plan. An invalid response pauses the mission. Inspect the timeline before resuming. A new studio mission is a separate decision. Carry forward the accepted objective and constraints and keep proposed outcomes separate from observations.

## Research inputs

Public retrieval defaults to off. To enable it, set `research_mode` to `provided_and_public` and include an explicit Wikipedia `public_query`, or supply one to four public targets as below. Only use queries suitable for public services.

~~~json
{
  "research_mode": "provided_and_public",
  "public_sources": [
    {"provider": "github", "query": "python csv validation"},
    {"provider": "crossref", "query": "data quality validation"},
    {"provider": "docs", "query": "https://docs.python.org/3/library/csv.html"}
  ]
}
~~~

The service retrieves up to three [repository descriptions](https://docs.github.com/en/rest/search/search#search-repositories) or [publication metadata records](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) per search. These identify leads. They cannot verify repository quality or a paper's findings. Documentation retrieval reads up to 4,000 extracted characters from a [fixed host list](../buildstencil/library.py). Supply up to six plain-text excerpts of 8,000 characters each for local documents or product comparisons. Scheduled missions can refresh approved targets at the configured cadence. The reviewer suggests further questions. New public queries require a new brief.

## Build and compare

~~~powershell
$python = '.\.venv\Scripts\python.exe'
& $python -m buildstencil.containers --prepare python flask
& $python -m docs.examples.adaptive --input docs/examples/queue.json
& $python -m docs.examples.adaptive --input docs/examples/stock-api.json
~~~

The last two commands preview the plan. Append `--live` to run a single scheduled step using account usage. A new private directory under `artifacts/adaptive` contains the database, Git repositories and exports. For ongoing work, add a unique `request_id` to the chosen JSON and use the service schedule and feedback endpoints.

| Studio option | Effect |
| --- | --- |
| `kind` | Choose `web` for a browser journey or `api` for HTTP-only validation. Both require a health endpoint. Python `cli` and `library` use [exact text examples](operations.md) and a supplied test adapter. |
| `contract` | Omit to let an independent planner specify the interface and checks. The [desk brief](examples/queue.json) supplies six ordered checks. Builders see the first and the public interface. Keep synthetic data in checks because the final ZIP includes them. |
| `seed` | Supply a reviewed file mapping as in the [inventory example](examples/stock-api.json). No repository credentials or host paths. The complete project must fit 16 files and 150 KB, with a 32 KiB limit per file. |
| `runtime` | Choose auto, python, node or flask. Imported code fixes the runtime. The app uses an isolated read-only container. In-memory data ends with that process. |
| `repair_limit` | Choose zero to three correction rounds. Default two. A repeated rejected snapshot stops repair. Low time or call allowances can stop it earlier. |

After research and critique, each organizer assigns roles, paths and dependencies to its own team. A rejected task graph can be revised once if budget permits. Workers receive source snapshots, with Git integration controlled by the coordinator. Verification checks every release again from its archive. Use `/strategy`, `/evaluation` and `/report` under the mission URL to inspect decisions and release digests. For local serving see [deployment commands](deployments.md). API releases have no browser journey. Query their documented endpoints.
