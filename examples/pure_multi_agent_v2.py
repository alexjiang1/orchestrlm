import requests
import json
import time

OLLAMA_API_URL = "http://localhost:11434/api/generate"

# 2026年顶尖极致小模型组合
REASONER_MODEL = "vibethinker:3b"     # 纯逻辑大脑（我们刚刚手动导入的极客模型）
CODER_MODEL = "granite-code:8b"       # IBM 企业级代码黑马
MANAGER_MODEL = "phi4"                # 微软端侧文档润色与审查专家 (通常 tag 是 phi4 或 phi4:mini)

def call_ollama(model_name, prompt):
    print(f"\n[🔄 系统] 正在将 {model_name} 加载至显存并开始工作...")
    start_time = time.time()
    
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False 
    }
    
    try:
        response = requests.post(OLLAMA_API_URL, json=payload)
        response.raise_for_status()
        result = response.json().get("response", "")
        elapsed = time.time() - start_time
        print(f"[✅ 完成] {model_name} 输出完毕！耗时: {elapsed:.1f} 秒\n")
        return result
    except Exception as e:
        print(f"[❌ 错误] 调用模型 {model_name} 失败: {e}")
        return ""

def run_2026_advanced_pipeline(user_task):
    print("="*60)
    print("🔥 2026 尖端小模型(SLM)异步协作流水线 (极客版) 🔥")
    print("="*60)
    print(f"用户任务: {user_task}\n")
    
    # --- Agent 1: VibeThinker-3B (硬核逻辑与数学推演) ---
    step1_prompt = f"""
    你是一个顶尖的数学家和算法科学家。
    请针对以下任务，给出最严密的底层数学逻辑、时间复杂度分析和核心解题思路。
    不要写出具体的实现代码，只输出你的思考逻辑。
    任务：{user_task}
    """
    logic_output = call_ollama(REASONER_MODEL, step1_prompt)
    print("--- 🧠 Agent 1 (VibeThinker) 逻辑输出 ---")
    print(logic_output)
    print("-" * 60)
    
    # --- Agent 2: IBM Granite 4.1 8B (企业级代码生成) ---
    step2_prompt = f"""
    你是一个资深的资深系统架构师和程序员。
    请根据下面科学家给出的核心逻辑，编写出具备工业级健壮性、可运行的 Python 代码。
    请只输出代码，并加上详尽的注释。
    科学家的逻辑：
    {logic_output}
    """
    code_output = call_ollama(CODER_MODEL, step2_prompt)
    print("--- 💻 Agent 2 (IBM Granite) 代码输出 ---")
    print(code_output)
    print("-" * 60)
    
    # --- Agent 3: Phi-4-mini (高效审查与人类文档生成) ---
    step3_prompt = f"""
    你是一个对用户极度友好的技术主管（Tech Lead）。
    请审查以下程序员写的代码是否有明显缺陷，并为用户写一份清晰、易读的 Markdown 格式 README 说明书（包含功能简介和如何运行）。
    程序员的代码：
    {code_output}
    """
    final_review = call_ollama(MANAGER_MODEL, step3_prompt)
    print("--- 📝 Agent 3 (Phi-4) 最终审核报告 ---")
    print(final_review)
    print("=" * 60)
    print("🎉 流水线执行完毕！")

if __name__ == "__main__":
    # 您可以随时替换为您感兴趣的复杂算法或逻辑题目
    test_task = "设计一个算法，在一个包含 10 亿个浮点数的无序数组中，快速找出最大的 1000 个数。请从内存受限的角度考虑。"
    run_2026_advanced_pipeline(test_task)
