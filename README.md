<p align="center">
  <img src="https://img.shields.io/badge/OrchestrLM-v0.2.0-185FA5?style=for-the-badge" alt="OrchestrLM"/>
</p>

<h1 align="center">OrchestrLM</h1>
<p align="center"><strong>本地优先、安全流式的多模型智能编排器</strong></p>

<p align="center">
  中文 | <a href="README_EN.md">English</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/License-MIT-green.svg?style=flat-square" alt="MIT License"/>
  <img src="https://img.shields.io/badge/Python-3.10+-blue.svg?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+"/>
  <img src="https://img.shields.io/badge/API-OpenAI_Compatible-412991.svg?style=flat-square" alt="OpenAI Compatible"/>
  <img src="https://img.shields.io/badge/Runtime-Ollama-black.svg?style=flat-square" alt="Ollama"/>
  <img src="https://img.shields.io/badge/Framework-FastAPI-009688.svg?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI"/>
</p>

OrchestrLM 是一个开源的 local-first LLM orchestrator，用统一的 OpenAI-compatible API 在本地模型与云端模型之间完成请求路由。它支持单模型直答、多智能体编排、真正的 Token 流式输出、工具调用，以及不暴露原始思维链的安全推理摘要。

它优先面向 Apple Silicon 与 Ollama，同时保持标准 Python/FastAPI 架构，不把运行环境限制在 macOS。

## 核心能力

- **单模型与多模型分流**：`auto`、`single`、`orchestrated` 三种响应模式。
- **动态专家路由**：Manager 根据任务类型选择 GENERAL、ARCHITECT、CODER、REVIEWER、DEBUGGER、PM 或 EXECUTOR。
- **端到端流式输出**：单模型路径可将上游 Token 增量转换为 OpenAI Chat Completions SSE。
- **结构化编排事件**：调度、专家开始、专家完成、答案增量和工具调用使用独立事件。
- **安全推理展示**：模型内部推理默认开启、对用户默认隐藏；仅在客户端请求且服务端允许时展示程序生成的阶段摘要，绝不透传原始 chain-of-thought。
- **本地与云端模型**：支持 Ollama，以及 OpenAI-compatible 云端接口。
- **工具安全边界**：内部工具只读、限制在项目工作区；客户端提供的写入类工具由客户端执行。
- **安全默认值**：默认只监听回环地址，配置接口脱敏，远程开放需显式设置 Token 和可信 CORS 来源。
- **Web 控制台**：实时查看任务调度、专家状态、答案流和遥测记录。

## 架构

```mermaid
flowchart LR
    Client[IDE / CLI / Web UI] --> Gateway[FastAPI gateway]
    Gateway --> Mode{Response mode}
    Mode -->|single| General[Direct model]
    Mode -->|orchestrated| Manager[Manager router]
    Manager --> Experts[Expert pool]
    General --> Stream[OpenAI-compatible stream]
    Experts --> Stream
    Stream --> Client
```

编排模式中的典型事件：

```text
dispatch -> expert_started -> reasoning_delta? -> answer_delta -> expert_completed -> final
```

其中 `reasoning_delta` 只能承载安全阶段摘要，不能承载模型原始隐藏推理。

## 快速开始

### 前置要求

- Python 3.10+
- Ollama（使用本地模型时）
- macOS、Linux 或 Windows；Apple Silicon 是主要优化场景

### 安装

```bash
git clone https://github.com/alexjiang1/orchestrlm.git
cd orchestrlm
bash scripts/setup.sh
```

也可以手动安装：

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -e .
cp config/nexus_config.example.json nexus_config.json
cp .env.example .env
chmod 600 nexus_config.json .env
```

当前 Python 导入包仍为 `nexus`，以保持 v0.2 兼容：

```bash
python -m nexus.server
```

服务默认地址：

- Web UI：`http://127.0.0.1:8003`
- OpenAI-compatible API：`http://127.0.0.1:8003/v1`
- Health check：`http://127.0.0.1:8003/healthz`

### 准备本地模型

