# 领导讲话/汇报材料智能扩写助手

> **技能包版本：v1.6.0-yj（yj 定制版，内置阳军画像）**。交互配置沿用 v3.3 规则结构；v3.3 是子系统规则代际，不是技能包版本号。版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## 与上一版的差别（v1.6.0-yj）

只新增一位可选领导画像，流程与检查逻辑不变：

- `references/style_profiles/阳军_profile.json`：据 20 篇 2024—2026 年山西云时代内部材料（职代会/工代会、经营调度会、党建与党风廉政、政绩观学习教育、签约致辞、座谈汇报、主持词、表态发言）提取，样本数 20、置信度 0.6（资料充分度启发值）。
- 调用方式：`--style 阳军` 或 `--leader-profile 阳军`；默认风格仍是戎劲光，不指定时行为不变。
- 人读版摘要：[阳军风格摘要.md](阳军风格摘要.md)（高频词、标志性短语、句式和开篇结尾习惯、语气四维、使用边界）。
- 语料是内部材料，不随包分发；要重训需自备目录，见下文“重新学习领导风格”。

## 组件分工

- `scripts/interaction_engine.py` 负责信息收集和输入识别，使用共享风格解析器与提示构造器生成预览提示。
- `scripts/entry.py` 是正式扩写准备和正文审查的规范入口：解析提纲、执行安全门控、按槽位规则整理内容、合并风格参数并输出 `expansion_prompt`。
- 宿主大模型依据 `expansion_prompt` 生成讲话正文。脚本不配置或调用外部文本生成 API。
- 将正文交回 `entry.py` 后，脚本扫描正文、运行合规检查，并在通过 P0 检查后生成 Word。

## 技能使用流程

1. 收集主题、会议背景、提纲、听众、篇幅、语气和特殊要求；风格未指定时默认使用戎劲光。
2. 需要交互解析时运行 `interaction_engine.py`；正式准备扩写提示时运行 `entry.py`，读取 JSON 中的 `expansion_prompt`、`expansion_plan` 和 `style_parameters`。
3. 宿主大模型按提示词逐条扩写提纲；资料没有提供的数字、案例、责任人和时间节点不得编造，缺项标为待补充或待核实。
4. 把正文展示给用户确认不确定点。
5. 将确认后的正文传回入口，执行正文审查和合规检查；审阅 `post_review_report` 后，只有确认所列项目才加 `--confirm-review` 重新提交并生成 Word。

## 命令行用法

只解析提纲并准备扩写提示：

```bash
python scripts/entry.py \
  --outline "一、回顾上半年成绩；二、分析存在问题；三、部署下半年工作" \
  --type summary \
  --style 戎劲光 \
  --content-theme 经营管理 \
  --meeting-background "半年度工作总结会" \
  --audience downward \
  --length-preference standard \
  --output speech_output.json
```

命令只生成 `speech_output.json`，其中包含 `expansion_prompt`；它不会生成讲话正文。

已有正文时，审查正文并生成 Word：

```bash
# 只有在已审阅前一次 post_review_report 后，才添加 --confirm-review
python scripts/entry.py \
  --outline "一、回顾上半年成绩；二、分析存在问题；三、部署下半年工作" \
  --content draft.md \
  --type summary \
  --style 领导A \
  --confirm-review \
  --output speech_output.json
```

`--content` 可以是正文文件路径，也可以是正文文本。若审查报告要求人工确认，首次运行会返回 `awaiting_confirmation`，不会写出 Word；人工审阅 `post_review_report` 后再加 `--confirm-review` 重跑。只有正文非空、合规检查成功且 P0 通过、必需确认已完成时，才会额外写出 `speech_output.docx`。检查器异常也会阻断 Word 输出。JSON 是结构化检查结果；Word 是正文排版产物。

`--output` 的落点规则：给 `.json` 时 Word 写成同名 `.docx`；给 `.docx` 时 JSON 写成同名 `.json`。两种写法都不会互相覆盖，也不会出现“名叫 .docx 的 JSON 文件”。

## 环境与排版

- Python 依赖清单见 `requirements.txt`，安装命令为 `python -m pip install -r requirements.txt`。必需项只有 `python-docx` 和 `jieba`（风格学习用）；语音/OCR 相关的 `requests`、`Pillow`、`pypinyin` 缺失时会自动降级，不影响提纲解析、提示生成和 Word 输出。
- 凭证配置：模板为 `config.example.json`，复制成 `config.json` 后填写；`config.json` 已加入 `.gitignore`，不会被提交。环境变量优先级高于配置文件。
- Word 排版参数由 `scripts/docx_generator.py` 管理；以脚本实现为准。
- 改动包内文件后，用 `python scripts/stamp_meta.py --write --version <版本>` 重算 `_meta.json` 摘要，`--check` 可校验当前摘要是否与文件一致。

## 提纲槽位与审查范围

槽位分配按模板槽位、标题/内容关键词和相邻子项关系匹配；提示词会附带匹配方式，要求宿主模型在关键词回退时重新按语义核对。词面覆盖和风格词命中只作为人工复核线索，不能证明语义完整或完全复现个人风格。

