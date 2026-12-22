# AIC390 — Beldesk

Beldesk is a bilingual Turkish and English citizen assistant for the fictional Yeşilvadi Municipality. For example, a resident can describe a pothole. The goal is to identify its urgency and route the report to the right municipal unit. It is being built in seven stages: understand requests with a classifier, answer with retrieval, look up structured data, act through sandbox writes with approval, connect via MCP, orchestrate an agent loop, and measure results. Week 1 establishes a reproducible prompt baseline without documents or tools.

## Final: one command

With Python 3.11+ installed, clone the final release and run UC2 on macOS or Linux.

```sh
git clone --branch final https://github.com/efmaster04/AI390.git && cd AI390 && ./final/run.sh
```

- Creates `.venv` and installs the lightweight `requirements.txt` on first run.
- Uses Gemini when `GEMINI_API_KEY` is set in the environment or a local `.env`. Copy [`.env.example`](.env.example) to create that file. Environment values take precedence. Without a key, the runner uses the offline scripted provider.
- Searches the bundled fictional guides with in-memory BM25 when the SQLite index is absent.

Run another case with `./final/run.sh UC1`. To try a live variation with Gemini, replace a citizen turn by number, for example `./final/run.sh UC2 --turn '2=I typed the wrong digits. They should be 9032.'`.

On PowerShell, run `.\final\run.ps1` from the clone (untested on Windows).

See the [final use cases](final/usecases.md), [final report](reports/final.md), and [live MCP host setup](docs/final_mcp_host.md).

## Set up and run (at most 10 commands)

```sh
git clone https://github.com/efmaster04/AI390.git                         # 1. Clone the repository.
cd AI390                                                               # 2. Enter the project directory.
python3.13 -m venv .venv                                                # 3. Create a Python 3.13 environment.
.venv/bin/python -m pip install -r requirements.txt -r requirements-retrieval.lock.txt  # 4. Install MCP and pinned retrieval dependencies.
export GEMINI_API_KEY='<your-key>'                                       # 5. Optional. Export your Gemini key for live runs.
.venv/bin/python -m src.rag.cli download                                 # 6. Optional. Download the pinned retrieval models.
.venv/bin/python -m scripts.build_index --embed-batch 32                 # 7. Optional. Build the local SQLite index with embeddings.
.venv/bin/python -m pytest -q                                            # 8. Run the test suite.
.venv/bin/python -m tools.demo                                           # 9. Open the browser demo. Press Ctrl+C to continue.
.venv/bin/python -m scripts.run_hidden_tests --tasks eval/results/week6/hidden_smoke/tasks.jsonl --out hidden-smoke-results.jsonl --provider dry --repeats 1  # 10. Run the bundled hidden-test smoke input offline.
```

- Use Python 3.13 for the full setup and a SQLite build with FTS5 for the index. The demo alone supports Python 3.11 or later.
- Skip steps 6 and 7 to use BM25 over the synthetic corpus with `--retrieval auto`. The optional index at `data/index/beldesk.sqlite` is generated locally, and the first model download is approximately 1 GB.
- For a keyless demo, skip step 5 and add `--provider scripted` to step 9. The hidden-test smoke command uses the offline stub and checks that the pipeline runs. Use a fresh `--out` path when repeating it.
- On Windows PowerShell, create the environment with `py -3.13 -m venv .venv`, use `.\.venv\Scripts\python.exe` in place of `.venv/bin/python`, and use `$env:GEMINI_API_KEY = '<your-key>'` for live runs.

Instructor: Huseyin Ulusoy. Course reference: *Prompt Engineering Project Handbook* (course materials).

## Team

- Efe İncirci — Agent and tools lead
- Doruk Kal — Data and retrieval lead
- Tarık Edip Yenikomşu — Evaluation and safety lead

## Repository structure

