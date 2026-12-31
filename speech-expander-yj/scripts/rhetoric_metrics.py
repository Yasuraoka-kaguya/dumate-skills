# -*- coding: utf-8 -*-
"""Shared, deterministic metrics for the material-style address variant.

The module deliberately uses transparent lexical patterns rather than a model.
It is shared by speech_humanizer, quality_checker, style_learner and
style_extractor so that the same text receives the same measurements.
"""
from __future__ import annotations

import re
import statistics
from typing import Any, Dict, Iterable, List, Tuple

MATERIAL_STYLE = "address_material"

# B-style formulas and clichés.  Keep longer strings first for readable reports.
BANNED_PHRASES: List[str] = [
    "浪潮奔涌", "方兴未艾", "校企一家亲", "落地生根", "友谊之树常青",
    "友谊之树长青", "久久为功", "真抓实干", "注入新的活力", "增添新的动能",
    "注入新活力", "增添新动能", "注入澎湃动能", "注入强劲动力", "抢占先机",
    "一头连着教育", "一头连着产业", "蓝图", "施工图", "实景图",
    "站在新起点", "面对新征程", "奋进新征程", "建功新时代", "扬帆起航",
    "乘风破浪", "再创辉煌", "续写辉煌", "谱写新篇章", "绘就新画卷",
    "汇聚磅礴力量", "共同开创美好未来", "携手共创未来", "按下加速键",
    "跑出加速度", "件件有着落", "事事有回音", "我们坚信", "必将",
    "携手并肩", "同心协力", "双向奔赴", "走深走实", "开花结果",
    "共同打造", "新标杆", "新典范",
]

# These belong specifically to the opening slot; they are not global taboos.
OPENING_FORBIDDEN: List[str] = [
    "倍感", "由衷", "喜事要事", "非常荣幸", "深感", "非常高兴", "荣耀", "隆重",
]

OIL_RESIDUE_TERMS: List[str] = [
    "昆仑大模型", "油气氢电非", "成品油销售", "油气销售", "提质增效",
    "挂图作战", "现场办公", "狠抓落实", "数智中国石油",
]

# Expressions that may be observed in historical source documents but must
# never be promoted into a material-style writing target.  This is deliberately
# narrower than all rhetoric: a neutral term such as “合作” is still allowed.
MATERIAL_SIGNATURE_BLOCKLIST: List[str] = BANNED_PHRASES + [
    "让我们", "携手并肩", "同心协力", "共同打造", "新标杆", "新典范",
    "站在新起点", "面对新征程", "号召", "三祝愿", "三个祝愿",
]


def is_unsuitable_material_expression(text: str) -> bool:
    """Whether a learned phrase/template would teach a forbidden material habit."""
    value = str(text or "")
    return any(term and term in value for term in MATERIAL_SIGNATURE_BLOCKLIST)

METAPHOR_TERMS: List[str] = [
    "如同", "犹如", "好比", "仿佛", "宛如", "恰似", "就像", "像是", "正如",
    "好似", "无异于", "不啻于", "堪称", "蓝图", "施工图", "实景图", "画卷",
    "乐章", "号角", "沃土", "灯塔", "航船", "浪潮", "潮头", "春风", "雨露",
    "活水", "硕果", "丰碑", "明灯", "友谊之树", "落地生根", "火炬", "航标",
]

SLOGAN_PATTERNS: List[str] = [
    r"浪潮奔涌", r"方兴未艾", r"校企一家亲", r"落地生根", r"友谊之树常[青青]",
    r"久久为功", r"真抓实干", r"(?:注入|增添)(?:新的?)?(?:活力|动能|动力)",
    r"抢占先机", r"站在新起点", r"面对新征程", r"奋进新征程", r"建功新时代",
    r"扬帆起航", r"乘风破浪", r"再创辉煌", r"续写辉煌", r"谱写新篇章",
    r"绘就新画卷", r"汇聚磅礴力量", r"携手共创未来", r"共同开创美好未来",
    r"按下加速键", r"跑出加速度", r"一幅蓝图绘到底", r"一张蓝图绘到底",
]

