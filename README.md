# NCD Cited Q&A

A retrieval-augmented generation (RAG) service that answers questions about
non-communicable diseases from a small set of WHO documents on diabetic
retinopathy. Every answer carries citations that point to the PDF and page it
came from, and answers that fail the citation checks are withheld instead of
shown.

> **This is a reference-lookup tool, not a clinician.** It summarises what the
> loaded documents say. It does not diagnose, and it must not be used to decide
> the care of an individual patient. Check important details against the source
> PDF.

## What it does

- Reads PDFs, splits them into 500-800 token chunks (100 token overlap), and
  remembers which pages each chunk came from.
- Finds the most relevant chunks for a question using meaning-based search and
  keyword search together, then re-ranks them.
- Asks a language model to answer **only** from those chunks, citing sources as
  `[1]`, `[2]`, and so on.
- Checks the answer: citations must exist and point to real sources, and every
  number in the answer must appear in a cited source. If the check fails, it
  retries once, and if it fails again, it withholds the answer and returns the
  source passages instead.
- Serves all of this through a small HTTP API with a built-in test page.

## How it works

```
Loading:   PDFs -> clean (strip running headers) -> chunk -> embed -> Qdrant
                                                          \-> data/chunks.jsonl (keyword index)

Question:  embed question -> dense search (Qdrant)      \
                             keyword search (BM25)       /-> fuse (RRF) -> rerank -> top 5
           top 5 chunks -> language model -> citation check -> retry once -> answer or withheld
```

| Stage | Choice |
|---|---|
| PDF reading | `pypdf`, with repeated page headers and footers removed |
| Chunking | `tiktoken` (`cl100k_base`), 500-800 tokens, 100 overlap, page numbers kept |
| Embeddings | `BAAI/bge-small-en-v1.5` through `sentence-transformers`, run locally |
| Vector store | Qdrant (a Docker service; local folder mode is also supported) |
| Keyword search | `rank-bm25` over `data/chunks.jsonl` |
| Fusion | Reciprocal Rank Fusion of 20 dense and 20 keyword candidates |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2`, scoring 300-word windows of each chunk |
| Answer model | Groq's API (`openai/gpt-oss-120b` by default), called with `httpx` |
| API | FastAPI with an API-key option, a rate limit and JSON request logs |
| Packaging | Docker Compose: `qdrant` and `api` services |

There is no orchestration framework. Each step is a plain Python function, so
each one can be read and tested on its own.

## Requirements

- **Docker Desktop**, with at least 4 GB of memory given to Docker
  (Settings, then Resources). The embedding model and reranker run inside the
  container.
- **A Groq API key.** The free tier at https://console.groq.com is enough for
  development.
- **The PDFs** you want to search, placed in `data/pdfs/`.
- *Optional, for running tests and scripts on your computer:* Python 3.11, for
  example in a conda environment named `rag`.

## Quick start

```bash
git clone <your-repo-url>
cd rag-system
```

**1. Create `.env`** in the project root (see [Configuration](#configuration)).
At minimum:

```
GROQ_API_KEY=your-key-here
GENERATION_MODEL=openai/gpt-oss-120b
```

**2. Add your PDFs** to `data/pdfs/`. Use descriptive file names, because the
file name appears in every citation.

**3. Make the helper script runnable (once):**

```bash
chmod +x dev.sh
```

**4. Start everything.** The first run builds the image, which takes about
5-10 minutes (PyTorch and the models are downloaded and baked in):

```bash
./dev.sh start
```

**5. Load your documents into the database:**

```bash
./dev.sh load
```

**6. Ask a question**, either in the browser at http://127.0.0.1:8000/docs
or from the terminal:

```bash
./dev.sh ask "How often should a person with moderate NPDR be re-screened?"
```

**7. Stop when you're done:**

```bash
./dev.sh stop
```

## Daily commands

Everything goes through `dev.sh`. Run `./dev.sh help` for the full list.

| Command | What it does |
|---|---|
| `./dev.sh start` | Start Qdrant and the API, and wait until the API is ready |
| `./dev.sh stop` | Stop the containers (the database is kept) |
| `./dev.sh restart` | Restart both containers |
| `./dev.sh status` | Show container state and API health |
| `./dev.sh logs` | Follow the API logs (`./dev.sh logs qdrant` for the database) |
| `./dev.sh ask "..."` | Send a question to the running API |
| `./dev.sh rebuild` | Rebuild the image after code, prompt or requirements changes |
| `./dev.sh sync` | Add, update or remove PDFs incrementally (`--dry-run` to preview) |
| `./dev.sh load` | Rebuild the whole database from `data/pdfs/` |
| `./dev.sh eval` | Run the evaluation inside Docker |
| `./dev.sh test` | Run the unit tests on your computer (activate the `rag` environment first) |
| `./dev.sh down` | Stop and remove the containers (the database is kept) |
| `./dev.sh reset` | **Delete the database** and start over (asks for confirmation) |

If you'd like to type `rag start` instead of `./dev.sh start`, add a small
shell function that finds `dev.sh` in the project folder.

Your code, prompts and requirements are copied into the Docker image when it is
built, so **after changing any of them, run `./dev.sh rebuild`**. Data, logs and
evaluation files are shared folders and need no rebuild.

## Using the API

The service listens on `http://127.0.0.1:8000` (only reachable from your own
computer).

