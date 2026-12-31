# 过往讲稿

这里登记已经学过的领导讲话稿。库可以是空的。之后要追加，把稿子放进一个文件夹，运行：

```bash
python scripts/style_learner.py --input <稿子目录> --leader-name <名字> --output references/style_profiles/<名字>_profile.json
```

学完后，扩写时用 `--style <名字>` 或 `--leader-profile <名字>`。不说保存的稿子只在当次使用。

| 文件 | 领导 | 说明 |
| --- | --- | --- |
| references/style_profiles/领导A_profile.json | 领导A | 已有档案，强硬、数据多 |
| references/style_profiles/领导B_profile.json | 领导B | 已有档案，主持词 |
| references/style_profiles/领导C_profile.json | 领导C | 已有档案，亲和 |
| references/style_profiles/戎劲光_profile.json | 戎劲光 | 山西云时代技术有限公司总经理、副董事长；据 21 篇讲话重建（19 篇标注稿 + 2 篇经确认归属），样本数 21、置信度 0.8084；强硬型，常讲发展、市场、项目、目标、板块 |
| references/style_profiles/阳军_profile.json | 阳军 | 山西云时代技术有限公司党委书记、董事长；据 20 篇 2024—2026 年内部材料学习（职代会/工代会 3、经营调度会 1、党建与党风廉政 1、政绩观学习教育 6、签约致辞 3、座谈与申报汇报 2、主持词 2、巡视整改表态 1、转型研讨会 1），样本数 20、置信度 0.6；亲和型，常讲发展、推动、高质量、数字、安全、问题 |

戎劲光档案的 21 篇语料由 19 篇会议记录拆分稿加 2 篇归属稿组成（`公司领导在年度生产经营调度会上的讲话 - 简版`、`落实与太原市委林书记座谈会议精神专题会议纪要`）。**这些语料不在本包内**：本包只随附 `references/speeches/戎劲光/` 下的两份汇总稿。要重训需自备 21 篇 docx 到一个目录，再按 README「重新学习领导风格」执行，重训会覆盖现有统计特征，`style_overrides.user_writing_rules` 与 `usage_note` 需手工保留。

阳军档案的 20 篇语料来自党委办公室 20261202 内部材料包（其中 4 篇为 .doc，先转 .docx 再学习；5 篇被学习器标为“疑似合稿或含附件”，仍按一篇一文件计入）。**语料为内部材料，不随本包分发**：重训需自备 20 篇 docx 到一个目录，并保留手写的 `usage_note`、`learning_metadata.corpus_composition`、`learning_metadata.manual_curation` 三段——重训只覆盖统计特征，不会重建这三段。
