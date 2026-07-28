#!/usr/bin/env python3
"""
MLX Dataset Exporter for OrchestrLM Manager Node
Converts nexus_routing_logs.jsonl into Apple MLX LoRA fine-tuning format (train.jsonl, valid.jsonl).
"""

import json
import os
import random
import sys


def export_dataset(
    log_path: str = "nexus_routing_logs.jsonl",
    output_dir: str = "mlx_dataset",
    train_ratio: float = 0.85
):
    if not os.path.exists(log_path):
        print(f"❌ Error: Routing log file '{log_path}' not found.")
        sys.exit(1)

    os.makedirs(output_dir, exist_ok=True)
    samples = []

    with open(log_path, encoding="utf-8") as f:
        for line_num, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                context = item.get("context", [])
                expected_json = item.get("expected_json", {})
                
                user_content = "当前的【任务上下文进度】如下：\n" + "\n".join(context) + "\n\n请输出下一步路由调度的 JSON："
                assistant_content = json.dumps(expected_json, ensure_ascii=False, indent=2)
                
                sample = {
                    "messages": [
                        {
                            "role": "system",
                            "content": "你是一个具备顶级智商(IQ)和极高情商(EQ)的全局门控中枢（General Gating Manager）。"
                        },
                        {
                            "role": "user",
                            "content": user_content
                        },
                        {
                            "role": "assistant",
                            "content": f"```json\n{assistant_content}\n```"
                        }
                    ]
                }
                samples.append(sample)
            except Exception as e:
                print(f"⚠️ Warning: Skipped line {line_num} due to parse error: {e}")

    if not samples:
        print("⚠️ Warning: No valid training samples extracted.")
        return

    random.seed(42)
    random.shuffle(samples)

    split_idx = int(len(samples) * train_ratio)
    train_samples = samples[:split_idx]
    valid_samples = samples[split_idx:]

    train_path = os.path.join(output_dir, "train.jsonl")
    valid_path = os.path.join(output_dir, "valid.jsonl")

    with open(train_path, "w", encoding="utf-8") as f:
        for s in train_samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    with open(valid_path, "w", encoding="utf-8") as f:
        for s in valid_samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    print("🎉 MLX Dataset Export Complete!")
    print(f"   - Total Samples: {len(samples)}")
    print(f"   - Train Set: {len(train_samples)} -> {train_path}")
    print(f"   - Valid Set: {len(valid_samples)} -> {valid_path}")
    print("\n💡 Run MLX LoRA Fine-Tuning with:")
    print(f"   mlx_lm.lora --model mlx-community/Qwen2.5-7B-Instruct-4bit --data {output_dir} --train")

if __name__ == "__main__":
    export_dataset()
