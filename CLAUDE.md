# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A local RAG (retrieval-augmented generation) system that answers questions from a folder of PDFs (medical / NCD guideline documents) with numbered source citations. The library code is in `app/`; the entry points are the CLI scripts in `scripts/`. There is no web server, test suite, or linter configured.

## Commands

Run every script **as a module from the repo root**. Imports are `from app...`, and paths such as `data/chunks.jsonl`, `./qdrant_data` and `.env` are relative to the current directory.

```bash
python -m scripts.chunk_pdfs          # data/pdfs/*.pdf -> data/chunks.jsonl
python -m scripts.ingest              # embed chunks.jsonl -> Qdrant (drops and recreates the collection)
python -m scripts.ask "question"      # retrieve + generate a cited answer
python -m scripts.compare_retrieval "query"   # dense vs BM25 vs hybrid, side by side
python -m scripts.search_test "query"         # raw dense search only
```

After changing chunking, rerun both `chunk_pdfs` and `ingest`. BM25 reads `chunks.jsonl` directly, while dense search reads Qdrant, so the two indexes drift apart if only one is rebuilt.

`requirements.txt` currently lists only `pypdf`. The code also needs `tiktoken`, `sentence-transformers`, `qdrant-client`, `rank-bm25`, `pydantic`, `pydantic-settings` and `httpx`.

## Architecture

The pipeline has two stages. They communicate through files on disk, not through a running service.

1. **Offline indexing**
   - `loader.py` extracts per-page text with pypdf. It removes running headers and footers: any line of 10+ characters that appears on 30% or more of pages is dropped.
   - `chunker.py` splits pages into paragraph units, then packs them into chunks of at most `chunk_size - chunk_overlap` new tokens (tiktoken `cl100k_base`). Each chunk then gets the previous chunk's last `chunk_overlap` tokens prepended. `page_start`/`page_end` cover only the chunk's own text, not the overlap.
   - `chunk_id` is `sha256(source:index)[:16]`. `vectorstore.py` turns it into a stable UUID5 for the Qdrant point id.
   - `scripts/chunk_pdfs.py` applies extra filters that are not in the chunker: it drops chunks under 100 tokens and chunks containing 3 or more `doi.org` references (bibliographies).
   - `scripts/ingest.py` embeds the chunks with `BAAI/bge-small-en-v1.5` (normalized, cosine) and stores the full `Chunk` as the Qdrant payload.

2. **Query time** (`retriever.retrieve`, default `mode="hybrid"`)
   - Dense search: `embedder.embed_query` adds the bge query instruction prefix (documents are embedded without it), then Qdrant searches.
   - Sparse search: `sparse.py` builds an in-memory BM25 index from `data/chunks.jsonl`, cached with `lru_cache`.
   - `hybrid.py` fuses the two with Reciprocal Rank Fusion (`k=60`) over 20 candidates from each, returns the top `top_k`, and annotates each result with `dense_rank` and `sparse_rank`.
   - `generator.py` numbers the chunks `[1]..[n]` and calls an OpenAI-compatible chat completions endpoint (**Groq**, `GROQ_BASE_URL`) with a strict system prompt: cite as `[n]`, answer only from the sources, and give no medical advice.
   - `scripts/ask.py` parses the `[n]` citations (it also accepts `【n`) and warns when the answer cites nothing or cites a source number that does not exist.

Retrieval results are plain `dict`s in every path: the Chunk fields plus `score` and, for hybrid, the rank fields. Only the indexing stage uses the `Chunk` model.

## Configuration

`app/config.py` uses pydantic-settings and reads `.env` from the current directory. `get_settings()` is `lru_cache`d, as are the embedding model, the Qdrant client and the BM25 index, so each is created once per process.

- Generation needs `GROQ_API_KEY`. The `generation_model` default (`claude-sonnet-4-6`) is not a Groq model, so `GENERATION_MODEL` must be set in `.env` to a model Groq serves. `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` exist in settings but nothing uses them.
- Qdrant runs in **embedded local mode** (`QdrantClient(path=...)`), which allows only one process at a time to open `qdrant_data/`. Running `ingest` while another script holds the store open will fail with a lock error.
- `data/`, `qdrant_data/` and `.env` are gitignored. Source PDFs go in `data/pdfs/`.

- Run the API: `python -m uvicorn app.api:app --port 8000` (docs at /docs)
- Local Qdrant allows one process at a time: stop the API before running scripts, and never use --workers
