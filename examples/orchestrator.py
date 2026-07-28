import requests
import json
import time

OLLAMA_API_URL = "http://localhost:11434/api/generate"

def query_ollama(model_name, prompt):
    """
    通过 Ollama API 调用指定模型。
    Ollama 的机制是，如果在调用一个新的 model_name，它会自动将显存中旧的模型卸载，并将新模型冷启动加载进显存。
    这完美符合我们“时间换空间”的流水线思路。
    """
    print(f"\n[System] 正在加载并调用模型: {model_name} (这可能需要几秒钟冷启动)...")
    start_time = time.time()
    
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False
    }
    
    response = requests.post(OLLAMA_API_URL, json=payload)
    
    if response.status_code == 200:
        elapsed = time.time() - start_time
        result = response.json().get('response', '')
        print(f"[System] 模型 {model_name} 运行完成，耗时: {elapsed:.2f} 秒")
        return result
    else:
        raise Exception(f"调用 Ollama 失败: {response.text}")

def medical_decision_pipeline(patient_record):
    print("=== 开始多智能体医疗决策流水线 ===")
    
    # 1. 信息提取：用通用能力强的小模型结构化病历
    print("\n--- 步骤 1: 症状提取 ---")
    extractor_model = "qwen2.5" # 假设使用 qwen2.5-7b
    prompt_1 = f"请提取以下病历中的关键症状、化验异常值和过敏史，以 JSON 格式输出：\n{patient_record}"
    structured_data = query_ollama(extractor_model, prompt_1)
    print("提取结果:\n", structured_data)
    
    # 2. 逻辑推演：用深思熟虑的推理模型进行鉴别诊断
    print("\n--- 步骤 2: 病理推演 ---")
    diagnostician_model = "deepseek-r1:7b" 
    prompt_2 = f"基于以下提取的结构化病历数据：\n{structured_data}\n\n请使用思维链(Chain of Thought)逐步推理，给出最可能的3种鉴别诊断，并说明逻辑理由。"
    diagnosis_reasoning = query_ollama(diagnostician_model, prompt_2)
    print("推演结果:\n", diagnosis_reasoning)
    
    # 3. 最终报告润色：用同理心强、表达自然的小模型输出报告
    print("\n--- 步骤 3: 医患报告生成 ---")
    communicator_model = "llama3.1"
    prompt_3 = f"基于以下医学推理结果：\n{diagnosis_reasoning}\n\n请用通俗易懂、具有人文关怀的口吻，为患者家属写一份病情分析说明书。"
    final_report = query_ollama(communicator_model, prompt_3)
    
    print("\n=== 最终报告 ===")
    print(final_report)

if __name__ == "__main__":
    sample_patient_record = "患者男，45岁，主诉右上腹痛痛持续3天，伴发热，体温38.5度。查体：巩膜轻度黄染，墨菲氏征阳性。实验室检查：WBC 12.5 x 10^9/L，ALT 120 U/L，AST 95 U/L，总胆红素 35 umol/L。患者有青霉素过敏史。"
    medical_decision_pipeline(sample_patient_record)
