# EPLAN_MCP

用中文给 Codex 下指令，在 Windows 本机的 EPLAN 2025 里创建可编辑的原理图。Python 标准库提供 MCP stdio 和命令行入口，C# 通过 [EPLAN Remote Client](https://eplan.help/en-us/Infoportal/Content/api/2025/EPLANRemoting.html) 调用本机 EPLAN 数据模型。无需安装 Python 第三方包。

**写入范围**限定为本仓库的 `local/projects/MCP_Test.elk`。可读取其他已打开的工程，不提供对它们的写入入口。创建与绘图默认预览。当前版本只追加页，不覆盖已有页。

## 在新电脑上运行

需要 64 位 Windows、Python 3.10 或以上、EPLAN 2025 及可用的 Remote Client、脚本和数据模型权限。实测环境为 Pro Panel 2025.0.3.23406 和 Python 3.12。使用 Windows 自带的 .NET Framework 64 位 C# 编译器。仓库不分发厂商 DLL、宏、项目和模板。

1. 打开 EPLAN 2025，等主窗口加载完成。确保启动时没有禁用 Remoting。
2. 在工作区根目录打开 PowerShell，编译并确认实例。

```powershell
.\build.ps1
python server.py instances
python server.py ping
python server.py projects
```

编译时自动查找 2025 安装路径。若找不到，可传入 `-Bin` 指向 Platform 2025 的 Bin 目录。存在多个实例时，先查 `instances`，再在其他命令上加 `--port 端口号` 或设置环境变量 `EPLAN_PORT`。不接受外部主机地址。

3. 首次使用先看目标路径，再创建工程。如果已创建，直接运行 `python server.py open`。

```powershell
python server.py create
python server.py create --apply
python server.py pages
python server.py symbols --library IEC_symbol --query F1
```

默认查找安装包中与当前平台版本对应的 IEC_bas001.zw9。若提示模板过旧，请用 `--template` 指定本地 2025 版 .zw9 绝对路径，或设置 `EPLAN_TEMPLATE`。无需更新原来的模板。

4. 在测试工程里画图，读回并导出单页 PDF。

```powershell
python server.py draw --plan demo.json
python server.py draw --plan demo.json --apply
python server.py inspect --page /901
python server.py pdf --page /901
```

[demo.json](demo.json) 给出三个支路，每个支路有三个符号。预期读回 9 个功能、5 个文字对象、6 条连接。上下端有意留空，仅用于接口验证，不能作为施工图。如果 /901 已存在，直接检查和导出即可。重复写入会被拒绝。

## 连接 Codex

在仓库根目录执行一次注册。若已注册，先用 `codex mcp get eplan_2025` 检查路径。

```powershell
codex mcp add eplan_2025 -- (Get-Command python.exe).Source (Join-Path $PWD 'server.py') serve
codex mcp get eplan_2025
```

在加载了该服务的 Codex 会话中试试以下指令。

> 用 eplan_2025 列出本机工程。只读检查 MCP_Test 的 /901 页，将实际元件与 demo.json 对照，列出每条连接的两端。

> 在测试工程预览 903 页。在同一列放两个 IEC 符号，先查符号库并返回坐标和设备标识，暂不写入。

如需取消注册，执行 `codex mcp remove eplan_2025`。更换工作区位置后需更新注册路径。

| MCP 工具 | 功能 |
| --- | --- |
| eplan_instances、eplan_ping | 枚举本机 2025 实例，检查远程响应 |
| eplan_projects、eplan_pages | 列出工程、符号库和页名 |
| eplan_inspect、eplan_symbols | 按完整页名核对元件及连接，查询符号与变体 |
| eplan_create、eplan_open | 创建或重开工作区测试工程 |
| eplan_draw | 预检或追加一页，提交后生成连接并读回 |
| eplan_pdf | 将单页或整个测试工程导出到新目录 |

## 图纸数据

- 新页的 `page` 为正整数字符串，如 `"903"`。查阅时用 EPLAN 返回的完整页名，如 `"/903"`。每页可包含 1 至 100 个放置项。
- `library` 填工程已加载的符号库名。每项均带毫米坐标 `x`、`y`，再选择 `symbol` 和 `tag`、`text` 或 `file` 其中一种。符号和宏的 `variant` 默认为 0。
- 窗口宏需先把可信的 .ema 文件放在 `local/macros/`。以 `{"file":"sample.ema","variant":0,"x":110,"y":170}` 放置。宏预检只检查文件位置与存在性，实际表示类型、尺寸和连接取决于宏内容。
- 明确指定的设备标识不得重复，插入点不得重合。预检不检查全部几何冲突、电气规范或宏内的标识。连线由 EPLAN 根据引脚位置生成，不能保证任意坐标都能形成电气连接。请核对端点、符号方向和导出的图面。
- `draw` 先提交新页，再更新测试工程的连接。连接生成、读回或传输失败时，页面可能已经存在。先查页列表和实际内容，避免重复提交。
- 用 `project` 或命令行 `--project` 传入已打开的 .elk 完整路径即可只读查询其他工程。读取结果会返回给 MCP 客户端，请遵守工程保密要求。

## 验证和排障

```powershell
python -m unittest -v
# 已打开带示例 /901 的 MCP_Test 时，再启用实机验证
$env:EPLAN_LIVE='1'
python -m unittest -v
```

实机测试通过独立的 stdio 子进程完成协议初始化、调用、重复页预检、元件坐标以及六组端点核对，不需要再次画图。

- `instances` 为空时检查 EPLAN 是否完全启动，客户端是否能访问同一 Windows 会话和本机 IPv4 监听端口。不要为了连接而开放公网端口。
- Ping 通但脚本无返回时，检查是否有弹窗、授权或脚本加载错误。请求与响应在 `local/jobs/`，可能包含工程数据。
- `local/bin/` 是编译输出和运行依赖，`local/projects/` 存放 EPLAN 工程，`local/exports/` 存放 PDF。整个 `local/` 均排除在 Git 之外。请勿把客户工程、授权文件或日志提交到仓库。
