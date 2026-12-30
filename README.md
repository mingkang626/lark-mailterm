# Lark Mail Hub

本地运行的 Lark 国际版只读聚合邮箱。Python 服务在本机端口提供网页和 API，浏览器打开即可使用。支持 Linux、macOS 和 Windows。所有前端资源随仓库提供，无需网站托管、Node.js、容器或特定桌面环境。

## 快速启动

安装 [uv](https://docs.astral.sh/uv/getting-started/installation/) 和现代浏览器。项目使用 Python 3.12，也兼容 3.13。首次运行时 uv 按锁文件准备虚拟环境，可能需要联网下载 Python 和依赖。

Linux / macOS（适用于 Fish、Bash 和 Zsh）

```fish
git clone https://github.com/mingkang626/lark-mailterm.git
cd lark-mailterm
./start.sh --demo
```

Windows PowerShell（也可以下载仓库 ZIP 并解压后进入目录）

```powershell
git clone https://github.com/mingkang626/lark-mailterm.git
cd lark-mailterm
.\start.cmd --demo
```

在浏览器打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。演示模式生成 30 个虚构邮箱和一位未分配邮箱的成员，可测试分页、阅读和异常状态。应用不会读取已存凭证或请求 Lark。

按 **Ctrl+C** 结束演示。正式使用时运行 `./start.sh` 或 `.\start.cmd`。也可以在项目目录下使用以下跨平台命令，端口被占用时换一个端口即可。

```sh
uv run --locked --no-dev python -m hub --port 8765
```

**打开本次启动时终端打印的完整链接**，其中 `#` 后是随机生成的本机访问密钥。仅访问端口时，页面会提示粘贴完整链接。每次启动都会更换密钥，已记住的 Lark 凭证可独立复用。请勿分享终端截图或链接。

服务只监听 `127.0.0.1`。请保持终端运行，使用完毕后按 Ctrl+C 停止。关闭标签页不会停止自动同步。同一服务的多个标签页共用邮箱、选择和同步状态。请勿使用公网转发或反向代理，也不要直接双击 HTML 文件。

## 首次连接

1. 在 [Lark 国际版开发者后台](https://open.larksuite.com/) 确认企业自建应用已发布，通讯录及邮箱数据范围已获组织授权。只勾选接口权限可能仍会出现 403。
2. 在网页的“邮箱设置”中填写 App ID 和 App Secret。首次建议将白名单设为一两个已授权的完整企业邮箱地址，用逗号或换行分隔。留空允许同步已发现的全部合格邮箱。白名单限制邮件访问，通讯录仍按应用授权范围发现成员。
3. 填写白名单内的测试邮箱，选择“测试连接”。依次检查身份认证、通讯录、成员企业邮箱字段、文件夹、邮件列表和元数据。空收件箱无法验证元数据字段。选择“保存并同步”应用设置。
4. 可选中“记住凭证，下次自动连接”。默认每 120 秒刷新，设为 0 关闭定时刷新。已发生的网络故障仍会触发恢复重试。

| 用途 | Lark 只读权限 |
| --- | --- |
| 通讯录和部门 | `contact:contact.base:readonly`、`contact:department.organize:readonly` |
| 成员和企业邮箱 | `contact:user.base:readonly`、`contact:user.employee:readonly` |
| 文件夹 | `mail:user_mailbox.folder:read` |
| 列表和详情 | `mail:user_mailbox.message:readonly` |
| 地址、主题、正文 | `mail:user_mailbox.message.address:read`、`mail:user_mailbox.message.subject:read`、`mail:user_mailbox.message.body:read` |

读取成员部门关系可能还需 `contact:user.department:readonly`，展开授权用户组可能还需 `contact:group:readonly`。客户端只用 `enterprise_email` 访问邮箱。接口、错误码、频率和官方文档见 [API.md](API.md)。

## 阅读与同步

- 拖动分隔线调整三栏宽度。左侧可搜索成员、选择邮箱或展开文件夹。右上角可切换深浅主题和打开设置。窄屏使用菜单与返回按钮切换视图。
- 全部收件箱合并当前加载的 INBOX，按收件时间排列。按 Ctrl+K 或 ⌘K 搜索。日期、邮箱、主题、发件人、附件及未读筛选只覆盖已加载结果。显示的最早和最晚收件时间不保证这段历史完整。
- “加载更多”按邮箱和文件夹独立推进，每页最多 20 封。定时同步从第一页核对已加载范围，复用近期元数据并定期重取。可刷新全部、只更新成员、刷新当前文件夹或取消任务。单邮箱失败时其余邮箱继续。
- “异常邮箱”列出明确的成员或邮箱异常。权限不足、缺失字段和网络错误会单独显示。未读数来自文件夹，逐封未读标识取决于可验证的数据。没有标记不能证明已读。
- 正式模式仅选中邮件时读取正文。HTML 只提取文字，不执行脚本或加载外部资源。附件仅显示名称和可用的大小。复制正文会向系统剪贴板写入文字，剪贴板历史可能保留副本。
- 没有发送、回复、删除、标记已读、修改成员或邮箱配置等写入操作。应用仅直接请求 `https://open.larksuite.com/open-apis`，没有遥测、远程脚本或云端 AI。

## 本机凭证与数据

默认凭证仅在服务内存中使用。开启记住功能后，App Secret、租户令牌和刷新时间由本机服务用 Fernet 加密保存到 `credentials.enc`。每次重启可复用有效令牌，到期前或被拒绝时重新认证。页面不会收到保存的 Secret 或租户令牌。标签页的 sessionStorage 仅保存本机访问密钥。

**能同时读取 `device.key` 和 `credentials.enc` 的程序或用户可以还原凭证。** 只在可信个人设备启用。请保护系统账户，避免将这两个文件放入共享目录、同步盘、代码库或公开备份。POSIX 系统限制目录为 0700、文件为 0600，Windows 使用用户目录的访问控制。点击“忘记凭证”会删除两个文件，本次内存连接继续有效。要结束使用，请一并停止服务。若凭证已泄露，应在 Lark 后台轮换。

| 系统 | 配置、密钥和缓存路径 |
| --- | --- |
| Linux | `$XDG_CONFIG_HOME/lark-mail-hub-web`、`$XDG_DATA_HOME/lark-mail-hub-web`、`$XDG_CACHE_HOME/lark-mail-hub-web`。默认根目录依次为 `~/.config`、`~/.local/share`、`~/.cache` |
| macOS | 配置和密钥在 `~/Library/Application Support/lark-mail-hub-web`，缓存在 `~/Library/Caches/lark-mail-hub-web` |
| Windows | `%LOCALAPPDATA%\lark-mail-hub-web` 下的 `config`、`data` 和 `cache` |

`settings.json` 明文保存 App ID、白名单、间隔及开关。可选的 SQLite 文件 `metadata.db` 默认关闭，开启后明文保存地址、主题、附件说明等元数据，不保存正文和附件内容。确认撤权时移除对应数据。离线期间无法发现撤权，可能仍显示上次缓存。点击“清除缓存”删除磁盘副本，关闭缓存并保存可防止后续写入。

卸载时停止服务并删除项目文件夹。如需清除个人数据，同时删除上表中的应用专用目录。

## 开发与验证

```sh
uv sync --locked
uv run --locked pytest -q
```

`hub/` 包含本机 HTTP 服务、认证、通讯录、邮件、同步和存储。`web/` 是浏览器界面。`tests/` 通过模拟 Lark 响应与进程内 HTTP 请求测试，无需真实凭证。首次在实际租户使用时，请验证授权边界、企业邮箱字段、元数据与正文权限、未读和附件字段，以及实际限流响应。
