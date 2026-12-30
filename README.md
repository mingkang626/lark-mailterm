# Lark Mail Hub

在本机浏览器里集中查看组织已授权的 **Lark 国际版企业邮箱**。可以按成员、文件夹和日期查找邮件，打开单封邮件查看正文，还能单独查看哪些邮箱无法访问。

服务只监听 `127.0.0.1`，网页和后端一起启动，无需网站托管、Node.js 或特定桌面环境。客户端只读，不发送、删除或修改邮件，不标记已读，也不下载附件。

[快速开始](#快速开始) · [配置 Lark 应用](#配置-lark-应用) · [连接企业邮箱](#连接企业邮箱) · [阅读与同步](#阅读与同步) · [本机数据](#本机数据) · [常见问题](#常见问题)

![全部收件箱实机截图，左侧选择成员，中间筛选邮件，右侧阅读正文和查看附件信息](docs/images/inbox.png)

*图 1　演示模式的全部收件箱。本文截图由 Firefox 离线渲染当前版本的网页，使用程序生成的虚构数据或首次启动状态。红色编号是操作提示。*

## 快速开始

### 1. 准备环境

需要现代浏览器和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。项目默认使用 Python 3.12，也兼容 3.13。首次启动时，uv 会根据 `uv.lock` 准备项目虚拟环境，可能需要联网下载 Python 和依赖。

如果还没安装 uv，在 **Linux / macOS** 上可以使用官方安装脚本。已安装 Homebrew 的用户也可以选择 `brew install uv`。

```sh
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**Windows PowerShell** 可通过 WinGet 安装。

```powershell
winget install --id=astral-sh.uv -e
```

重新打开终端，运行 `uv --version` 确认安装成功。

### 2. 获取项目

```sh
git clone https://github.com/mingkang626/lark-mailterm.git
cd lark-mailterm
```

没有 Git 时，可[下载源码 ZIP](https://github.com/mingkang626/lark-mailterm/archive/refs/heads/main.zip)，解压后在包含 `pyproject.toml` 的目录打开终端。后续命令都在这个目录执行。

### 3. 先试用演示模式

**Linux / macOS**（Fish、Bash、Zsh）

```fish
./start.sh --demo
```

**Windows**（PowerShell）

```powershell
.\start.cmd --demo
```

打开 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。看到右上角的“演示模式”后，可以展开成员文件夹、搜索邮件或查看“异常邮箱”。演示模式使用 30 个虚构邮箱和一位未分配邮箱的成员，不读取已保存的应用凭证，也不请求 Lark。

在终端按 **Ctrl+C** 停止演示。已完成授权配置的用户可直接[启动正式模式](#连接企业邮箱)。

## 配置 Lark 应用

这一步需要组织授权。如果应用已发布，可对照下表核对当前生效的权限。

1. 登录 [Lark 开发者控制台](https://open.larksuite.com/app)，打开对应组织的企业自建应用。在 **Credentials and Basic Information** 中找到同一应用的 App ID 和 App Secret。
2. 在应用权限管理中，按下表核对**应用身份**可用的只读权限。客户端自行获取并刷新 `tenant_access_token`，无需手动生成或粘贴令牌。
3. 请管理员核对通讯录可见范围，以及邮件和文件夹的数据访问范围。先选择一个有邮件的测试邮箱，确认它同时在这些范围内。
4. 如果调整了权限，按组织流程发布并完成审批。确认变更已经生效后再测试。

| 功能 | 权限标识 |
| --- | --- |
| 读取通讯录授权范围 | `contact:contact.base:readonly` |
| 遍历下级部门 | `contact:department.organize:readonly` |
| 读取成员基本信息和任职信息 | `contact:user.base:readonly`、`contact:user.employee:readonly` |
| 获取邮箱文件夹与未读计数 | `mail:user_mailbox.folder:read` |
| 列出邮件、读取邮件详情 | `mail:user_mailbox.message:readonly` |
| 读取发件人、收件人和抄送 | `mail:user_mailbox.message.address:read` |
| 读取主题 | `mail:user_mailbox.message.subject:read` |
| 读取正文和附件信息 | `mail:user_mailbox.message.body:read` |

通过用户组授权时，还需核对 `contact:group:readonly` 和用户组数据范围。需要成员的部门关系时，再核对 `contact:user.department:readonly`。程序只使用成员的 `enterprise_email` 访问邮箱，不使用个人联系邮箱 `email`。

相关文档包括 [Lark 授权说明](https://open.larksuite.com/document/home/introduction-to-scope-and-authorization/overview)、[成员字段](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/contact-v3/user/find_by_department.md)和[邮件字段权限](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/mail-v1/user_mailbox-message/batch_get.md)。具体接口、分页和错误码见 [API.md](API.md)。

## 连接企业邮箱

### 1. 启动正式模式

| 系统 | 默认端口 8765 | 改用端口 9876 |
| --- | --- | --- |
| Linux / macOS | `./start.sh` | `./start.sh --port 9876` |
| Windows PowerShell | `.\start.cmd` | `.\start.cmd --port 9876` |

也可以在任意系统直接运行 `uv run --locked --no-dev python -m hub --port 8765`。

**打开终端打印的完整链接，包括 `#` 后面的内容。** 如果只打开了端口地址，会看到图 2。将本次启动的完整链接粘贴到“本机链接”，点击“继续”。这里不要填写 App Secret 或 Lark 令牌。

![打开本机邮箱的验证窗口，输入框接收终端显示的完整本机链接](docs/images/unlock.png)

*图 2　本机访问验证。每次启动服务都会生成新的链接，旧书签中的密钥随上次服务结束而失效。*

> [!WARNING]
> 完整链接可以打开本次邮箱会话。不要转发链接、公开终端截图或将端口映射到公网。请直接使用终端显示的 `127.0.0.1` 地址。

### 2. 填写邮箱设置

首次进入会自动打开“邮箱设置”。以后可点击右上角的齿轮重新打开。下图的 App ID 和地址均为示例，请换成自己的授权信息。

![邮箱设置操作指引，依次标注 App ID、App Secret、邮箱白名单、测试邮箱、测试连接和保存并同步](docs/images/settings.png)

*图 3　首次接入时，建议先只同步一个已授权邮箱。*

| 编号 | 操作 | 填写或检查要点 |
| --- | --- | --- |
| ① | App ID | 从 Lark 应用详情复制。 |
| ② | App Secret | 首次连接时填写。已连接且 App ID 未变时，留空可沿用当前凭证。切换应用或密钥轮换后应填写新值。 |
| ③ | 邮箱白名单 | 建议先填一个完整企业邮箱地址。多个地址可用逗号、分号、空格或换行分隔。 |
| ④ | 测试邮箱 | 填写一个可访问的企业邮箱。配置了白名单时，测试地址也要在名单中。仅测试时需要该字段。 |
| ⑤ | 测试连接 | 依次检查身份认证、通讯录范围、成员及企业邮箱、文件夹、邮件列表与元数据。测试不会保存这份设置。 |
| ⑥ | 保存并同步 | 应用当前配置并开始同步。查看底栏的可访问邮箱数和进度，打开一封已知有正文的邮件验证正文权限。 |

> [!IMPORTANT]
> **白名单留空会尝试同步所有符合条件的已授权邮箱。** 白名单只限制邮件访问，成员列表仍可能显示通讯录授权范围内的其他成员，并标记为“白名单外”。填写地址无法扩大 Lark 授权范围。

### 3. 选择刷新与保存方式

| 设置 | 默认值 | 行为 |
| --- | --- | --- |
| 自动刷新间隔（秒） | `120` | 可填 `0` 至 `86400` 的整数。`0` 关闭定时刷新，仍可手动同步，网络失败后仍可能重试。 |
| 记住凭证，下次自动连接 | 关闭 | 开启后在本机加密保存应用密钥与租户令牌，重启时复用有效凭证。 |
| 在本机缓存邮件元数据 | 关闭 | 开启后在本机 SQLite 中保存邮件列表信息，下次连接时先显示缓存。 |

**首次验证**时，建议先保持两个保存选项关闭。确认预期邮箱可以展开文件夹、查看主题和发件人、打开正文后，再按需扩展白名单并保存。若测试收件箱为空，换一个有邮件的授权邮箱验证元数据。

## 阅读与同步

![深色模式下的单邮箱视图，标注文件夹展开箭头、当前邮箱刷新和加载更多](docs/images/folders.png)

*图 4　选择成员后，可分别操作这个邮箱的文件夹和分页。右上角的太阳或月亮按钮用于切换主题。*

1. **展开文件夹**。点击成员姓名进入其收件箱，点击 ① 上方的箭头展开系统和自建文件夹。拖动栏间分隔线调整宽度，双击可恢复。窄屏下使用左上角菜单和返回按钮切换视图。
2. **同步当前文件夹**。点击 ② 左侧的刷新图标。右上角“全部同步”会重新发现成员、更新各收件箱及当前打开的其他文件夹。“组织成员”旁的刷新图标只更新成员列表。
3. **加载下一页**。点击 ③ 旁的“加载更多”，为当前邮箱和文件夹请求下一页，每页最多 20 封。列表按收件时间排序，下一页未必全是更早的邮件。在“全部收件箱”中，该按钮会推进仍有下一页的邮箱。选定邮箱筛选后，只推进该邮箱。

按 **Ctrl+K** 或 **⌘K** 聚焦搜索框，可搜主题、发件人或所属邮箱。日期、邮箱、未读和附件筛选仅作用于**已加载的邮件**，不搜索正文。底栏显示当前结果的时间范围，不能据此判断这段时间的所有邮件都已加载。

- **阅读**。正式模式只在选中邮件后请求单封正文。优先显示纯文本，HTML 仅提取文字，不加载远程图片和脚本。附件只展示接口返回的信息。复制正文会把内容写入系统剪贴板。
- **未读**。成员旁的数字来自文件夹计数。蓝点表示已确认未读，未显示蓝点也可能是未读状态尚未核对完成。
- **异常**。“异常邮箱”汇总明确拒绝访问、邮箱不存在、成员冻结或离职、未分配地址等情况。字段缺失和网络异常会单独标明。悬停成员可查看状态。
- **停止**。点击“取消”中断当前任务。关闭标签页后服务仍会运行，同一服务的多个标签页共用选择和同步状态。要停止服务，在启动终端按 **Ctrl+C**。

## 本机数据

**记住 Lark 凭证后，重启仍需使用新的本机链接。** 本机访问密钥只供浏览器连接本次服务使用，存入标签页的 `sessionStorage`。Lark 租户令牌由 Python 服务管理，刷新时自动更新。应用直接请求 `https://open.larksuite.com/open-apis`，不使用第三方邮件中转、分析或遥测服务。

| 文件 | 所在目录 | 内容 |
| --- | --- | --- |
| `settings.json` | 配置 | 明文保存 App ID、白名单、间隔和开关。 |
| `credentials.enc` | 配置 | 选择记住凭证后，用 [Fernet](https://cryptography.io/en/latest/fernet/) 加密保存应用身份、App Secret、租户令牌及刷新时间。 |
| `device.key` | 数据 | 本机自动生成的解密密钥。 |
| `metadata.db` | 缓存 | 可选的明文 SQLite 数据库，包含地址、主题、时间、标签和附件说明，不含正文、附件内容或凭证。 |

> [!CAUTION]
> 能同时读取 `device.key` 和 `credentials.enc` 的用户或程序可以还原凭证。只在可信设备上启用记住功能。不要把这些文件上传到仓库、共享目录或公开备份中。

<details>
<summary>查看 Linux、macOS 和 Windows 的存储路径</summary>

| 系统 | 配置目录 | 数据目录 | 缓存目录 |
| --- | --- | --- | --- |
| Linux | `~/.config/lark-mail-hub-web` | `~/.local/share/lark-mail-hub-web` | `~/.cache/lark-mail-hub-web` |
| macOS | `~/Library/Application Support/lark-mail-hub-web` | 与配置目录相同 | `~/Library/Caches/lark-mail-hub-web` |
| Windows | `%LOCALAPPDATA%\lark-mail-hub-web\config` | `%LOCALAPPDATA%\lark-mail-hub-web\data` | `%LOCALAPPDATA%\lark-mail-hub-web\cache` |

Linux 设置了 XDG 路径时，分别使用 `XDG_CONFIG_HOME`、`XDG_DATA_HOME`、`XDG_CACHE_HOME` 下的 `lark-mail-hub-web` 子目录。Linux 和 macOS 上，应用专用目录权限为 `0700`，文件为 `0600`。Windows 使用当前用户目录的访问控制。

</details>

### 清除与卸载

- **忘记凭证**会移除本机保存的凭证和解密密钥。当前内存连接仍可用。要立即结束本次连接，请同时停止服务。若密钥已经泄露，请在 Lark 后台轮换。
- **清除缓存**会删除磁盘缓存中的记录。若开关仍打开，下次同步会重新写入。要长期关闭，请取消勾选并保存。客户端确认撤权后会清理相应数据，离线时可能仍显示上次缓存。
- **卸载**时，先停止服务，再删除项目文件夹。需要一并移除个人数据时，仅删除上表中本应用专用的 `lark-mail-hub-web` 目录。

## 常见问题

| 现象 | 处理方法 |
| --- | --- |
| 找不到 `uv`，或 `./start.sh` 没有执行权限 | 重新打开终端，先运行 `uv --version`。ZIP 解压后脚本没有执行权限时可用 `sh start.sh --demo`。 |
| 无法监听端口或浏览器提示连接失败 | 确认终端中服务仍在运行。若 8765 已被占用，改用 `--port 9876`，打开新打印的链接。 |
| 每次启动都显示“打开本机邮箱” | 复制当前终端中的完整链接。不要沿用上次的密钥，也不要将地址改成 `localhost`。 |
| 设置项呈灰色，无法输入凭证 | 检查右上角是否显示“演示模式”。按 Ctrl+C 停止，去掉 `--demo` 后重新启动。 |
| 身份认证失败 | 核对 App ID 和 App Secret 是否来自同一个 Lark 国际版自建应用。轮换过密钥时重新填写并保存。 |
| 发现成员但缺少企业邮箱 | 核对成员是否已分配企业邮箱、`enterprise_email` 字段是否返回以及成员状态。缺少字段时不能直接判断邮箱不存在。 |
| 能读取通讯录，但文件夹或邮件返回 403 | 依次核对应用身份的文件夹与邮件权限、目标邮箱数据范围、应用发布与审批状态。 |
| 能看到列表但没有正文 | 测试连接只检查到元数据。核对 `mail:user_mailbox.message.body:read`，再打开一封已知包含文字的邮件。 |
| 找不到历史邮件 | 先清除搜索条件和日期筛选，确认所选邮箱与文件夹，再点击“加载更多”。 |
| 同步遇到 429 或断网 | 等待客户端退避重试，避免连续点击刷新。频繁限流时可增大自动刷新间隔或缩小白名单。 |

反馈问题时请注明系统、浏览器、失败步骤和错误码。请遮挡邮箱、邮件内容、应用凭证、令牌和完整启动链接。

## 更新与测试

使用 Git 安装时，先按 Ctrl+C 停止服务，在项目目录执行 `git pull --ff-only`，再按原命令启动。uv 会按更新后的锁文件同步依赖。

开发者可以运行以下命令验证认证、通讯录、邮件分页、同步、存储和本机 HTTP 接口。

```sh
uv sync --locked
uv run --locked pytest -q
```

测试使用模拟接口，无需真实凭证。接入实际组织时，仍需在该租户验证授权范围、字段返回、未读计数和限流行为。
