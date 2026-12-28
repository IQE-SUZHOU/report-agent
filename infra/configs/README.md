# infra/configs

Deployment-level configuration notes. For application runtime configuration see `harness/langchain/configs/.env.example` (copy it to `.env` at the repo root).

Environment variables required for deployment:

- Model: `LLM_MODE`, `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `LLM_MODEL`, `LLM_EXTRA_BODY`
- Plane: `PLANE_BACKEND`, `PLANE_BASE_URL`, `PLANE_API_KEY`, `PLANE_WORKSPACE_SLUG`, `PLANE_PROJECT_ID`, `PLANE_PROJECT_IDENTIFIER`, `PLANE_WEB_URL`
- Storage: `DB_PATH`, `PLANE_MOCK_STORE`

With `PLANE_BACKEND=http`, inject real Plane credentials at runtime through environment variables or secrets; never commit secrets.
