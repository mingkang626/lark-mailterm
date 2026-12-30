# Lark 国际版接口核对记录

实现仅访问 `https://open.larksuite.com/open-apis`。下列链接指向 Lark 国际版开发者文档，使用其 Markdown 版本查看字段表。表中“本地”指客户端采用的保守节流策略，不代表平台公布的配额。

| 参考文档 | 请求与字段 | 速率依据 |
| --- | --- | --- |
| [自建应用认证](https://open.larksuite.com/document/ukTMukTMukTM/ukDNz4SO0MjL5QzM/auth-v3/auth/tenant_access_token_internal.md) | POST `/auth/v3/tenant_access_token/internal`，JSON 为 app_id、app_secret。令牌和 expire 秒数位于响应顶层 | 本地最小间隔 1 秒，按 expire 提前刷新 |
| [授权范围](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/contact-v3/scope/list.md) | GET `/contact/v3/scopes`，合并 department_ids、user_ids、group_ids，每页 50 | 本地间隔 210 毫秒 |
| [子部门](https://open.larksuite.com/document/server-docs/contact-v3/department/children.md) | GET `/contact/v3/departments/{id}/children`，fetch_child=false，手动遍历各层，每页 50 | 本地间隔 210 毫秒 |
| [直属成员](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/contact-v3/user/find_by_department.md) | GET `/contact/v3/users/find_by_department`，department_id 为 0 时校验全员范围，直属成员由 items 返回，每页 50 | 每秒 50 且每分钟 1000 |
| [单独授权成员](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/contact-v3/user/batch.md) | GET `/contact/v3/users/batch`，重复 user_ids 参数，指定 user_id_type=open_id | 每秒 50 且每分钟 1000 |
| [用户组成员](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/contact-v3/group-member/simplelist.md) | GET `/contact/v3/group/{id}/member/simplelist`，分别取用户和部门，memberlist 返回 member_id | 本地间隔 210 毫秒 |
| [文件夹](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/mail-v1/user_mailbox-folder/list.md) | GET `…/folders`，folder_type 为 1 或 2，items 中取 id、name、parent_folder_id、unread_message_count | 每秒 5 |
| [邮件 ID](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/mail-v1/user_mailbox-message/list.md) | GET `…/messages`，指定 folder_id、page_size=20。items 是 ID 数组。only_unread=true 可查询未读 ID | 每秒 10 |
| [批量元数据](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/mail-v1/user_mailbox-message/batch_get.md) | POST `…/messages/batch_get`，format=metadata，每批最多 20 个 message_ids。按 data.messages 中的 message_id 配对 | 每秒 10 |
| [单封详情](https://open.larksuite.com/document/uAjLw4CM/ukTMukTMukTM/reference/mail-v1/user_mailbox-message/get.md) | GET `…/messages/{id}`，format=full，读取 data.message，解析 Base64URL 正文。只在点击时请求 | 每分钟 100 |

表中邮件前缀为 `/mail/v1/user_mailboxes/{完整企业邮箱}`，每个路径段独立 URL 编码。所有分页请求首轮省略 page_token，以 has_more 和 page_token 继续，遇到游标缺失或循环即停止。文件夹列表无分页参数。全员授权时 scopes 返回一级部门，使用根部门直属成员查询的权限校验区分全员与部分授权。部分授权按返回的范围遍历。

## 错误与资源控制

[平台限流](https://open.larksuite.com/document/ukTMukTMukTM/uUzN04SN3QjL1cDN.md)以 HTTP 429 或 99991400 识别。全局最多六个并发请求，各接口分开排队。依据 x-ogw-ratelimit-reset 秒数或 Retry-After 秒数延后请求，网络和 5xx 错误指数退避并加入抖动。每次请求最多五次尝试。令牌并发刷新使用异步锁。

[平台通用错误](https://open.larksuite.com/document/ukTMukTMukTM/ugjM14COyUjL4ITN.md)中 99991663、99991677 等可触发一次重新认证，99991672 等表示缺少应用权限。邮件错误按具体接口和 HTTP 状态解析。列表或文件夹的 1230003 表示内部错误，批量元数据接口 HTTP 400 的 1230003 表示邮箱不存在。详情接口区分 1235013 邮箱不存在、1234034 邮件不存在和 1234017 无权访问。

元数据不会写入正文、body_preview、附件 body 或原始 API 响应。附件大小及逐封未读标记不保证随元数据返回。客户端只使用可确认的数据，不把 message_state 当作已读标志。企业邮箱缺失字段与显式空字符串分开处理。具体租户是否省略空字段、数据权限是否已发布和实际配额需要首次接入验证。
