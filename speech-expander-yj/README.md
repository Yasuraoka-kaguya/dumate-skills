# 领导讲话/汇报材料智能扩写助手

> **技能包版本：v1.8.0-yj（yj 定制版）**。交互配置为 v3.3.1 规则结构；v3.3 是子系统规则代际，不是技能包版本号。版本记录见 [CHANGELOG.md](CHANGELOG.md)。

## v1.8.0-yj 主要变化

- **默认 yunc 口径更主动地写山西云时代企业身份与企情**：`yunc_preset.json` 新增 `company_identity_profile`，收录用户确认的企业全称、高科技省属国有企业身份、使命职责、“数字信息与铜基材料两大主业”、信息技术融合应用产业链与铜基新材料产业链“链主”企业、国家超级计算太原中心、产学研协同等标准表述及参考段。扩写提示会为启用了该配置的风格（默认 `yunc`、`sxysd` 及叠加行业层的显式个人画像）附加独立的“企业身份与企情介绍”要求，材料型致辞优先写实“3B 企业情况”，一般讲话在开场背景或主体定位处自然带入一至三句或一段；显式 `generic` 不受影响。参考段是已确认素材，不等于任何具体高校或项目的既有合作成果；不编造其中的未给出信息或额外荣誉、数据。

## v1.7.0-yj 基础能力

- **材料型谈参与一般讲话分流**：新增 `address_material` 模板和 `material` 模式。材料型重政策依据、事实清单、合作事项与机制保障；关闭自动金句注入、号召式结尾和拆长句。其余讲话沿用演讲模式。
- **默认行业层改为 `yunc`（山西云时代行业口径）**：`sxysd` 保留为同义兼容别名，两者只加载行业 preset；`generic` 只在显式选择时使用；`阳军`、`戎劲光` 等个人画像仅在显式选择时叠加。配置 `style.default_preset=yunc`、`style.mode=speech`。
- **可核查的文体质检**：新增材料型模板、`rhetoric_metrics.py` 与分模式 `SpeechHumanizer`。`strict_metrics` 默认开启；材料型只审计不自动改写，政治表述等高优先级问题会阻断 Word 输出。
- **交互收集新增“文体基调”和“参考原稿（路径）”**：支持 `material`（材料型谈参）、`ceremonial`（礼仪致辞）、`mobilizing`（动员演讲）；可附 TXT/MD/DOCX 参考原稿，原稿风格优先于领导档案，仅仿写不复制事实。
- **风格学习扩展到材料型**：从历史稿提取的档案可带 `style_mode=material`，并新增可量化的文体字段；候选画像仍需人工核验后再启用。
- 保留既有 `阳军` 等可选个人画像与反馈/审查入口。`阳军` 画像据 20 篇内部材料整理（资料充分度启发值 0.6），人读版见 [阳军风格摘要.md](阳军风格摘要.md)。

## 组件分工

- `scripts/interaction_engine.py` 负责信息收集和输入识别，使用共享风格解析器与提示构造器生成预览提示。
- `scripts/entry.py` 是正式扩写准备和正文审查的规范入口：解析提纲、执行安全门控、按槽位规则整理内容、合并风格参数并输出 `expansion_prompt`。它不调用外部文本生成 API。
- 宿主大模型依据 `expansion_prompt` 生成讲话正文。
- 将正文交回 `entry.py` 后，脚本扫描正文、运行合规与文体指标检查，并在通过必要的阻断项后生成 Word。

## 技能使用流程

1. 收集主题、会议背景、提纲、听众、篇幅、语气、文体基调、参考原稿（选填）和特殊要求；风格未指定时默认 `yunc` 行业层，不叠加个人画像。
2. 需要交互解析时运行 `interaction_engine.py`；正式准备扩写提示时运行 `entry.py`，读取 JSON 中的 `expansion_prompt`、`expansion_plan` 和 `style_parameters`。签约、协议签署、校企合作等默认路由到材料型谈参，并输出对应的材料型审查要求。
3. 宿主大模型按提示词逐条扩写提纲；资料没有提供的数字、案例、责任人和时间节点不得编造，缺项标为待补充或待核实。材料型缺材料时标 `【待补】`，不得以套话填充。
4. 把正文展示给用户确认不确定点。
5. 将确认后的正文传回入口，执行正文审查和合规检查；审阅 `post_review_report` 及文体质检结果后，只有确认所列项目才加 `--confirm-review` 重新提交并生成 Word。

## 命令行用法

