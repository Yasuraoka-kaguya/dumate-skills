# dumate-skills

本仓库是 DuMate（百度搭子）定制技能的**私有版本存档**，保存我们已经生成并交付的技能源码、各正式版本快照，以及对应的原始压缩包。`main` 分支是当前最新版本；历史标签和 GitHub Releases 用来回看或下载任一保留版本。

> **访问与保密**：仓库为私有，仅限获授权的使用者。技能资料包含内部讲话画像、行业措辞与企业介绍信息，请勿公开转发或转为公开仓库。仓库不包含 AK/SK、访问令牌或本地私有密钥文件；请不要把任何真实凭证提交到 Issue、提交记录或技能文件中。

## 当前内容

| 技能 | 当前 `main` 版本 | 用途 |
| --- | --- | --- |
| [speech-expander-yj](speech-expander-yj/) | `1.8.0-yj` | 领导讲话/汇报材料智能扩写：个人画像、山西云时代行业口径、材料型谈参、文风审计与 Word 生成。 |
| [qianfan-kb-reader](qianfan-kb-reader/) | `0.1.1` | 千帆平台知识库只读连接器：列知识库/文档/切片，按问题检索。 |

## 版本索引

每个正式版本有一个带注释的 Git 标签；GitHub Releases 附上该版本交付时的 zip 原件（资产名称做了统一，内容与本地交付包逐字节相同，校验值见 [`versions.json`](versions.json)）。

| 技能 | 版本 | Git 标签 | Release 资产 | 版本要点 |
| --- | --- | --- | --- | --- |
| `speech-expander-yj` | `1.6.0-yj` | `speech-expander-yj-v1.6.0-yj` | [`speech-expander-yj-v1.6.0-yj.zip`](https://github.com/Yasuraoka-kaguya/dumate-skills/releases/tag/speech-expander-yj-v1.6.0-yj) | 保留的初始基线：阳军个人画像与 yj 定制版。 |
| `speech-expander-yj` | `1.7.0-yj` | `speech-expander-yj-v1.7.0-yj` | [`speech-expander-yj-v1.7.0-yj.zip`](https://github.com/Yasuraoka-kaguya/dumate-skills/releases/tag/speech-expander-yj-v1.7.0-yj) | 材料型谈参分流、文风指标与门控、山西云时代 yunc 默认口径；同时不再在文档末尾追加生成标识。 |
| `speech-expander-yj` | `1.8.0-yj` | `speech-expander-yj-v1.8.0-yj` | [`speech-expander-yj-v1.8.0-yj.zip`](https://github.com/Yasuraoka-kaguya/dumate-skills/releases/tag/speech-expander-yj-v1.8.0-yj) | 默认 yunc 口径下主动、自然地融入山西云时代企业身份和企情介绍。 |
| `qianfan-kb-reader` | `0.1.1` | `qianfan-kb-reader-v0.1.1` | [`qianfan-kb-reader-v0.1.1.zip`](https://github.com/Yasuraoka-kaguya/dumate-skills/releases/tag/qianfan-kb-reader-v0.1.1)（另附 flat 包） | 千帆平台知识库只读连接器（试运行版）：列知识库、文档和切片，按问题检索；不含写入能力。 |

- `speech-expander-yj` 的 `1.7.0-yj` 与 `1.8.0-yj` 是本次对话中实际修改发布的版本；`1.6.0-yj` 是修改前保留的初始基线。
- 另有内部开发检查点标签 `checkpoint-speech-expander-yj-v1.7.0-before-footer-removal`：保存 v1.7.0-yj 去除输出末尾生成标识之前的备份。它只保留在 Git 历史中，**不是正式发行版**，对应 Release 不单独发布。
- `qianfan-kb-reader` 的早期 `0.1.0` 草稿包已被 `0.1.1` 覆盖，未保留可上传的原始压缩包；这里归档的是实际保留并交付的 `0.1.1`。Qianfan Release 同时附标准目录包与平铺目录备用包。

## 取得某个版本

- 直接下载：打开 [Releases](https://github.com/Yasuraoka-kaguya/dumate-skills/releases)，选择版本标签，下载对应 zip。
- 检出某个标签（私有仓库需先完成 GitHub 身份认证）：

```text
git clone https://github.com/Yasuraoka-kaguya/dumate-skills.git
cd dumate-skills
git tag
git checkout speech-expander-yj-v1.7.0-yj
```

也可以从任一版本标签新建分支，例如 `git switch -c restore-v1.7 speech-expander-yj-v1.7.0-yj`。`main` 包含最新的语音扩写技能与千帆知识库连接器；较早的标签只包含该版本当时存在的技能目录。

## 安全与配置说明

- **凭证不入库**：`speech-expander-yj` 中语音/OCR 的密钥配置项为空，需要在本机用环境变量或本地配置提供。`qianfan-kb-reader/config.json` 只有连接地址、项目标识和 `keyFile` 的本机路径引用，不含 AK/SK；真实密钥文件位于仓库之外，被忽略规则排除。
- `qianfan-kb-reader` 的配置可能包含内部地址和项目标识，因此本仓库保持私有。云端或他机部署前请把 `keyFile` 改为实际可用的本地路径，或通过 `QIANFAN_KB_ACCESS_KEY` / `QIANFAN_KB_SECRET_KEY` 注入凭证。
- 标签和提交记录是历史快照，不要为了更新身份验证信息而改写已发布历史；更新技能时请新建提交与新版本标签。