| Endpoint | Purpose |
|---|---|
| `GET /health` | Status, active prompt version and number of chunks indexed |
| `POST /query` | Ask a question |
| `GET /docs` | Interactive test page, generated from the code |

```bash
curl -s -X POST http://127.0.0.1:8000/query \
  -H "Content-Type: application/json" \
  -d '{"question": "What is the prevalence of diabetic retinopathy in South-East Asia?"}'
```

If you set `API_KEY` in `.env`, add `-H "X-API-Key: your-key"`.

Main fields in the response:

| Field | Meaning |
|---|---|
| `answer` | The answer, with `[N]` citations |
| `status` | `verified`, `verified_after_retry`, or `failed` (answer withheld) |
| `attempts` | 1 or 2 |
| `citation_check` | Whether the checks passed, any problems, and uncited paragraphs |
| `sources` | Every retrieved chunk: file, pages, score, whether it was `cited`, and a snippet |
| `prompt_version` | Which prompt version produced the answer |
| `latency_ms` | Total time taken |

Error responses: `401` wrong or missing API key, `422` invalid question
(3-500 characters), `429` rate limit reached, `503` the answer model is
unavailable or rate limited.

## Configuration

Settings are read from `.env`. Anything you leave out uses the default shown.
After changing `.env`, run `docker compose up -d --force-recreate api`.

| Setting | Default | Meaning |
|---|---|---|
| `GROQ_API_KEY` | none | Required. Key for the answer model |
| `GENERATION_MODEL` | none | Model name as listed in the Groq console |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model (also baked into the image) |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Reranker (also baked into the image) |
| `RERANK_CANDIDATES` | `20` | How many candidates the reranker sees |
| `QDRANT_COLLECTION` | `ncd_chunks` | Collection name |
| `QDRANT_URL` | set by Docker Compose | Qdrant server address |
| `QDRANT_PATH` | `./qdrant_data` | Local-mode folder, used only without Docker |
| `CHUNK_SIZE` / `MIN_CHUNK_SIZE` / `CHUNK_OVERLAP` | `800` / `500` / `100` | Chunking, in tokens |
| `TOP_K` | `5` | Chunks sent to the answer model |
| `PROMPT_VERSION` | empty | Empty means use `active_version` from `config/prompts.yaml` |
| `API_KEY` | empty | Empty switches authentication off (local use only) |
| `RATE_LIMIT_PER_MINUTE` | `10` | Per client; `0` turns the limit off |
| `LOG_DIR` | `logs` | Where request logs are written |
| `LOG_QUESTIONS` | `true` | `false` logs only each question's length |

