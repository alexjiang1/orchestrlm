import httpx
import json
import sys

URL = "http://127.0.0.1:8003/v1/chat/completions"
PAYLOAD = {
    "model": "orchestrlm",
    "messages": [
        {"role": "user", "content": "帮我设计并用Python写一个简易的命令行贪吃蛇游戏"}
    ],
    "stream": True
}

def main():
    print("Testing streaming connection to Nexus API Server...")
    try:
        with httpx.Client(trust_env=False, timeout=120.0) as client:
            with client.stream("POST", URL, json=PAYLOAD) as r:
                r.raise_for_status()
                for line in r.iter_lines():
                    if not line.strip():
                        continue
                    if line.startswith("data:"):
                        data_str = line[5:].strip()
                        if data_str == "[DONE]":
                            print("\n[DONE]")
                            break
                        try:
                            data = json.loads(data_str)
                            choices = data.get("choices", [])
                            if choices:
                                delta = choices[0].get("delta", {})
                                content = delta.get("content")
                                if content:
                                    sys.stdout.write(content)
                                    sys.stdout.flush()
                                tool_calls = delta.get("tool_calls")
                                if tool_calls:
                                    print(f"\n[Tool Call Requested]: {tool_calls}")
                        except Exception as e:
                            print(f"\nError decoding JSON: {e} (line: {line})")
    except Exception as e:
        print(f"\nFailed to connect: {e}")

if __name__ == "__main__":
    main()
