import asyncio
import json
import os
import time

import httpx

from nexus.config import load_config

async def test_model(client, base_url, api_key, role_name, model_name, system_prompt, test_prompt):
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": model_name,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": test_prompt}
        ],
        "stream": True,
        "max_tokens": 500
    }
    
    start_time = time.time()
    ttft = None
    token_count = 0
    full_text = ""
    
    try:
        async with client.stream("POST", f"{base_url}/chat/completions", headers=headers, json=payload, timeout=60.0) as response:
            if response.status_code != 200:
                print(f"[{role_name}] ❌ API Error: {response.status_code}")
                return
                
            async for line in response.aiter_lines():
                if line.startswith("data: ") and line != "data: [DONE]":
                    if ttft is None:
                        ttft = time.time() - start_time
                    try:
                        data = json.loads(line[6:])
                        if "choices" in data and len(data["choices"]) > 0:
                            delta = data["choices"][0].get("delta", {})
                            if "content" in delta and delta["content"]:
                                full_text += delta["content"]
                                token_count += 1
                    except Exception:
                        pass
                        
    except Exception as e:
        print(f"[{role_name}] ❌ Request failed: {e}")
        return
        
    total_time = time.time() - start_time
    generation_time = total_time - ttft if ttft else 0
    tps = token_count / generation_time if generation_time > 0 else 0
    
    print(f"\n{'='*50}")
    print(f"🚀 Expert: {role_name} (Model: {model_name})")
    print(f"⏱️  Time to First Token (TTFT): {ttft:.3f}s")
    print(f"⚡ Generation Speed: {tps:.1f} tokens/s")
    print(f"⏱️  Total Time: {total_time:.3f}s (Tokens: {token_count})")
    print(f"📝 Output Preview: {full_text[:100]}...")

async def main():
    config = load_config()
    base_url = config.get("cloud_base_url", "http://127.0.0.1:8002/v1")
    api_key = os.environ.get("NEXUS_CLOUD_API_KEY", config.get("cloud_api_key", ""))
    roster = config.get("team_roster", {})
    
    print(f"Starting benchmark against API: {base_url}")
    print(f"Total Experts to test: {len(roster)}")
    
    test_prompt = "请用50个字简短介绍一下你自己。"
    
    async with httpx.AsyncClient() as client:
        for role, details in roster.items():
            model_name = details.get("model_name")
            sys_prompt = details.get("system_prompt", "你是一个AI助手。")
            await test_model(client, base_url, api_key, role, model_name, sys_prompt, test_prompt)
            
if __name__ == "__main__":
    asyncio.run(main())
