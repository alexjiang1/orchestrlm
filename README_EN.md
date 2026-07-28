<p align="center">
  <img src="https://img.shields.io/badge/OrchestrLM-v0.2.0-185FA5?style=for-the-badge" alt="OrchestrLM"/>
</p>

<h1 align="center">OrchestrLM</h1>
<p align="center"><strong>Model-native, protocol-first, local-first multi-model orchestration gateway</strong></p>

<p align="center">
  <a href="README.md">中文</a> | English
</p>

<p align="center">
  <img src="https://img.shields.io/badge/License-MIT-green.svg?style=flat-square" alt="MIT License"/>
  <img src="https://img.shields.io/badge/Python-3.10+-blue.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/API-OpenAI_Compatible-412991.svg?style=flat-square" alt="OpenAI Compatible"/>
  <img src="https://img.shields.io/badge/Runtime-Ollama-black.svg?style=flat-square" alt="Ollama"/>
  <img src="https://img.shields.io/badge/Framework-FastAPI-009688.svg?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"/>
</p>

OrchestrLM is an open-source **model-native multi-model orchestration gateway**. Rather than introducing another agent application framework, it exposes heterogeneous local and cloud models as one OpenAI-compatible virtual model while preserving native reasoning, streaming, and tool-call semantics where supported.

It is optimized for Apple Silicon and Ollama while retaining a portable Python/FastAPI architecture.

## Positioning: not another LangChain or AutoGen

LangChain focuses on composing agent applications from models, tools, prompts, and middleware. AutoGen focuses on agents, teams, messaging, and reusable multi-agent patterns. OrchestrLM operates closer to the model gateway and control-plane layer:

1. Preserve provider-native reasoning, streaming, and `tool_calls` instead of redefining them behind a framework-specific tool DSL.
2. Route work across models with different capabilities, costs, and deployment locations under bounded steps, concurrency, timeouts, and failures.
3. Present one `orchestrlm` model endpoint to IDEs, CLIs, Web UIs, LangChain, AutoGen, or any OpenAI-compatible client.
4. Separate model proposals from execution authority: internal experts receive sandboxed read-only tools, while mutating client tools are returned as standard `tool_calls` for client-side execution.
5. Emit typed orchestration events without mixing internal state into ordinary answer content.

## Highlights

- `auto`, `single`, and `orchestrated` response modes
- Dynamic routing across specialized experts
- End-to-end token streaming for direct model responses
- Typed dispatch, expert status, answer, and tool-call events
- Safe program-generated reasoning summaries; raw hidden reasoning is never forwarded
- Ollama and OpenAI-compatible cloud providers
- Provider-native tool-call parsing, bounded internal read-tool loops, and client-owned tool delegation
- Workspace-bounded internal read-only tools
- Loopback-only defaults, redacted configuration, explicit remote authentication
- Real-time Web dashboard and task telemetry

## Quick start

Requirements:

- Python 3.10+
- Ollama for local models
- macOS, Linux, or Windows; Apple Silicon is the primary optimized target

```bash
git clone https://github.com/alexjiang1/orchestrlm.git
cd orchestrlm
bash scripts/setup.sh
```

Or install manually:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -e .
cp config/nexus_config.example.json nexus_config.json
cp .env.example .env
chmod 600 nexus_config.json .env
```

The Python import package remains `nexus` in v0.2 for compatibility:

```bash
python -m nexus.server
```

- Web UI: `http://127.0.0.1:8003`
- OpenAI-compatible API: `http://127.0.0.1:8003/v1`
- Health check: `http://127.0.0.1:8003/healthz`

## API example

```bash
curl -N http://127.0.0.1:8003/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "orchestrlm",
    "stream": true,
    "response_mode": "orchestrated",
    "reasoning": {
      "enabled": true,
      "effort": "medium",
      "visible": true
    },
    "messages": [{"role": "user", "content": "Review a FastAPI service security boundary"}]
  }'
```

