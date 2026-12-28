# invoker/

Agent Invoker Service: according to the project structure draft, this service handles **Jenkins result fetching and scheduling** (pulling test/benchmark results and invoking `harness/langchain` to process them).

Current status: **placeholder directory, no implementation code yet**.

- `src/`: future Jenkins fetching & scheduling service code
- `configs/`: scheduling and data source configuration
- `tests/`

For now the report processing entry points live in `harness/langchain` (CLI `report-agent` and HTTP API).