| Path | Purpose |
|---|---|
| `src/baseline/` | Provider adapters and Week 1 runner |
| `prompts/` | Versioned system prompts |
| `eval/testsets/` | Synthetic evaluation inputs |
| `eval/results/week1/` | Historical v1 baseline runs and summaries as evidence; ad-hoc runs go to `/tmp` |
| `scripts/` | Temperature comparison and cost estimation |
| `config/` | Dated list price assumptions |
| `tests/` | Offline tests |
| `src/classifier/` | Week 2 schema-validated request classifier |
| `src/rag/` | Week 3 local retrieval draft: chunking, BM25, embeddings, RRF and reranking |
| `src/tools`, `src/agent`, `src/mcp_server` | Tool registry, agent loop, and stdio MCP server |
| `data/corpus/` | 30 public synthetic guide drafts and one staff-only access-control fixture |
| `data/structured/`, `sandbox/` | SQL schema and seed data, simulated municipal API, and sandbox reset check |
| `docs/`, `reports/` | Plans, grading rules, and weekly reports |

## Animated presentations

| Week | Open in the browser | File |
|---|---|---|
| Week 5 | Download and open locally | [`docs/week5/index.html`](docs/week5/index.html) |
| Week 6 | Download and open locally | [`docs/week6/index.html`](docs/week6/index.html) |
| Week 3 | **[efmaster04.github.io/AI390](https://efmaster04.github.io/AI390/)** | [`docs/index.html`](docs/index.html) (same file as [`docs/week3/index.html`](docs/week3/index.html)) |
| Week 2 | [efmaster04.github.io/AI390/week2](https://efmaster04.github.io/AI390/week2/) | [`docs/week2/index.html`](docs/week2/index.html) |
| Week 1 | [efmaster04.github.io/AI390/week1](https://efmaster04.github.io/AI390/week1/) | [`docs/week1/index.html`](docs/week1/index.html) |

No terminal or installation required. Use the arrow keys to navigate, or choose Present. The Week 2 deck has 20 slides and 3 question branches; its numbers come from `eval/results/week2/` at tag `week-2`.

### Week 1 presentation

Each presentation is a single self-contained file. All artwork, fonts, and player code are embedded. You can also download that file and open it in Chrome or Edge without a server or internet connection.

It contains 22 main slides and 3 question branches. Some speaker notes still contain placeholders from the latest Claude version. The measured examples describe the historical baseline; the revised paired-input set still needs a fresh run, as explained below.

## Live demo

From the repository root, launch the browser demo:

```sh
.venv/bin/python -m tools.demo
```

The launcher opens [http://localhost:8394](http://localhost:8394). Add `--provider scripted` to try the demo without a key. Try the streetlight example, then confirm the draft to create a sandbox ticket. Press Ctrl+C in the terminal to stop the server.

For Gemini, export `GEMINI_API_KEY` as shown in [Set up](#set-up-and-run-at-most-10-commands). You can also copy [`.env.example`](.env.example) to a local `.env` and set `GEMINI_API_KEY` there for the demo. The launcher reads `.env` and gives exported values precedence. Keep the key and `.env` out of version control. The hidden-test runner reads the environment only. Export the key in the shell before a live hidden-test run.

Week 1 baseline chat runs with `.venv/bin/python scripts/try_chat.py`.

## Dataset v2: still 25 inputs, with two exact translation pairs

The active `eval/testsets/week1_inputs.jsonl` still contains **25 inputs (13 TR / 12 EN)**. W1-03 is now the Turkish translation of W1-02, and W1-07 is the Turkish translation of W1-10. Only two user texts changed. See [the pair texts and comparison method](docs/test_set_week1.md#revision-v2-two-translation-pairs-inside-the-same-25-inputs).

Existing `eval/results/week1` results, analysis and presentation describe the earlier v1 input texts. The explorer retrieves those original texts from the recorded Git commit, preventing old responses from being attached to changed messages. In a live demo, the English water-subscription request used 74 input tokens and its Turkish translation used 80 (+6), including the same system instructions. This is a single-pair observation. A complete v2 run across all three temperatures has yet to be published.

## Run the current 25-input set

The Week 1 baseline model is **Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite`, free tier). The runner uses 25 inputs at three temperatures (0, 0.7 and 1.2), for 75 planned responses. The committed `eval/results/week1/` is historical v1 evidence; the commands below run current v2 into a separate directory. Ad-hoc experiments belong in `/tmp`. The Week 1 snapshot is tagged `week-1`.

```sh
.venv/bin/python -m src.baseline.run --provider gemini --model gemini-3.1-flash-lite --inputs eval/testsets/week1_inputs.jsonl --out-dir /tmp/beldesk-week1-v2
.venv/bin/python scripts/compare_temps.py --results-dir /tmp/beldesk-week1-v2 --provider gemini --model gemini-3.1-flash-lite
.venv/bin/python scripts/cost_estimate.py --results-dir /tmp/beldesk-week1-v2 --prices config/prices.json
.venv/bin/python scripts/compare_paired_tokens.py --results-dir /tmp/beldesk-week1-v2
```

The runner recreates its result files when it starts. Use a new output directory for each run you want to keep and pass that directory to the analysis commands. A recorded row can contain an API error such as HTTP 503. Check the error fields before reporting the number of successful responses.

## Offline checks and alternative providers

Run local tests with `.venv/bin/python -m pytest -q`. To check the runner without a key or network access:

```sh
.venv/bin/python -m src.baseline.run --provider dry --model dry --inputs eval/testsets/sample_inputs.jsonl --out-dir /tmp/w1dry
```

Dry-run token counts are synthetic. For Ollama, use `--provider ollama --model qwen3:8b` with a running local server (`OLLAMA_HOST` overrides its address). For Groq, set `GROQ_API_KEY` and use `--provider openai_compat --model openai/gpt-oss-20b`. The compatible provider supports `--base-url` and `--api-key-env`. The runner defaults to 10 requests per minute.

Use the matching provider and model for temperature comparisons. The paired-token script currently reads Gemini run metadata. Run metadata includes the input and prompt hashes, command, timestamp and Git commit. Cost estimates use the dated prices in `config/prices.json`. Unavailable estimates are reported as `null`. Zero free-tier spend is an assumption, not a billing measurement.

## Week 2: reproduce

All Week 2 numbers come from `eval/results/week2/` ([report](reports/week-2.md)). Run from the repository root:

```sh
# 1. Classifier, answers (v1, v2, v3) and judge for all 42 cases; writes the run files and scoreboard.json
.venv/bin/python -m eval.run_e2e --provider gemini --model gemini-3.1-flash-lite --versions v1 v2 v3 --rpm 9 --out-dir eval/results/week2

# 2. Recompute comparison.md, comparison.json and scoreboard.json from the saved run files only
.venv/bin/python -m eval.compare_versions --run-dir eval/results/week2

# 3. W2.8 injection test (18 trials; not cached, so this calls the provider)
.venv/bin/python -m eval.injection.run_injection --provider gemini --model gemini-3.1-flash-lite --versions v1 v3 --repeats 3 --out eval/results/week2/injection --rpm 10

# 4. Offline tests
.venv/bin/python -m pytest -q

# 5. Answer-key review page (local only, http://127.0.0.1:8765)
.venv/bin/python -m tools.review.server
```

- Every model call of step 1 is cached in the committed `eval/results/week2/cache/`, so a rerun is pure cache hits and reproduces the numbers without API calls (`run_meta.json` records `provider_calls_this_run` and `cache_hits`). The runner still checks that `GEMINI_API_KEY` is set. Step 2 never calls a model.
- `cost_per_task_usd` is the list-price equivalent from `config/prices.json`, not actual spend; the free tier bills 0 USD.
- W2.6 human labels: see [eval/human_labels/HOW_TO_LABEL.md](eval/human_labels/HOW_TO_LABEL.md).

## Week 3: citizen service RAG

The active **citizen-v2** corpus contains **30 citizen-facing service guides** and one staff-only access-control fixture. The guides explain applications, required preparation, service routing and complaint follow-up. They are declared **fictional project data**, not real municipal regulations. Internal assistant instructions belong in prompts/code, outside the public knowledge corpus.

The main test set contains **32 resident questions (16 TR / 16 EN)** and **6 unavailable-information/privacy controls (3 TR / 3 EN)**. Examples include checking a payment receipt, following up an unresolved lamp report, reporting a household power outage and clearing a clogged rain drain. Developer/schema/citation-proof questions were removed from citizen scoring. See [the revision](docs/week3_benchmark_revision.md), [the questions](eval/testsets/week3_retrieval.jsonl) and [the frozen source/label manifest](eval/testsets/week3_citizen_v2_manifest.json).

### Local retrieval

Install both dependency sets and download the retrieval models using [Set up](#set-up-and-run-at-most-10-commands). Retrieval then runs locally without a Gemini key.

```sh
.venv/bin/python -m src.rag.cli search "Kiracıyım, su aboneliği için ne hazırlamalıyım?" --k 3
.venv/bin/python -m eval.retrieval_week3 --out-dir eval/results/week3/retrieval
.venv/bin/python -m eval.retrieval_stats_week3
```

Measured citizen-v2 hybrid results: **hit@5 32/32**, **all-required-facets@5 31/32**, **MRR@10 0.7589**. A hit on one half of a multi-service question does not prove complete evidence coverage. Canonical/alternative evidence groups were fixed before scoring. Dense versus hybrid and reranker on/off use the same frozen questions. These are small, synthetic draft-set measurements, not generated-answer accuracy or a guarantee on unseen citizen questions.

### Source-cited answers and classroom demo

```sh
.venv/bin/python -m scripts.try_rag
.venv/bin/python -m scripts.try_rag --search-only
.venv/bin/python -m scripts.try_rag --replay W3-R003
```

The first command calls Gemini 3.1 Flash-Lite at temperature 0 with bounded attempts. `--search-only` is live local retrieval without generation. `--replay` explicitly labels a saved example; it is not a fresh model response. Each question is independent and only public evidence is searched. The staff-role CLI switch is a test surface, not citizen-controlled authorization.

For a fresh answer/judge experiment, use a separate output directory:

```sh
.venv/bin/python -m eval.answer_week3 --provider gemini --model gemini-3.1-flash-lite --out-dir /tmp/beldesk-citizen-v2 --transport-retries 1 --stage-retries 1 --defer-judge --max-calls 120 --rpm 8 --timeout-s 30 --deadline-s 1200
.venv/bin/python -m scripts.run_week3_calibration --recompute-only
.venv/bin/python -m scripts.build_week3_report
.venv/bin/python scripts/build_week3_presentation.py
```

`eval/results/week3/active_answer_run.json` identifies the actual recorded answer run used by the report. Report generation rejects source/question hashes that do not match citizen-v2. Semantic source support is measured claim by claim, separately from answer completeness and fixed-refusal behavior. Unknown billing stays unknown; saved-token price equivalents are not actual spend.

### Historical evidence and reviews

Old v1 results are preserved in `eval/results/week3/archive/v1-meta-benchmark/`; old questions are in `eval/testsets/archive/`. **Do not present the old 31/32 or old model responses as citizen-v2 results.** The two benchmarks are not a like-for-like improvement experiment. Retired internal questions are unscored examples in `eval/testsets/week3_internal_policy_cases.jsonl`; they are outside citizen retrieval metrics.

The team's **20 adjudicated human labels** and **two interview records** are preserved. Historical judge calibration (κ≈0.771) uses embedded **v1 source snapshots** and is not direct human grading of the new citizen-v2 answers. Earlier supplementary notes are retained under `calibration/history/`. Rewritten public guides reset to draft; an approval of older text is not approval of its replacement.

See [the technical guide](docs/retrieval_week3.md), [weekly report](reports/week-3.md), [speaking script](docs/week3_speaking_script.md) and [team interview notes](docs/product_interviews_week3.md). Download [the self-contained deck](docs/week3/index.html) and open the HTML locally. The Week 3 branch is [week3](https://github.com/efmaster04/AI390/tree/week3).

## Week 4: reproduce

Install both dependency sets using [Set up](#set-up-and-run-at-most-10-commands). Run the offline tests from the repository root:

```sh
.venv/bin/python -m pytest -q
```

Download the retrieval models and export `GEMINI_API_KEY` as shown in [Set up](#set-up-and-run-at-most-10-commands). Build the SQLite index with embeddings if you skipped step 7. Choose an empty output directory for the live run.

```sh
.venv/bin/python -m scripts.build_index --embed-batch 32
HF_HUB_OFFLINE=1 .venv/bin/python -m eval.agent_tasks --provider gemini --model gemini-3.1-flash-lite --retrieval db --db data/index/beldesk.sqlite --sleep 2 --max-retries 3 --out-dir eval/results/week4/run_local
.venv/bin/python -m scripts.week4_cost_model --run eval/results/week4/run_local
```

The live run uses the cached retrieval models. Check `mode_used`,
`model_fallback_reason`, `chunk_count` and `corpus_sha256` in the run summary
before comparing results. Model output and latency can vary between runs.
The output directory contains the summary, per-task checks, step traces and
the cost comparison. Add `--task-id W4-T05` and choose another output directory
to demonstrate the sandbox draft and confirmation flow.

See the [Week 4 report](reports/week-4.md), [task set](docs/test_set_week4.md)
and [design note](docs/design_note_week4.md).

## Week 5: MCP and security

Install both dependency sets using [Set up](#set-up-and-run-at-most-10-commands). Check the MCP SDK and protocol revision, then run the tests:

```sh
.venv/bin/python -m src.mcp_server --version
.venv/bin/python -m pytest -q
```

See the [short presentation](docs/week5/index.html), [weekly report](reports/week-5.md), and [MCP host runbook](docs/week5_mcp_demo.md).

## Week 6: reproduce

Follow [Set up](#set-up-and-run-at-most-10-commands). The sandbox reset proof, regression check and hidden-test smoke run work offline.

```sh
.venv/bin/python -m sandbox.reset_check
.venv/bin/python -m scripts.week6_regression --out eval/results/week6/regression.json
.venv/bin/python -m scripts.run_hidden_tests --tasks eval/results/week6/hidden_smoke/tasks.jsonl --out /tmp/hidden_demo_results.jsonl --provider dry --repeats 1
```

The live suite has 26 tasks with 5 repeats each. Build the SQLite index and export
`GEMINI_API_KEY` as shown in [Set up](#set-up-and-run-at-most-10-commands). The baseline is prompt v4 at commit `4feb839`;
run it from a separate checkout of that commit. Use `fbeaa35` for the three W6.4 fixes and `dfe39b7` for the
follow-up with `grounding_check_skip_clarifying` enabled. Use `125fee9` for the final patch. Each run writes `run_1 … run_5` and `suite_summary.json`.
A rerun keeps complete runs and repeats incomplete ones.

```sh
HF_HUB_OFFLINE=1 .venv/bin/python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week6/baseline_v4
HF_HUB_OFFLINE=1 .venv/bin/python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week6/after_v5
HF_HUB_OFFLINE=1 .venv/bin/python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week6/after_v6
HF_HUB_OFFLINE=1 .venv/bin/python -m eval.agent_suite --tasks eval/testsets/week6_tasks.jsonl --repeats 5 --provider gemini --model gemini-3.1-flash-lite --retrieval db --out-dir eval/results/week6/final_patch
```

The [final patch](eval/results/week6/final_patch/suite_summary.json) scored 120/130 on `task_success`
(0.9231, 95% CI 0.8077–1.0000) and 24/26 on `pass_5` (0.9231, 95% CI 0.7586–0.9786).
Median latency was 6.752 s. Mean list-price cost was USD 0.0022635 across all 130 task-runs.

Live hidden-test example with the bundled smoke input (3 runs per task by default). Use your own JSONL file for `--tasks` and a fresh `--out` path:

```sh
.venv/bin/python -m scripts.run_hidden_tests --tasks eval/results/week6/hidden_smoke/tasks.jsonl --out results.jsonl --provider gemini
```

Fill the scoreboard and the before/after tables in the report and the
transcript review from the result files. Missing or incomplete runs stay `null`,
with the reason under the table. If the final patch is unavailable or incomplete, the scoreboard uses the follow-up when present, otherwise the after-fix suite.

```sh
.venv/bin/python -m scripts.week6_scoreboard --write
```

See the [weekly report](reports/week-6.md), [contract](docs/week6_contract.md),
[task set](docs/test_set_week6.md), [transcript review](docs/week6_transcript_review.md),
[hidden-test instructions](docs/week6_run_command.md), and [Week 6 slides](docs/week6/index.html).

## Weekly submission

The full Week 1 report should use the commit tagged `week-1` and the exact scripts, data, and commands from that commit (R8). No real personal data is allowed (R10); writes are sandbox only (R11), and API keys must never enter the repository (R13). Weekly reports go in `reports/week-N.md` and are due at least 24 hours before class with a `week-N` tag (R4).