If you change `EMBEDDING_MODEL` or `RERANK_MODEL`, update the model download
line in the `Dockerfile` too, or the container will download the new model on
every start.

## Adding or updating documents

1. Copy the PDF into `data/pdfs/`.
2. If it has pages to skip (cover, copyright, contents), add its name and the
   number of opening pages to `SKIP_FIRST_PAGES` in `app/pipeline.py`, then run
   `./dev.sh rebuild`.
3. Preview the plan, then apply it:

   ```bash
   ./dev.sh sync --dry-run
   ./dev.sh sync
   ```

   `sync` compares each PDF's fingerprint with `data/manifest.json` and only
   processes new, changed or removed files. It restarts the API afterwards so
   the keyword index reloads.
4. Run `./dev.sh eval` and compare with your previous results, because new
   documents can push the right page out of the top 5.

If you change chunking settings, unchanged PDFs are not re-processed by
`sync`. Delete `data/manifest.json` and run `./dev.sh sync`, or run
`./dev.sh load` for a full rebuild.

Page numbers in citations are the **PDF viewer's** page numbers, not the
numbers printed on the page.

## Prompts

All prompts live in `config/prompts.yaml`, grouped by version (`v1`, `v2`...).
Three prompts make up a version: `answer_system`, `answer_user` and
`retry_feedback`.

- **Never edit a version that has been used for real answers or evaluations.**
- To change a prompt, copy the latest version to a new name, edit the copy,
  and select it with `PROMPT_VERSION=v2` in `.env` or by changing
  `active_version` in the file.
- Every API response, log line and evaluation result records the prompt version
  that produced it, so versions can be compared on the same questions.

## Citation checks

`app/citations.py` and `app/answering.py` enforce these rules on every answer:

- Citation styles such as `【1†L1-L5】` and `[1, 2]` are normalised to `[1][2]`.
- An answer needs at least one citation, unless it honestly says it could not
  find the answer in the documents.
- Every cited number must refer to a source that exists.
- Every number in the answer must appear in at least one cited source (or in
  the question).
- Paragraphs without a citation are reported as warnings.

A failed check triggers one retry that tells the model what was wrong. A second
failure withholds the answer and returns the retrieved passages instead.

These checks confirm that citations exist and that numbers are grounded. They
do **not** prove that every sentence is a faithful paraphrase of its source.

## Evaluation

`eval/questions.json` holds a hand-written test set: questions with the PDF
pages that contain each answer, key facts the answer should include, and
questions the documents cannot answer (which must be refused).

```bash
./dev.sh eval                              # retrieval metrics for dense, hybrid and rerank
./dev.sh eval --answers-only --pause 10    # full answers: citation pass rate, key facts, refusals
```

It reports hit@1, hit@5 and MRR, lists the questions whose answer page was not
in the top 5, and saves a JSON result named with the prompt version to
`eval/results/` (not committed to Git). Baseline from the first run, before the
header cleanup was applied:

| Mode | hit@1 | hit@5 | MRR |
|---|---|---|---|
| dense | 31% | 69% | 0.46 |
| hybrid | 50% | 75% | 0.60 |
| rerank | 56% | 75% | 0.64 |

Re-run it after any change to chunking, retrieval, prompts or documents. Gold
pages for new documents are added to the question file by hand; when a "miss"
retrieves a page that really does answer the question, add that page to the
question's `expected` list.

## Logs

Each request writes one JSON line to `logs/app.jsonl`: the question, retrieved
and cited pages, status, retries, and the time spent on retrieval and
answering.

```bash
python -m scripts.log_summary
```

prints status rates, latency percentiles, the most-cited pages and the slowest
requests.

## Tests

```bash
conda activate rag
./dev.sh test
```

The tests run in seconds and need no model or network. They cover chunking-adjacent
helpers, citation checks, prompt loading, the API (with the pipeline replaced by
fakes), the rate limiter, logging, the vector store client choice and the sync
planner.

