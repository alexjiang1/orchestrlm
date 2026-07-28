# OrchestrLM Architecture Overview

## Positioning: a Model-Native Orchestration Gateway

OrchestrLM is not intended to be a general agent application framework, a tool integration marketplace, or a distributed agent runtime. LangChain-style harnesses and AutoGen-style agent teams can sit above it as clients. OrchestrLM sits closer to the model gateway and control-plane layer and focuses on:

1. exposing heterogeneous local and cloud models as one OpenAI-compatible virtual model;
2. selecting direct, serial, or parallel/review execution without forcing the client to understand the topology;
3. preserving provider-native streaming, reasoning controls, and Tool Calling semantics where supported;
4. bounding model-driven orchestration with validated decisions, allowlists, timeouts, concurrency limits, cancellation, and telemetry;
5. separating model tool proposals from execution authority.

Multi-model collaboration is a means, not the product boundary. A single capable model should answer directly; multiple specialists are used only when independent generation, review, or role separation is expected to improve the result.

## Core Components

### 1. The Manager Node (Orchestrator)
The brain of OrchestrLM. It does NOT write code. Its sole purpose is to:
- Understand the user's intent.
- Break down the task into sub-tasks.
- Route the sub-tasks to the appropriate Experts.
- Make the final decision on when a task is complete.

### 2. The Expert Pool
- **ARCHITECT**: A reasoning-oriented model that produces system designs, boundaries, and implementation plans.
- **CODER**: A coding-oriented model that produces maintainable, testable implementation proposals.
- **REVIEWER**: An independent model that checks correctness, security, performance, and maintainability.
- **EXECUTOR**: A configured model role that translates reviewed instructions into client-provided tool calls. It proposes calls but does not execute client-owned mutations inside OrchestrLM.

### 3. The Tool Boundary

OrchestrLM relies on each upstream model's native Tool Calling ability to choose a tool and produce structured arguments. The orchestrator does not make a weak model good at tool selection; it supplies the surrounding control plane that a model cannot provide by itself.

- **Internal read-only tools** are registered by OrchestrLM, executed server-side inside the workspace sandbox, bounded by size/result/round limits, and reinjected as `tool` messages.
- **Client-owned tools** are provided in the incoming OpenAI-compatible request. EXECUTOR may propose standard `tool_calls`, but OrchestrLM returns them to the client instead of executing unknown or mutating operations.
- **The orchestrator remains responsible for governance**: tool visibility per expert, provider normalization, permissions, loop limits, cancellation, timeouts, audit events, and deciding when control returns to the client.

This means effective tool capability is a composition of model capability, granted schemas, protocol fidelity, execution environment, result reinjection, and policy. It is not created by the orchestrator, but it is also not equal to the model's capability in isolation.

Current implementation limitation: client tools are routed through the orchestrated EXECUTOR path. Direct/single-mode client tool passthrough, complete `tool_choice`/sampling parameter forwarding, and tool-enabled token-level streaming remain roadmap work.

## Data Flow (SWARM Mode)

1. **User Request**: "Build a React login page."
2. **Manager Dispatch**: Manager sends the request to ARCHITECT and CODER simultaneously.
3. **Parallel Generation**: Both experts generate their proposals.
4. **Fusion Review**: Manager forwards both proposals to REVIEWER to pick the best approach or fuse them.
5. **Execution**: The finalized plan is sent to EXECUTOR, which outputs the exact file modifications.

## MLX Fine-Tuning Integration
Every routing decision made by the Manager is recorded in a JSONL file (`nexus_routing_logs.jsonl`). As you use Nexus, this file grows into a high-quality dataset of "Orchestration Behavior". 
In the future, you can use Apple's MLX framework to LoRA fine-tune a tiny 8B model to become your personalized, highly efficient Manager Node.
