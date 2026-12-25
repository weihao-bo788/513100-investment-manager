# 513100 官方 PCF 实时接口核验记录（2026-12-25）

## 本阶段结论

本次只读浏览器审计成功完成。已找到并验证国泰基金页面实际使用的 ETF PCF 查询接口，并从该接口取得多个历史日期的 PCF 原始文件。该发现显著改善了历史 PCF 数据的可获取性，但**没有证明这些历史文件在各自交易日当时的首次公开时间**，因此仍不能据此宣布历史发布时间/未来函数审计通过，也不启动正式回测。

## 执行与证据

- GitHub Actions：`Audit SSE ETF detail page JavaScript and browser Network (read-only)`
- Run ID：`51758447644`
- Run URL：https://github.com/weihao-bo788/513100-investment-manager/actions/runs/51758447644
- Head commit：`76bc01b860746873e6b2e0d1c37d55808614b71c`
- Job：`audit`，最终结论 `success`
- Artifact：`sse-etf-page-js-audit`，Artifact ID `17838326323`
- Artifact SHA-256：`1459b1f589b0e356fee09eb16b3c015b111950789d006f842134a5b5730c3d0f`
- Artifact 大小：1,034,844 bytes；本地解压后包含 81 个文件，约 4.70 MB。
- 全程只读；未登录、未执行申购赎回或其他状态变更。

## 一、国泰基金官网：确认可用的官方 PCF 查询链路

客服提供的精确页面 URL：

`https://e.gtfund.com/Etrade/Jijin/view/id/513100`

浏览器导航返回 HTTP 200，页面标题为“基金详情”，页面内可见“申购/赎回清单”标签。通过页面可见控件及页面自身下载处理程序，成功取得 PCF 文件。

浏览器 Network 捕获到的页面查询请求：

- URL：`https://e.gtfund.com/Etrade/Public/cochin/info.etf`
- 方法：POST
- Content-Type：`application/json; charset=UTF-8`
- 请求体示例：
  `{"api":"info.etf","params":{"code":"513101","date":"2026-12-24T00:00:00.000Z"}}`
- 返回结构含 `info`、`t-1`、`t`、`securities`；可读出交易日、前交易日、NAV、NAVperCU、申赎限制及成分证券。
- 页面内部使用一级市场代码 `513101` 查询，但返回数据中的基金代码/交易品种对应 513100；历史早期记录字段名称存在制度/格式差异，不能只依赖单一代码字段判断。

页面下载动作实际触发的 URL 模式：

`https://m.gtfund.com/cochin/etf/download/513101/YYYYMMDD`

本次通过页面原生下载处理程序成功保存 5 份文件，均有文件长度及 SHA-256：

| 日期 | 文件名 | 字节数 | SHA-256 |
|---|---|---:|---|
| 2026-12-25 | ssepcf_513101_20261225.xml | 42,769 | d43bbbbd89149c04eee5b3013adb4c2afdaedc04066e4c585b1d332cd78c13f9 |
| 2026-12-24 | ssepcf_513101_20261224.xml | 42,770 | d05c0e8d9228a58edd6e84e7efc768acf5beaa4a295dddeccf53e06da10977bd |
| 2025-12-25 | ssepcf_513101_20251225.xml | 43,114 | e13a931f35e7813353a9d3ca54f28fe4f0c3b8ad98c8b298215ea83d861d8fdd |
| 2020-04-20 | 5131000420.ETF | 5,428 | 4aed0da282f5a09e5c6e4ea667bd0f601063e6a19327ada86ca76487142eeccb |
| 2013-05-15 | 5131000515.ETF | 5,280 | 5019450efac07d42e2c18de0249e716a008f0a020089d158a5bf83e768712291 |

历史抽样返回状态均为 HTTP 200，且有成分证券数据。2013、2020 文件为旧格式，2025、2026 文件为 XML 格式；因此后续解析器必须按格式版本/字段差异处理，不能用单一 XML 解析逻辑覆盖全历史。