## Project layout

```
dev.sh                  one command for daily work (start, stop, load, eval...)
Dockerfile              the API image, with the models baked in
docker-compose.yml      the qdrant and api services
requirements.txt
config/prompts.yaml     versioned prompts
eval/questions.json     the evaluation test set
app/
  api.py                FastAPI service
  answering.py          generate, check, retry once, or withhold
  citations.py          citation normalising and checks
  generator.py          calls the answer model
  retriever.py          picks dense, hybrid or reranked retrieval
  hybrid.py             dense search + keyword search + fusion
  sparse.py             BM25 keyword index
  reranker.py           cross-encoder reranker
  vectorstore.py        Qdrant client and helpers
  embedder.py           embedding model
  loader.py             PDF reading and header cleanup
  chunker.py            token-based chunking
  pipeline.py           shared PDF processing and change detection
  prompts.py            prompt loading
  ratelimit.py          per-client rate limit
  logging_setup.py      JSON request logs
  config.py             settings from .env
  schemas.py            data types
scripts/                command-line tools (chunk_pdfs, ingest, sync, evaluate,
                        log_summary, client, ask, search_test, compare_retrieval)
tests/                  unit tests
data/pdfs/              your PDFs (not in Git)
```

## Troubleshooting

| Problem | What to do |
|---|---|
| `Docker isn't running` | Open Docker Desktop and wait until it says it is running |
| Port 8000 already in use | `lsof -i :8000`, stop that program (often an old local `uvicorn`), and start again |
| Changes to code, prompts or requirements have no effect | `./dev.sh rebuild` |
| Changes to `.env` have no effect | `docker compose up -d --force-recreate api` |
| `chunks_indexed` is 0 | The database is empty. Run `./dev.sh load` |
| Answers come from old data after adding PDFs | Restart the API (`docker compose restart api`) so the keyword index reloads |
| `429` from `/query` | Your client hit `RATE_LIMIT_PER_MINUTE`. Wait, or raise it |
| `503` with "Groq rate limit reached" | The free tier's limits were reached. The code already waits and retries; try again in a minute |
| `Groq error 404` or "model not found" | `GENERATION_MODEL` doesn't match a model listed in the Groq console |
| A PDF produces no chunks | It's probably a scan. It needs OCR before it can be used |
| `./dev.sh test` fails with "pytest isn't available" | `conda activate rag` first |

## Security and privacy

- **Never commit `.env`** and never paste your keys into chat or screenshots.
  If a key is exposed, create a new one in the provider's console and delete
  the old one. `.gitignore` only protects files Git is not already tracking
  (`git ls-files | grep .env` should print nothing).
- The API and the Qdrant dashboard are bound to `127.0.0.1`, so only your own
  computer can reach them. Before exposing the service to a network, set an
  `API_KEY`, put it behind HTTPS, and review the rate limit. The limiter keeps
  its counts in memory, which is fine for one server process only.
- **Questions and the retrieved passages are sent to Groq** to produce each
  answer. Do not put private or patient-identifiable information into this
  system. The corpus is meant to contain general medical knowledge only.
- Set `LOG_QUESTIONS=false` if other people will use it, so logs record only
  the length of each question.

## Limitations

- Answers are only as good as the documents and the retrieval. Check
  anything that matters against the source page.
- PDF extraction flattens tables and wide layouts, which can scramble them.
- The reranker was trained on general web search, not medical text.
- The test set is small, so differences of one question are noise.
- Qdrant in local-folder mode allows only one process at a time. The Docker
  setup avoids this.
- The free answer-model tier has rate limits.

## Sources and licence

The documents are WHO publications on diabetic retinopathy screening in the
South-East Asia Region. Check the licence printed in each document before
sharing it or anything derived from it. For example, `RAG1.pdf` states that it
is available under CC BY-NC-SA 3.0 IGO. The PDFs are not stored in this
repository.

Add a licence for the code before sharing it.