# infra/configs

Deployment-level configuration notes. For application runtime configuration see `harness/langchain/configs/.env.example` (copy it to `.env` at the repo root).

Environment variables required for deployment:

- Model: `LLM_MODE`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_MODEL`, `LLM_EXTRA_BODY`
- Ticket adapter: `TICKET_PLATFORM`, `TICKET_API_KEY`, `TICKET_BASE_URL`, `TICKET_DEFAULT_STATE`
- Plane backend: `PLANE_BACKEND`, `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`
- Storage: `DB_PATH`, `PLANE_MOCK_STORE`

With `PLANE_BACKEND=http`, inject real Plane credentials at runtime through environment variables or secrets; never commit secrets.
