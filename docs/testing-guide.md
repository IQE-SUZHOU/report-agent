# report-agent 测试操作说明

本文档说明如何对本项目做测试验证，包括：环境准备、自动化测试、离线演示、手工功能测试场景、HTTP API 验证、常见问题排查与清理。

适用版本：`test/agent-test` 分支，HEAD `806b83d`（harness 0.2.1 / ticket-adapter 0.1.0），验证日期 2026-12-30；第 5 节根据本机历史会话（2026-12-29 ~ 12-30）整理补充。

---

## 1. 测试原则与前置条件

- **离线优先**：自动化测试与手工离线测试不得访问内网或外部服务，一律使用 `LLM_MODE=mock`（规则抽取）+ `PLANE_BACKEND=mock`（文件型 Plane 模拟）。
- **依赖工具**：`uv`（每个组件自带 `.venv` 与 `uv.lock`）、`make`、`bash`。
- **环境隔离**：每个组件的环境变量归各自所有，优先级为 `进程环境变量 > 仓库根 .env > ~/.ticket-adaptor > 字段默认值`。

### 1.1 安装依赖

```bash
cd /testCode/report-agent
make bootstrap    # 分别在 harness/langchain 与 tools/ticket-adapter 下 uv sync
```

产物：`harness/langchain/.venv`、`tools/ticket-adapter/.venv`（均已被 `.gitignore` 忽略）。

### 1.2 执行测试前的环境变量检查（重要）

`tools/ticket-adapter` 的 `make test` 只显式设置 `PLANE_BACKEND=mock`，**不会清空**其他 `TICKET_*` / `PLANE_*` 环境变量；`tests/test_settings.py` 中的优先级断言会直接继承 shell 的导出值。若 shell 里残留对接真实 Plane 时的变量（如 `PLANE_PROJECT_IDENTIFIER`、`PLANE_PROJECT_ID`），测试会出现“既不是文件值也不是默认值”的莫名失败。

执行前先检查：

```bash
env | grep -E '^(PLANE_|TICKET_|LLM_|OPENAI_|DB_PATH|SKILLS_DIR)'
```

预期应无输出；如有残留，用 `unset PLANE_XXX ...` 清除，或在干净 shell / `env -u` 中运行：

```bash
env -u PLANE_PROJECT_IDENTIFIER -u PLANE_PROJECT_ID make test
```

---

## 2. 自动化测试

### 2.1 全量测试（推荐入口）

```bash
make test
```

该命令依次执行 `harness/langchain` 与 `tools/ticket-adapter` 的 pytest。最近一次实测结果：

| 组件 | 命令 | 用例数 | 结果 |
|---|---|---|---|
| harness/langchain | `make -C harness/langchain test` | 108 | 全部通过（约 1.6s） |
| tools/ticket-adapter | `make -C tools/ticket-adapter test` | 21 | 全部通过（约 0.4s） |

### 2.2 分组件测试与 Lint

```bash
make -C harness/langchain test                 # 只跑 harness
make -C tools/ticket-adapter lint              # ruff 检查（E4/E7/E9/F）
make -C tools/ticket-adapter test              # 只跑 adapter（已带 PLANE_BACKEND=mock）
```

### 2.3 用例覆盖范围

