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
