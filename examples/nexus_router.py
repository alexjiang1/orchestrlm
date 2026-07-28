import requests
import json
import time
import subprocess
import os

OLLAMA_API_URL = "http://localhost:11434/api/generate"

# ==============================================================================
# 🎯 终极配置：动态路由多智能体架构 (OrchestrLM)
# ==============================================================================
MANAGER_MODEL   = "qwen2.5-coder:7b"     # 扮演 Nexus 的中控调度员，负责分发任务
ARCHITECT_MODEL = "vibethinker:3b"       # 席位1: 纯逻辑推演 (学霸)
CODER_MODEL     = "granite-code:8b"      # 席位2: 工业级写码
DEBUGGER_MODEL  = "vibethinker-fc:3b"    # 席位3: 沙盒修虫极客
PM_MODEL        = "phi4"                 # 席位4: 项目经理

def call_ollama(model_name, prompt, system="", json_format=False):
    payload = {
        "model": model_name,
        "prompt": prompt,
        "stream": False,
        "system": system
    }
    if json_format:
        payload["format"] = "json"
        
    try:
        response = requests.post(OLLAMA_API_URL, json=payload)
        response.raise_for_status()
        return response.json().get("response", "")
    except Exception as e:
        print(f"[❌ 错误] 调用模型 {model_name} 失败: {e}")
        return ""

def extract_code(text):
    import re
    pattern = r"```python\s*(.*?)\s*```"
    matches = re.findall(pattern, text, re.DOTALL | re.IGNORECASE)
    if matches:
        return matches[-1]
    return text.replace("```", "")

# ---------------------------------------------------------
# 大模型状态机：Manager 系统指令
# ---------------------------------------------------------
MANAGER_SYSTEM_PROMPT = """你是一个高级的 AI 软件工厂厂长（Manager Node）。
你的手下有 4 个部门：
1. "ARCHITECT" (架构师)：负责将模糊的用户需求拆解为纯文字的算法步骤。
2. "CODER" (程序员)：负责把架构师的文字步骤翻译成具体的 Python 代码。
3. "DEBUGGER" (修虫师)：负责分析在终端沙盒里运行报错的代码和日志，并重写修复代码。
4. "PM" (项目经理)：在代码完全通过测试后，负责写 Markdown 说明书。

工作规则：
- 你每次必须根据当前的【任务上下文进度】决定把下一步任务分派给哪个部门。
- 如果用户刚提出需求，首先必须派给 ARCHITECT。
- 如果收到了 ARCHITECT 的规划，必须派给 CODER 写代码。
- 如果 CODER 写完了代码，必须告诉沙盒去执行（输出 next_agent: "SANDBOX"）。
- 如果你在上下文中看到了【沙盒报错日志】，必须派给 DEBUGGER。
- 如果你在上下文中看到了【沙盒测试通过】，必须派给 PM。
- 如果 PM 提交了说明书，任务彻底完成（输出 next_agent: "FINISH"）。

你必须且只能输出严格的 JSON 格式，如下：
{
  "thought": "用一句简短的话说明你现在的思考逻辑和决策原因",
  "next_agent": "ARCHITECT 或 CODER 或 SANDBOX 或 DEBUGGER 或 PM 或 FINISH",
  "payload": "给下一个 Agent 的具体指令要求或上下文组合"
}
绝对不要输出任何其他内容。
"""

