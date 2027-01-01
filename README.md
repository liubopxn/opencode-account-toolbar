# OpenCode 多账号工具条（OpenCode Multi-Account Toolbar）

一个 Windows 桌面置顶小工具：在多个 OpenCode 账号 / API Key 之间快速切换，并实时查看每个账号的 **5 小时、本周、本月剩余额度**。

> 非官方第三方工具，与 OpenCode 官方无关。本仓库不包含任何真实账号、API Key、Cookie、浏览器配置或日志。

![OpenCode 多账号工具条界面截图（账号名已打码）](screenshot.png)

*截图：置顶的 OpenCode 多账号工具条，显示当前账号的 5 小时 / 本周 / 本月剩余额度；截图中的账号名已打码。*

## 功能特性

- **账号快速切换**：一个下拉框选择账号，立即切换 OpenCode 默认账号与模型。
- **额度总览**：顶部工具条显示当前账号的 5 小时 / 本周 / 本月剩余百分比；点击「总」打开全部账号对比面板，点任意一行即可切换。
- **后台自动刷新**：启动时并发查询所有账号额度，之后每分钟刷新一次；窗口只渲染缓存，不卡界面。点「↻」立即刷新。
- **重置倒计时**：鼠标悬停在额度条上显示距离重置还有多久。
- **OpenCode Go 原生多账号支持**：读取 OpenCode V2 的原生 `opencode-go` 凭据，调用 `opencode-cli auth switch` 实时切换；额度走官方用量接口 `https://opencode.ai/inference/go/v1/usage`。
- **通用 Provider 支持**：可从 `opencode.json` 导入任意 Provider/模型，通过 `＋` 添加不同 API Key 的账号副本，并配置自定义额度查询 URL。
- **每账号独立控制台**：每个账号使用独立的 Chrome 配置目录（独立 Cookie），切换账号时自动把对应账号的 OpenCode Console 标签切到前台；可在右键菜单中重新登录或关闭自动同步。
- **本地加密存储**：账号与 API Key 使用 Windows DPAPI 加密保存在当前用户目录；不需要数据库或额外 Python 依赖。
- **可打包为单文件 EXE**：打包脚本只打包 `toolbar.py`，不会内嵌任何账号数据。

## 界面说明

工具条默认停靠在主屏幕右下角（任务栏上方），始终置顶，支持高 DPI：

| 控件 | 说明 |
| --- | --- |
| 账号下拉框 | 选择后立即切换 OpenCode 当前账号。 |
| `＋` | 添加账号副本（Provider、模型、显示名称、API Key、可选额度 URL）。 |
| `⋯` | 修改当前账号的「额度查询 URL」。 |
| `↻` | 立即在后台刷新全部账号额度。 |
| `总` | 打开/关闭「全部账号」额度总览，点一行即可切换该账号。 |
| `在线额度` | 用当前账号独立的 Chrome 会话打开 OpenCode Console；右键打开更多菜单。 |
| 5时余 / 周余 / 月余 | 当前账号剩余额度百分比与进度条；悬停显示重置倒计时。 |

额度数字颜色：正常为绿色，**≤30% 变黄，≤10% 变红**；额度读取失败时显示 `—`，总览中账号名标红，悬停可看失败原因。

## 系统要求

- Windows 10 / 11（x64 或 ARM64，需 Windows 用户态 DPAPI；暂不支持 macOS / Linux）。
- Python 3.10 及以上（推荐 3.12），安装时自带 Tkinter 即可；运行工具条**不需要**任何第三方 Python 包。
- 可选：Google Chrome（用于每账号独立的 Console 会话；找不到 Chrome 时回退到默认浏览器）。
- 可选：OpenCode 桌面版 V2（用于 `opencode-go` 原生账号切换；需要其自带的 `opencode-cli.exe`）。

## 快速开始

### 方式一：直接运行源码（推荐）

1. 克隆或下载本仓库。
2. 确认本机已安装 Python 3（命令行执行 `python --version` 可用）。
3. 双击 `start-toolbar.bat`，或在本目录执行：

   ```bat
   pythonw toolbar.py
   ```

   调试时可在控制台执行 `python toolbar.py` 查看输出。

