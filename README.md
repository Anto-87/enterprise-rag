# Enterprise RAG

Question answering over a company's internal knowledge (chat, email, tickets, wikis, code) with cited answers and document-level access control.

> **Status: early development.** The data preparation, the UI and the Go API exist. Retrieval and generation are not built yet, so the UI still runs on sample data by default. Nothing here has been measured.

## Architecture

The target design. The dataset stands in for the live sources, and users and groups are simulated.

![Architecture](docs/architecture.svg)

## Stack

| Part | Technology | Folder | Status |
|---|---|---|---|
| UI | React, Vite, TypeScript, Tailwind CSS | `web/` | Search, ingestion and evaluation screens, on sample data |
| Backend API | Go (standard library only) | `api/` | Endpoints, test users, rate limiting and request logging; search and ingestion forward to the AI service, which does not serve HTTP yet |
| AI service | Python, uv | `ai/` | Dataset subset builder only |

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
```

### API

```
cd api
go test ./...
go run ./cmd/server
```

Listens on `127.0.0.1:8080`. Settings are environment variables: `API_ADDR`, `AI_SERVICE_URL`, `AI_SERVICE_TOKEN`, `DATA_DIR`, `SEARCH_PER_MINUTE`. Until the AI service runs, search and ingestion return 503; users, source counts and health work.

### UI

```
cd web
npm install
npm run dev
```

Open http://localhost:5173. The UI uses built-in sample data until `VITE_USE_MOCK=false` is set (see `web/.env.example`).

## Roadmap

1. ~~Go API with the endpoints defined in `web/src/api/types.ts`~~ (done; storage is in memory until Postgres is added)
2. Ingestion (chunk, redact, embed, index), triggered from the UI
3. Keyword, semantic and hybrid retrieval with reranking, scored on the question set
4. Generation with citations
5. Access groups and the access filter
6. Guardrails and tracing
7. Live SQL over operational databases through a query router
