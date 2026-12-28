# report-agent

## Proposed project structure (draft)

This draft outlines the planned repository layout for review. The directories and files below have not yet been created, except for this README.

```text
report-agent/
├── harness/                    # Agent Harness
│   ├── deepseek-harness/       # Upstream source code
│   └── plugins/                # Custom plugins
│
├── invoker/                    # Agent Invoker Service
│   ├── src/                    # Jenkins fetching & scheduling
│   ├── configs/
│   └── tests/
│
├── tools/                      # Agent Tools
│   └── ticket-adapter/
│       ├── src/                # CLI source code
│       ├── skills/             # CLI usage skills
│       │   └── ticket-management/
│       │       └── SKILL.md
│       ├── tests/
│       └── pyproject.toml
│
├── skills/                     # Report Agent business skills
│   ├── failure-analysis/
│   │   └── SKILL.md
│   ├── regression-analysis/
│   │   └── SKILL.md
│   └── report-generation/
│       └── SKILL.md
│
├── infra/                      # Infrastructure & Deployment
│   ├── docker/
│   ├── configs/
│   └── deploy/
│
├── scripts/                    # Development & Maintenance
├── docs/                       # Documentation
├── AGENTS.md
├── Makefile
└── README.md
```