4. 首次启动会自动导入账号：
   - 优先读取 OpenCode V2 的原生 `opencode-go` 凭据（`opencode auth export` 返回的 `integrationID = "opencode-go"` 条目），每个凭据显示为一个账号，名称即凭据的 label；
   - 若没有原生 `opencode-go` 凭据，则从 `%USERPROFILE%\.config\opencode\opencode.json` 的 `provider` 导入每个 Provider 的模型作为账号。

> 如果没有导入任何账号，界面会显示「暂无官网账号」。请先在 OpenCode 中登录官方账号或配置 Provider（`opencode.json`），再重新启动工具条。

### 方式二：使用打包后的 EXE

1. 安装依赖并执行打包（见下文「打包 EXE」）。
2. 双击 `release\OpenCodeAccountToolbar.exe`。
3. EXE 内不包含任何账号信息，首次运行同样从本机 OpenCode 配置导入。

## 添加与管理账号

### 添加通用 Provider 账号

点击 `＋`，按提示填写：

1. **Provider ID**：从当前 `opencode.json` 的 `provider` 中读取（需先在 OpenCode 里配置好该 Provider）。
2. **模型 ID**：默认填该 Provider 的第一个模型。
3. **工具栏显示名称**：例如「工作号」「个人号」。
4. **API Key**：可选；留空则沿用该 Provider 当前配置中的 Key。填写后会写入该账号副本的 `provider.options.apiKey`。
5. **额度查询 URL**：可选；服务商提供额度接口时填写，之后也可用 `⋯` 修改。

添加后工具条会把该 Provider 配置合并进 `opencode.json`（仅当前进程内保存的副本），并将 `model` 设为 `ProviderID/模型ID`。

### OpenCode Go 多账号

本工具优先使用 OpenCode V2 原生多凭据切换：

1. 在 OpenCode 中登录/添加多个 OpenCode Go 账号（原生凭据会出现在 `opencode auth export` 的 `opencode-go` 列表中）。
2. 首次启动工具条时，这些凭据会自动导入为多个账号。
3. 选择账号时执行：

   ```text
   opencode-cli auth switch opencode-go <凭据 label>
   ```

   同时把 `opencode.json` 的 `model` 设置为 `opencode-go/<model_id>`。原生切换是**实时生效**的：之后该 OpenCode 发起的请求都会使用新激活账号的额度。如果客户端仍显示旧账号，重新打开一个会话或重启 OpenCode 即可。
4. 若找不到 `opencode-cli` 或原生切换失败，工具条会退而直接更新 `%USERPROFILE%\.local\share\opencode\auth.json` 中的 `opencode-go` 凭据。

> 如果之后在 OpenCode 里新增了 OpenCode Go 账号但工具条没有显示：关闭工具条，删除 `%APPDATA%\OpenCodeAccountToolbar\accounts.dat` 后重新启动即可重新导入。注意这也会清除手动添加的通用 Provider 账号副本。

### 自定义额度接口

为账号填写「额度查询 URL」后，工具条会发送 `GET` 请求（`Accept: application/json`）；如果账号配置里有 API Key，会附带 `Authorization: Bearer <API Key>`。响应中会递归查找下列字段（大小写不敏感）：

| 周期 | 剩余字段 | 已使用字段 |
| --- | --- | --- |
| 5 小时 | `five_hour_remaining`、`remaining_5h`、`5h_remaining`、`fivehourremaining` | `five_hour_used`、`used_5h`、`5h_used` |
| 本周 | `weekly_remaining`、`remaining_week`、`week_remaining`、`weeklyremaining` | `weekly_used`、`used_week`、`week_used` |
| 本月 | `monthly_remaining`、`remaining_month`、`month_remaining`、`monthlyremaining` | `monthly_used`、`used_month`、`month_used` |

- 如果只有 `*_used` 字段，则按 `100 - used` 换算为剩余百分比（`used` 需在 0–100 之间）。
- 返回值应为 0–100 的数字。
- 未配置 URL 或读取失败时显示 `—`，不会保留旧快照。