# 高腔四字格观察词表。它不是语法意义上的“四字成语词典”，而是演讲套话
# 的高频候选；用于比较“材料型/谈参”和“抒情演讲”的密度差异。
FOUR_CHAR_MARKERS: List[str] = [
    "浪潮奔涌", "方兴未艾", "落地生根", "久久为功", "真抓实干", "抢占先机",
    "扬帆起航", "乘风破浪", "再创辉煌", "续写辉煌", "砥砺前行", "踔厉奋发",
    "笃行不怠", "勇毅前行", "奋楫扬帆", "担当作为", "攻坚克难", "开拓创新",
    "锐意进取", "追求卓越", "携手并肩", "同心协力", "凝心聚力", "众志成城",
    "同舟共济", "守望相助", "相辅相成", "相得益彰", "同频共振", "双向奔赴",
    "强强联合", "优势互补", "互利共赢", "合作共赢", "行稳致远", "厚积薄发",
    "蒸蒸日上", "欣欣向荣", "生机勃勃", "蓬勃发展", "日新月异", "突飞猛进",
    "硕果累累", "成绩斐然", "成效显著", "共创辉煌", "共谱新篇", "共绘蓝图",
]

_WISH_RE = re.compile(r"衷心祝愿|祝愿|预祝|祝(?=大家|各位|会议|大会|双方|我们|学院|学校|企业|合作|活动|论坛|签约)")
_COMMON_RE = re.compile(
    r"共同(?:打造|建设|推进|推动|开创|创造|书写|谱写|绘就|培育|搭建|探索|"
    r"努力|促进|提升|维护|守护|迈向|走向|迎来|构建|健全|深化|拓展|加强)"
)
_SENTENCE_RE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
_QUESTION_RE = re.compile(r"[？?]")
_EXCLAMATION_RE = re.compile(r"[！!]")
_ENUM_RE = re.compile(r"(?:^|[。；;\n])\s*([一二三四五六七八九十]是)")
_ENUM_ANY_RE = re.compile(r"(?<![第])([一二三四五六七八九十]是)")
_ORG_RE = re.compile(
    r"[\u4e00-\u9fffA-Za-z0-9]{2,18}?"
    r"(?:有限责任公司|股份有限公司|有限公司|集团有限公司|集团|大学|学院|学校|"
    r"研究院|研究所|实验室|委员会|人民政府|政府|公司|医院|协会|学会|基金会)"
)
_ACRONYM_RE = re.compile(r"(?<![A-Za-z])[A-Z][A-Za-z0-9.+-]{1,}(?![A-Za-z])")
_TITLE_RE = re.compile(r"《[^》\n]{2,60}》")
_QUOTE_RES = [
    re.compile(r"“[^”\n]+”"), re.compile(r"「[^」\n]+」"),
    re.compile(r"『[^』\n]+』"), re.compile(r'"([^"\n]+)"'),
]
_NUM_RE = re.compile(r"\d+(?:\.\d+)?(?:%|％)?")
_FACT_CUE_RE = re.compile(
    r"\d|第[一二三四五六七八九十]+|入选|获批|获评|获准|揭牌|签约|共建|成立|建成|"
    r"投运|上线|印发|出台|发布|明确|提出|完成|达到|覆盖|落地|设立|入选|评为"
)


def visible_length(text: str) -> int:
    """Length as editors count a Chinese paragraph: non-whitespace characters."""
    return len(re.sub(r"\s+", "", text or ""))


def prose_paragraphs(text: str) -> List[str]:
    """Return prose paragraphs, ignoring Markdown headings/fences/table rules."""
    paragraphs: List[str] = []
    in_fence = False
    for raw in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.strip()
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not line:
            continue
        if line.startswith("#") or re.fullmatch(r"[-*_]{3,}", line):
            continue
        if line.startswith("|") and line.endswith("|"):
            continue
        line = re.sub(r"^(?:[-*+]|\d+[.)、])\s+", "", line)
        if line:
            paragraphs.append(line)
    return paragraphs


def sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENTENCE_RE.findall(text or "") if s.strip()]


def find_phrase_hits(text: str, phrases: Iterable[str]) -> List[Dict[str, Any]]:
    """Return every occurrence with 1-based character positions and a snippet."""
    hits: List[Dict[str, Any]] = []
    for phrase in sorted(set(phrases), key=lambda p: (-len(p), p)):
        if not phrase:
            continue
        for m in re.finditer(re.escape(phrase), text or ""):
            start, end = m.start(), m.end()
            hits.append({
                "phrase": phrase, "start": start + 1, "end": end,
                "snippet": (text or "")[max(0, start - 9):min(len(text or ""), end + 13)].replace("\n", " "),
            })
    return sorted(hits, key=lambda h: (h["start"], h["phrase"]))


def _parallel_groups(sentence_list: List[str]) -> List[Dict[str, Any]]:
    """Detect >=3 adjacent non-enumerative sentences with the same opening."""
    groups: List[Dict[str, Any]] = []
    i = 0
    while i < len(sentence_list):
        raw = re.sub(r"^[\s，,、]+", "", sentence_list[i])
        # 一是/二是 lists are the required implementation inventory, not rhetoric.
        if re.match(r"^[一二三四五六七八九十]是", raw) or len(raw) < 4:
            i += 1
            continue
        prefix = raw[:2]
        j = i + 1
        while j < len(sentence_list):
            nxt = re.sub(r"^[\s，,、]+", "", sentence_list[j])
            if re.match(r"^[一二三四五六七八九十]是", nxt):
                break
            if len(nxt) >= 4 and nxt.startswith(prefix):
                j += 1
            elif prefix == "我们" and nxt.startswith("共同"):
                j += 1
            else:
                break
        if j - i >= 3:
            groups.append({"prefix": prefix, "count": j - i, "examples": sentence_list[i:j]})
            i = j
        else:
            i += 1
    return groups


def _enumeration(text: str) -> Tuple[int, int, int]:
    """(group count, largest item count, total markers) for 一是/二是 inventories.

    The list may be written in one long paragraph (the usual material style)
    or one item per paragraph, which is common in LLM Markdown output.  A run
    only counts when it starts with ``一是`` and continues in numeric order.
    """
    paragraphs = prose_paragraphs(text)
    # Paragraph breaks must not destroy an otherwise valid 一是/二是 list.
    combined = "\n".join(paragraphs)
    # 正则捕获的是“一是/二是/…”，编号表按单字“一/二/…”索引，取首字。
    total_markers = [m.group(1)[0] for m in _ENUM_ANY_RE.finditer(combined)]
    order = {c: i for i, c in enumerate("一二三四五六七八九十")}
    groups = 0
    max_items = 0
    vals = [order.get(m, -1) for m in total_markers]
    # Count one inventory for each maximal ordered run that starts with 一是.
    idx = 0
    while idx < len(vals):
        if vals[idx] != 0:
            idx += 1
            continue
        end = idx + 1
        while end < len(vals) and vals[end] == vals[end - 1] + 1:
            end += 1
        size = end - idx
        if size >= 2:
            groups += 1
            max_items = max(max_items, size)
        idx = end
    return groups, max_items, len(total_markers)


