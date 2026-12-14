# EPLAN 2025 桥接工作区

- 从本目录运行命令。先读 README.md，优先使用 eplan_2025 MCP。若会话尚未加载该服务，可直接使用 python server.py。
- 枚举实例与工程，明确当前端口和工程完整路径。不要仅凭窗口标题选择工程。
- 现有工程只读。测试写入使用 local/projects/MCP_Test.elk，先预检，按用户要求执行。写后重新读取页、功能和连接，明确报告未验证之处。
- 变更 C# 后执行 build.ps1。用 python -m unittest -v 运行测试。已有示例页时可设置 EPLAN_LIVE=1 核对实机连接。
- 上传前检查 Git 文件列表，不提交 local/、客户数据、EPLAN 二进制文件、模板或授权信息。
