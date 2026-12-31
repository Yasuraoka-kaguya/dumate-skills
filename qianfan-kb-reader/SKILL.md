---
name: qianfan-kb-reader
description: 千帆平台知识库只读连接器。用户要查询千帆知识库、查看某知识库有哪些文档、读取文档切片、按问题检索知识库内容时使用；通过已配置的千帆 OpenAPI 凭证读取真实数据，不编造知识库内容，不执行写入。
---

# 千帆知识库（只读连接器）

用随技能附带的 `scripts/qianfan_kb.py` 调用千帆平台 OpenAPI。它只依赖 Python 3 标准库，支持列出知识库、查看文档、查看切片和检索知识库。**当前版本严格只读**：不提供新增、修改、删除、上传或重建索引能力。

## 先检查连接

在技能根目录运行（Windows 下如 `python` 不可用，可换 `py -3`）：

```text
python scripts/qianfan_kb.py doctor
```

脚本输出 JSON。`"ok": true` 且 `"connection": "ok"` 才表示配置和网络都正常。不要在回答中展示任何凭证值；脚本也不会打印 SK。

脚本会按以下顺序取得凭证：优先使用环境变量 `QIANFAN_KB_ACCESS_KEY` / `QIANFAN_KB_SECRET_KEY`；如果它们没有值，则读取 `config.json` 中 `keyFile` 指向的技能包外本地密钥文件（当前指向用户已提供的 `E:/太行实验室/Dumate_workspace/key_private.txt`，文件本身不在包内）。如果报缺少凭证或 `KEY_FILE_NOT_FOUND`，请告诉用户：本地运行时检查该文件是否仍在原位置；云端沙箱运行时则需要由平台管理员通过 Vault/Credential 或运行环境注入上述两个环境变量。不要把 AK/SK 写进聊天、`SKILL.md` 或脚本：

- `QIANFAN_KB_ACCESS_KEY`
- `QIANFAN_KB_SECRET_KEY`

`QIANFAN_KB_BASE_URL`、`QIANFAN_KB_PROJECT_ID`、`QIANFAN_KB_RERANK_MODEL` 可用环境变量覆盖。连接地址和项目 ID 的当前值已写在随包的 `config.json`，不需要用户重复提供。也支持 `QIANFAN_KB_KEY_FILE` 环境变量覆盖外部密钥文件位置；脚本不会打印密钥文件内容。

## 常用操作

所有命令都输出 UTF-8 JSON；`--kb` 同时接受知识库名称或 ID。

1. 看有哪些知识库：

   ```text
   python scripts/qianfan_kb.py kb list
   ```

2. 看一个知识库的详情：

   ```text
   python scripts/qianfan_kb.py kb get --kb "知识库名称"
   ```

3. 看知识库里的文档及处理状态：

   ```text
   python scripts/qianfan_kb.py doc list --kb "知识库名称"
   ```

   加 `--all` 按 `nextMarker` 继续翻页；文档很多时先用默认一页（最多 100 条），不要无限拉取。

4. 看某个文档的切片列表：

   ```text
   python scripts/qianfan_kb.py chunk list --kb "知识库名称" --doc-id "文档ID"
   ```

   默认每条内容最多显示 600 字符并标注 `contentTruncated`。需要完整原文时调用 `chunk get --kb ... --chunk-id ...`。列表接口未返回内容时可改用 `doc get` 看状态，或直接 `query`。

5. 按问题检索知识库：

   ```text
   python scripts/qianfan_kb.py query --kb "知识库名称" --question "用户的问题"
   ```

   可选：`--top 5`、`--type hybrid|semantic|fulltext`、`--threshold 0.0`、`--expand-chunk`。默认只取前 5 条、每条最多 1200 字符；需要更多时显式增加 `--top` 或 `--max-content-chars`。

检索需要 `rerankModelName`。随包默认使用已在本环境实测可用的 `lzw-vl-rerank-2b`，也可用 `QIANFAN_KB_RERANK_MODEL` 或 `--rerank-model` 覆盖；不要臆造其他模型名。用户问“怎么配置/查资料”可先列文档和切片，不依赖检索模型。

## 回答规则

- 先确认知识库名称。只有一个明显匹配时可直接用；名称重复或指代不明时列出候选并让用户选，不要默认读“测试”库。
- 回答知识库内容时，只依据检索/切片返回的原文；标注来源文档名和 `chunkId`。没有命中就说没检索到，不把模型自身知识说成知识库内容。
- `available` 或 `completed` 表示文档已有可用索引（实测本平台文档列表会返回 `completed`）；若 `status` 是 `not_configured`、`parsing`、`indexing`、`queuing` 等，提醒用户文档尚未完成处理，此时切片可能为空。`parseError`/`error` 时说明处理失败。不要声称已自动重建。
- 检索无结果时，可先确认文档是否 `available`，再减少 `--threshold` 或扩大 `--top` 重试一次；仍无结果就如实说明。
- 用户要求“添加信息、上传文件、修改切片、删除知识库/文档”等写入操作时，明确回复：当前是只读试运行版，不能写入，以免误改。不要用其他程序、直接 HTTP 或控制台代做写入。
- 不要把 `--config` 指向的文件内容、AK/SK、Token 或请求签名展示出来；也不要复述环境变量里的密钥。

## 排错

| 输出/现象 | 处理 |
|---|---|
| `缺少凭证` / `KEY_FILE_NOT_FOUND` | 本地运行检查 `keyFile` 原路径；云端运行需注入 `QIANFAN_KB_ACCESS_KEY`、`QIANFAN_KB_SECRET_KEY` |
| `AuthenticateError` / 签名错误 | 检查 AK/SK 是否配反、是否过期；检查运行机器时间是否准确 |
| `code: 401` / 无当前接口权限 | 检查 `projectId` 是否属于凭证可访问的项目 |
| 网络错误/超时 | 运行环境需要能访问 `config.json` 里的内网地址；检查网络/防火墙，不要换未知地址重试 |
| `--kb` 未找到 | 先运行 `kb list`，使用完整名称或 UUID |

本地直接运行而非在搭子中运行时，可用 `--config 本地配置文件路径` 或 `QIANFAN_KB_CONFIG` 指向**技能包之外**的本地 JSON 配置文件。该文件可含 `accessKey`、`secretKey`、`rerankModel`、`knowledgeBaseId`、`keyFile`，绝不能把含真实密钥的文件打进技能包。
