# transfer_to_agent 是 ADK 的内置工具
## 结论依据
- ADK 源码解读 + 官方文档材料
## 1. 框架自动注入
- ADK（如 Go 版 2.x）内部由 AgentTransferRequestProcessor 自动为每个 Agent 注入
- 开发者无需手动定义该工具的函数声明或执行逻辑
## 2. 内置实现机制
- 对应框架内部的 TransferToAgentTool 结构体
- 运行时仅将目标 Agent 名称写入 Actions.TransferToAgent 字段
- 后续由框架请求处理器完成控制权移交与上下文共享
## 3. 参数动态生成
- 工具内置，但可选目标 Agent 列表（enum 参数）由框架自动生成
- 生成依据：当前 Agent 的 sub_agents、父代理、兄弟代理关系
- 目的：确保 LLM 只能转移到合法的关联 Agent
## 4. 区别于自定义工具
- 不同于用户代码定义的普通 Function Tool
- 属于 ADK 多智能体协作体系中的原生控制流原语
- 用于实现「控制权移交」模式（相对于「Agent-as-Tool」的函数调用模式）
## 补充说明
- 上述结论主要基于 ADK 2.x（Go/Python）版本
- 极早期版本或其他语言的非官方移植版，内部类名可能略有差异
- transfer_to_agent 作为内置多智能体转接工具的设计在 ADK 体系中是一致的
