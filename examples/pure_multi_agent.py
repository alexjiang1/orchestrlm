import requests
import json
import time

# 配置本地 Ollama API 地址
OLLAMA_API_URL = "http://localhost:11434/api/generate"

# 我们在计划中选定的三个原生支持的小模型
REASONER_MODEL = "deepseek-r1:7b"     # 负责打草稿、出逻辑
CODER_MODEL = "qwen2.5-coder:7b"      # 负责写代码
MANAGER_MODEL = "qwen2.5:7b"          # 负责审查和总结输出

def call_ollama(model_name, prompt):
    """
    核心调用函数。向 Ollama 发送请求。
    利用 Ollama 自带的模型置换机制，实现“时间换空间”。
    """
    print(f"\n[🔄 系统] 正在将 {model_name} 加载至显存并开始思考...")
    start_time = time.time()
    
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False # 为了今晚快速跑通，这里用非流式，等待一次性返回结果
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

def run_programming_pipeline(user_task):
    """
    运行编程场景的多模型协作流水线
    """
    print("="*50)
    print("🚀 极致小模型协作流水线启动 (纯 Python 版)")
    print("="*50)
    print(f"用户任务: {user_task}\n")
    
    # ---------------------------------------------------------
    # 第一步：唤醒大脑 (DeepSeek-R1) 进行逻辑推导
    # ---------------------------------------------------------
    step1_prompt = f"""
    你现在是一个顶尖的算法架构师。
    请针对以下编程任务，不要写具体代码，而是利用你的 <think> 模式给出详细的伪代码、时间复杂度分析和核心算法逻辑：
    任务：{user_task}
    """
    reasoning_output = call_ollama(REASONER_MODEL, step1_prompt)
    print("--- Agent 1 (DeepSeek) 逻辑输出 ---")
    print(reasoning_output)
    print("-" * 50)
    
    # ---------------------------------------------------------
    # 第二步：唤醒代码生成器 (Qwen2.5-Coder)
    # ---------------------------------------------------------
    step2_prompt = f"""
    你是一个资深的程序员，精通各类语言。
    请根据下面架构师给出的核心逻辑和伪代码，编写出高质量、可运行的 Python 代码。
    请只输出代码，并加上必要的注释。
    架构师逻辑：
    {reasoning_output}
    """
    code_output = call_ollama(CODER_MODEL, step2_prompt)
    print("--- Agent 2 (Qwen Coder) 代码输出 ---")
    print(code_output)
    print("-" * 50)
    
    # ---------------------------------------------------------
    # 第三步：唤醒项目经理 (Qwen2.5) 进行 Review 并输出最终版
    # ---------------------------------------------------------
    step3_prompt = f"""
    你是一个技术主管(Tech Lead)。
    请审查以下程序员写的代码，确认有没有明显的语法错误。
    然后，为这段代码写一个简短的 Markdown 格式的 README 文档说明（包含功能简介和运行方式）。
    程序员的代码：
    {code_output}
    """
    final_review = call_ollama(MANAGER_MODEL, step3_prompt)
    print("--- Agent 3 (Qwen Manager) 最终报告 ---")
    print(final_review)
    print("=" * 50)
    print("🎉 流水线执行完毕！")

if __name__ == "__main__":
    # 今晚您可以修改这个测试任务
    test_task = "实现一个能自动解数独（Sudoku）的算法，要求用到回溯法（Backtracking）。"
    run_programming_pipeline(test_task)