def analyze_rhetoric_metrics(text: str) -> Dict[str, Any]:
    """Compute structure, punctuation, lexical imagery and data-density metrics."""
    text = text or ""
    paras = prose_paragraphs(text)
    sents = sentences(text)
    n_sent = len(sents)
    lengths = [visible_length(p) for p in paras]
    substantive: List[int] = []
    for i, (p, length) in enumerate(zip(paras, lengths)):
        if i == 0 and length <= 80:
            continue  # short opening/thanks is explicitly exempt
        if i == len(paras) - 1 and len(sentences(p)) <= 2 and length < 120:
            continue  # short closing wish is explicitly exempt
        substantive.append(length)

    def sent_hits(patterns: Iterable[str]) -> List[str]:
        found: List[str] = []
        for s in sents:
            if any(re.search(p, s) for p in patterns):
                found.append(s)
        return found

    metaphor_sents = sent_hits([re.escape(x) for x in METAPHOR_TERMS] + [r"一头连着.{1,16}一头连着", r"是.{0,8}的(?:桥梁|纽带|引擎|基石)"])
    slogan_sents = sent_hits(SLOGAN_PATTERNS)
    question_sents = [s for s in sents if _QUESTION_RE.search(s)]
    exclaim_sents = [s for s in sents if _EXCLAMATION_RE.search(s)]
    parallel_groups = _parallel_groups(sents)
    parallel_sent_count = sum(g["count"] for g in parallel_groups)
    wish_matches = [m.group(0) for m in _WISH_RE.finditer(text)]
    common_matches = [m.group(0) for m in _COMMON_RE.finditer(text)]
    enum_groups, enum_max, enum_total = _enumeration(text)
    if not paras:
        enum_groups, enum_max, enum_total = 0, 0, 0

    quotes = 0
    for qre in _QUOTE_RES:
        quotes += len(qre.findall(text))
    semicolons = text.count("；") + text.count(";")
    dunhao = text.count("、")
    orgs = [m.group(0) for m in _ORG_RE.finditer(text)]
    acrs = _ACRONYM_RE.findall(text)
    titles = _TITLE_RE.findall(text)
    proper_count = len(orgs) + len(acrs) + len(titles)
    number_matches = _NUM_RE.findall(text)
    vis = max(visible_length(text), 1)
    banned_hits = find_phrase_hits(text, BANNED_PHRASES)
    opening_forbidden = find_phrase_hits(paras[0] if paras else "", OPENING_FORBIDDEN)
    oil_hits = find_phrase_hits(text, OIL_RESIDUE_TERMS)
    opening_len = lengths[0] if lengths else 0
    closing_sents = len(sentences(paras[-1])) if paras else 0
    out_of_range = [x for x in substantive if not 120 <= x <= 250]
    four_char_hits = find_phrase_hits(text, FOUR_CHAR_MARKERS)
    factual_sents = []
    for sent in sents:
        has_proper = bool(
            _ORG_RE.search(sent) or _ACRONYM_RE.search(sent) or _TITLE_RE.search(sent)
            or any(q.search(sent) for q in _QUOTE_RES)
        )
        if _FACT_CUE_RE.search(sent) or has_proper:
            factual_sents.append(sent)
    return {
        "paragraph_count": len(paras),
        "paragraph_lengths": lengths,
        "paragraph_length_avg": round(sum(lengths) / len(lengths), 1) if lengths else 0.0,
        "paragraph_length_median": round(float(statistics.median(lengths)), 1) if lengths else 0.0,
        "paragraph_length_min": min(lengths) if lengths else 0,
        "paragraph_length_max": max(lengths) if lengths else 0,
        "substantive_paragraph_lengths": substantive,
        "substantive_paragraph_out_of_range_count": len(out_of_range),
        "opening_length": opening_len,
        "closing_sentence_count": closing_sents,
        "total_sentences": n_sent,
        "avg_sentence_length": round(sum(visible_length(s) for s in sents) / n_sent, 1) if n_sent else 0.0,
        "rhetorical_question_count": len(question_sents),
        "rhetorical_question_ratio": round(len(question_sents) / n_sent, 4) if n_sent else 0.0,
        "exclamation_count": len(exclaim_sents),
        "exclamation_ratio": round(len(exclaim_sents) / n_sent, 4) if n_sent else 0.0,
        "metaphor_count": len(metaphor_sents),
        "metaphor_ratio": round(len(metaphor_sents) / n_sent, 4) if n_sent else 0.0,
        "metaphor_sentences": metaphor_sents,
        "slogan_count": len(slogan_sents),
        "slogan_sentences": slogan_sents,
        "parallelism_group_count": len(parallel_groups),
        "parallelism_ratio": round(parallel_sent_count / n_sent, 4) if n_sent else 0.0,
        "parallelism_groups": parallel_groups,
        "slogan_density": round(len(slogan_sents) / n_sent, 4) if n_sent else 0.0,
        "four_char_phrase_count": len(four_char_hits),
        "four_char_density": round(len(four_char_hits) / vis, 4),
        "four_char_hits": four_char_hits,
        "verifiable_fact_sentence_count": len(factual_sents),
        "verifiable_fact_sentence_ratio": round(len(factual_sents) / n_sent, 4) if n_sent else 0.0,
        "wishes_count": len(wish_matches),
        "wishes": wish_matches,
        "three_wishes_detected": len(wish_matches) >= 3,
        "common_phrases_count": len(common_matches),
        "common_phrases": common_matches,
        "four_commons_detected": len(common_matches) >= 4,
        "enumeration_group_count": enum_groups,
        "enumeration_max_items": enum_max,
        "enumeration_marker_count": enum_total,
        "quote_count": quotes,
        "semicolon_count": semicolons,
        "dunhao_count": dunhao,
        "semicolon_to_dunhao_ratio": round(semicolons / dunhao, 4) if dunhao else (round(float(semicolons), 4) if semicolons else 0.0),
        "semicolons_per_sentence": round(semicolons / n_sent, 4) if n_sent else 0.0,
        "proper_noun_count": proper_count,
        "proper_nouns": orgs + acrs + titles,
        "proper_noun_density": round(proper_count / vis, 4),
        "number_count": len(number_matches),
        "number_tokens": number_matches,
        "number_density": round(len(number_matches) / vis, 4),
        "banned_phrase_hit_count": len(banned_hits),
        "banned_phrase_hits": banned_hits,
        "opening_forbidden_hits": opening_forbidden,
        "oil_residue_hits": oil_hits,
        "visible_chars": vis,
    }


