<p align="center">
  <img src="https://img.shields.io/badge/OrchestrLM-v0.2.0-185FA5?style=for-the-badge" alt="OrchestrLM"/>
</p>

<h1 align="center">OrchestrLM</h1>
<p align="center"><strong>Local-first multi-model orchestration with safe streaming</strong></p>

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

OrchestrLM is an open-source, local-first LLM orchestrator that routes requests across local and cloud models through a unified OpenAI-compatible API. It supports direct single-model responses, multi-agent orchestration, true token streaming, tool calls, and safe reasoning summaries without exposing raw chain-of-thought.

It is optimized for Apple Silicon and Ollama while retaining a portable Python/FastAPI architecture.

## Highlights

- `auto`, `single`, and `orchestrated` response modes
- Dynamic routing across specialized experts
- End-to-end token streaming for direct model responses
- Typed dispatch, expert status, answer, and tool-call events
- Safe program-generated reasoning summaries; raw hidden reasoning is never forwarded
- Ollama and OpenAI-compatible cloud providers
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

## OpenAI-compatible scope

The current implementation covers the commonly used Chat Completions subset, including `messages`, streaming, tools, `temperature`, and `max_tokens`. It adds `response_mode`, `reasoning`, and `nexus_event` extensions. It does not claim complete compatibility with every OpenAI endpoint or parameter.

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
- [ ] Broader provider simulation tests and coverage
- [ ] Stable public Python API and package-name migration
- [ ] Reproducible multi-model benchmarks
- [ ] Production-ready MLX Manager fine-tuning workflow

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT License](LICENSE)
