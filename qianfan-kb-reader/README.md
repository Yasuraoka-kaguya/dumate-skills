# 千帆知识库只读连接器（v0.1.1）

这是给 DuMate（百度搭子）自定义技能用的试运行包：让搭子通过千帆 OpenAPI 读取已授权的知识库。

## 包里有什么

- `SKILL.md`：搭子读取的技能说明、触发条件与回答规则
- `scripts/qianfan_kb.py`：只依赖 Python 3 标准库的只读 CLI
- `config.json`：非敏感的连接地址、项目 ID 和默认重排模型名

**包内没有任何 AK/SK。** 不要把密钥粘贴到对话、写进 `SKILL.md` 或脚本。

## 在 DuMate 中试用

1. 在 DuMate 的「技能」页面安装 `qianfan-kb-reader.zip`。
2. **本机桌面版快捷路径：** 随包 `config.json` 的 `keyFile` 已引用你的 `E:\太行实验室\Dumate_workspace\key_private.txt`（只引用路径，密钥文件本身不在 zip 内）。如果 DuMate 运行在本机并允许该路径，上传后直接说“用千帆知识库技能检查一下连接”即可，不需要把密钥粘进对话。
3. **云端/沙箱路径：** 如果它看不到该本地路径，在会话/凭证库（Vault）中配置两条类型为 `ENV` 的凭证：
   - 变量名 `QIANFAN_KB_ACCESS_KEY`，值填 Access Key；
   - 变量名 `QIANFAN_KB_SECRET_KEY`，值填 Secret Key。
4. 确认这次会话绑定了含上述凭证的 Vault，并挂载了本技能（个人版入口名称可能不同，看到“凭证/环境变量”就填这两项）。
5. 新开或刷新会话后说：

   > 用千帆知识库技能检查一下连接。

   正常时 `doctor` 会返回 `"ok": true, "connection": "ok"` 和知识库总数。

6. 然后可以直接问：

   > 千帆知识库有哪些？  
   > “发言稿-测试”知识库有哪些文档？  
   > 在“发言稿-测试”知识库里查一下：2025年营业收入目标是多少？

如果运行环境既看不到 `keyFile` 又没有 Vault/环境变量入口，`doctor` 会提示缺少凭证或 `KEY_FILE_NOT_FOUND`。这是预期的安全行为：不要用把密钥打进 zip 的办法绕过，等有凭证注入方式后再做端到端测试。

## 本地直接试用

在能访问千帆平台地址的电脑上，准备技能包之外的本地配置文件（如 `config.local.json`）：

```json
{
  "accessKey": "你的 Access Key",
  "secretKey": "你的 Secret Key"
}
```

然后在技能根目录运行：

```text
python scripts/qianfan_kb.py --config D:\path\to\config.local.json doctor
python scripts/qianfan_kb.py --config D:\path\to\config.local.json kb list
python scripts/qianfan_kb.py --config D:\path\to\config.local.json doc list --kb 发言稿-测试
python scripts/qianfan_kb.py --config D:\path\to\config.local.json query --kb 发言稿-测试 --question "2025年营业收入目标是多少？"
```

也可以把凭证放进 `QIANFAN_KB_ACCESS_KEY`、`QIANFAN_KB_SECRET_KEY` 环境变量；脚本优先读环境变量，其次读 `--config` 指向的外部本地 JSON，或其中 `keyFile` 指向的外部文本（`QIANFAN_KB_KEY_FILE` 亦可覆盖）。本机快捷路径直接用原始 key 文件，不需要创建含密钥的 JSON。不要把含密钥的文件打进或上传到技能包。

## 当前边界

- 只读：列知识库、看文档/切片、检索；不含上传、新增/修改/删除切片或知识库。
- 需要运行环境能访问 `config.json` 里的内网地址。
- 首次端到端目标是用你的搭子会话完成 `doctor` 和一次真实检索；若搭子沙箱不通内网，本机通过 CLI 成功不等于云端一定可达。
