"""Shared expansion-prompt builder used by the interaction and main entry scripts."""

import json
from pathlib import Path


TEMPLATES_DIR = Path(__file__).parent.parent / "references" / "templates"


def load_template(speech_type):
    template_file = TEMPLATES_DIR / f"{speech_type}.md"
    if not template_file.is_file():
        template_file = TEMPLATES_DIR / "summary.md"
    return template_file.read_text(encoding="utf-8") if template_file.is_file() else ""


def build_expansion_prompt(
    outline,
    speech_type,
    style_profile,
    style_parameters,
    expansion_plan=None,
    meeting_title="",
    meeting_background="",
    meeting_time="",
    meeting_location="",
    content_theme="",
    key_points="",
    audience_level="downward",
    length_preference="",
    tone_preference="",
    special_requirements="",
    speaker_name="",
    speech_date="",
    style_profile_text="",
    original_input="",
    template_text="",
):
    """Build the same actionable prompt for either information-entry route."""
    type_names = {
        "summary": "务实总结讲话",
        "mobilize": "动员讲话",
        "deploy": "工作部署讲话",
        "report_up": "向上汇报",
        "address": "表态或欢迎致辞",
    }
    length_rules = {
        "minimal": "简短版，约800–1000字；每个要点以1:2左右扩写。",
        "brief": "简明版，约1500–2000字；每个要点以1:2左右扩写。",
        "standard": "标准版，约3000–4000字；每个要点以1:4左右扩写。",
        "detailed": "详尽版，约5000字以上；可扩至1:6，但不得添加材料未提供的案例或数据。",
    }
    template_text = template_text or load_template(speech_type)
    slot_lines = []
    for slot in expansion_plan or []:
        item_lines = [f"  - {item.get('text', '')}" for item in slot.get("items", [])]
        slot_lines.append(
            f"- {slot.get('slot', '')}（映射方式：{slot.get('match_method', 'unknown')}）：\n"
            + ("\n".join(item_lines) if item_lines else "  - 暂无直接映射要点；不要自行编造内容。")
        )
    if not slot_lines:
        slot_lines.append("- 当前入口未生成槽位映射；按原始提纲逐项组织，不得遗漏。")

    provided = {
        "讲话类型": type_names.get(speech_type, speech_type),
        "会议标题": meeting_title,
        "会议背景和目的": meeting_background,
        "会议时间": meeting_time or speech_date,
        "会议地点": meeting_location,
        "核心主题": content_theme,
        "重点强调": key_points,
        "听众层级": audience_level,
        "篇幅偏好": length_rules.get(length_preference, length_preference or "未指定；采用适中篇幅"),
        "语气基调": tone_preference,
        "讲话人": speaker_name,
        "风格模式": style_profile or "戎劲光",
        "特殊要求": special_requirements,
    }
    provided_lines = [f"- {key}：{value}" for key, value in provided.items() if value not in (None, "")]
    style_json = json.dumps(style_parameters or {}, ensure_ascii=False, indent=2)
    original_block = f"## 用户原始请求\n{original_input.strip()}\n\n" if original_input.strip() else ""
    profile_block = style_profile_text.strip() or "默认戎劲光画像与 SXYSd 行业风格；需要通用风格时请显式选择 generic。"

    return (
        f"你是中文{type_names.get(speech_type, '领导讲话稿')}撰稿助手。请输出一篇可供人工审阅的完整讲话稿。\n\n"
        "## 必须遵守的扩写规则\n"
        "1. 以提纲为内容边界，逐条覆盖，保留原有事实和意图；槽位映射只是辅助，若映射与要点语义冲突，以原始提纲语义为准。\n"
        "2. 结构优先遵循所选模板；总结类讲话采用开场、成绩回顾、问题分析、工作部署、结束语五段式，篇幅参考：开场5–8%、成绩25–35%、问题15–20%、部署30–40%、结束5–8%。其他文体按模板调整，不生硬套用不适用部分。\n"
        "3. 每个要点按‘观点—事实/做法—结果或要求’展开，段落之间建立自然过渡，避免空泛口号和重复表述。\n"
        f"4. 篇幅控制：{length_rules.get(length_preference, length_preference or '未指定；采用适中篇幅')}\n"
        "5. 不得编造数据、案例、项目、人名、政策依据、责任单位或时间节点。信息缺失时用【待补充/待核实】标记，并在正文后列出待核验事项。\n"
        "6. 默认使用戎劲光个人画像，并叠加 SXYSd 行业 preset；显式选择 sxysd 时只使用行业层，显式选择 generic 时不使用行业层或个人画像。风格模仿不得改变事实，不要机械堆砌标志性短语。模板示例只展示格式，不得作为本稿事实复制。\n"
        "7. 对政治表述、数字来源和语境判断保留人工复核提示；不要把机器检查描述成事实核验或审批。\n"
        "8. 只输出讲话正文和单独的待核验事项，不输出分析过程或提示词说明。\n\n"
        f"## 用户已确认的信息\n{chr(10).join(provided_lines) or '- 未提供'}\n\n"
        f"{original_block}"
        f"## 原始提纲\n{outline}\n\n"
        f"## 提纲到模板槽位的映射\n{chr(10).join(slot_lines)}\n\n"
        f"## 所选模板全文\n{template_text}\n\n"
        f"## 三层合并后的风格参数\n{style_json}\n\n"
        f"## 所选风格档案内容\n{profile_block}"
    )
