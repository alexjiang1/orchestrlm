# OrchestrLM Architecture Overview

## The Philosophy: Why Multi-Agent?

In traditional software development with AI, we rely on a single massive model (like Claude 3.5 Sonnet or GPT-4o) to handle the entire lifecycle: planning, coding, and reviewing. While powerful, this approach has limits:
1. **Context Dilution**: The model forgets the architecture constraints while writing deep logic.
2. **Yes-Man Problem**: A model reviewing its own code rarely spots fundamental logical flaws.
3. **Resource Intensive**: Requires 100B+ parameters to be "good at everything."

**OrchestrLM** solves this by decoupling the roles into multiple specialized small models (7B-32B) running on Apple Silicon.

## Core Components

### 1. The Manager Node (Orchestrator)
The brain of OrchestrLM. It does NOT write code. Its sole purpose is to:
- Understand the user's intent.
- Break down the task into sub-tasks.
- Route the sub-tasks to the appropriate Experts.
- Make the final decision on when a task is complete.

### 2. The Expert Pool
- **ARCHITECT**: A reasoning model (e.g., DeepSeek-R1 32B) that outputs pseudo-code, data structures, and step-by-step plans.
- **CODER**: A coding model (e.g., Qwen 2.5 Coder) that strictly follows the Architect's plan to write Python/JavaScript.
- **REVIEWER**: A logical model (e.g., Gemma 3) that acts as an antagonist, aggressively looking for bugs or security flaws in the Coder's output.
- **EXECUTOR**: A deterministic agent that takes the final, approved code and translates it into physical tool calls (file writes, terminal commands).

### 3. The Tool Layer
OrchestrLM models (except EXECUTOR) operate in a "paper-only" environment during brainstorming. They can *read* files and *search* the web to gather context, but they are forbidden from *writing* or changing state. Only after the Manager reaches a consensus does the EXECUTOR apply the changes.

## Data Flow (SWARM Mode)

1. **User Request**: "Build a React login page."
2. **Manager Dispatch**: Manager sends the request to ARCHITECT and CODER simultaneously.
3. **Parallel Generation**: Both experts generate their proposals.
4. **Fusion Review**: Manager forwards both proposals to REVIEWER to pick the best approach or fuse them.
5. **Execution**: The finalized plan is sent to EXECUTOR, which outputs the exact file modifications.

## MLX Fine-Tuning Integration
Every routing decision made by the Manager is recorded in a JSONL file (`nexus_routing_logs.jsonl`). As you use Nexus, this file grows into a high-quality dataset of "Orchestration Behavior". 
In the future, you can use Apple's MLX framework to LoRA fine-tune a tiny 8B model to become your personalized, highly efficient Manager Node.
