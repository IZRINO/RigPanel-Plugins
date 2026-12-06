# RigPanel 官方插件源

此仓库维护 RigPanel 的可审查插件源码和签名静态目录。首发为 `example.pureaural-peq-direct 1.0.0`，依据 PureAural 固件 `0.5` 单机试点，仅随附合成预设。[正式目录](https://izrino.github.io/RigPanel-Plugins/index.json) · [试点证据](https://github.com/IZRINO/RigPanel/blob/main/docs/pureaural-development.md#2026-12-06-里程碑-3-单机试点)

## 提交插件

- 在 `source.toml` 声明源码目录和最低 RigPanel 版本。包 ID、分发版本和格式由清单决定。
- `plugins/` 按插件存放 `manifest.toml`、`plugin.luau`、资源、假 HID `fixture.json`、许可和来源说明。`.rgp` 由 Windows CI 打包。
- 提交 PR 时附型号、固件、复验范围和公开证据。公开材料限型号级，移除序列号、设备实例串、原始设备日志、录音、账户路径和凭据。只有获得再分发许可的资源才可随包。
- `Check exact plugin bytes` 使用固定 RigPanel 提交构建 CLI，按 Git blob 打包，在最终制品路径运行 `plugin check`、`plugin test --fixture`，再验证完整制品树。

源码使用 MPL-2.0。见 [LICENSE](LICENSE) 和各插件的来源说明。

## 发布

维护者从 `main` 手动运行 `Publish official plugin index`，输入已审查源码的完整小写提交 SHA。发布遵循 [RigPanel 发布契约](https://github.com/IZRINO/RigPanel/blob/9cd5af65a75fc35c5a0915341a32e7fa6e32f7a6/docs/plugin-source-publishing.md)。

1. 构建任务验签全部正式索引，从 Pages 核对和复原历史制品，再构建未签名目录。
2. `github-pages` 环境部署完整制品树，沿用当前索引的原字节。`publication-archive` 分支记录候选与本次序号的对应关系。
3. `official-index-signing` 环境只允许 `main`，须经维护者审批。签名步骤使用 `RIGPANEL_INDEX_SIGNING_KEY_B64` 环境 Secret，将 Ed25519 PKCS#8 DER 暂存于 runner 临时区。固定工具核对线上制品原字节后签名，随后清理私钥文件。库变量 `RIGPANEL_OFFICIAL_INDEX_KEYS` 和 `RIGPANEL_OFFICIAL_INDEX_KEY_ID` 分别保存公开验签密钥和签名 key ID。
4. 签名索引按原字节追加到 `publication-archive` 的 `history/`，然后部署并回读正式索引。该分支只保存索引和发布状态，历史制品继续由 Pages 供应。

两次 Pages 部署分别使用制品归档提交和签名归档提交作为部署版本。签名前失败时可用同一源码 SHA 重新运行发布。索引归档后，若 Pages 部署或回读失败，重跑失败的索引任务，或手动运行 `publish_archived_index` 复验并部署最新归档的原字节。恢复任务依赖公开的签名归档和线上制品。保留不可变制品，发布过的版本及地址不能复用。用户的安装和设备授权沿用 RigPanel 本机流程。
