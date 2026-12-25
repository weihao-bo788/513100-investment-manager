# 513100 纳指投资管家

一个可添加到 iPhone 主屏幕的静态 PWA 页面。

## 部署到 GitHub Pages
1. 将本目录全部文件上传到仓库 `weihao-bo788/513100-investment-manager` 的 `main` 分支，保持目录结构。
2. 打开仓库 Settings → Pages，Build and deployment 选择 **GitHub Actions**。
3. 等待 Actions 中 `Deploy 513100 Investment Manager` 成功。
4. 访问 `https://weihao-bo788.github.io/513100-investment-manager/`。
5. iPhone Safari 打开网址 → 分享 → 添加到主屏幕。

## 当前功能
- 本地录入持仓市值、均价、场内价、参考净值、现金预算。
- 计算估算溢价率和持仓浮动盈亏。
- 纳指回撤阶梯情景表。
- 每周复盘清单、数据导入导出。
- PWA 基础离线缓存。

## 重要限制
行情与参考净值需要手动录入；没有接入实时行情、券商账户、后台通知或自动风险监测。浏览器本地存储不等同于云端备份。此工具仅供记录与情景测算，不构成投资建议。

## 历史数据审计联系状态（2026-12-25）
- 上交所技术支持于13:22回复要求使用公司邮箱；个人Gmail渠道不受理，状态为“上交所要求公司邮箱，个人渠道关闭”。不再等待或重发该个人邮箱咨询。
- 国泰基金咨询继续等待；两个工作日无回复后再催办。任何催办邮件须先经用户审阅并明确确认发送。
- 正式回测启动条件不变，详见 [NAV/PCF历史可用时间审计记录](NAV_PCF_AVAILABILITY_AUDIT.md)。