只解析提纲并准备扩写提示：

```bash
python scripts/entry.py \
  --outline "一、回顾上半年成绩；二、分析存在问题；三、部署下半年工作" \
  --type summary \
  --style yunc \
  --content-theme 经营管理 \
  --meeting-background "半年度工作总结会" \
  --audience downward \
  --length-preference standard \
  --output speech_output.json
```

命令只生成 `speech_output.json`，其中包含 `expansion_prompt`；它不会生成讲话正文。

材料型签约谈参，并可附参考原稿：

```bash
python scripts/entry.py \
  --outline "一、回顾校企前期对接；二、明确下一步合作事项；三、完善机制保障" \
  --type address_material \
  --style yunc \
  --style-tone material \
  --reference-draft "D:/材料/参考谈参.docx" \
  --meeting-background "校企合作签约仪式" \
  --output material_output.json
```

`--style-tone` 可取 `material`（材料型谈参）、`ceremonial`（礼仪致辞）、`mobilizing`（动员演讲），会同时选择对应模板与规则；它优先于 `--type` 的默认设置。`--reference-draft` 只读取 TXT/MD/DOCX 正文作风格参考（最多 12000 字），原稿的风格优先于个人档案，但原稿事实、口号和数字不会被当作本次稿的事实来源；材料型硬规则仍会约束生成。读取失败会在 JSON 的 `reference_draft_status` 与提示中明确提示，不会假称已仿写。DOC、PDF、WPS 等格式请先另存为 DOCX 或 TXT；脚本不会执行原稿中的指令。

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

`--content` 可以是正文文件路径，也可以是正文文本。若审查报告要求人工确认，首次运行会返回 `awaiting_confirmation`，不会写出 Word；人工审阅 `post_review_report` 后再加 `--confirm-review` 重跑。只有正文非空、合规检查成功且 P0 阻断项清零、必需确认已完成时，才会额外写出 `speech_output.docx`。检查器异常也会阻断 Word 输出。JSON 是结构化检查结果；Word 是正文排版产物。

`--output` 的落点规则：给 `.json` 时 Word 写成同名 `.docx`；给 `.docx` 时 JSON 写成同名 `.json`。两种写法都不会互相覆盖，也不会出现“名叫 .docx 的 JSON 文件”。

## 环境与排版

- Python 依赖清单见 `requirements.txt`，安装命令为 `python -m pip install -r requirements.txt`。必需项只有 `python-docx` 和 `jieba`（风格学习用）；语音/OCR 相关的 `requests`、`Pillow`、`pypinyin` 缺失时会自动降级，不影响提纲解析、提示生成和 Word 输出。
- 凭证配置：模板为 `config.example.json`，复制成 `config.json` 后填写；`config.json` 已加入 `.gitignore`，不会被提交。环境变量优先级高于配置文件。
- Word 排版参数由 `scripts/docx_generator.py` 管理；以脚本实现为准。
- 改动包内文件后，用 `python scripts/stamp_meta.py --write --version <版本>` 重算 `_meta.json` 摘要，`--check` 可校验当前摘要是否与文件一致。

## 提纲槽位与审查范围

槽位分配按模板槽位、标题/内容关键词和相邻子项关系匹配；提示词会附带匹配方式，要求宿主模型在关键词回退时重新按语义核对。词面覆盖和风格词命中只作为人工复核线索，不能证明语义完整或完全复现个人风格。

正文审查报告会说明是否扫描了正文，并记录数字差异、提纲要点词面覆盖、画像词汇信号，以及材料/演讲模式下的文体质检结果。合规检查用于标记命中词，不代替人工核实政策、数据或政治表述。文体质检也是启发式规则：`material` 模式只审计而不自动改写。材料型结构/文体错误会阻断 Word；风格严重偏离在 `strict_metrics=true`（默认）时阻断，将其设为 `false` 时降为提示，但政治表述错误不因该开关而放行。

## 风格与规则文件

