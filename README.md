# RigPanel Plugins

[RigPanel](https://github.com/IZRINO/RigPanel) 的官方插件源仓库。仓库托管可审查的 Luau 插件源码，通过 Windows CI 确定性打包为不可变 `.rgp` 制品，并在 GitHub Pages 上发布经 **Ed25519** 签名的静态索引。

<p>
<a href="https://izrino.github.io/RigPanel-Plugins/index.json"><img alt="Signed Index" src="https://img.shields.io/badge/index-Ed25519%20signed-2f7cf6?style=flat-square" /></a>
<img alt="Format" src="https://img.shields.io/badge/package-.rgp%20%2F%20.rgp.luau-181b20?style=flat-square" />
<a href="LICENSE"><img alt="License: MPL-2.0" src="https://img.shields.io/badge/license-MPL--2.0-22b573?style=flat-square" /></a>
</p>

* **正式索引地址**：`https://izrino.github.io/RigPanel-Plugins/index.json`

* **主仓库与客户端**：[IZRINO/RigPanel](https://github.com/IZRINO/RigPanel)

* **发布协议规范**：[源仓发布指南](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FIZRINO%2FRigPanel%2Fblob%2Fmain%2Fdocs%2Fplugin-source-publishing.md)

## 使用方式

终端用户无需克隆本仓库。在 RigPanel 桌面端进入 **插件 → 插件源** 即可浏览并选装：

1. 客户端拉取静态索引并使用内置官方公钥验证 Ed25519 签名与防回滚序号。

2. 下载后核对包长度、原始 `SHA-256` 与内容指纹。

3. 导入与设备控制权限均在本机由用户分别确认；安装完成后可完全离线运行，版本更新不会静默执行。

## 当前收录

| 插件 ID | 目标设备 | 版本 | 附带预设 | 说明与证据 | 
| ----- | ----- | ----- | ----- | ----- | 
| `example.pureaural-peq-direct` | NICEHCK PureAural（固件 `0.5`） | `1.0.0` | 仅合成示例预设 | 外部直通 PEQ 与只读预设编号单机试点（[试点证据](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FIZRINO%2FRigPanel%2Fblob%2Fmain%2Fdocs%2Fpureaural-development.md%232026-12-06-%E9%87%8C%E7%A8%8B%E7%A2%91-3-%E5%8D%95%E6%9C%BA%E8%AF%95%E7%82%B9)） | 

> 完整版 `nicehck.pureaural` 将随 RigPanel `0.2.0` 发布并替代该试点候选；历史制品与已签索引将保持不可变归档。

## 发布流水线

```
flowchart LR
  SRC["PR: source.toml + plugins/"] --> CI["Check exact plugin bytes<br/>(plugin check + fixture)"]
  CI --> ART["GitHub Pages<br/>不可变 artifacts/"]
  ART --> SIGN["Protected Env<br/>Ed25519 签名校验"]
  SIGN --> ARCH["publication-archive<br/>history/ 原字节归档"]
  ARCH --> IDX["Pages: index.json"]
  IDX --> APP["RigPanel 客户端验签"]

```

## 仓库结构

```
.
├── source.toml                    # 收录声明（源码目录与最低 RigPanel 版本）
├── plugins/
│   └── pureaural-peq-direct/      # 单插件目录（manifest.toml / plugin.luau / fixture.json / 资源与许可）
├── scripts/                       # 构建与发布辅助脚本
└── .github/workflows/             # PR 字节校验与受保护签名发布工作流

```

## 提交插件（PR 规范）

1. 在 `plugins/<plugin-dir>/` 下提供明文 `manifest.toml`、`plugin.luau`、假 HID `fixture.json`，以及必要的静态资源、许可与来源说明。**不要提交预打包的 `.rgp` 文件**，制品由 Windows CI 直接读取 Git blob 确定性生成。

2. 在 [source.toml](https://www.google.com/search?q=source.toml) 中注册源码目录与最低兼容的 RigPanel 版本；包 ID、分发版本与格式由清单声明决定。

3. 在 PR 描述中注明目标型号、固件版本、实际验证范围及可公开核查的证据链接。

4. **公开材料边界**：

   * 仅保留型号级信息，移除设备序列号、实例串、原始设备日志、录音、本机账户路径及凭据。

   * 仅可随包附带拥有明确再分发许可的预设、图像或其他静态资源。

提交 PR 后，`Check exact plugin bytes` 工作流将基于固定提交构建 `rigpanel-cli`，在最终不可变路径上对 `.rgp` 原字节逐包执行 `plugin check`、`plugin test --fixture`，并校验完整制品树。

<details>
<summary><strong>维护者发布与故障恢复（Runbook）</strong></summary>

从 `main` 手动触发 `Publish official plugin index` 工作流，输入已审查提交的完整 40 位小写 SHA（遵循主仓库[发布契约](https://www.google.com/search?q=https%3A%2F%2Fgithub.com%2FIZRINO%2FRigPanel%2Fblob%2Fmain%2Fdocs%2Fplugin-source-publishing.md)）：

1. **构建与历史复核**：验签全部历史正式索引，从 Pages 核对并复原历史制品，生成未签名目录。

2. **部署制品树**：`github-pages` 环境部署完整制品树并保持现有 `index.json` 原字节不变；`publication-archive` 分支记录候选与序号对应关系。

3. **受保护签名**：`official-index-signing` 环境仅限 `main` 且需维护者审批。通过 `RIGPANEL_INDEX_SIGNING_KEY_B64` Secret 将 Ed25519 PKCS#8 DER 临时写入 runner，校验线上制品原字节通过后执行签名，随后立即清理私钥。公开验签密钥与 `key_id` 分别存放于仓库变量 `RIGPANEL_OFFICIAL_INDEX_KEYS` 与 `RIGPANEL_OFFICIAL_INDEX_KEY_ID`。

4. **归档并上线索引**：签名索引按原字节追加至 `publication-archive` 的 `history/`，随后部署并回读正式 `index.json`。`publication-archive` 仅保存索引与发布状态，历史制品持续由 Pages 提供服务。

**版本不可变性与恢复**：

* 两次 Pages 部署分别使用制品归档提交和签名归档提交作为部署版本。已发布的版本号与制品路径永不复用。

* **签名前失败**：使用同一源码 SHA 重新触发发布流程即可。

* **索引已归档但 Pages 部署或回读失败**：重跑失败的索引任务，或手动触发 `publish_archived_index` 复验并部署最新归档的原字节。

</details>

## 许可

仓库源码采用 [Mozilla Public License 2.0 (MPL-2.0)](https://www.google.com/search?q=LICENSE) 许可，各插件目录内的第三方素材与来源声明以对应文件为准。
