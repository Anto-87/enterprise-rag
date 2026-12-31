# Enterprise RAG

Question answering over a company's internal knowledge (chat, email, tickets, wikis, code) with cited answers and document-level access control.

> **Status: early development.** Ingestion, retrieval and answer generation work end to end. A question typed in the UI returns an answer written by the language model you choose (Claude, OpenAI or Groq), with each claim cited to a source passage. Retrieval configurations are scored on the dataset's questions; answer quality is not measured yet. Access groups are not applied: every user sees the same results.

## Architecture

The target design. The dataset stands in for the live sources, and users and groups are simulated.

![Architecture](docs/architecture.svg)

## Stack

| Part | Technology | Folder | Status |
|---|---|---|---|
| UI | React, Vite, TypeScript, Tailwind CSS | `web/` | Search, browse, ingestion, evaluation and model screens, all able to run against the real backend |
| Backend API | Go (standard library only) | `api/` | Endpoints, test users, rate limiting and request logging; forwards search and ingestion to the AI service |
| AI service | Python, FastAPI, fastembed, Qdrant | `ai/` | Subset builder, ingestion (chunking, rule-based PII redaction, local embeddings with a cache), keyword, semantic and hybrid retrieval with optional reranking, the evaluation runner, and cited answers from Claude, OpenAI or Groq behind one interface |

The browser talks only to the Go API. The Python service is internal: it handles ingestion, retrieval, generation and evaluation, and accepts requests only from the Go API.

## Dataset

[EnterpriseRAG-Bench](https://huggingface.co/datasets/SJChen02/EnterpriseRAG-Bench): a synthetic company with about 512,000 documents across Slack, Gmail, Linear, Google Drive, HubSpot, Fireflies, GitHub, Jira and Confluence, and 500 questions with reference answers.

This project works on a fixed subset: 4,999 documents (every document a question needs, plus distractors from all nine sources) and all 500 questions, split 350 for development and 150 held out.

## Getting started

### Data

Download both files from the dataset page and place them as:

```
data/documents/test.parquet
data/questions/test.parquet
```

Then build the subset (writes to `data/subset/`):

```
cd ai
uv sync
uv run build-subset
uv run pytest
uv run serve
uv run evaluate
```

`uv run serve` starts the internal service on `127.0.0.1:8000`. The first ingestion downloads the embedding model (`BAAI/bge-small-en-v1.5`, about 70 MB) into `data/models/`. Set the same `AI_SERVICE_TOKEN` for this service and the Go API so the service rejects other callers.

Without a Qdrant server (`ES_QDRANT_URL`), the vector index runs in memory and is refilled at startup from `data/index/chunks/`, where chunks and vectors are saved per source.

### API

```
cd api
go test ./...
go run ./cmd/server
```

Listens on `127.0.0.1:8080`. Settings are environment variables: `API_ADDR`, `AI_SERVICE_URL`, `AI_SERVICE_TOKEN`, `DATA_DIR`, `SEARCH_PER_MINUTE`. If the AI service is not running, search and ingestion return 503.

### UI

```
cd web
npm install
npm run dev
```

Open http://localhost:5173. `VITE_USE_MOCK` in `web/.env.local` chooses the data source: `true` (default) is all sample data, `search` makes ingestion real while search answers stay sample data, and `false` uses the backend for everything (see `web/.env.example`).

### Answers

Open the **Model** screen, pick a provider (Claude, OpenAI or Groq), paste your API key, load the models the key can use and save. Searches then return a written answer with citations.

- The key goes from the browser to the Go API to the AI service, all on your machine, and is held in memory only. It is never written to disk, logged or returned, and is gone when the AI service restarts.
- To keep a key across restarts, put it in `ai/.env` instead (see `ai/.env.example`). `.env` files are ignored by Git.
- With no model set up, search still works and returns the sources alone.

The model is told to use only the retrieved passages, to cite each claim as `[n]`, and to say so when the passages do not contain the answer. Its reply is then checked: a citation to a source that was not retrieved is removed, and an answer with no valid citation is shown with a warning.

### All services at once (Windows)

Once the steps above have each been done once, `start.bat` in the project folder starts the AI service, the API and the UI in three windows and opens the UI. A service that is already running is left as it is. Close a window to stop that service.

## Results so far

Retrieval on the 141 scored held-out questions, 4,999 documents:

| Configuration | Recall@5 | MRR | P50 latency |
|---|---|---|---|
| Keyword (BM25), the baseline | 86.4% | 0.843 | 0.5 ms |
| Semantic | 70.8% | 0.681 | 70 ms |
| Hybrid, semantic weight 0.4 (chosen) | 86.5% | 0.859 | 70 ms |
| Hybrid + reranker on the top 20 | 85.4% | 0.876 | 736 ms |

The hybrid's lead over keyword search is inside the noise for this many questions. The full table, what each comparison showed and what has not been tested yet are in [docs/decisions.md](docs/decisions.md). `uv run evaluate` in `ai/` reproduces it.

## Roadmap

1. ~~Go API with the endpoints defined in `web/src/api/types.ts`~~ (done; storage is in memory until Postgres is added)
2. ~~Ingestion (chunk, redact, embed, index), triggered from the UI~~ (done with one simple chunking strategy and rule-based redaction)
3. ~~Keyword, semantic and hybrid retrieval with reranking, scored on the question set~~ (done; chunking, embedding model and harder distractors are still to be compared)
4. ~~Generation with citations~~ (done for Claude, OpenAI and Groq, chosen in the UI; the factuality judge, its calibration and a model comparison are still to do)
5. Access groups and the access filter
6. Guardrails and tracing
7. Live SQL over operational databases through a query router
