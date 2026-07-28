import asyncio
import httpx
import json

LOCAL_OLLAMA_URL = "http://localhost:11434/api/generate"

async def call_llm(model, sys_prompt, prompt):
    payload = {"model": model, "prompt": prompt, "system": sys_prompt, "stream": False}
    print(f"\n[🚀 唤醒小模型] {model} 正在思考...")
    async with httpx.AsyncClient(timeout=300) as client:
        try:
            resp = await client.post(LOCAL_OLLAMA_URL, json=payload)
            resp.raise_for_status()
            return resp.json().get("response", "")
        except Exception as e:
            return f"Error: {e}"

async def run_swarm_poc(task):
    print(f"=== 🐺 狼群战术演示 (Swarm POC) ===")
    print(f"【目标任务】: {task}\n")
    
    # Phase 1: Generator (背靠背盲写)
    sys_coder = "你是一个极客程序员。只输出代码，禁止废话。"
    
    print(">>> ⚔️ Phase 1: 兵分两路，背靠背盲写")
    task1 = call_llm("phi4:latest", sys_coder, task)
    task2 = call_llm("phi4:latest", sys_coder, task)
    
    draft1, draft2 = await asyncio.gather(task1, task2)
    
    print("\n--- 草稿 A (Phi-4 Instance 1) ---")
    print(draft1[:300] + "...\n")
    print("--- 草稿 B (Phi-4 Instance 2) ---")
    print(draft2[:300] + "...\n")
    
    # Phase 2: Discriminator (严厉审查与融合)
    print(">>> ⚔️ Phase 2: 审判长介入 (Discriminator Fusion)")
    sys_critic = "你是一个极其严厉的顶级 CTO。你的任务是审查两份草稿，挑出漏洞，并吸取两者的优点，重构出最完美的代码版本。"
    critic_prompt = f"任务需求：{task}\n\n草稿A:\n{draft1}\n\n草稿B:\n{draft2}\n\n请进行严厉点评，并给出最终完美的融合代码。"
    
    final_result = await call_llm("phi4:latest", sys_critic, critic_prompt)
    
    print("\n=== 🏆 狼群最终产出 (Final CR1) ===")
    print(final_result)
    
    with open("swarm_result.md", "w") as f:
        f.write(f"# Swarm 狼群协同产出\n\n## 任务\n{task}\n\n## 最终融合版本\n{final_result}")

if __name__ == "__main__":
    task = "编写一个带 Redis 缓存机制的 Python 装饰器，要求考虑到并发竞争(Cache Stampede)问题并进行防御。"
    asyncio.run(run_swarm_poc(task))
