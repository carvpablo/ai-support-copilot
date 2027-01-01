# AI Support Copilot

Copiloto de suporte interno baseado em **RAG Híbrido (vetorial + lexical)**, **orquestração com agente crítico** (anti-alucinação com citações obrigatórias), **streaming em tempo real (SSE)**, **observabilidade no Langfuse** e **pipeline de avaliação automatizada (LLM-as-a-Judge)**, acompanhado de uma interface web em **Next.js**.

---

## Principais Funcionalidades

### 1. Ingestão de Documentos (`.pdf` e `.md`)
- **Upload via API (`POST /ingest`) ou Drag-and-Drop no frontend**, com validação de extensão, *content-type*, *magic bytes* (`%PDF-`) e limite de 10 MB.
- **Parser inteligente ([app/ingestion/parser.py](app/ingestion/parser.py)):**
  - **PDF (`PyMuPDF`):** extrai texto página por página preservando `page_number` e título do documento.
  - **Markdown:** segmenta por headings (`#` a `######`), preservando o título de cada seção.
- **Chunking com overlap ([app/ingestion/chunker.py](app/ingestion/chunker.py)):** divide em blocos configuráveis (`chunk_size=500`, `overlap=100`) anexando metadados (`doc_id`, `page_number`, `title`, `source_file`, `chunk_index`) em coluna `JSONB`.
- **Re-upload idempotente:** reenviar um documento com o mesmo `doc_id` substitui os chunks antigos na mesma transação, evitando duplicatas.
- **Gerenciamento de base:** listagem (`GET /documents`) e remoção (`DELETE /documents/{doc_id}`) de documentos indexados.

### 2. Busca Híbrida no PostgreSQL (`pgvector` + `tsvector` + RRF)
- Armazena no mesmo PostgreSQL:
  - **Busca Semântica (`pgvector` + índice `HNSW`):** encontra trechos por significado, sinônimos e paráfrases.
  - **Busca Lexical (`tsvector` em português + índice `GIN`):** encontra códigos exatos (`ERR-4092`), siglas (`SLA`, `VPN`), nomes próprios e números.
- **Reciprocal Rank Fusion — RRF ([app/retrieval/search.py](app/retrieval/search.py)):** combina os rankings das duas buscas diretamente em SQL via CTEs (`ROW_NUMBER()` + `FULL OUTER JOIN`), entregando os chunks mais relevantes sem depender de escalas de score incompatíveis.

