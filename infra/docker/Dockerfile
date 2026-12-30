# Build from repo root:
#   docker build -f infra/docker/Dockerfile -t report-agent .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY tools/ticket-adapter /app/tools/ticket-adapter
COPY harness/langchain /app/harness/langchain
COPY skills /app/skills

RUN pip install /app/tools/ticket-adapter \
 && pip install /app/harness/langchain

ENV LLM_MODE=auto \
    PLANE_BACKEND=mock

EXPOSE 8000
VOLUME ["/app/data"]

CMD ["report-agent", "serve", "--host", "0.0.0.0", "--port", "8000"]
