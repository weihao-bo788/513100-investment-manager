# 513100 官方净值查询 iframe：浏览器 Network 捕获指南

日期：2026-12-25  
目标：取得国泰基金官方“业绩—净值查询”iframe 的真实页面资源与查询请求。  
目标页面：https://www.gtfund.com/product/productlist/haiwai/513100/netvalue/index.html  
已确认 iframe：https://www.gtfund.com/webapps/products/products-yeji?fundcode=513100

## 为什么需要这一步

网页读取工具能够确认外层页面和 iframe 地址，但不能执行 iframe 内查询控件，也不能读取浏览器开发者工具 Network 请求。公开网页索引本轮没有提供可验证的脚本 URL 或 API 路由。因此不能猜测接口地址。

## 推荐方式：Chrome / Edge 桌面浏览器

1. 打开目标页面。
2. 按 F12（或菜单“更多工具 → 开发者工具”），进入 **Network（网络）**。
3. 勾选 **Preserve log（保留日志）**；如有缓存干扰，可勾选 **Disable cache（停用缓存）**。
4. 选择 **All**，先清空已有记录，再刷新页面。
5. 等页面加载完成，找到 URL 含 `products-yeji?fundcode=513100` 的 iframe Document 请求；记录其 Request URL、Request Method、Status、Response Headers。
6. 在页面“净值查询”区域选择一个较短的历史日期范围（例如 2026-12-01 至 2026-12-10），点击“查询”。
7. 回到 Network，筛选 **Fetch/XHR**，找到点击查询后新增的请求。逐一记录：
   - Request URL、Request Method、Query String / Form Data / Request Payload；
   - Status、Response Headers；
   - Response 原文（保留完整 JSON/HTML，不要只截取净值字段）；
   - Initiator（发起脚本/调用栈，如可见）。
8. 对疑似 JS 资源，记录完整 URL；可在 Sources 中查看引用脚本，但不要修改或执行页面代码。
9. 导出 HAR（Network 请求列表右键 → Save all as HAR with content），并另存相关 JS 文件或复制其 URL。

## 隐私与安全

- 只在未登录的公开产品页面操作；不要登录基金账户。
- 导出前检查 HAR 是否包含 Cookie、Authorization、个人账号信息或其他令牌。若有，先删除/脱敏后再分享。
- 不需要提供任何密码、验证码、账户截图或个人信息。
- 最有价值的是 iframe Document、相关 JS、点击查询触发的 XHR/fetch 请求及其完整响应。

## 如何判定结果

- 若响应只有净值日期、单位净值、累计净值和分页字段：可用于评估 NAV 数值覆盖，但**不能**证明历史首次公开时间。
- 若响应存在创建/上传/审核/发布/公开时间、版本号、修订/撤回/重发记录：仍需核对字段定义、时区、精度、历史完整性及是否为首次对公众可见时间。
- 当前页面响应头的 Date、Last-Modified、ETag 只描述当前 HTTP 资源/响应，不能自动视为历史 NAV 逐条时间戳。
- 测试环境响应不得未经生产环境对照验证就替代生产数据。

## 回测门槛

在逐日 NAV 可用时间没有可靠证据、或明确采用经批准且标注为保守代理的可用时间规则之前，正式回测继续暂停。此指南只用于获取证据，不代表审计通过。