def material_metric_violations(m: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Turn measurements into actionable hard-rule violations for material mode."""
    issues: List[Dict[str, Any]] = []

    def add(code: str, message: str, actual: Any, limit: Any) -> None:
        issues.append({"code": code, "message": message, "actual": actual, "limit": limit, "severity": "error"})

    for key, label in (("metaphor_count", "比喻"), ("rhetorical_question_count", "设问"), ("slogan_count", "口号")):
        if m.get(key, 0) > 1:
            add("MATERIAL_" + key.upper(), f"{label} {m[key]} 处，材料型硬上限为 1；改为事实、政策原文或直接表述。", m[key], "≤1")
    if m.get("quote_count", 0) < 6:
        add("MATERIAL_QUOTES_LOW", f"成对引号 {m['quote_count']} 对，至少 6 对；补充可核查文件名、原话、数据口径。", m["quote_count"], "≥6")
    if m.get("semicolon_count", 0) < 5:
        add("MATERIAL_SEMICOLONS_LOW", f"分号 {m['semicolon_count']} 个，至少 5 个；用分号承载并列事实与政策原句。", m["semicolon_count"], "≥5")
    if not 8 <= m.get("paragraph_count", 0) <= 9:
        add("MATERIAL_PARAGRAPHS", f"正文自然段 {m['paragraph_count']} 段，应为 8–9 段。", m["paragraph_count"], "8–9")
    if not 120 <= m.get("paragraph_length_median", 0) <= 250:
        add("MATERIAL_PARAGRAPH_MEDIAN", f"段长中位数 {m['paragraph_length_median']} 字，应为 120–250 字。", m["paragraph_length_median"], "120–250")
    if m.get("substantive_paragraph_out_of_range_count", 0) > 0:
        bad = [x for x in m.get("substantive_paragraph_lengths", []) if not 120 <= x <= 250]
        add("MATERIAL_PARAGRAPH_LENGTH", f"主体段中有 {len(bad)} 段不在 120–250 字：{[int(x) for x in bad]}；勿靠口号凑字。", [int(x) for x in bad], "120–250")
    if m.get("opening_length", 0) > 80:
        add("MATERIAL_OPENING_LONG", f"开场 {m['opening_length']} 字，应≤80字；只留称呼、仪式名、一句致谢。", m["opening_length"], "≤80")
    if m.get("closing_sentence_count", 0) > 2:
        add("MATERIAL_CLOSING_LONG", f"结尾 {m['closing_sentence_count']} 句，原则表态+祝语不超2句，删去号召排比。", m["closing_sentence_count"], "≤2句")
    if m.get("three_wishes_detected"):
        add("MATERIAL_THREE_WISHES", f"检测到三个祝愿套路（祝愿词共 {m['wishes_count']} 个）；保留一句简短祝语。", m["wishes_count"], "≤2个祝愿词")
    if m.get("four_commons_detected"):
        add("MATERIAL_FOUR_COMMONS", f"检测到四个共同套路（共同+动词 {m['common_phrases_count']} 处）；改为可执行事项或删去。", m["common_phrases_count"], "≤3处且不得排比")
    if m.get("parallelism_group_count", 0) > 0:
        add("MATERIAL_PARALLELISM", f"检测到 {m['parallelism_group_count']} 组三段以上同起句/排比；“一是二是”合作清单不计入此类。", m["parallelism_group_count"], "0组")
    if not (m.get("enumeration_group_count", 0) >= 1 and 2 <= m.get("enumeration_max_items", 0) <= 6):
        add("MATERIAL_ACTION_LIST", "下一步清单须用“一是…二是…”列 2–6 项，动宾开头；当前未满足。", {"groups": m.get("enumeration_group_count", 0), "items": m.get("enumeration_max_items", 0)}, "一组、2–6项")
    if m.get("banned_phrase_hit_count", 0) > 0:
        phrases = sorted({h["phrase"] for h in m.get("banned_phrase_hits", [])})
        add("MATERIAL_BANNED_PHRASES", f"命中材料型禁用词：{'、'.join(phrases)}；删除或改为可核查事实。", phrases, "0处")
    if m.get("opening_forbidden_hits"):
        phrases = sorted({h["phrase"] for h in m["opening_forbidden_hits"]})
        add("MATERIAL_OPENING_TONE", f"开场命中礼仪煽情词：{'、'.join(phrases)}；改为平实致谢，不用“倍感/由衷/喜事要事”。", phrases, "0处")
    if m.get("oil_residue_hits"):
        phrases = sorted({h["phrase"] for h in m["oil_residue_hits"]})
        add("MATERIAL_OIL_RESIDUE", f"检测到石油行业串味词：{'、'.join(phrases)}；替换为云时代/校企合作口径。", phrases, "0处")
    if m.get("verifiable_fact_sentence_ratio", 0.0) < 0.40:
        issues.append({
            "code": "MATERIAL_FACT_DENSITY_LOW",
            "message": f"含数字、专名、文件名或引文等可核查线索的句子占比 {m.get('verifiable_fact_sentence_ratio', 0):.0%}，低于建议值 40%；补充学校荣誉/试点/数据、企业平台/主业、对接日期与具体事项。",
            "actual": m.get("verifiable_fact_sentence_ratio", 0.0), "limit": "建议≥0.40",
            "severity": "warning",
        })
    return issues


def summarize_rhetoric_metrics(m: Dict[str, Any]) -> str:
    """One-line diagnostic used in humanizer reports and logs."""
    return (f"段{m['paragraph_count']}·中位{m['paragraph_length_median']}字·"
            f"比喻{m['metaphor_count']}·设问{m['rhetorical_question_count']}·口号{m['slogan_count']}·"
            f"引号{m['quote_count']}·分号{m['semicolon_count']}·"
            f"共同{m['common_phrases_count']}·祝愿{m['wishes_count']}·"
            f"事实句{m['verifiable_fact_sentence_ratio']:.0%}·四字格密度{m['four_char_density']}")
