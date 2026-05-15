# Research Buddy

AI-powered research assistant with web search, page reading, and MCP knowledge base integration. Built with [Chainlit](https://chainlit.io/), OpenAI, and [Dapr](https://dapr.io/).

## Architecture

```
User → Chainlit UI → OpenAI (GPT-4o) → Tool Executor → DuckDuckGo / Trafilatura / MCP
                        ↕
                  Dapr State Store (Redis) — persistent conversation history
                        ↕
                  Dapr Pub/Sub — tutor notifications
```

## Features

- **Web Search** — Searches the web via DuckDuckGo, returns ranked results
- **Page Reading** — Fetches and extracts readable text from any URL using Trafilatura
- **MCP Knowledge Tools** — Connects to a FastMCP server to expose knowledge-base query tools to the LLM
- **Persistent History** — Conversation state stored in Redis via Dapr state management
- **Tutor Notifications** — Issues or requests for human assistance published as Dapr Pub/Sub events
- **Chainlit UI** — Interactive chat interface with command buttons

## Prerequisites

- Python 3.10+
- [Dapr CLI & sidecar](https://docs.dapr.io/getting-started/install-dapr-cli/)
- Redis (for Dapr state store and pub/sub)
- OpenAI API key
- (Optional) FastMCP server URL for knowledge-base tools

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

Set `OPENAI_API_KEY` and optionally `MCP_SERVER_URL` as environment variables.

### 3. Run with Docker Compose

```bash
# Start all services: app + Dapr sidecar + Redis
OPENAI_API_KEY=sk-your-key docker compose up --build
```

Navigate to `http://localhost:8000` in your browser.

### 4. Run locally with Dapr

```bash
# Start Redis
docker run -d --name redis -p 6379:6379 redis:7-alpine

# Run with Dapr sidecar
dapr run --app-id research-buddy --app-port 8000 \
  --dapr-http-port 3500 --components-path ./components -- \
  chainlit run app.py --host 0.0.0.0 --port 8000
```

## Docker

```bash
docker build -t research-buddy .
docker run --net=host --rm -p 8000:8000 -e OPENAI_API_KEY=sk-your-key research-buddy
```

## Dapr Components

The `components/` directory contains Dapr component manifests:

| File | Purpose |
|---|---|
| `redis-statestore.yaml` | Redis-based state store (`research_store`) for conversation history |
| `pubsub.yaml` | Redis-based Pub/Sub (`study_events`) for tutor notifications |

These are mounted into the Dapr sidecar container in the Docker Compose setup.

## Tools Available

### Built-in

| Tool | Description |
|---|---|
| `search_web` | DuckDuckGo web search (up to 5 results) |
| `visit_page` | Extracts readable text from a URL |
| `notify_tutor` | Publishes a notification via Dapr Pub/Sub |

### MCP (optional)

Any tools exposed by the configured FastMCP server are dynamically loaded at startup and prefixed with `mcp_`.

## Project Structure

```
research-buddy/
├── app.py                  # Main Chainlit application + agent logic
├── database.py             # Dapr state store for conversation history
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container build
├── docker-compose.yaml     # Multi-service orchestration (app + Dapr + Redis)
├── .dockerignore
├── .gitignore
├── components/
│   ├── redis-statestore.yaml
│   └── pubsub.yaml
└── README.md
```

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `OPENAI_API_KEY` | Yes | — | OpenAI API key |
| `MCP_SERVER_URL` | No | `http://localhost:8080/sse` | FastMCP server SSE URL |
| `AGENT_PORT` | No | `8000` | Chainlit server port |