### 3. Provedor de Embeddings Flexível (Local ou Google Gemini)
Controlado pela variável `EMBEDDING_PROVIDER`:
- **`local` ([app/retrieval/embeddings.py](app/retrieval/embeddings.py)):** roda 100% offline/gratuito com `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (**384 dimensões**), carregando direto do cache local (`local_files_only=True`).
- **`gemini` ([app/retrieval/embeddings_gemini.py](app/retrieval/embeddings_gemini.py)):** usa a API do Google Gemini (`gemini-embedding-001`, **768 dimensões** com normalização L2 e `task_type` dedicado para documento vs. query) — ideal para deploy em nuvem com pouca RAM (ex.: Render Free Tier).

### 4. Agente Orquestrador com Verificação de Citações ([app/agent/orquestrator.py](app/agent/orquestrator.py))
Fluxo estruturado em 4 etapas usando *Structured Outputs* (Pydantic):
1. **Roteador (`route_question`):** decide se a pergunta precisa consultar a base (`needs_retrieval=True`) e reescreve a `search_query`, ou se pode responder diretamente (`direct_answer`) em saudações simples.
2. **Recuperação (`search_docs`):** gera o embedding da query e executa a busca híbrida no Postgres.
3. **Geração (`generate_answer`):** responde usando apenas o contexto recuperado, retornando `answer`, `citations` (`doc_id` e `page_number`) e `found_in_docs`.
4. **Crítico (`critique_answer`):** valida rigorosamente se cada afirmação e citação do rascunho realmente existe no contexto recuperado. Se reprovar, devolve feedback e aciona novo ciclo de refinamento (até `max_retries`), caindo em um fallback seguro caso não consiga confirmar a resposta.

### 5. Streaming em Tempo Real (SSE) e Robustez da API
- **`POST /chat/stream`:** envia eventos **Server-Sent Events** (`event: status`, `event: final`, `event: error`) em tempo real para o cliente acompanhar cada etapa (*Analisando pergunta → Buscando na documentação → Gerando resposta → Validando citações*).
- **`GET /health`:** valida a conectividade com o PostgreSQL (`SELECT 1;`), retornando `503` se o banco estiver indisponível.
- **Tratamento de erros de LLM:** captura `RateLimitError` (**HTTP 429**) e `APITimeoutError` (**HTTP 504**) com timeout explícito no cliente.
- **Processamento não bloqueante:** operações pesadas de ingestão rodam via `run_in_threadpool`.

### 6. Observabilidade (Langfuse) e Avaliação Automatizada (Evals)
- **Langfuse:** rastreamento completo das etapas com `@observe()` e wrapper `langfuse.openai`, registrando latência, tokens e entradas/saídas.
- **Golden Dataset ([evals/dataset/](evals/dataset/)):** casos divididos em perguntas **literais** (testam `tsvector`), **conceituais** (testam `pgvector`) e **negativas/armadilhas** (testam `found_in_docs=False` e o Crítico).
- **LLM-as-a-Judge ([evals/evaluate_answer.py](evals/evaluate_answer.py)):** avalia automaticamente `faithfulness_score` (1–5), `relevance_score` (1–5) e `reasoning`.
- **Relatório e Scores ([evals/run_evals.py](evals/run_evals.py)):** roda o dataset com retry automático para 429, grava métricas agregadas em `evals/results/baseline.json` e envia os scores diretamente para os traces no Langfuse (`langfuse.create_score`).

### 7. Frontend Web em Next.js ([frontend/](frontend/))
- Interface em duas colunas com **Next.js (App Router) + TypeScript + Tailwind CSS**:
  - Indicador de saúde da API (`Online` / `Offline`).
  - Área de **drag-and-drop** para envio de `.pdf` e `.md`.
  - Lista de documentos já enviados com contagem de chunks e botão de exclusão.
  - Chat conectado ao stream **SSE** exibindo etapas em tempo real e badges de citação (`doc_id · pág. X`).

---

## Arquitetura

```mermaid
flowchart LR
    UI["Frontend Next.js\n(Drag-and-Drop + Chat SSE)"] --> API["FastAPI\n(/ingest, /documents, /chat/stream)"]
    API --> ING["Ingestão\n(Parser PDF/MD + Chunker)"]
    API --> AG["Orquestrador\n(Router -> Search -> Generator -> Critic)"]
    ING --> EMB["Embeddings\n(Local 384d ou Gemini 768d)"]
    AG --> EMB
    ING --> PG[("PostgreSQL\npgvector + tsvector + JSONB")]
    AG --> PG
    AG --> LLM["Groq API\n(OpenAI SDK + Structured Outputs)"]
    AG --> LF["Langfuse\n(Traces + Scores)"]