默认配置使用以下 Ollama 模型，可按设备能力修改：

```bash
ollama pull qwen3:8b
ollama pull qwen3:30b-a3b
ollama pull deepseek-r1:32b
ollama pull gemma3:27b
```

## API 示例

### 普通响应

```bash
curl http://127.0.0.1:8003/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "orchestrlm",
    "response_mode": "auto",
    "messages": [{"role": "user", "content": "解释这个项目的架构"}]
  }'
```

### 流式响应与安全推理摘要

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
    "messages": [{"role": "user", "content": "审查一个 FastAPI 服务的安全边界"}]
  }'
```

`reasoning.visible=true` 只是客户端请求；服务端还必须启用 `reasoning_summary_allowed`，才会返回安全摘要。

## 配置与安全

复制模板后编辑本地配置：

```bash
cp config/nexus_config.example.json nexus_config.json
cp .env.example .env
```

以下文件包含本地密钥、提示词或运行数据，已被 `.gitignore` 排除，不应提交：

```text
.env
nexus_config.json
*.jsonl
*.log
.workbuddy/
```

密钥优先使用环境变量注入。为兼容 v0.2，环境变量暂时保留 `NEXUS_` 前缀：

```bash
export NEXUS_CLOUD_BASE_URL="https://api.example.com/v1"
export NEXUS_CLOUD_API_KEY="..."
```

默认服务仅监听 `127.0.0.1`。如果需要对局域网或公网开放，至少设置：

```bash
export NEXUS_HOST="0.0.0.0"
export NEXUS_API_KEY="a-long-random-token"
export NEXUS_ADMIN_TOKEN="another-long-random-token"
export NEXUS_CORS_ORIGINS="https://your-trusted-client.example"
```

不要在没有认证和网络边界保护的情况下直接暴露服务。

## OpenAI-compatible 范围

当前实现覆盖常用的 Chat Completions 子集：

- `messages`
- `stream`
- `tools` / `tool_calls`
- `temperature`
- `max_tokens`
- 自定义 `response_mode`
- 自定义 `reasoning`
- 自定义 `nexus_event` 编排扩展

项目不宣称完整实现 OpenAI API 的全部参数与端点。

## 开发与验证

```bash
python -m pip install -e ".[dev]"
ruff check nexus tests scripts
mypy nexus
pytest --cov=nexus --cov-report=term-missing --cov-fail-under=50
python -m compileall -q nexus tests scripts
bash -n scripts/setup.sh
```

CI 在 macOS 和 Python 3.13 环境执行 lint、类型检查及测试覆盖率门禁。

## 项目结构

```text
orchestrlm/
├── config/                   # 无密钥配置模板
├── docs/                     # 架构文档
├── examples/                 # 历史原型和调用示例
├── nexus/                    # v0.2 兼容 Python 包
│   ├── client.py             # Ollama / OpenAI-compatible 客户端
│   ├── config.py             # 配置校验、脱敏与原子保存
│   ├── manager.py            # 有界编排状态机
│   ├── router.py             # 路由决策模型与解析
│   ├── server.py             # FastAPI 网关
│   ├── tasks.py              # 任务隔离与取消
│   └── tools.py              # 沙箱内只读工具
├── scripts/                  # 安装与数据导出脚本
├── tests/                    # 自动化测试
└── web/index.html            # Web 控制台
```

## 路线图

- [x] OpenAI-compatible FastAPI 网关
- [x] 单模型与多模型响应模式
- [x] Token 级流式输出
- [x] Ollama 与云端模型接入
- [x] 安全推理摘要与结构化编排事件
- [x] 配置脱敏、任务隔离和只读工具沙箱
- [ ] 扩充 Provider 模拟测试与覆盖率
- [ ] 发布稳定的 Python API 与迁移后的包命名
- [ ] 增加可复现的多模型 Benchmark
- [ ] 完善 MLX Manager 微调流程

## 贡献

欢迎提交 Issue 和 Pull Request。开始前请阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。

## License

本项目基于 [MIT License](LICENSE) 开源。