`reasoning.visible=true` is a client request. The server must also allow `reasoning_summary_allowed` before a safe summary is emitted.

## Security

These local files may contain secrets, prompts, or user task data and are excluded from Git:

```text
.env
nexus_config.json
*.jsonl
*.log
.workbuddy/
```

For v0.2 compatibility, environment variables retain the `NEXUS_` prefix:

```bash
export NEXUS_CLOUD_BASE_URL="https://api.example.com/v1"
export NEXUS_CLOUD_API_KEY="..."
```

The service listens on `127.0.0.1` by default. Before remote exposure, configure at least:

```bash
export NEXUS_HOST="0.0.0.0"
export NEXUS_API_KEY="a-long-random-token"
export NEXUS_ADMIN_TOKEN="another-long-random-token"
export NEXUS_CORS_ORIGINS="https://your-trusted-client.example"
```

Do not expose the service directly without authentication and an appropriate network boundary.

## Tool calling: inherit model capability, retain orchestration responsibility

OrchestrLM does not replace provider-native Tool Calling with its own DSL. Models produce calls from client-provided names, descriptions, and JSON Schemas. OrchestrLM controls which model receives which tools, normalizes provider differences, bounds tool rounds, and decides whether execution is server-owned or client-owned.

```text
Effective tool capability = model Tool Calling capability
                          × granted tool set
                          × provider protocol fidelity
                          × execution environment and permissions
                          × result reinjection and multi-round closure
                          × timeout, approval, audit, and safety policy
```

The model determines whether it can select and populate a tool correctly. The orchestration layer determines what it may call, where it runs, and how failures converge.

Current boundaries:

- Internal experts can use `read_file`, `list_directory`, and `search_code`; OrchestrLM executes them inside a workspace sandbox and reinjects results.
- EXECUTOR can receive client-provided tool definitions and returns model-generated `tool_calls` to the client. Unknown or mutating client tools are not executed by the server.
- `max_tool_rounds` bounds internal loops.
- Client tools are not yet passed through the `single` / `DIRECT` paths; `tool_choice` is accepted but not fully forwarded; provider token streaming while tools are enabled still needs completion.

## OpenAI-compatible scope

The current implementation covers a commonly used Chat Completions subset: `messages`, streaming, `tools` / `tool_calls`, and the custom `response_mode`, `reasoning`, and `nexus_event` extensions. `temperature`, `max_tokens`, and `tool_choice` are accepted by the request model but are not yet fully forwarded to upstream providers. The project does not claim compatibility with every OpenAI endpoint or parameter.

## Development

```bash
python -m pip install -e ".[dev]"
ruff check nexus tests scripts
mypy nexus
pytest --cov=nexus --cov-report=term-missing --cov-fail-under=50
python -m compileall -q nexus tests scripts
bash -n scripts/setup.sh
```

## Roadmap

- [x] OpenAI-compatible FastAPI gateway
- [x] Direct and orchestrated response modes
- [x] Token-level streaming
- [x] Ollama and cloud providers
- [x] Safe reasoning summaries and typed orchestration events
- [x] Redacted configuration, task isolation, and read-only tool sandbox
- [x] Provider-native `tool_calls` parsing, internal read-tool loops, and client tool delegation
- [ ] Pass client tools through `single` / `DIRECT` mode
- [ ] Fully forward and verify `tool_choice`, `temperature`, and `max_tokens`
- [ ] Add token/tool-call delta streaming and cross-provider consistency tests for tool-enabled requests
- [ ] Add model capability profiles, capability-aware routing, policy approval, idempotency keys, and fine-grained tool audit
- [ ] Broader provider simulation tests and coverage
- [ ] Stable public Python API and package-name migration
- [ ] Reproducible multi-model benchmarks
- [ ] Production-ready MLX Manager fine-tuning workflow

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT License](LICENSE)