```

---

## Estrutura do Projeto

```text
ai-support-copilot/
├── app/
│   ├── main.py                        # Rotas FastAPI, CORS, handlers 429/504 e SSE
│   ├── agent/
│   │   ├── orquestrator.py            # Roteador, busca, gerador, crítico e streaming SSE
│   │   └── schemas.py                 # Modelos Pydantic (RouteDecision, AgentAnswer, etc.)
│   ├── core/
│   │   ├── config.py                  # Configurações via pydantic-settings (.env)
│   │   ├── database.py                # Conexão psycopg + registro pgvector
│   │   ├── migrations/001_init.sql    # Schema local (VECTOR(384))
│   │   └── migrations_prod/001_init_768.sql  # Schema produção Gemini (VECTOR(768))
│   ├── ingestion/
│   │   ├── parser.py                  # Extração de PDF (PyMuPDF) e Markdown
│   │   └── chunker.py                 # Quebra em chunks com overlap e metadados
│   └── retrieval/
│       ├── embeddings.py              # Embeddings locais (SentenceTransformers 384d)
│       ├── embeddings_gemini.py       # Embeddings em nuvem (Google Gemini 768d)
│       └── search.py                  # Busca híbrida (pgvector + tsvector + RRF)
├── evals/
│   ├── dataset/                       # golden_dataset.json e golden_dataset_mini.json
│   ├── evaluate_answer.py             # Juiz LLM (faithfulness e relevance)
│   └── run_evals.py                   # Runner de avaliação -> baseline.json + Langfuse
├── frontend/                          # Aplicação Next.js (App Router + Tailwind)
├── Dockerfile                         # Build otimizado com uv (--no-dev, sem PyTorch)
├── docker-compose.yml                 # Serviços db (pgvector) e api
├── pyproject.toml                     # Dependências Python gerenciadas via uv
└── .env.example                       # Modelo de variáveis de ambiente
```

---

## Endpoints da API

| Método | Rota | Descrição |
|---|---|---|
| `GET` | `/health` | Verifica saúde da API e conectividade com o Postgres (`SELECT 1`) |
| `POST` | `/ingest` | Faz upload de `.pdf` ou `.md` (`multipart/form-data`), gera chunks/embeddings e salva no banco |
| `GET` | `/documents` | Lista os documentos ingeridos (`doc_id`, `title`, `source_file`, `chunks_count`, `updated_at`) |
| `DELETE` | `/documents/{doc_id}` | Remove todos os chunks de um documento |
| `POST` | `/chat` | Executa o agente de forma síncrona e retorna `AgentRunResult` |
| `POST` | `/chat/stream` | Executa o agente via **SSE** (`event: status`, `event: final`, `event: error`) |

Documentação interativa disponível em `http://localhost:8000/docs`.

---

## Como Rodar Localmente

### 1. Configurar variáveis de ambiente
Copie o arquivo de exemplo e preencha suas chaves:
```bash
cp .env.example .env
```

### 2. Subir o banco e a API

**Opção A — Tudo com Docker Compose:**
```bash
docker compose up --build
```
*(No Docker, `sentence-transformers` não é instalado para manter a imagem leve — configure `EMBEDDING_PROVIDER=gemini` e `GEMINI_API_KEY` no `.env`, ou use o modo local abaixo.)*

**Opção B — Banco no Docker + API local com `uv`:**
```bash
docker compose up -d db
uv sync
uv run uvicorn app.main:app --reload
```

### 3. Subir o Frontend (Next.js)
Em outro terminal:
```bash
cd frontend
npm install
npm run dev
```
Acesse **http://localhost:3000**.

---

## Rodando as Avaliações (Evals)

Com o banco populado e as chaves configuradas no `.env`:
```bash
uv run python -m evals.run_evals
```
O script executa o dataset, imprime os acertos de recuperação/citação e notas do juiz, salva o relatório completo em `evals/results/baseline.json` e envia os scores (`faithfulness` e `relevance`) para o Langfuse.

---

## Deploy (Vercel + Render + Neon/Supabase)

Este repositório funciona como monorepo pronto para deploy separado:

1. **Banco de dados (Neon ou Supabase):**
   - Crie um banco PostgreSQL com `pgvector` e execute [app/core/migrations_prod/001_init_768.sql](app/core/migrations_prod/001_init_768.sql).
2. **Backend (Render):**
   - Crie um **Web Service** usando **Docker** na raiz do repositório (`Dockerfile`).
   - Defina as variáveis de ambiente (`DATABASE_URL`, `GROQ_API_KEY`, `GROQ_MODEL`, `GROQ_BASE_URL`, `EMBEDDING_PROVIDER=gemini`, `GEMINI_API_KEY`, `LANGFUSE_*`, `CORS_ORIGINS=https://seu-app.vercel.app`).
3. **Frontend (Vercel):**
   - Importe o mesmo repositório configurando **`Root Directory` = `frontend`**.
   - Defina `NEXT_PUBLIC_API_URL=https://sua-api.onrender.com`.
