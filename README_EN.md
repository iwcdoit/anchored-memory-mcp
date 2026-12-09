# Anchored Memory MCP — Code-Anchored Engineering Memory for AI Coding

**[简体中文](README.md)** | **English**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![CLI Bilingual](https://img.shields.io/badge/CLI-EN_%2F_ZH-059669)
![MCP Streamable HTTP](https://img.shields.io/badge/MCP-Streamable_HTTP-2563EB)
![SQLite FTS5 + sqlite-vec](https://img.shields.io/badge/SQLite-FTS5_%2B_sqlite--vec-003B57?logo=sqlite&logoColor=white)
![MkDocs Material](https://img.shields.io/badge/MkDocs-Material-526CFE?logo=materialformkdocs&logoColor=white)

A lightweight engineering memory service and out-of-the-box CLI built for **Claude Code, Codex, and Cursor** across individual and team workflows. In daily AI-assisted development, hard-won debugging lessons and design trade-offs get trapped inside ephemeral chat sessions—start a new session and the agent forgets, switch coding tools and context is siloed, write static wiki pages and they quietly rot after the next refactor. This project versions **shared repository rules** in Git and stores **cross-session troubleshooting and design notes** in a unified MCP memory service. Every note binds directly to real source paths, core symbols, and verification commands so agents can jump straight to target files, check whether underlying code has drifted, and keep knowledge fresh—while teams browse the exact same notes in a live web portal.

![Anchored Memory Overview](docs/assets/anchored-memory-comic-en.svg)

---

## Out-of-the-Box Bilingual CLI (`anchored-memory` / `cmem`)

The built-in CLI (`anchored-memory`, shorthand `cmem`) runs with zero third-party dependencies for client-side scaffolding, offline note search, and CI code-anchor drift audits. It supports both **English (`--lang en`)** and **Chinese (`--lang zh`)**, automatically adapting to your system locale or `CMEM_LANG`.

### 1. Install or Run Directly

```bash
# Option A: Install globally as an isolated CLI tool via uv
uv tool install --python 3.12 .
anchored-memory --help

# Option B: Run directly from a clone with any Python 3.10+ (zero package install needed for client commands)
./bin/anchored-memory --lang en --help
```

### 2. Common CLI Commands

```bash
# One-command onboarding: safely generate/merge AGENTS.md, CLAUDE.md, .ai/ rules, Skills & MCP configs
anchored-memory init /path/to/your-service-repo --lang en

# Check health of MCP (:8000), local Embedding (:8001), MkDocs UI (:8088), and local note count
anchored-memory status

# Hybrid search (BM25 + dense vector) from terminal, or pass --offline to scan local Markdown directly
anchored-memory search "ERR_ACCOUNT_LOCK_TIMEOUT" --repo pay-ledger
anchored-memory read "热点账户行锁超时排查" --offline

# Audit notes against a target Git repo for 3-tier Code-Anchor drift (CLEAN / MODIFIED_SAFE / DRIFTED)
anchored-memory drift --repo-dir /path/to/your-service-repo --fail-on-drift

# Extract cross-platform Git repository, branch, commit SHA & developer provenance as JSON
anchored-memory context /path/to/your-service-repo
```

---

## Core Design: On-Demand Loading & Self-Healing Memory

Multiple microservice repositories share one Basic Memory MCP instance while isolating project notes logically via **repository** metadata:

### Step 1: Mount Shared MCP Configs (`anchored-memory init`)
Each repository connects to the shared Streamable HTTP MCP service via `.mcp.json`, `.codex/config.toml`, and `.cursor/mcp.json`. Everyday coding tasks incur zero MCP calls and zero extra token overhead.

The hosted MCP domain is [https://mcp.bottlecz.cn](https://mcp.bottlecz.cn). Connect using the full `/memory/mcp` endpoint.

```bash
anchored-memory init /path/to/your-service-repo --lang en --mcp-url https://mcp.bottlecz.cn/memory/mcp
```

### Step 2: Single Source of Truth in `AGENTS.md`
Agents entering a repository read a concise **AGENTS.md** (**CLAUDE.md** contains a single `@AGENTS.md` pointer) with build/test commands and a bottom routing hook:

```markdown
# Agent Instructions
Read and follow `.ai/AI_CONTEXT.md` and `.ai/MEMORY_POLICY.md` before starting work.
```

### Step 3: On-Demand Local Doc Routing (`.ai/AI_CONTEXT.md`)
Agents never preload the entire `docs/` tree; they open `docs/development/conventions.md`, `docs/architecture/`, `docs/adr/`, or `docs/tasks/` strictly on demand.

### Step 4: Code-Anchored Memory & Playbook Self-Healing (`.ai/MEMORY_POLICY.md` & Skills)
Each note binds lightweight **Code Anchors** (~70 tokens) and an **Executable Playbook**, saving 3–5 full-repo `grep/find` search turns:

- **Hybrid Recall & Zero-Turn Inline Drift Check (`memory-continue`)**:
  Combines SQLite FTS5 (BM25 exact match for error codes and class names) with local BGE dense embeddings (`BAAI/bge-small-en-v1.5` or `BAAI/bge-small-zh-v1.5`). After reading a matched note, the agent opens the files in **code_paths** directly and verifies **code_symbols** inline (**CLEAN** / **MODIFIED_SAFE** / **DRIFTED**).

- **Executable Playbook (`## Playbook`)**:
  - **[probe]**: Read-only diagnostic log queries or parameterized SQL checks.
  - **[verify]**: Targeted regression test commands (e.g., `mvn test -Dtest=HotAccountShardingServiceTest` or `pytest`).

- **Deduplicated Synthesis & 4-State Lifecycle (`memory-capture` / `memory-notes`)**:
  Agents search before writing, synthesize updates in place under `projects/<repository>/<memory_type>/` (`incident` | `debugging` | `solution` | `pitfall` | `practice` | `task-context`), and maintain a 4-state loop:
  **draft** $\rightarrow$ **verified** (anchored to `commit` + `code_paths` + `code_symbols`) $\rightarrow$ **stale** (drifted after refactor, re-verified via Playbook back to `verified`) / **promoted** (codified into Git ADRs or conventions).

**Living Memory Note Example:**

```markdown
---
title: Hot Account Row-Lock Timeout Troubleshooting
repository: pay-ledger
memory_type: troubleshooting
status: verified
commit: 8f3a1c2
code_paths: [pay-ledger-server/src/main/java/com/pay/ledger/account/HotAccountShardingService.java]
code_symbols: [HotAccountShardingService#routeSubAccount, ERR_ACCOUNT_LOCK_TIMEOUT]
---

# Hot Account Row-Lock Timeout Troubleshooting

## Observations
- [root_cause] Concurrent settlement writes contend on a single platform revenue account row lock, exhausting the DB pool.
- [fix] Shard hot accounts into sub-accounts routed by order-hash modulo and aggregate balances asynchronously on schedule.

## Playbook
- [probe] Query lock timeout logs over the last 15m: error_code="ERR_ACCOUNT_LOCK_TIMEOUT"
- [verify] Run sub-account routing & aggregation unit test: mvn -pl pay-ledger-server test -Dtest=HotAccountShardingServiceTest

## Relations
- relates_to [[Terminal Transaction Event Orchestration]]
```

---

## Quick Start: Running the Server Stack

### Option 1: Docker Compose (Recommended)

Supports Linux x86_64 / ARM64 and Apple Silicon. Set `CMEM_EMBED_LANG=en` (uses `BAAI/bge-small-en-v1.5`, 384d) or `CMEM_EMBED_LANG=zh` (default, `BAAI/bge-small-zh-v1.5`, 512d) in `.env`:

```bash
CMEM_EMBED_LANG=en docker compose up --build --wait --wait-timeout 420
docker compose ps
```

| Component | Default Local Endpoint | Responsibility |
| :--- | :--- | :--- |
| **Basic Memory MCP** | http://localhost:8000/mcp | On-demand note search, read, write, and graph context for AI agents |
| **MkDocs Portal** | http://localhost:8088/ | Live browser search & reading UI over the same Markdown notes |
| **Local BGE Embedding** | `http://embedding:8001/v1` | CPU-friendly local L2-normalized embeddings (`en` 384d / `zh` 512d), no external API keys |

### Option 2: Run Locally Without Docker (`uv`)

```bash
uv sync --locked --managed-python --python 3.12
uv run --locked anchored-memory up --embed-lang en
```

### End-to-End Verification

```bash
# Audit Code Anchors & Playbooks across notes (zero LLM token cost)
anchored-memory drift --require-contract

# Verify MCP Streamable HTTP handshake, 3-mode retrieval (text/vector/hybrid) & live MkDocs rendering
uv run --locked anchored-memory verify --write-check --lang en
```

---

## Repository Structure

```text
.
├── bin/anchored-memory          # Zero-dependency standalone CLI launcher (en / zh)
├── compose.yaml                 # Docker Compose 3-service stack (embedding / memory / site)
├── Dockerfile                   # Multi-stage uv container image
├── mkdocs.yml                   # Material for MkDocs live portal configuration
├── pyproject.toml               # Package scripts (anchored-memory, cmem) & dependency groups
├── coding_memory/
│   ├── cli.py                   # Bilingual out-of-the-box CLI (init / status / search / read / drift / up / verify)
│   ├── i18n.py                  # Locale auto-detection and en/zh message translation
│   ├── scaffold.py              # Safe workspace onboarding & cross-platform Git context extractor
│   ├── config.py                # Runtime config & bilingual embedding profiles (zh / en)
│   ├── encoder.py               # FastAPI OpenAI-compatible local BGE embedding server
│   ├── drift.py                 # 3-tier Code-Anchor drift detector & Playbook parser
│   ├── __main__.py              # Local multi-process orchestrator & container role runner
│   └── verify.py                # MCP Streamable HTTP client & end-to-end verification suite
├── examples/
│   ├── client-project/          # Reference repository integration layout (AGENTS.md + .ai/ + 3 Skills)
│   └── notes/                   # Sample engineering notes with Code Anchors & Playbooks
└── docs/assets/                 # Architecture & 4-panel overview SVGs (ZH & EN)
```

## License

MIT License