def run_nexus_pipeline(user_task):
    print("="*80)
    print("🐙 OrchestrLM: LLM 驱动的动态多智能体流水线点火 🐙")
    print("="*80)
    print(f"客户终极需求: {user_task}\n")
    
    # 用一个列表来保存全局上下文记忆（Memory）
    context_history = [f"原始需求：{user_task}"]
    
    current_code = ""
    error_log = ""
    
    # 打开日志记录文件，为未来的 MLX 炼丹积累数据
    log_file = open("nexus_routing_logs.jsonl", "a", encoding="utf-8")
    
    # 状态机主循环
    while True:
        manager_prompt = "当前的【任务上下文进度】如下：\n" + "\n".join(context_history) + "\n\n请输出下一步路由调度的 JSON："
        
        print(f"[👔 Manager (Qwen2.5-7B)] 正在思考下一步决策...")
        manager_reply = call_ollama(MANAGER_MODEL, manager_prompt, system=MANAGER_SYSTEM_PROMPT, json_format=True)
        
        try:
            decision = json.loads(manager_reply)
        except json.JSONDecodeError:
            print("[⚠️ 警告] Manager 输出非标准 JSON，尝试强制修正。")
            continue
            
        thought = decision.get("thought", "")
        next_agent = decision.get("next_agent", "")
        payload = decision.get("payload", "")
        
        print(f"  👉 思考逻辑: {thought}")
        print(f"  👉 派发给: {next_agent}\n")
        
        # 记录宝贵的训练日志数据
        log_entry = {"context": context_history.copy(), "expected_json": decision}
        log_file.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        
        if next_agent == "FINISH":
            print("🎉 Manager 宣布项目彻底完工！所有日志已保存供未来 MLX 微调使用。")
            break
            
        elif next_agent == "ARCHITECT":
            print("  [正在唤醒 🧠 架构师 (VibeThinker)]...")
            sys_arch = "你是一个首席架构师，负责拆解需求，输出纯文本的步骤规划和数据结构设计，绝对不要写具体的代码实现。"
            arch_reply = call_ollama(ARCHITECT_MODEL, payload, system=sys_arch)
            print("  --- 架构报告已生成 ---\n")
            context_history.append(f"【架构师报告】: {arch_reply}")
            
        elif next_agent == "CODER":
            print("  [正在唤醒 💻 码农 (Granite 8B)]...")
            sys_coder = "你是一个死板但严谨的高级程序员。只根据提供的架构图写Python代码，并用 ```python 包裹你的代码。必须是独立可运行的脚本。"
            coder_reply = call_ollama(CODER_MODEL, payload, system=sys_coder)
            current_code = extract_code(coder_reply)
            print("  --- 初始代码已生成 ---\n")
            context_history.append(f"【码农代码提交】: 已提交最新代码片段，等待沙盒测试。")
            
        elif next_agent == "SANDBOX":
            print("  [正在启动 🛠️ 致命沙盒测试环境]...")
            test_file = "sandbox_test_app.py"
            with open(test_file, "w") as f:
                f.write(current_code)
            
            process = subprocess.run(["python", test_file], capture_output=True, text=True)
            if process.returncode == 0:
                print("  🟢 沙盒测试通过！代码零报错运行。\n")
                context_history.append("【沙盒测试状态】: 测试完全通过！代码无报错。")
            else:
                error_log = process.stderr
                print("  🔴 沙盒崩溃！捕获到报错日志。\n")
                context_history.append(f"【沙盒报错日志】: 代码运行失败，具体报错如下:\n{error_log[:500]}")
            if os.path.exists(test_file): os.remove(test_file)
                
        elif next_agent == "DEBUGGER":
            print("  [正在唤醒 🚑 修虫极客 (VibeThinker-FC)]...")
            sys_debug = "你是一个专门修Bug的技术极客。根据当前的有Bug的代码和报错日志，找出原因并重新输出用 ```python 包裹的修复代码。"
            debug_prompt = f"代码：\n{current_code}\n\n报错日志：\n{error_log}\n\n请修复 Bug 并返回完整代码。"
            debug_reply = call_ollama(DEBUGGER_MODEL, debug_prompt, system=sys_debug)
            current_code = extract_code(debug_reply)
            print("  --- 修复版代码已生成 ---\n")
            context_history.append("【修虫师提交】: 代码已修复完毕，请重新提交给沙盒测试。")
            
        elif next_agent == "PM":
            print("  [正在唤醒 📝 项目经理 (Phi-4)]...")
            sys_pm = "你是一个产品经理，请为最终测试通过的代码写一份极其友好的 Markdown 用户操作手册。"
            pm_reply = call_ollama(PM_MODEL, f"代码如下：\n{current_code}\n客户的原始需求是：{user_task}\n请写 README。", system=sys_pm)
            print("  --- 交付说明书已生成 ---\n")
            context_history.append(f"【项目经理文档】: README 已就绪。")
            with open("NEXUS_FINAL_README.md", "w") as f: f.write(pm_reply)
            with open("nexus_final_app.py", "w") as f: f.write(current_code)

    log_file.close()

if __name__ == "__main__":
    test_task = "帮我写一个 Python 命令行待办事项工具，包含增、删、查功能，并能保存到本地 tasks.json 文件中。"
    run_nexus_pipeline(test_task)
