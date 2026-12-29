# apl-tv-source
APL TV SideStore/AltStore source


## 自动更新（GitHub Actions）

仓库内置 `.github/workflows/update-apl-tv-source.yml` 和 `update_source.py`：

- Release 发布后立即触发；
- 每 30 分钟定时检查一次；
- 也可在 Actions 页面手动运行；
- 自动下载 `apl-tv-ios.ipa`，计算 SHA-256、读取大小并更新 `source.json`；
- 提交后 GitHub Pages 自动部署，SideStore 刷新源即可看到新版本。

注意：当前 buildVersion 按 `3.8.8 -> 30808` 的规则生成。若作者改变 build 号规则，需要改成从 IPA 的 `Info.plist` 读取。
