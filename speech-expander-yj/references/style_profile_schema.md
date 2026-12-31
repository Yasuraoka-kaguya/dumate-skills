# 风格档案 Schema

创建或检查领导风格档案时，按以下字段结构处理。

`usage_note` 是 v1.5.4 新增的可选字段：画像 JSON 会整体进入 `expansion_prompt`，写在这里的边界说明模型能看到，适合交代“语料来自内部会议、对外场景要收敛”这类口径。

`style_overrides`（可选）是“用户口径”的落点：里面的键值会合并进 `style_parameters`，优先级高于统计特征。固定键 `user_writing_rules` 是字符串数组，一条一个要求（如标题凝练、不要绕、说家常话），每条建议以「【用户口径，优先于统计特征】」开头，便于模型区分“要求”与“统计出来的倾向”。

`learning_metadata.corpus_composition`（可选，v1.6.0-yj 起）登记语料的文体构成与使用提示；`learning_metadata.manual_curation`（可选）登记人工改动清单（剔除哪些词、金句怎么收敛、示例怎么脱敏），便于复核“改了什么、没改什么”。这两个字段不参与计算，只作审计。可参考 `references/style_profiles/阳军_profile.json`。

```json
{
  "leader_name": "领导姓名",
  "organization": "所属单位（可选）",
  "title": "职务",
  "level": "集团|销售公司|地区公司|部门",
  "speech_type": "务实型|动员型|总结型|部署型",
  "role_tag": "角色标签",
  "document_type": "文体类型",
  "scene_context": "场景上下文",
  "usage_note": "使用边界（可选）：语料来自哪些场合、什么场景可直接套用、什么场景需要收敛",

  "vocabulary_fingerprint": {
    "high_freq_words": ["高频词1", "高频词2"],
    "signature_phrases": ["标志性用语1", "标志性用语2"],
    "preferred_idioms": ["偏好成语1"],
    "term_density": 0.15
  },

  "sentence_features": {
    "avg_sentence_length": 45,
    "parallelism_ratio": 0.3,
    "rhetorical_question_ratio": 0.05,
    "exclamation_ratio": 0.02,
    "long_sentence_ratio": 0.4
  },

  "paragraph_features": {
    "avg_paragraph_length": 280,
    "argument_evidence_conclusion_ratio": [1, 3, 1],
    "transition_style": "硬过渡|软过渡|自然过渡"
  },

  "rhetoric_style": {
    "antithesis_ratio": 0.15,
    "metaphor_ratio": 0.08,
    "numerical_summary": "三要|五抓|六字诀",
    "golden_sentence_templates": ["以...为统领"]
  },

  "data_style": {
    "data_presentation": "累计型|增长型|对比型",
    "data_density": 0.2,
    "preferred_metrics": ["同比增长", "覆盖范围"]
  },

  "political_density": {
    "central_spirit_ratio": 0.1,
    "group_strategy_ratio": 0.15,
    "quotation_style": "直接引用|间接引用|精神贯彻"
  },

  "tone_profile": {
    "dominant_tone": "强硬型|温和型|亲和型|权威型",
    "tone_scores": {"强硬": 0.3, "温和": 0.2, "亲和": 0.4, "权威": 0.5},
    "mood_variation": "开场-温和, 部署-强硬, 结尾-号召"
  },

  "signature_expressions": {
    "opening_greeting": ["开场问候模式"],
    "agenda_transition": ["议程过渡语模式"],
    "parallel_structure": ["排比结构模式"],
    "requirement_structure": ["要求结构模式"],
    "cooperative_expression": ["配合型表达模式"]
  },

  "deep_style_analysis": {
    "opening_pattern": "开篇模式描述",
    "ending_pattern": "结尾模式描述",
    "structure_pattern": "结构组织模式",
    "data_usage_pattern": "数据使用模式",
    "narrative_perspective": "叙事视角",
    "heading_pattern": ["可选：小标题句式，如“第一，动宾+动宾+在……中……”“一是/二是/三是”“一要/二要/三要”"]
  },

  "learning_metadata": {
    "sample_count": 5,
    "learning_date": "2026-08-14",
    "confidence_score": 0.85
  }
}
```
