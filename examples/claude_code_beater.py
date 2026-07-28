import requests
import json
import time
import subprocess
import re
import os

OLLAMA_API_URL = "http://localhost:11434/api/generate"

# ==============================================================================
# 🎯 核心配置：Claude Code 狙击手队伍名单 (4 核极客小模型)
# ==============================================================================
ARCHITECT_MODEL = "vibethinker:3b"       # 席位1: 纯逻辑推演 (使用刚才导入的学霸)
CODER_MODEL     = "granite-code:8b"      # 席位2: 工业级写码 (IBM 企业级代码模型)
DEBUGGER_MODEL  = "vibethinker-fc:3b"    # 席位3: 修虫极客 (带机械臂的 VibeThinker 函数调用版)
PM_MODEL        = "phi4"                 # 席位4: 项目经理 (微软端侧文档专家)

MAX_DEBUG_RETRIES = 3  # 最大修复循环次数

def call_ollama(model_name, prompt, system=""):
    print(f"\n[🔄 调度中心] 正在唤醒 {model_name}...")
    start_time = time.time()
    
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "system": system
    }
    
    try:
        response = requests.post(OLLAMA_API_URL, json=payload)
        response.raise_for_status()
        result = response.json().get("response", "")
        elapsed = time.time() - start_time
        print(f"[✅ 完成] {model_name} 耗时: {elapsed:.1f} 秒\n")
        return result
    except Exception as e:
        print(f"[❌ 错误] 调用模型 {model_name} 失败: {e}")
        return ""

def extract_code(text):
    """使用正则提取大模型输出的 python 代码块"""
    pattern = r"```python\s*(.*?)\s*```"
    matches = re.findall(pattern, text, re.DOTALL | re.IGNORECASE)
    if matches:
        return matches[-1] # 取最后一段被认为是最终代码
    return text.replace("```", "") # 兜底

def run_claude_beater_pipeline(user_task):
    print("="*70)
    print("🔥 Claude Code Beater: 终端全自动闭环软件工厂 🔥")
    print("="*70)
    print(f"客户需求: {user_task}\n")
    
    # ---------------------------------------------------------
    # 席位 1：架构师进行需求拆解
    # ---------------------------------------------------------
    sys_architect = "你是一个首席架构师，负责拆解需求，输出纯文本的步骤规划和数据结构设计，绝对不要写具体的代码实现。"
    prompt_1 = f"客户需求：{user_task}\n请给出实现此需求的详细架构设计、边界条件分析和步骤规划。"
    plan_output = call_ollama(ARCHITECT_MODEL, prompt_1, system=sys_architect)
    print("--- 🧠 首席架构师 (VibeThinker) 规划报告 ---")
    print(plan_output[:500] + "...\n(截断显示)...\n")
    
    # ---------------------------------------------------------
    # 席位 2：码农根据架构图写初始代码
    # ---------------------------------------------------------
    sys_coder = "你是一个极度死板但严谨的高级程序员。只根据提供的架构图写Python代码，并用 ```python 包裹你的代码。必须是能够独立运行的完整脚本。"
    prompt_2 = f"架构师规划如下：\n{plan_output}\n请立刻开始写完整的 Python 代码实现。"
    raw_code_output = call_ollama(CODER_MODEL, prompt_2, system=sys_coder)
    
    current_code = extract_code(raw_code_output)
    
    # ---------------------------------------------------------
    # 席位 3：沙盒自动运行与 ReAct 报错自修复 (核心灵魂！)
    # ---------------------------------------------------------
    test_file = "sandbox_test_app.py"
    success = False
    
    for attempt in range(1, MAX_DEBUG_RETRIES + 1):
        print(f"--- 🛠️ 启动第 {attempt} 次沙盒自动化测试 ---")
        
        # 将代码写入本地沙盒文件
        with open(test_file, "w") as f:
            f.write(current_code)
            
        # 尝试在宿主机运行这段代码，捕获报错日志
        process = subprocess.run(["python", test_file], capture_output=True, text=True)
        
        if process.returncode == 0:
            print("🟢 沙盒测试通过！代码零报错运行。")
            print("程序输出结果:\n", process.stdout[:200], "...\n")
            success = True
            break
        else:
            error_log = process.stderr
            print("🔴 沙盒测试失败，捕获到崩溃日志：")
            print(error_log[:300] + "...\n")
            
            # 唤醒修虫师进行代码修复
            sys_debugger = "你是一个专门修Bug的技术极客。我会给你有Bug的代码和报错日志。你必须找出原因，并重新输出用 ```python 包裹的完整修复代码。"
            prompt_3 = f"出错的代码：\n{current_code}\n\n终端报错日志：\n{error_log}\n\n请修复 Bug 并返回完整可运行代码。"
            
            print(f"[🚑 警报] 正在唤醒修虫师 ({DEBUGGER_MODEL}) 分析日志并重构代码...")
            debug_output = call_ollama(DEBUGGER_MODEL, prompt_3, system=sys_debugger)
            current_code = extract_code(debug_output)
            time.sleep(1) # 稍作喘息
            
    # 清理沙盒
    if os.path.exists(test_file):
        os.remove(test_file)

    if not success:
        print("💥 修虫失败次数达到上限，流水线异常终止。")
        return

    # ---------------------------------------------------------
    # 席位 4：产品经理验收与文档输出
    # ---------------------------------------------------------
    sys_pm = "你是一个非技术出身但很懂用户的产品经理，请为最终测试通过的代码写一份极其友好的 Markdown 用户操作手册。"
    prompt_4 = f"最终零报错上线的代码如下：\n{current_code}\n客户的原始需求是：{user_task}\n请写一份漂亮的 README 说明书。"
    readme_output = call_ollama(PM_MODEL, prompt_4, system=sys_pm)
    print("--- 📝 项目经理 (Phi-4) 最终交付文档 ---")
    print(readme_output)
    
    # 交付最终资产
    with open("final_delivered_app.py", "w") as f:
        f.write(current_code)
    with open("FINAL_README.md", "w") as f:
        f.write(readme_output)
        
    print("\n="*70)
    print("🎉 狙击完成！")
    print("已在当前目录生成可直接执行的 final_delivered_app.py 和说明书 FINAL_README.md")

if __name__ == "__main__":
    # 故意刁难的一个测试需求，带业务逻辑，测试沙盒修复能力
    complex_task = "写一个 Python 脚本，生成前 50 个斐波那契数列，然后找出其中所有的质数并打印。如果没找到就打印'无'。"
    run_claude_beater_pipeline(complex_task)
