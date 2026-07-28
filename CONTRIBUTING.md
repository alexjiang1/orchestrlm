# 🤝 贡献指南

感谢你对 OrchestrLM 的关注！我们欢迎一切形式的贡献。

## 如何贡献

### 🐛 报告 Bug

1. 在 [Issues](https://github.com/alexjiang1/orchestrlm/issues) 页面搜索是否已有相同问题
2. 如果没有，创建新 Issue 并包含：
   - 操作系统版本与芯片型号 (如 macOS 15.5, M4 Max)
   - Python 版本与 Ollama 版本
   - 复现步骤
   - 期望行为 vs 实际行为
   - 相关日志输出

### 💡 提出新功能

请创建 Issue 并打上 `enhancement` 标签，描述：
- 你想解决什么问题
- 建议的实现方案
- 对现有架构的影响

### 🔧 提交代码

1. **Fork** 本仓库
2. 创建功能分支：`git checkout -b feature/your-feature-name`
3. 编写代码并确保通过测试
4. 提交 commit（遵循 [Conventional Commits](https://www.conventionalcommits.org/) 规范）：
   ```
   feat: 添加新的专家模型适配器
   fix: 修复 MoE 路由在并发请求下的竞态条件
   docs: 更新 API 文档
   ```
5. 推送到你的 Fork：`git push origin feature/your-feature-name`
6. 创建 **Pull Request**

## 开发规范

### 代码风格

- 遵循 PEP 8
- 使用 Type Hints
- 关键函数必须包含 docstring
- 变量命名使用英文，注释可中英混合

### 架构原则

> ⚠️ **核心铁律**：请务必理解并遵守以下原则

1. **角色解耦**：绝对不允许让单一模型干所有事情
2. **流水线隔离**：架构推演 → 源码编写 → 沙盒测试 → 最终审计，各环节物理隔离
3. **脑手分离**：赛马阶段只读不写，定案后单点收口执行
4. **日志为王**：所有路由决策必须生成结构化 JSON 日志，为未来 MLX 微调积累语料

### 测试

```bash
python -m pip install -e ".[dev]"
ruff check nexus tests scripts
mypy nexus
pytest --cov=nexus --cov-report=term-missing
```

新增行为必须补测试，尤其是配置脱敏、任务取消、工具沙箱、流式协议和状态机转换。不要在测试夹具或提交记录中写入真实密钥。

## 行为准则

请保持友善、包容、专业。我们致力于为所有参与者创造一个积极的社区环境。

---

<p align="center">
  <sub>每一行贡献都在让 OrchestrLM 离"本地模型特种部队"的终极目标更近一步 🚀</sub>
</p>