**harness/langchain/tests/**

| 文件 | 覆盖内容 |
|---|---|
| `test_agent.py` | 单缺陷 JSON 建单并生成复核；重跑幂等；汇总 Markdown 一缺陷一工单；追问报告评论 + 新建；近似标题判重；不同环境不合并；legacy 输入；单个缺陷失败不中断；保留标签不可被覆盖；无类型默认 `investigation`；改写标题同 testcase 经派生签名命中；同组件不同缺陷不碰撞；按 issue_type 选模板；模型 signature 漂移不改变身份；注释标记被剥离后靠 fp 标签 + 存储判重 |
| `test_dedupe.py` | 标题归一化与指纹稳定性；标题相似度；描述/评论/复核 marker 往返；按 fingerprint 与相似度判重；环境兼容性；`identity_signature`；`derive_signature`；无 marker 时按 fp 标签判重 |
| `test_ingest.py` | 严重度→优先级映射；`to_defect` 归一化、标题截断、标签上限；`type:*` 标签提升为 issue_type；非法 issue_type 拒绝；签名派生（testcase / 错误短语 / 无区分事实留空）；native 与 legacy JSON 解析及校验错误；mock LLM 抽取；`load_raw` 各输入形态 |
| `test_llm.py` | OpenAI 兼容端点返回 ```` ```json ```` 围栏或纯 JSON 时都能正确解析 |
| `test_reviews.py` | 建单后生成 pending 复核；approve/edit/approve+edits/reject；状态错误；复核不阻塞建单；审计评论带 marker 可安全重试 |
| `test_regression.py` | 1019 vs 1021 无回归并给出归因；10% 降级判回归；5% warning 判 inconclusive；20% 告警生成 high 优先级 Template A 缺陷；候选失败判 reliability 回归；KV cache 下降只告警；不可比/未配对/缺 test_results 判 inconclusive；回归缺陷建单；CLI 解析 |
| `test_report.py` | 运行报告文档与 HTML；反映复核状态；包含回归 verdict；失败列表与动态内容转义；无详情回退；模板占位符契约与错误；CLI `run`/`report`；`regression --report-out`；`/api/runs/{id}/report.html` |
| `test_skill_contract.py` | skill 文档格式、引用权威文档、抽取 prompt 由 failure-analysis 组装、优先级表/去重阈值/回归阈值/issue_type 分类/模板映射/渲染顺序与代码一致、marker 脱敏、运行报告模板占位符契约、ticket-management skill 命令可解析 |
| `test_api.py` | `/`、`/api/health`；文本与结构化报告的复核流程；结构化 payload 校验；404 与非法 edit |

**tools/ticket-adapter/tests/**

| 文件 | 覆盖内容 |
|---|---|
| `test_backend.py` | 默认平台 plane；http 后端选择；不支持平台报错；无 `ticket_platform` 属性时默认 plane；`build_backend()` 自加载配置；mock 使用配置的默认状态 |
| `test_cli.py` | `projects list`；`tickets create/list/get/search/update/comment` 全链路；显式 `--state`；错误退出码 |
| `test_plane_mock.py` | 项目列表；标签只创建一次；状态按名/组解析；工单生命周期与持久化；默认 Backlog 与自动建标签；未知状态拒绝；按名状态流转 |
| `test_settings.py` | `~/.ticket-adaptor` 兜底、本地 `.env` 覆盖兜底、进程环境变量覆盖两者、用户配置缺失可容忍 |

### 2.4 ticket-adapter 改动后的构建验证（按 AGENTS.md 顺序，遇错即停）

```bash
make -C tools/ticket-adapter lint
make -C tools/ticket-adapter test
make ticket-adapter
./dist/tools/ticket-adapter/ticket-adapter --help
test -s dist/tools/ticket-adapter/skills/ticket-management/SKILL.md
diff -ru tools/ticket-adapter/skills dist/tools/ticket-adapter/skills
```

可重复执行一次 `make ticket-adapter` 检查产物中无过期文件、无嵌套 `skills/skills/`。

---

## 3. 离线演示（make demo）

```bash
make demo          # 即 bash scripts/demo.sh
```

脚本自动设定 `LLM_MODE=mock`、`PLANE_BACKEND=mock`，并先删除旧的 `data/demo.db` 与 `data/demo_plane_mock.json`，全程不联网。依次执行 7 步：

| 步骤 | 操作 | 预期结果 |
|---|---|---|
| 1 | `run examples/single_defect.json` | `created` 1 张工单（OPS-1） |
| 2 | `run examples/summary_report.md --report-out data/demo_report.html` | 3 个缺陷各建 1 张工单（OPS-2/3/4），生成 HTML 报告 |
| 3 | 重跑 `examples/summary_report.md` | 3 条全部 `already_recorded`（幂等，不重复建单/评论） |
| 4 | `run examples/followup_report.md` | OPS-2 命中重复 → `duplicate_commented`；新缺陷 → `created`（OPS-5） |
| 5 | `ticket-adapter tickets list` | 列出 OPS-1 至 OPS-5 及托管标签（`report-agent`、`needs-review`、`source:agent`、`type:*`、`fp:*`） |
| 6 | `report-agent reviews --status pending` | 列出 5 条待复核项 |
| 7 | `report-agent approve <review_id> --reviewer demo --note "looks good"` | 复核状态变为 `approved`，工单标签切换为 `reviewed` |

产物位置：`data/demo.db`（SQLite：runs / ticket_links / reviews / run_details）、`data/demo_plane_mock.json`（模拟 Plane 数据）、`data/demo_report.html`（运行报告）。

---

## 4. 手工功能测试（CLI 场景）

建议每条用例在独立数据目录下执行，避免污染 `data/` 下默认状态。先设置公共环境变量：

```bash
cd /testCode/report-agent
export LLM_MODE=mock
export PLANE_BACKEND=mock
export DB_PATH="$PWD/data/manual/report_agent.db"
export PLANE_MOCK_STORE="$PWD/data/manual/plane_mock.json"
mkdir -p data/manual
rm -f data/manual/*
RA="harness/langchain/.venv/bin/report-agent"
TA="tools/ticket-adapter/.venv/bin/ticket-adapter"
```

> 注意：不要同时设置 `OPENAI_API_KEY`；`LLM_MODE=auto` 在有 key 时会走真实模型。

### 场景 1：单缺陷结构化 JSON

```bash
$RA run examples/single_defect.json
```

预期：`action=created`，`llm=mock`，`input=json`（结构化输入不经过模型），生成 `review=rev-xxx`。

### 场景 2：汇总测试报告（Markdown → 多工单 + HTML 报告）

```bash
$RA run examples/summary_report.md --report-out data/manual/summary.html
```

预期：`type=test_summary`，`counts: total=3 created=3`，每个缺陷各生成一张工单和一条 pending 复核；`summary.html` 包含统计卡片、缺陷卡片与折叠的工单描述。

### 场景 3：幂等性（重跑同一份报告）

```bash
$RA run examples/summary_report.md
```

预期：3 条全部 `already_recorded`（detail 形如 `already filed by report <report_id> (same fingerprint)`），不产生新工单、新评论、新复核。

### 场景 4：追问报告（重复评论 + 新建）

```bash
$RA run examples/followup_report.md
```

预期：已存在缺陷记为 `duplicate_commented`（工单下追加“复现”评论）；新缺陷记为 `created`。

### 场景 5：复核队列（approve / edit / reject）

```bash
$RA reviews --status pending
$RA review-show <review_id>
$RA edit <review_id> --reviewer tester --title "修正后的标题" --priority high
$RA approve <review_id> --reviewer tester --note "ok" --title "再次修正" --priority medium
$RA reject <review_id> --reviewer tester --note "误报"
```

预期：
- `edit` 修改工单标题/优先级/描述并在工单追加审计评论；
- `approve` 后工单加 `reviewed`、移除 `needs-review`，复核状态 `approved`；
- `reject` 后工单状态转到 `cancelled` 组对应状态（mock 中为 `Cancelled`），加 `review-rejected` 标签；
- 对已决复核重复操作报错 `review ... is already approved/rejected`（退出码 2）；
- 重复执行相同 `edit` 为无操作，不重复追加审计评论。

### 场景 6：回归分析

```bash
# 仅对比，不建单
$RA regression examples/ai_benchmark/benchmark-summary-1019.json examples/ai_benchmark/benchmark-summary-1021.json

# 结论为 regression 时建单并输出 HTML 报告
$RA regression examples/ai_benchmark/benchmark-summary-1019.json examples/ai_benchmark/benchmark-summary-1021.json --file --report-out data/manual/regression.html
```

预期：示例 1019 vs 1021 为 `no_regression`，给出可比性/可靠性问题、变更项与排除项归因；加 `--file` 时非回归结论不建单（输出 `no ticket filed: verdict is no_regression`）。

### 场景 7：ticket-adapter 独立 CLI

```bash
$TA projects list
$TA states list
$TA tickets create --title "手工验证工单" --priority high --labels "demo,manual" --description-html "<p>hello</p>" --json
$TA tickets list
$TA tickets get <ticket_id>
$TA tickets search "手工验证"
$TA tickets update <ticket_id> --priority medium --add-labels "updated" --remove-labels "demo"
$TA tickets comment <ticket_id> --body "验证评论 **markdown**"
$TA tickets comments <ticket_id>
$TA labels list
$TA states resolve --group cancelled
```

预期：建单自动应用 `TICKET_DEFAULT_STATE`（mock 默认 `Backlog`）；标签不存在时自动创建；未知状态名报 `state not found` 并返回退出码 2；Markdown 正文在 CLI 边界被转为 HTML。

### 场景 8：HTTP API 验证

终端 A：

```bash
make serve        # 监听 http://127.0.0.1:8000，OpenAPI 见 /docs
```

终端 B（沿用第 4 节的隔离环境变量启动的 serve；若已在别的终端设置，请确保同一组变量）：

```bash
curl -s http://127.0.0.1:8000/api/health
curl -s -X POST http://127.0.0.1:8000/api/reports -H 'Content-Type: application/json' \
     -d '{"text":"Defect: GPU reset fails with SMU timeout\nSeverity: P1\nComponent: GPU / SMU"}'
curl -s http://127.0.0.1:8000/api/runs
curl -s http://127.0.0.1:8000/api/runs/<run_id>/report.html -o data/manual/api_report.html
curl -s 'http://127.0.0.1:8000/api/reviews?status=pending'
curl -s -X POST http://127.0.0.1:8000/api/reviews/<review_id>/approve \
     -H 'Content-Type: application/json' -d '{"reviewer":"api-test","note":"ok"}'
curl -s http://127.0.0.1:8000/api/plane/issues
```

预期：`/api/health` 返回 `{"status":"ok","llm_mode":"mock"}`；`POST /api/reports` 同时缺 `text` 与 `report` 或同时提供时报 422；不存在的 review 报 404，已决 review 再操作报 409，输入错误报 422，后端错误报 502。

### 场景 9：真实模型 / 真实 Plane 联调（可选，非离线测试范围）

- 配置写在仓库根 `.env`（已 gitignore，模板见 `harness/langchain/configs/.env.example`），**禁止提交密钥**。
- 真实模型：`LLM_MODE=openai`（或 `auto` + `OPENAI_API_KEY`），按需设置 `OPENAI_BASE_URL`、`LLM_MODEL`、`LLM_EXTRA_BODY`。只有自由文本输入走模型；结构化 JSON 不调用模型。
- 真实 Plane：`TICKET_PLATFORM=plane`、`PLANE_BACKEND=http`、`TICKET_API_KEY`、`TICKET_BASE_URL`（只填域名，代码自行拼 `/api/v1/workspaces/{slug}/projects/{id}/...`）、`PLANE_WORKSPACE_SLUG`、`PLANE_PROJECT_ID`、`PLANE_PROJECT_IDENTIFIER`、`PLANE_WEB_URL`、`TICKET_DEFAULT_STATE`。
- 新项目先执行 `ticket-adapter states list` 核对状态名；建单只做状态名精确匹配（不回退状态组），默认 `Backlog` 不存在时会报 `state not found: 'Backlog'`，需改为项目实际存在的状态名。
- 联调验证建议先用独立测试项目/测试工作区，避免向正式项目写入测试工单。

---

## 5. 历史手工测试过程记录（来自本机 `/testCode` 会话）

本节汇总 2026-12-29 ~ 2026-12-30 在本机 Qoder 会话中实际做过的手工测试，按会话时间线整理，供复测与回归对照。历史会话中产生的部分临时测试文件只存在于当时的工作区/其他分支，**当前 `test/agent-test` 分支的 `examples/` 只有**：`single_defect.json`、`single_report.txt`、`summary_report.md`、`followup_report.md`、`legacy_report_agent_input.json`、`ai_benchmark/benchmark-summary-1019.json`、`ai_benchmark/benchmark-summary-1021.json`。

### 5.1 会话时间线总览

| 日期 | 会话内容 | 关键结论 |
|---|---|---|
| 12-29 | 首次手工测试：`make bootstrap/test/demo`、逐项跑通 `report-agent` 与 `ticket-adapter` 全部子命令、补测试数据、真实模型与真实 Plane 联调 | 建立全部 CLI 子命令可用性基线；发现真实 Plane 无 `Backlog` 状态、Plane 剥离 HTML 注释 marker 等问题 |
| 12-29 | 围栏 JSON 报错排查 | `deepseek-flash` 概率性返回 ```` ```json ```` 围栏导致 SDK 强校验失败；已由远端 `c6ab0f1` 改为 `json_mode` + 去围栏解析修复 |
| 12-30 | `make test` 失败排查 + 全参数 CLI 回归 + 扩充测试数据 | 失败根因是 shell 残留 `PLANE_PROJECT_IDENTIFIER=LAI`，非代码问题；53 项 CLI 检查全部通过；新增数据逐条验证幂等 |
| 12-30 | 真实模型重复建单调查 + 全 CLI 回归 + 仓库规范扫描 | 根因是模型 `signature` 漂移与 Plane 剥离注释 marker 叠加；改为确定性 `derive_signature` + `fp:*` 标签判重；29 项冒烟脚本通过 |

### 5.2 离线全命令回归（与第 2、3 节互补）

历史会话在**隔离环境**（独立 `DB_PATH`、独立 `PLANE_MOCK_STORE`、`LLM_MODE=mock`、`PLANE_BACKEND=mock`，不写真实 Plane）下逐项验证过以下命令，当前复测可直接沿用第 4 节环境设置。

**report-agent（历史全量验证均通过）**

| 命令 | 验证要点 |
|---|---|
| `run <file>` / `run "<literal>"` / `run -` | 文件、字面文本、stdin 三种输入；`--json` 输出含 `counts`、`review_id`、`input_mode` |
| 重复 `run examples/summary_report.md` | 全部 `already_recorded`（幂等）；`followup_report.md` 命中 `duplicate_commented` |
| `runs` / `runs --limit N` / `show <run_id>` | 运行历史与单次详情，均支持 `--json` |
| `reviews` / `reviews --status pending\|approved\|rejected` / `review-show <id>` | 复核队列与单条快照（`snapshot.defect` 为完整抽取字段） |
| `edit <id>` / `approve <id>` / `reject <id>` | `edit` 重复执行为 no-op；`approve` 后 `reviewed` 标签；`reject` 后状态进 `Cancelled`；已决复核再操作退出码 2 |
| `issues` / `issues --json` | 列出 mock Plane 工单 |
| `report --run <id> --out <path>` | 生成独立 HTML 运行报告 |
| `regression <base> <cand>` / `--json` / `--file` | 默认只读分析 `no_regression`；仅 verdict 为 `regression` 时 `--file` 建单（样例 1019 vs 1021 不会建单） |
| `serve --host/--port` + `GET /api/health`、`POST /api/reports` | 服务启动与健康检查、建单接口可用 |

**ticket-adapter（历史全量验证均通过）**

| 命令 | 验证要点 |
|---|---|
| `projects list [--json]` | 返回 mock 项目 `OPS` |
| `states list` / `states resolve --name <名>` / `--group <组>` | `--name Backlog` → `state-backlog`；`--group unstarted` → `state-todo`；未知状态名返回退出码 2 |
| `labels ensure a b c` / `labels list` | `labels ensure` 多个标签用**空格分隔**（逗号串会被当成单个标签名）；重复确保不重复建 |
| `tickets create` 全参数 | `--description-file`（Markdown 转 HTML）、`--description-html`、`--priority`、`--labels`、`--state`、`--json`；`--description-file` 与 `--description-html` 同时给、空 `--title` 均退出码 2 |
| `tickets list/get/search` | `get` 不存在 id 退出码 2；`search` 按标题相似度命中；`--limit`、`--json` 可用 |
| `tickets update` 全参数 | `--title --priority --state --add-labels --remove-labels --description-html`；无任何更新参数报 `nothing to update` 退出码 2 |
| `tickets comment` | 四种来源 `--body` / `--file` / `--html-file` / `--html` 各自正确入库；0 个或 2 个以上来源报错；`tickets comments` 查看评论列表 |

历史脚本产物（当前分支未包含，仅记录）：会话中曾形成 `scripts/cli_smoke_test.py`（29 项断言，独立 mock 临时目录，`--keep` 保留 DB/mock/HTML/日志）与 `data/cli-test/run_cli_checks.py`（53 项检查）；如后续需要可参照本表重建。

### 5.3 会话中补充的测试数据与验证结果

以下样例在历史会话中新增并逐条验证（**不在当前 `test/agent-test` 分支**，其中几条与后续修复背景相关）：

- `examples/accuracy_regression.json`：原生 JSON，`accuracy-regression` / Template A，覆盖 `test_config`、`performance_metrics` 对比表、`regression_info`。
- `examples/ci_nightly_report.md`：Markdown 汇总报告（4 缺陷），覆盖 `script-error`、`infrastructure`、`environment`、`flaky-test` 及 Template B/C。
- `examples/single_report_investigation.txt`：自由文本单缺陷，故意不写 `Type`，验证默认 `investigation` 与 generic 模板。
- `examples/single_defect_zh.json` / `examples/structured_summary.json` / `examples/script_error_report.txt`：中文单缺陷、结构化汇总、脚本错误报告，用于真实模型/真实 Plane 联调与新增用例。
- `examples/ai_benchmark/benchmark-summary-1023.json`：第三份 benchmark 样例，用于回归分析用例扩充。
- 验证方式：在独立 mock 库中 `run` 全部 `created`、重跑全部 `already_recorded`；核对标签（`type:*` / `source:agent` / `needs-review`）、优先级映射（P1→high、P2→medium、P3→low）、模板章节渲染均符合预期；新增样例与原 examples 合并运行无意外去重冲突。

### 5.4 历史测试中真实遇到的问题与处理

| 现象 | 根因 | 当时处理 / 当前建议 |
|---|---|---|
| 在 `/testCode` 下执行 `git checkout/pull` 报 `not a git repository` | `/testCode` 只是上级目录，git 仓库在 `/testCode/report-agent` | 先 `cd /testCode/report-agent` 再执行 git 命令 |
| `uv pip install dist/ticket_adapter-0.1.0-py3-none-any.whl` 报 `No virtual environment found` | 仓库根目录没有 `.venv`（每个组件各自独立 venv） | 用组件 venv 的 pip（`harness/langchain/.venv/bin/python -m pip install ...`）、建独立临时 venv 或加 `--system`；或用 standalone 产物 `./dist/tools/ticket-adapter/ticket-adapter` |
| `make test` 失败：`assert 'LAI' == 'USR'` | shell 残留 `PLANE_PROJECT_IDENTIFIER=LAI` 覆盖测试临时 env 文件（`test_settings.py`） | `unset PLANE_PROJECT_IDENTIFIER` 或 `env -u ... make test`；详见 1.2 节 |
| 真实模型 `report-agent run` 报 ``Invalid JSON: expected value at line 1 column 1 [input_value='```json...']`` | 端点概率性无视 `response_format`，返回带 Markdown 代码围栏（```` ```json ````）的 JSON；SDK 在 `json_schema` 路径提前强校验 | 当前代码已用 `method="json_mode"` + `parse_json_markdown` 去围栏（commit `c6ab0f1`）；本机 qoder 端点只支持 tool calling 的历史方案已弃用 |
| 报 `'ascii' codec can't encode character '\u2011' ... (header 'Authorization')` | API Key 中混入非 ASCII 连字符 `U+2011`（从不换行连字符的网页/文档复制） | 把 Key 中 `\u2010`~`\u2014`、`\u2212` 等替换为 ASCII `-` 后重新导出；检查 `~/.bashrc` 里是否残留；验证 `OPENAI_API_KEY` 全 ASCII |
| 真实 Plane 建单报 `state not found: 'Backlog'` | 真实项目状态只有 `New`/`Triage`/… 没有 `Backlog`；或 shell 还残留之前 `set -a; source .env; set +a` 导出的旧 `TICKET_DEFAULT_STATE=Backlog` 覆盖了 `.env` 新值 | `ticket-adapter states list` 核对后设 `TICKET_DEFAULT_STATE=New`，并 `unset TICKET_DEFAULT_STATE` 清残留；建单只做状态名精确匹配，不回退状态组 |
| 真实 Plane 报 `429 RATE_LIMIT_EXCEEDED`（请求 `GET .../issues/`） | 每个缺陷判重都拉一次全量工单列表，无 429 退避重试；同一 API Key 并发/连续运行会放大请求量 | 降低运行频率、串行执行、先检查是否其他脚本共用 Key；历史代码未加退避重试，排查时注意单缺陷 `failed` 不中断整批 |
| 真实 Plane 上同一报告重跑不断追加评论、重复建单 | 自托管 Plane 读写时会剥离 `<!-- report-agent:... -->` 注释 marker，`already_recorded` 与“同指纹”分支失效；同时模型自生成的 `signature` 跨运行漂移，只剩标题相似度兜底 | 当前代码已改为确定性 `derive_signature`，并靠 `fp:<fingerprint>` 托管标签 + 本地 `ticket_links` + 标题相似度做多层判重；修改去重逻辑时勿删 marker/fp 标签 |
| 真实模型偶发空输出，CLI 抛 `AttributeError: 'NoneType' object has no attribute 'defects'`（历史 `function_calling`/`json_schema` 版） | 端点偶发不返回 tool call / 无效响应 | 当前 `json_mode` 路径下如再遇空输出，先重跑确认是否模型端点稳定性问题；不要再切回默认 `json_schema` |
| 用 `bug-report-template.md` 当作报告输入，mock 下生成 2 张标题为占位符的工单（如 `OPS-6`/`OPS-7`） | 模板里的 `### 1.` 等占位小节被 mock 规则解析器当成两个缺陷（garbage in → garbage out） | 只把真实缺陷报告/结构化 JSON 喂给 `run`；误建单可 `reject` 或在隔离数据目录下清理对应 DB/mock 文件 |
| `run examples/single_report.txt` 输出 `duplicate_commented` 且 `review_id: null` | 命中了真实 Plane 中已有的同类工单（标题完全一致 similarity=1.00），只追加了复现评论 | 正常行为：重复评论不进入复核队列；想验证新建请换标题不重复的报告 |
| 真实模型抽取 `input_mode: text` 慢（约 9–15 秒/次）；结构化 JSON 输入却“很快” | 只有自由文本/Markdown 才调用大模型；JSON/legacy JSON 直接解析不调模型（即使 `llm_mode: openai`） | 需要验证大模型时喂 `single_report.txt`、`summary_report.md` 等自由文本；查 `/api/health` 的 `llm_mode` 确认 mock 还是真实模型 |

### 5.5 真实模型与真实 Plane 联调记录（2026-12-29 ~ 12-30，非离线测试）

- **真实模型**：历史会话用本机 Qoder 兼容端点与 `api.deepseek.com` 的 `deepseek-flash` 做过联调。结果：本机端点需 tool calling 结构化输出；官方端点 `json_schema` / `function_calling` 均可用、`json_mode` 需提示词含 “JSON” 字样（当前提示词已满足）。端到端实测 `single_report.txt` 约 9s 建 1 单、`summary_report.md` 约 15s 建 3 单、`followup_report.md` 约 11s 建 2 单（真实模型对 followup 的改写标题/签名未命中阈值，未走 `duplicate_commented`；mock 下可命中）。**所有密钥只通过环境变量或本地 `.env` 使用，不得写入文档、日志或测试。**
- **真实 Plane**：用独立项目联调过 `single_defect_zh.json`（修正 `TICKET_DEFAULT_STATE=New` 后 `created: 1`）和 `single_report.txt`（命中历史工单 `duplicate_commented`）。在真实实例上观察到：接口 429 限流、工单正文 HTML 注释 marker 被剥离、状态名不存在 `Backlog`。这些现象直接促成了后续 `fp:*` 标签判重、确定性签名等修复。
- **查看抽取结果的正确方式**（历史会话中反复确认）：`report-agent run` 只打印摘要；完整抽取字段看 `reviews --status pending --json` 取 review id 后 `review-show <id> --json` 的 `snapshot.defect`；建单渲染内容看 `issues --json` 或 mock 存储/Plane 工单正文（大模型原始返回 JSON 不落库，Plane 只展示模板渲染后的工单内容；`duplicate_commented` 不产生 review 快照）。

---

## 6. 验收检查清单

- [ ] `make bootstrap` 成功，两个组件 `.venv` 建立
- [ ] shell 无残留 `PLANE_*` / `TICKET_*` 变量
- [ ] `make test` 全部通过（harness 108 + ticket-adapter 21）
- [ ] `make demo` 7 步输出符合第 3 节预期
- [ ] 手工场景 1–8 按预期通过（重点核对幂等、去重、复核标签切换、模板渲染、退出码）
- [ ] 生成的 HTML 报告可打开且内容完整
- [ ] 未产生真实网络调用、未提交任何密钥

---

## 7. 常见问题排查

> 真实模型/真实 Plane 相关的报错（围栏 JSON、API Key 非 ASCII 连字符、429 限流、`Backlog` 状态缺失、Plane 剥离注释 marker、真实模型重复建单、模板文件误喂等）的详细经过见 5.4 节。

| 现象 | 原因 | 处理 |
|---|---|---|
| `ticket-adapter` 的 `test_settings.py` 断言失败，值既非文件值也非默认值 | shell 残留 `PLANE_*` / `TICKET_*` 导出变量覆盖了测试配置 | 按 1.2 节清理或 `env -u` 后重跑 |
| `make demo` 报 `run 'make bootstrap' first` | 尚未同步依赖 | 执行 `make bootstrap` |
| 建单报 `state not found: 'Backlog'` | 真实 Plane 项目没有名为 Backlog 的状态，或 mock 中状态名不匹配 | `ticket-adapter states list` 核对，改 `TICKET_DEFAULT_STATE` |
| 手工测试结果与 demo 互相干扰 | 共用了默认 `data/report_agent.db` 或 `data/plane_mock.json` | 每次把 `DB_PATH`、`PLANE_MOCK_STORE` 指向独立目录 |
| 明明配置了 mock 却调用了真实模型 | shell 或 `.env` 中设置了 `OPENAI_API_KEY` 且 `LLM_MODE=auto` | 显式 `export LLM_MODE=mock` 或取消 key |
| HTML 报告报 `unknown report template placeholders` | 自定义模板含未知占位符 | 对照 `report.py` 中 `REPORT_PLACEHOLDERS` 修正模板 |
| 复核操作报 `review ... is already approved/rejected` | 复核已决，仅 pending 可操作 | `report-agent reviews` 查看状态 |
| 重复缺陷被判为新建 | fingerprint 不同（testcase/组件/平台/错误短语不同）或标题相似度低于 0.82 且环境字段不兼容 | 检查输入字段与 `DEDUPE_SIMILARITY_THRESHOLD` |
| 单缺陷失败但整批仍继续 | 设计如此：单条异常记为 `action=failed`，不中断同批其他缺陷 | 用 `show <run_id>` 或 HTML 报告“Failures”区查看 `error` |
| 真实模型报 `Invalid JSON ... '```json'` | 端点返回 Markdown 围栏 JSON，旧版 `json_schema` 路径 SDK 提前强校验 | 当前已改 `json_mode` + 去围栏解析；升级到含 `c6ab0f1` 的代码，详见 5.4 |
| 报 `'ascii' codec ... '\u2011' (header 'Authorization')` | API Key 混入非 ASCII 连字符 | 替换为 ASCII `-` 重新导出，详见 5.4 |
| 真实 Plane 报 `429 RATE_LIMIT_EXCEEDED` | 判重时逐缺陷拉全量工单列表、无 429 退避 | 降频/串行/排查共用 Key，详见 5.4 |
| 真实 Plane 重复建单或重复追加评论 | Plane 剥离 HTML 注释 marker + 模型签名漂移 | 当前靠 `derive_signature` + `fp:*` 标签 + 本地存储判重；勿删 marker 与 fp 标签，详见 5.4 |
| `uv pip install dist/*.whl` 报 `No virtual environment found` | 根目录无 `.venv` | 用组件 venv 的 python -m pip、独立 venv 或 `--system` |
| 用模板文件（如 `bug-report-template.md`）跑 `run` 生成占位符工单 | 模板占位小节被 mock 规则解析为缺陷 | 只输入真实报告；误建单用 `reject` 或隔离数据目录清理，详见 5.4 |
| `git` 报 `not a git repository` | 在 `/testCode` 而非 `/testCode/report-agent` 执行 | 先 `cd /testCode/report-agent` |

---

## 8. 测试后清理

```bash
make -C tools/ticket-adapter clean     # 删除 standalone 构建目录与产物
make clean                             # 删除根 data/、.pytest_cache、组件缓存与构建输出
# 仅清理本次手工测试数据（可选，保留 demo 产物时不要执行 make clean）
rm -rf data/manual
```

说明：`make clean` 会删除根 `data/`（含默认 SQLite 与 mock Plane 数据）、`dist/` 等产物；`.venv` 由 `make bootstrap` 管理，如需重建可手动删除后重新 bootstrap。