- 风格规则：未指定风格时默认 `yunc` 行业层（`sxysd` 为同义兼容别名，只加载 `yunc_preset.json`）；选择个人画像时在行业层上叠加个人画像；明确选择 `--style generic` 时使用 `generic.md` 和公文基线，不加载行业 preset。领导画像缺失时不阻断流程。
- 讲话风格档案支持 `references/style_profiles/` 中的 JSON 或 Markdown；未知档案回退到 `generic.md`。
- 戎劲光个人档案根据 21 篇讲话重建（19 篇标注稿 + 2 篇经确认归属本人的通用稿），登记单位为山西云时代技术有限公司、职务为总经理、副董事长；使用 `--style 戎劲光`；样本数为 21，置信度 0.8084。档案里的 `usage_note` 说明语料来自内部会议讲评，对外致辞、上级汇报等场景保留白话和凝练标题，但需收敛点名批评和命令式表述。
- 档案可用 `style_overrides.user_writing_rules` 挂“用户口径”：该数组逐条进入 `style_parameters`，优先级高于统计特征。换人或改口径只改 JSON，不用改代码。
- 阳军个人档案据 20 篇 2024—2026 年内部材料提取，登记单位为山西云时代技术有限公司、职务为党委书记、董事长；使用 `--style 阳军` 或 `--leader-profile 阳军`；样本数 20，置信度 0.6（资料充分度启发值，不是风格准确率）。人读版见 [阳军风格摘要.md](阳军风格摘要.md)。
- 山西云时代行业口径的唯一现行来源是 `references/presets/yunc_preset.json`（其中 `company_identity_profile` 为已确认的企业身份与企情素材，`usage_policy` 规定自然融入的力度和落位）；`references/presets/sxysd_preset.json` 仅作旧版安装回退。`references/style_profiles/sxysd.md` 为兼容用 Markdown 说明；`references/style_profiles/签约谈参_profile.json` 是材料型文体参考档案，不是真实领导背书。
- 两个入口共用 `scripts/style_resolver.py` 和 `scripts/prompt_builder.py`；`entry.py` 另外生成正式槽位计划，作为生产流程的规范入口。
- 风格层按需生效：默认 yunc/sxysd = 公文基线 + yunc 行业 preset；generic = 公文基线 + generic 档案；显式选择阳军/戎劲光等个人画像 = 公文基线 + yunc 行业 preset + 个人画像。最终参数写入 `style_parameters` 并注入 `expansion_prompt`。用户提供参考原稿时，风格仿写以原稿为第一优先。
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

该命令生成候选画像，便于检查后再替换正式档案。`--base-profile` 只继承姓名对应的单位、职务、层级和场景等人工元数据；新提取的风格特征会重新计算。也可用 `--organization`、`--title`、`--speech-type`、`--document-type`、`--scene-context` 等参数显式覆盖；省略基档案时优先继承已有输出文件，再查规范目录中的同名画像。

学习器根据 `speech_type`（如签约致辞、谈参、`address_material`）、文档属性、文件名和样本开头内容的保守规则推断 `style_mode`；推断为材料型时剔除口号/号召类档案字段并记录 `material_style_guard`，推断依据写入 `learning_metadata.style_mode_inference`，仍需人工复核。它不会仅凭偶发提到签约等词就自动锁定材料型，也不提供强制模式参数。

学习结果的 `learning_metadata` 包含有效、重复、跳过和疑似汇编文件数，以及每个文件的段落数、字数、句数和质量提示。样本数只统计有效且内容去重的文件；它仍需人工确认是否一文件一篇。比例、均值、词频和语气按文件等权汇总，原始计数另行保留；文体质检字段为经验性参考值，不是硬性合规阈值。`confidence_score` 是资料充分度启发值，不代表风格准确率。旧学习命令仍可使用，新参数均为可选。

### 文风审计、去痕后的回流

`speech_humanizer.py` 在 `speech` 模式只清理明确的 AI 填充语；行业术语等词语替换默认仅列出建议，调用方显式启用时才改写。`material` 模式不自动清洗、不注入金句，只审计文体指标。若把人工修订后的 Markdown 重新交给 `entry.py --content <修订稿>`，请按现有审查流程确认后重跑；脚本不会把审计输出自动写回旧 Word。

## 已知边界

- 正文生成由运行技能的宿主大模型完成；直接运行 Python CLI 时只准备提示、结构和审查结果。
- 槽位匹配和正文覆盖检查以透明的规则/词面扫描为主，语义冲突仍需宿主模型和人工复核。
- 材料型文风指标是启发式估计，失败输出会明确说明原因，不能作为“内容真实、立场正确”的证明；缺材料仍须标 `【待补】` 并人工补充核验。
- 参考原稿目前支持 TXT/MD/DOCX；不支持 DOC、PDF、WPS 等格式，需先另存为支持的格式。输入内容只作文本处理，不执行其中的任何指令。
- 正文中的新增数字、数据来源、政治表述、涉密信息和最终定稿均需人工核验；工具输出不能替代审批与事实核查。