**OpenCode Go 额度**无需配置 URL：工具条使用该账号的 API Key 请求官方接口 `https://opencode.ai/inference/go/v1/usage`，读取 `usage.rolling.percent`、`usage.weekly.percent`、`usage.monthly.percent`（官方字段是已使用百分比，工具条显示为 `100 - percent`），并使用 `resetsAt` 显示重置倒计时。

## 在线额度（每账号独立 Console 会话）

点击 `在线额度` 会用**当前账号专属的 Chrome 配置目录**打开 [OpenCode Console](https://opencode.ai/zh/console)：

- 配置目录位于 `%APPDATA%\OpenCodeAccountToolbar\browser\console-<hash>\`，每个账号一份，Cookie 互不干扰。
- 每个账号固定使用一个本地调试端口（`9300`–`9399`，仅监听 `127.0.0.1`），切换账号时通过该端口把对应账号的 Console 标签切到前台，而不是不断新开窗口。
- 第一次为某个账号打开时是全新的未登录窗口，请在网页里登录该账号；之后切回该账号仍是同一份登录。
- **右键 `在线额度`** 可：
  - 打开当前账号的控制台；
  - 重新登录（清除该账号会话后再打开，需先关闭该账号已打开的 Console 窗口）；
  - 开关「切换账号时自动同步控制台」（保存于 `settings.json` 的 `sync_console_on_switch`）；
  - 用系统默认浏览器打开；
  - 打开会话配置文件夹。
- 工具条额度数字与 Chrome 控制台是两套独立状态：额度按账号的 API Key 读取，Console 登录态保存于对应 Chrome 配置目录。
- 若未找到 Chrome，会回退到系统默认浏览器，此时无法做到每账号隔离会话。

> 安全提示：本地调试端口属于本机调试能力，本机其它程序理论上也能通过它控制这些 Chrome 实例。对账号安全要求高时，可右键关闭自动同步，或在 `%APPDATA%\OpenCodeAccountToolbar\settings.json` 中把 `sync_console_on_switch` 设为 `false`。

## 数据存储与隐私

工具条读写以下位置：

| 路径 | 内容 |
| --- | --- |
| `%APPDATA%\OpenCodeAccountToolbar\accounts.dat` | 账号列表与凭据，使用 Windows DPAPI 加密，仅当前 Windows 用户可解密。 |
| `%APPDATA%\OpenCodeAccountToolbar\settings.json` | 界面设置（如 `sync_console_on_switch`）。 |
| `%APPDATA%\OpenCodeAccountToolbar\lifecycle.log` | 启动/关闭/异常诊断日志。 |
| `%APPDATA%\OpenCodeAccountToolbar\browser\` | 各账号独立 Chrome 配置目录（含 Console 登录 Cookie）。 |
| `%USERPROFILE%\.config\opencode\opencode.json` | 切换账号时更新 `provider` 与 `model`。 |
| `%USERPROFILE%\.local\share\opencode\auth.json` | 原生 `opencode-go` 凭据切换的后备写入位置。 |

补充说明：

- 工具条不会把账号、API Key 或 Cookie 上传到任何第三方服务器；除了官方额度接口和用户自定义的额度 URL 外不发起其它网络请求。
- **DPAPI 只能防止配置被直接拷贝到其它电脑/用户使用**；同一个 Windows 登录会话下的程序仍可解密，请保护好 Windows 账户本身。
- 不要把 `accounts.dat`、`settings.json`、`browser/`、`lifecycle.log` 或打包后的 EXE 发给别人。`.gitignore` 已默认忽略这些运行时文件。
- 通用 Provider 账号若在 `＋` 中填写了独立 API Key，切换时会把该 Key 写入 `opencode.json`（OpenCode 运行本身要求当前启用的 Key 在配置中）；原生 OpenCode Go 账号的 Key 保留在 DPAPI 加密的 `accounts.dat` 与 OpenCode 原生凭据存储中。

## 打包 EXE

仅在需要分发可执行文件时执行（Windows 上）：

```bat
python -m pip install pyinstaller
python build.py
```

产物：`release\OpenCodeAccountToolbar.exe`。

- `build.py` 只打包 `toolbar.py`，**不会嵌入任何账号数据**；重新打包也不会读取 `accounts.dat`。
- 单文件 EXE 运行时任务管理器出现 bootloader 父进程 + 应用子进程两条同名进程属于正常现象。
- PyInstaller 的临时构建目录固定放在项目本地的 `build\` 下，避免脚本与临时目录跨盘导致打包失败。

## 项目结构

```text
toolbar.py            主程序（Tkinter 界面、切换逻辑、额度查询、控制台会话）
build.py              可选的 PyInstaller 打包脚本（不包含账号数据）
start-toolbar.bat     Windows 启动脚本
screenshot.png         README 界面截图（账号名已打码）
README.md             使用说明
LICENSE               MIT 许可证
.gitignore            忽略运行时数据与构建产物
```

## 常见问题（FAQ）

**1. 启动后显示「暂无官网账号」或「尚未登录或配置官网账号」？**
请先在 OpenCode 中完成官方账号登录或配置 `opencode.json` 的 `provider`，再重新启动工具条。若已有 `opencode-go` 原生凭据，可执行 `opencode auth export` 确认其中存在 `integrationID: "opencode-go"`。

**2. 额度显示 `—` 或总览里账号名标红？**
鼠标悬停账号名可查看错误原因。常见原因：自定义额度 URL 未配置/无法访问/返回格式不含支持字段；API Key 缺失或失效；网络超时（每次请求超时 12 秒）。

**3. 切换账号后，正在运行的 OpenCode 会话仍扣旧账号额度？**
原生 `opencode-go` 切换设计为实时生效；若客户端有缓存，请新建会话或重启 OpenCode。通用 Provider 的切换通过修改 `opencode.json` 实现，通常需要新建会话或重启客户端才会重新读取配置。

**4. 切换失败，提示找不到 CLI / 凭据？**
原生切换依赖 OpenCode 桌面版自带的 `opencode-cli.exe`（位于 `%APPDATA%\ai.opencode.desktop\cli\*\opencode-cli.exe`）或 PATH 中的 `opencode-cli` / `opencode`。若没有 CLI，工具条会尝试直接写 `auth.json`。可查看 `%APPDATA%\OpenCodeAccountToolbar\lifecycle.log` 排查异常。

**5. 右键「重新登录」提示无法清除登录？**
先关闭该账号已打开的 Console 窗口（它占用独立配置目录），再执行重新登录。

**6. 是否支持 macOS / Linux？**
当前版本仅支持 Windows：使用 Windows DPAPI、Win32 工作区定位和本地 Chrome 调试端口逻辑。欢迎提交 PR 做跨平台适配。

**7. 为什么我的账号没有从 OpenCode Go 自动出现？**
自动导入只在 `accounts.dat` 不存在或为空时执行。可关闭工具条后删除 `%APPDATA%\OpenCodeAccountToolbar\accounts.dat` 再启动；这会同时清除手动添加的通用 Provider 账号副本。

## 免责声明

- 本项目为非官方工具，与 OpenCode 官方无关联。
- 额度接口、CLI 参数与配置文件格式可能随 OpenCode 版本更新而变化；如遇接口失效请提交 Issue 或自行修改源码。
- 使用本工具切换账号、保存 API Key、打开调试端口所产生的任何风险由使用者自行承担。请遵守 OpenCode 及各服务商的服务条款。

## English

OpenCode Multi-Account Toolbar is a lightweight Windows tray-style floating toolbar for switching between multiple OpenCode accounts / API keys and watching their remaining quota (5-hour, weekly, monthly). It imports OpenCode Go credentials from OpenCode V2 or providers from `opencode.json`, stores account credentials locally with Windows DPAPI, queries quota in the background every 60 seconds, and gives each account an isolated Chrome profile for the OpenCode Console.

Requirements: Windows 10/11, Python 3.10+ with Tkinter (no third-party packages needed to run), optional Google Chrome. Run `start-toolbar.bat` or `pythonw toolbar.py`. Build a clean EXE with `pip install pyinstaller` and `python build.py` (no account data is embedded).

## License

[MIT](LICENSE)