正文审查报告会说明是否扫描了正文，并记录数字差异、政治表述候选项、提纲要点词面覆盖和画像词汇信号。合规检查用于标记命中词，不代替人工核实政策、数据或政治表述。

## 风格与规则文件

- 风格规则：未指定风格时默认使用戎劲光个人画像，并叠加 SXYSd 行业 preset；明确选择 `--style sxysd` 时只加载行业层；明确选择 `--style generic` 时使用 `generic.md` 和公文基线，不加载 SXYSd 行业 preset。领导画像缺失时不阻断流程。
- 讲话风格档案支持 `references/style_profiles/` 中的 JSON 或 Markdown；未知档案回退到 `generic.md`。
- 戎劲光个人档案根据 21 篇讲话重建（19 篇标注稿 + 2 篇经确认归属本人的通用稿），登记单位为山西云时代技术有限公司、职务为总经理、副董事长；使用 `--style 戎劲光`；样本数为 21，置信度 0.8084。档案里的 `usage_note` 说明语料来自内部会议讲评，对外致辞、上级汇报等场景保留白话和凝练标题，但需收敛点名批评和命令式表述。
- 档案可用 `style_overrides.user_writing_rules` 挂“用户口径”：该数组逐条进入 `style_parameters`，优先级高于统计特征。当前戎劲光档案有三条——标题凝练、不要绕、说家常话；换人或改口径只改 JSON，不用改代码。
- 阳军个人档案据 20 篇 2024—2026 年内部材料提取，登记单位为山西云时代技术有限公司、职务为党委书记、董事长；使用 `--style 阳军` 或 `--leader-profile 阳军`；样本数 20，置信度 0.6（资料充分度启发值，不是风格准确率）。档案含三段可复核信息：`usage_note`（语料边界与收敛要求）、`learning_metadata.corpus_composition`（文体分布）、`learning_metadata.manual_curation`（人工改动清单：剔除人名、金句从 77 条收敛到 24 条、示例去姓名）。人读版见 [阳军风格摘要.md](阳军风格摘要.md)。
- `references/style_profiles/sxysd.md` 与配套 `references/presets/sxysd_preset.json` 是山西云时代行业口径；戎劲光个人画像通过 `--style 戎劲光` 叠加使用。
- 两个入口共用 `scripts/style_resolver.py` 和 `scripts/prompt_builder.py`；`entry.py` 另外生成正式槽位计划，作为生产流程的规范入口。
- 风格层按需生效：默认戎劲光 = 公文基线 + SXYSd 行业 preset + 戎劲光个人画像；generic = 公文基线 + generic 档案；sxysd = 公文基线 + 行业 preset；其他领导画像 = 公文基线 + SXYSd 行业 preset + 个人画像。最终参数写入 `style_parameters` 并注入 `expansion_prompt`。
- 交互维度中文名称从 `config/interaction_rules.json` 读取。

## 重新学习领导风格

学习器以一个有效文件作为一个讲话样本。先把汇编资料按完整讲话拆分到独立目录，再运行学习；不要把原汇编和拆分稿同时放进该目录。DOCX 直接保留 Word 正文段落，TXT/Markdown 按空行识别段落；表格不进入风格统计，读取摘要会提示这一点。

```bash
python scripts/style_learner.py \
  --input "拆分后的讲话目录" \
  --leader-name 戎劲光 \
  --base-profile references/style_profiles/戎劲光_profile.json \
  --output 戎劲光_profile_candidate.json
```

该命令生成候选画像，便于检查后再替换正式档案。`--base-profile` 只继承姓名对应的单位、职务、层级和场景等人工元数据；新提取的风格特征会重新计算。也可用 `--organization`、`--title` 等参数显式覆盖；省略基档案时优先继承已有输出文件，再查规范目录中的同名画像。

学习结果的 `learning_metadata` 包含有效、重复、跳过和疑似汇编文件数，以及每个文件的段落数、字数、句数和质量提示。样本数只统计有效且内容去重的文件；它仍需人工确认是否一文件一篇。比例、均值、词频和语气按文件等权汇总，原始计数另行保留；`confidence_score` 是资料充分度启发值，不代表风格准确率。旧学习命令仍可使用，新参数均为可选。

### AI 痕迹消除后的回流

`speech_humanizer.py` 只吃 Markdown，产出 `humanized_output.md` 不会自动写回 Word。去痕后要用 `--content <humanized_output.md> --confirm-review` 再跑一次 `entry.py`，否则交付的 docx 仍是去痕前的版本。

## 已知边界

- 正文生成由运行技能的宿主大模型完成；直接运行 Python CLI 时只准备提示、结构和审查结果。
- 槽位匹配和正文覆盖检查以透明的规则/词面扫描为主，语义冲突仍需宿主模型和人工复核。
- 正文中的新增数字、数据来源、政治表述、涉密信息和最终定稿均需人工核验。
