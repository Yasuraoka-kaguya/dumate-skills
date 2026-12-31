# -*- coding: utf-8 -*-
"""演讲/致辞稿 AI 痕迹控制（v1.7.0-yj）。

两种模式：
- material：材料型签约致辞/谈参。只审计，不改写；禁止自动植金句、套行业词、
  加号召、拆长句。事实密度和文风由 quality_checker 报告。
- speech：礼仪致辞、动员讲话等。只自动清理少量明确的 AI 填充语，可做保内容
  的节奏整理；一般政务词、引语和搭配只报告不删除。行业术语转换属于显式选项，
  默认关闭。不注入石油行业口号。

用法：
    python speech_humanizer.py -i draft.md -o out.md --section address_material
    python speech_humanizer.py -i draft.md -o out.md --mode material
    python speech_humanizer.py -i draft.md -o out.md --section closing --mode speech
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    from .rhetoric_metrics import (
        BANNED_PHRASES, MATERIAL_STYLE, analyze_rhetoric_metrics,
        find_phrase_hits, material_metric_violations, summarize_rhetoric_metrics,
    )
except (ImportError, SyntaxError):
    from rhetoric_metrics import (  # type: ignore
        BANNED_PHRASES, MATERIAL_STYLE, analyze_rhetoric_metrics,
        find_phrase_hits, material_metric_violations, summarize_rhetoric_metrics,
    )

# 保留旧名字给外部脚本引用。TIER1/TIER2 仅作为“委婉/程度过度”的评分提示，
# 不是删除清单；material 模式完全不使用。
TIER1_WORDS = ["赋能", "抓手", "闭环", "顶层设计", "深度融合", "全方位", "多维度"]
TIER2_WORDS = ["持续发力", "精准发力", "系统推进", "高质量发展", "全链条"]
# 旧 speech 模式可直接删除的仅是明确的 AI 填充语。BANNED_PHRASES 含
# “久久为功”“真抓实干”“必将”等正常政务表达，只能用于 material 审计，
# 不能借“去 AI 腔”静默删改讲话原意。
AI_PHRASES: List[str] = ["在当今时代", "值得注意的是", "众所周知", "总而言之"]
FILLER_PHRASES = [("在当今时代，", 1), ("值得注意的是，", 1), ("众所周知，", 1), ("总而言之，", 1)]

# 显式启用的可选同义转换，只改措辞，不凭空添加事实、荣誉或数字。其中一些
# 不是严格等义词，默认只展示建议项，不能静默替换原稿术语。
TERM_REPLACEMENTS = {
    "产学研合作": "产教融合、校企协同",
    "实习实训基地": "实训基地",
    "实习基地": "实训基地",
    "技术转移": "成果转化",
    "人才共育": "校企协同育人",
    "数字信息技术产业": "数字信息产业",
    "信息技术产业": "数字信息产业",
}

RHYTHM_RULES = {
    "tone_markers": {
        "humble": ["学习", "请教", "对接"],
        "factual": ["根据", "按照", "下一步", "前期", "目前"],
        # No automatic call-to-action injection is allowed in either mode.
        "call_to_action": [],
    },
    "avoid_excessive_parallelism": True,
}

# 事实型/政策型默认模板。material 模式一律不调用注入；speech 模式只有传入
# section 且原段缺少同类标记时才使用，故不会凭空在材料型稿末加号召。
DEFAULT_GOLDEN_TEMPLATES: Dict[str, List[str]] = {
    "opening": ["今年，国家和省里出台了一系列政策，对产教融合、校企协同提出了明确要求。"],
    "transition": ["围绕上述任务，双方已经明确了对接事项和推进节点。"],
    "deployment": ["下一步，重点在合作事项落实、平台共建和人才共育三个方面协同推进。"],
    "closing": ["祝本次合作顺利推进，谢谢大家。"],
}


class GoldenSentenceInjector:
    """从风格档案/preset 读取模板；material 模式是硬性 no-op。"""

    def __init__(self, style_profile: Optional[Dict[str, Any]] = None, style_mode: str = "speech"):
        self.profile = style_profile or {}
        self.style_mode = style_mode
        self.templates = self._load_templates()

    def _load_templates(self) -> Dict[str, List[str]]:
        found: List[str] = []
        prof = self.profile or {}
        for candidate in (
            prof.get("golden_sentence_templates"),
            (prof.get("rhetoric_style") or {}).get("golden_sentence_templates"),
            prof.get("material_sentence_templates"),
        ):
            if isinstance(candidate, list):
                found.extend(str(x) for x in candidate if isinstance(x, str) and x.strip())
        merged = {k: list(v) for k, v in DEFAULT_GOLDEN_TEMPLATES.items()}
        if found:
            # 金句是可选的口径素材，不把同一个通用句注入每一段。
            merged["transition"] = found[:2]
        return merged

    def inject(self, text: str, section: str) -> str:
        if self.style_mode == "material" or section == MATERIAL_STYLE:
            return text
        templates = self.templates.get(section or "", [])
        if not templates or self._has_golden_marker(text):
            return text
        template = templates[0]
        # 空模板槽的模板不能擅自填造；只允许完整模板。
        if re.search(r"【[^】]+】|\{[^}]+\}|……", template):
            return text
        text = text.rstrip()
        if not text:
            return template
        # speech 模式只做段末自然承接，不改变原有事实句。
        return text + ("" if text.endswith(("。", "！", "？")) else "。") + template

    @staticmethod
    def _has_golden_marker(text: str) -> bool:
        return bool(re.search(r"今年.{0,20}(?:印发|出台|发布)|根据.{0,20}(?:文件|政策|精神)|下一步.{0,8}重点", text))


class AI_ArtifactRemover:
    """仅清理明确的 AI 填充语；不删正常政务词，不作材料内容的代笔。"""

    def __init__(self):
        self.pattern = re.compile("|".join(re.escape(p) for p in sorted(set(AI_PHRASES), key=len, reverse=True)))

    def remove(self, text: str) -> Tuple[str, List[str]]:
        changes: List[str] = []
        counts: Dict[str, int] = {}
        for m in self.pattern.finditer(text):
            counts[m.group(0)] = counts.get(m.group(0), 0) + 1
        if not counts:
            return text, changes
        cleaned = self.pattern.sub("", text)
        # 清理因删除出现的连续逗号/句首逗号，不补写任何新观点。
        cleaned = re.sub(r"[，,]{2,}", "，", cleaned)
        cleaned = re.sub(r"(^|[。！？；\n])[，,、]+", r"\1", cleaned)
        for phrase, count in counts.items():
            changes.append(f"清理套话: '{phrase}' ({count}处)")
        return cleaned, changes


class RhythmOptimizer:
    """speech 模式的可选节奏整理；material 模式直接返回原文。"""

    def optimize(
        self,
        text: str,
        style_profile: Optional[Dict[str, Any]] = None,
        style_mode: Optional[str] = None,
    ) -> Tuple[str, List[str]]:
        changes: List[str] = []
        # 显式 speech 覆盖优先于档案的 material 标记；只有 auto/旧接口才按档案判断。
        profile_mode = (style_profile or {}).get("style_mode")
        if style_mode == "material" or (style_mode not in ("speech", "material") and profile_mode == "material"):
            return text, changes
        metric = analyze_rhetoric_metrics(text)
        observations = []
        if metric.get("metaphor_count", 0) > 1:
            observations.append(f"比喻{metric['metaphor_count']}处（建议≤1）")
        if metric.get("rhetorical_question_count", 0) > 1:
            observations.append(f"设问{metric['rhetorical_question_count']}处（建议≤1）")
        if metric.get("slogan_count", 0) > 1:
            observations.append(f"口号{metric['slogan_count']}处（建议≤1）")
        if metric.get("four_commons_detected"):
            observations.append("四个共同排比")
        if metric.get("three_wishes_detected"):
            observations.append("三个祝愿排比")
        if metric.get("parallelism_group_count", 0):
            observations.append(f"排比组{metric['parallelism_group_count']}组")
        if observations:
            changes.append("文风提示（只定位、不改写）：" + "、".join(observations))
        paras = text.split("\n")
        out: List[str] = []
        for para in paras:
            stripped = para.strip()
            if len(stripped) > 200 and not re.search(r"一是|二是|根据|按照", stripped):
                para = self._split_long_sentences(para)
            out.append(para)
        text = "\n".join(out)
        if out and any(x != y for x, y in zip(paras, text.split("\n"))):
            changes.append("节奏整理：对超长非清单句按分号/句号自然断句")
        return text, changes

    def _split_long_sentences(self, text: str) -> str:
        if len(text) <= 200 or "；" not in text:
            return text
        # 只在分号处断为并列句，不删除任何内容，适合致辞口播。
        return text.replace("；", "；\n", 1)

    def _has_excessive_parallelism(self, text: str) -> bool:
        m = analyze_rhetoric_metrics(text)
        return bool(m["parallelism_group_count"] or m["four_commons_detected"] or m["three_wishes_detected"])

    def _add_variation(self, text: str) -> str:
        return re.sub(r"([，,])([^\n，,。！？]{18,})", r"\1\2", text)

    def _add_tone_transition(self, text: str) -> str:
        return text


class SpeechHumanizer:
    """统一入口，返回修改文本、修改记录和可追踪修辞指标。"""

    def __init__(
        self,
        style_profile_path: Optional[str] = None,
        style_mode: str = "auto",
        apply_term_replacements: bool = False,
    ):
        self.profile: Dict[str, Any] = {}
        self.style_mode = style_mode or "auto"
        self.apply_term_replacements = bool(apply_term_replacements)
        if style_profile_path:
            self._load_profile(style_profile_path)
        self.remover = AI_ArtifactRemover()
        # Resolve the effective mode after loading the profile; a material
        # profile must not receive a speech-mode golden-sentence injector.
        self.injector = GoldenSentenceInjector(self.profile, self._resolve_mode(None))
        self.rhythm_optimizer = RhythmOptimizer()

    def _load_profile(self, path: str) -> None:
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.profile = json.load(f)
        except Exception as e:  # profile 失败时不悄悄改变文风
            print(f"Warning: Could not load style profile: {e}", file=sys.stderr)
            self.profile = {}

    def _resolve_mode(self, section_type: Optional[str]) -> str:
        if self.style_mode in ("material", "speech"):
            return self.style_mode
        if section_type == MATERIAL_STYLE or self.profile.get("style_mode") == "material":
            return "material"
        st = str(self.profile.get("speech_type") or "")
        if any(k in st for k in ("签约致辞", "谈参", "签约谈参", "材料型")):
            return "material"
        return "speech"

    def humanize(self, text: str, section_type: Optional[str] = None) -> Dict[str, Any]:
        mode = self._resolve_mode(section_type)
        metrics_before = analyze_rhetoric_metrics(text)
        ai_score_before = self._calculate_ai_score(text)

        if mode == "material":
            issues = material_metric_violations(metrics_before)
            return {
                "original": text, "humanized": text, "changes": [],
                "style_mode": "material", "rewrites_applied": False,
                "injected_golden": False, "call_to_action_injected": False,
                "reason": "材料型模式关闭自动清词、术语替换、金句植入、号召注入与长句拆分；仅输出审计结果。",
                "ai_score_before": ai_score_before, "ai_score_after": ai_score_before,
                "improvement": 0, "quality_issues": issues,
                "banned_phrase_hits": metrics_before["banned_phrase_hits"],
                "ai_phrase_hits": find_phrase_hits(text, AI_PHRASES),
                "ai_phrase_hits_before": find_phrase_hits(text, AI_PHRASES),
                "banned_phrase_hits_before": metrics_before["banned_phrase_hits"],
                "rhetoric_metrics": metrics_before,
                "metrics_summary": summarize_rhetoric_metrics(metrics_before),
            }

        changes: List[str] = []
        cleaned_text, removal_changes = self.remover.remove(text)
        changes.extend(removal_changes)
        term_suggestions: List[Dict[str, str]] = []
        if self.apply_term_replacements:
            cleaned_text, term_changes = self._replace_terms(cleaned_text)
            changes.extend(term_changes)
        else:
            for old, new in TERM_REPLACEMENTS.items():
                if old in cleaned_text:
                    term_suggestions.append({"from": old, "to": new})
        injected = False
        if section_type:
            new_text = self.injector.inject(cleaned_text, section_type)
            if new_text != cleaned_text:
                injected = True
                changes.append(f"植入{section_type}类型事实型金句")
                cleaned_text = new_text
        optimized_text, rhythm_changes = self.rhythm_optimizer.optimize(cleaned_text, self.profile, mode)
        changes.extend(rhythm_changes)
        metrics_after = analyze_rhetoric_metrics(optimized_text)
        return {
            "original": text, "humanized": optimized_text, "changes": changes,
            "style_mode": "speech", "rewrites_applied": optimized_text != text,
            "injected_golden": injected, "call_to_action_injected": False,
            "reason": "讲话模式：仅清理明确的 AI 填充语和可选的保内容节奏整理；正常政务词、引语与固定搭配只报告不删除，术语转换默认仅建议。",
            "ai_score_before": ai_score_before,
            "ai_score_after": self._calculate_ai_score(optimized_text),
            "improvement": ai_score_before - self._calculate_ai_score(optimized_text),
            "quality_issues": [], "banned_phrase_hits": metrics_after["banned_phrase_hits"],
            "ai_phrase_hits": find_phrase_hits(optimized_text, AI_PHRASES),
            "ai_phrase_hits_before": find_phrase_hits(text, AI_PHRASES),
            "banned_phrase_hits_before": metrics_before["banned_phrase_hits"],
            "term_suggestions": term_suggestions,
            "rhetoric_metrics": metrics_after,
            "metrics_summary": summarize_rhetoric_metrics(metrics_after),
        }

    def _replace_terms(self, text: str) -> Tuple[str, List[str]]:
        changes: List[str] = []
        for old, new in TERM_REPLACEMENTS.items():
            if old in text:
                count = text.count(old)
                text = text.replace(old, new)
                changes.append(f"术语统一: '{old}' → '{new}' ({count}处)")
        return text, changes

    def _calculate_ai_score(self, text: str) -> int:
        """0–100，仅是套话密度的透明启发式，不是事实或质量判定。"""
        score = 0
        ai_word_count = sum(1 for word in TIER1_WORDS + TIER2_WORDS if word in text)
        word_count = len(text)
        density = ai_word_count / word_count * 1000 if word_count > 0 else 0
        score += min(25, int(density * 8))
        metric = analyze_rhetoric_metrics(text)
        score += min(45, metric["banned_phrase_hit_count"] * 8 + metric["slogan_count"] * 5
                    + metric["metaphor_count"] * 3 + metric["parallelism_group_count"] * 5)
        score += min(15, max(0, metric["wishes_count"] - 2) * 5)
        filler_count = sum(1 for filler, _ in FILLER_PHRASES if filler in text)
        score += min(15, filler_count * 5)
        return min(100, score)


def main() -> int:
    parser = argparse.ArgumentParser(description="演讲稿 AI 痕迹控制（material/speech 双模式）")
    parser.add_argument("--input", "-i", required=True, help="输入文件路径(.md/.txt)")
    parser.add_argument("--style-profile", "-p", help="风格档案路径(.json)")
    parser.add_argument("--section", "-s", help="段落类型，或 address_material")
    parser.add_argument("--mode", choices=["auto", "material", "speech"], default="auto")
    parser.add_argument(
        "--apply-term-replacements", action="store_true",
        help="在 speech 模式显式启用术语建议映射（默认只报告建议，不改写）",
    )
    parser.add_argument("--output", "-o", required=True, help="输出文件路径(.md/.txt)")
    args = parser.parse_args()
    text = Path(args.input).read_text(encoding="utf-8")
    result = SpeechHumanizer(
        args.style_profile, args.mode, apply_term_replacements=args.apply_term_replacements,
    ).humanize(text, args.section)
    Path(args.output).write_text(result["humanized"], encoding="utf-8")
    print("=" * 60)
    print(f"AI痕迹/套话审计  [{result['style_mode']} 模式]")
    print("=" * 60)
    print(f"套话分数: {result['ai_score_before']} → {result['ai_score_after']}")
    print(result["metrics_summary"])
    input_hits = result.get("ai_phrase_hits_before", result.get("ai_phrase_hits", []))
    if input_hits:
        print(f"原文套话/禁用表达命中 {len(input_hits)} 处（位置为1基字符偏移）：")
        for hit in input_hits:
            print(f"  • [{hit['start']}-{hit['end']}] {hit['phrase']}：…{hit['snippet']}…")
    else:
        print("原文套话/禁用表达命中：0 处")
    if result["style_mode"] == "speech" and result.get("ai_phrase_hits") != input_hits:
        remaining = result.get("ai_phrase_hits") or []
        print(f"清理后剩余命中：{len(remaining)} 处")
    if result["style_mode"] == "material":
        print("未改写原文：" + result["reason"])
        if result["quality_issues"]:
            for issue in result["quality_issues"]:
                print(f"  • [{issue['code']}][{issue.get('severity', 'error')}] {issue['message']}")
            if any(i.get("severity", "error") == "error" for i in result["quality_issues"]):
                return 1
        return 0
    if result.get("term_suggestions"):
        print("术语建议（未改写；如确认映射另行启用显式选项）：")
        for item in result["term_suggestions"]:
            print(f"  • '{item['from']}' → '{item['to']}'")
    print(f"修改记录 ({len(result['changes'])}项):")
    for change in result["changes"]:
        print(f"  • {change}")
    print(f"输出已保存: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
