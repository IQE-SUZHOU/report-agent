# infra/deploy

Deployment notes (placeholder).

A single container image is provided (`infra/docker/Dockerfile`) that runs the `report-agent` HTTP API:

```bash
docker build -f infra/docker/Dockerfile -t report-agent .
docker run -p 8000:8000 -v report-agent-data:/app/data --env-file .env report-agent
```

Jenkins scheduling and multi-environment orchestration will be added once `invoker/` is implemented.
