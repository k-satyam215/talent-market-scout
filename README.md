# Talent Market Scout

Turn a hiring request into a market brief with traceable evidence. The scout can ask for clarification, search Adzuna through a model-selected LangChain tool, and produce a client-readable Markdown brief and a structured JSON record.

## Quick start

Requires Python 3.11+. From the repository root:

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS/Linux
# source .venv/bin/activate
python -m pip install -r requirements.txt
python -m scout --demo --role "Data Analyst" --location "Bangalore" --country in
python -m scout --demo --role "Engineer" --location "Texas" --country us
```

For the second command, answer `Mechanical Engineer` and `Austin, TX`. Try `Engineer` as the first answer to see the scout re-ask only the unresolved question. Use `--out runs/my-run` to preserve separate outputs. Demo data is fictional and uses a fixed date for reproducibility. The two recorded outputs are in [samples](samples).

### Live mode

Copy `.env.example` to `.env`. Add your OpenAI key and [Adzuna application credentials](https://developer.adzuna.com/). Check current API terms and account limits before sharing live evidence. Leave `--demo` off:

```sh
python -m scout --role "Data Analyst" --location "Bangalore" --country in --out runs/live-india
python -m scout --role "Mechanical Engineer" --location "Austin, TX" --country us --seniority "Senior" --out runs/live-austin
```

Country selects the jobs index and the reporting currency. Supported indices in the CLI are `in`, `us`, `gb`, `ca`, and `au`. The optional `--workplace any|remote|hybrid|on-site` and `--seniority` filters are enforced during relevance analysis against available snippets. `--currency` records a requested currency; reports use the source's local currency and disclose any mismatch. Adding keys may incur provider charges. Only share output that you are permitted to redistribute.

## Graph

```mermaid
flowchart LR
    Start([Start]) --> Intake
    Intake -->|ambiguous| Clarify
    Intake -->|clear| Plan
    Clarify -->|unresolved| Clarify
    Clarify -->|resolved| Plan
    Plan --> Fetch --> Analyse
    Analyse -->|below relevant target; retries remain| Broaden --> Fetch
    Analyse -->|target reached or retries exhausted| Report --> End([End])
```

- **Intake and clarify** combine basic ambiguity rules with model classification. The graph surfaces one or two questions, then resumes via `Command(resume=...)` on the same checkpoint thread. Accepted answers survive a re-prompt.
- **Plan and fetch** constrain tool arguments to the original role and close title variants, the original geography, bounded pages, and an age window. Up to three tool calls run per stage across at most three stages. Each broadening adds 15 days to the initial window and can explore equivalent titles or more pages. Adzuna network errors, 429s and 5xx responses get up to two HTTP retries per search call.
- **Analyse and report** classify groups of at most 20, retry invalid structured results once, and exclude unclassified IDs from claims. Aggregation computes exact counts and sample statistics in Python. JSON includes source IDs, URLs and evidence rows. The final schema is validated with Pydantic.

## Reading the brief

- **Demand** is unique relevant ads encountered by the scout. The employer counts are from this sample. Recent means posted within seven calendar days as of the run date.
- **Pay** uses disclosed, valid ranges in the source's local currency. Price each posting at the midpoint of its range, then compute median and inclusive quartiles over those midpoints. Show quartiles at three usable ranges and recommend a salary band at five. Exclude predictions and incomplete ranges. If an adapter supplies known periods, monthly values use 12 months and full-time hourly values use 2,080 hours. The Adzuna adapter consumes normalized annual salary fields.
- **Skills** come from model extraction on snippets. Aliases are normalized before counting each skill once per relevant ad.
- **Confidence** is High with at least 30 supporting ads and 60% coverage, Medium with at least 10 and 25% coverage, and Low otherwise. Coverage for pay is the share of relevant ads with usable pay and for recency it is the share with usable dates. Other findings use the available sample and their explicit evidence count. Fetch or analysis warnings cap High at Medium.
- **Outlook** is a posting-pressure heuristic. Hard to fill requires reaching the sample target, at least 15 recent ads, and at least 10 employers. Competitive covers other outcomes, with a thin-sample caveat when appropriate. Favourable is reserved for a future candidate-supply signal. The agent cannot estimate candidate availability, exact vacancy counts, or time to hire from this data.

## Verification

```sh
python -m unittest discover -s tests -v
```

The suite covers direct and interrupted runs, re-prompting, thin and empty samples, 216 ads across batches, incomplete batch responses, aliases, salary normalization, and mocked Adzuna network failures. The bundled samples were generated through the CLI with fixtures. A real Adzuna/OpenAI run requires active credentials and is not represented by the samples.

See the [one-page engineering write-up](WRITEUP.md) and the [timed walkthrough outline](DEMO.md).