## 二、上交所官方页面与接口

已访问官方详情页：

`https://www.sse.com.cn/disclosure/fund/etflist/detail.shtml?etfClass=33&fundid=513100`

页面显示 513100、最新公告日期 2026-12-25，以及当日 PCF 核心信息。浏览器真实 Network 请求捕获到两个同源查询：

- `https://query.sse.com.cn/commonQuery.do?...sqlId=COMMON_SSE_CP_JJLB_ETFJJGK_GGSGSHQD_JBXX_C&...FUNDID2=513100`
- `https://query.sse.com.cn/commonQuery.do?...sqlId=COMMON_SSE_CP_JJLB_ETFJJGK_GGSGSHQD_COMPONENT_C&...FUNDID2=513100`

两个请求均 HTTP 200，分别返回 PCF 基本信息和成分证券信息，响应体已保存并计算 SHA-256。

页面脚本 `funddetail_new.js` 显示下载处理器会请求：

`https://query.sse.com.cn/etfDownload/downloadETF2Bulletin.do?&etfType=44`

本次对该下载地址做了 3 次只读测试，HTTP 状态虽为 200，但响应体均为 105 字节 JSON 错误：`success:false`、`系统繁忙...`，没有返回 PCF 文件。不能把 HTTP 200 误判为下载成功。当前可确认上交所查询接口可读，PCF 下载端点本次未成功；国泰基金官方页面的历史下载链路则已成功。

## 三、数据用途与限制

已确认可建立的历史 PCF 数据采集链路：

1. 以国泰基金页面的 `info.etf` POST 请求查询指定日期；
2. 读取返回交易日、NAV、NAVperCU、申赎限制及成分证券；
3. 按页面原生下载模式取得对应日期原始文件；
4. 保存原始响应、文件字节数、SHA-256、查询请求体、查询日期及返回交易日；
5. 按 2013 旧格式、2020 格式切换及 2025/2026 XML 格式分别解析，并逐条做字段/成分核验。

**关键限制：**本次抓取时间是 2026-12-25。历史日期查询成功，只证明当前能够回溯下载这些日期的 PCF；下载文件名中的日期、PCF 内的 TradingDay、当前响应的 HTTP Date，均不能证明历史首次公开时间。当前响应的 `Date` 也不是历史发布时刻。不得把当前可回溯下载当成当时可用。

此外，本次抽样只覆盖 2013-05-15、2020-04-20、2025-12-25、2026-12-24、2026-12-25，不能代表全历史逐日完整性。需要进一步对全量日期执行查询、文件下载、字段解析、重复/缺失/异常检查，并继续寻找历史首次公开时间的独立证据。

## 四、下一阶段建议

1. 将国泰基金 `info.etf` 查询与 `m.gtfund.com/cochin/etf/download/513101/YYYYMMDD` 下载链路纳入正式只读采集脚本。
2. 对全量历史交易日做分页/逐日下载和校验，记录请求参数、HTTP 状态、响应头、原始文件 hash、解析结果和失败原因。
3. 统一 PCF 历史日期与 NAV 的交易日定义，特别处理 `PreTradingDay`、节假日、非交易日及旧格式字段。
4. 单独审计历史首次公开可用时间；在找到逐日官方时间戳/存档快照前，将时间可用性标记为“未验证”，不用于回测信号。
5. 上交所当前下载端点仍需查明触发“系统繁忙”的真实原因；不可因国泰链路成功就忽略上交所原始来源核验。

## 证据归档

本次完整原始证据已由 GitHub Actions artifact 保存（有效期以 GitHub artifact 页面为准）。Artifact 内包括上交所页面 HTML、脚本、Network 请求及响应体，国泰基金页面 HTML、Network 请求及响应体、5 份历史 PCF 下载文件及审计 JSON。
