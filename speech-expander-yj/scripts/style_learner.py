#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
风格学习器 (Style Learner)

从领导历史讲话稿中提取个人风格特征，生成结构化风格档案。
支持 .docx / .txt / .md 格式；.doc 需先转换。
每个有效文件作为一个待确认的讲话样本，不自动拆分汇编文档。

用法:
    # 学习新领导风格
    python3 style_learner.py --input <history_docs_dir> --leader-name <姓名> --output <profile.json>
    
    # 加载已有风格档案
    python3 style_learner.py --load-profile <姓名> --output <profile.json>
"""

import os
import sys
import json
import re
import argparse
import hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path
from collections import Counter

from rhetoric_metrics import analyze_rhetoric_metrics, is_unsuitable_material_expression

try:
    import jieba
except ImportError:
    print("Error: jieba not installed. Run: pip install jieba")
    sys.exit(1)

# 停用词表
STOPWORDS = set([
    '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都', '一', '一个', '上', '也', '很', '到', '说', '要', '去', '你', '会', '着', '没有', '看', '好', '自己', '这', '那', '们', '他', '她', '它', '为', '之', '与', '及', '等', '对', '将', '并', '从', '而', '或', '但', '以', '被', '把', '给', '让', '向', '往', '于', '则', '却', '因为', '所以', '因此', '如果', '虽然', '然而', '可以', '进行', '作为', '根据', '通过', '对于', '关于', '以及', '及其', '其中', '一下', '一些', '这些', '那些', '这个', '那个', '这样', '那样', '这里', '那里', '什么', '怎么', '为什么', '如何', '谁', '哪', '个', '种', '类', '些', '者', '家', '员', '长', '总', '同志', '领导', '会议', '工作', '公司', '单位', '我们', '大家', '各位'
])

# 通用政治术语标记词；只用于统计，不自动生成政治表述。
POLITICAL_TERMS = [
    '习近平', '党中央', '党组', '董事长', '战略', '高质量', '世界一流',
    '新质生产力', '两个维护', '两个确立',
    '不忘初心', '牢记使命', '四个自信', '四个意识', '四个全面',
    '以人民为中心', '绿水青山', '碳达峰', '碳中和', '绿色发展'
]

# 山西云时代战略术语
STRATEGIC_TERMS = [
    '数字信息', '铜基材料', '省市贯通', '市场拓展', '数字化转型',
    '数字化赋能', '智能化发展', '人工智能+', '智能体', '数据资产',
    '可信数据空间', '数据资源', '产品能力'
]

# 管理层术语
MANAGEMENT_TERMS = [
    '价值创造', '精益管理', '闭环管理', '风险防控', '改革创新',
    '产业升级', '科技创新', '对标一流', '数字化转型', '协同育人',
    '成果转化', '人才引育', '产教融合', '项目化管理', '合规经营'
]

# 执行层术语
EXECUTION_TERMS = [
    '任务清单', '责任分工', '节点推进', '专班攻坚', '一线调研',
    '需求对接', '平台建设', '实训基地', '资源共享', '成果转化',
    '清单管理', '闭环落实', '联合攻关', '人才共育'
]


SUPPORTED_SUFFIXES = {'.txt', '.md', '.docx'}

# ``speech_type`` 的规范取值。前六个是原有英文枚举；新增两类可直接用中文取值，
# 同时接受英文别名，避免调用方因中英文键名不同而落回“待判断”。
SUPPORTED_SPEECH_TYPES = [
    'host_speech', 'leader_speech', 'expert_speech', 'support_speech',
    'work_report', '签约致辞', '谈参',
]
SPEECH_TYPE_ALIASES = {
    'signing_speech': '签约致辞', 'signing_address': '签约致辞',
    '签约仪式致辞': '签约致辞', '签约致辞': '签约致辞',
    'negotiation_talk': '谈参', 'material_speech': '谈参', '谈参': '谈参',
}
MATERIAL_SPEECH_TYPES = {'签约致辞', '谈参', 'address_material'}


def normalize_speech_type(value):
    """把常见中英文别名规范到 ``SUPPORTED_SPEECH_TYPES``，未知值原样保留。"""
    raw = (value or '').strip()
    return SPEECH_TYPE_ALIASES.get(raw.casefold(), raw)


def classify_material_context(speech_type='', document_type='', scene_context='',
                              file_names=(), texts=()):
    """Return the material context inferred from type/document metadata or content.

    ``--document-type 签约致辞`` and ``--speech-type`` must behave the same.
    Filenames/titles and a conservative look at the opening are used only when
    the explicit metadata is silent, so an ordinary leadership speech is not
    marked material merely because it mentions a signing event somewhere.
    """
    normalized_type = normalize_speech_type(speech_type)
    detected_type = ''
    signals = []
    if normalized_type in MATERIAL_SPEECH_TYPES:
        detected_type = '谈参' if normalized_type == '谈参' else (
            '签约致辞' if normalized_type in {'签约致辞', 'address_material'} else normalized_type
        )
        signals.append('speech_type')

    metadata_blob = f'{document_type}\n{scene_context}'
    filename_blob = '\n'.join(str(name) for name in (file_names or ()))
    for source, blob in (('document_type/scene_context', metadata_blob), ('filename', filename_blob)):
        if not blob.strip():
            continue
        matched = ''
        if '谈参' in blob:
            matched = '谈参'
        elif re.search(r'签约(?:仪式)?(?:致辞|讲话)', blob) or '材料型签约致辞' in blob or '材料型致辞' in blob:
            matched = '签约致辞'
        if matched:
            detected_type = detected_type or matched
            signals.append(source)
            break

    if not signals:
        for text in (texts or ()):
            opening = str(text or '')[:4000]
            matched = ''
            if '谈参' in opening or '谈判参考' in opening:
                matched = '谈参'
            elif '签约仪式' in opening and ('致辞' in opening or '讲话' in opening):
                matched = '签约致辞'
            elif ('签约' in opening and '合作协议' in opening
                  and any(word in opening for word in ('尊敬的', '各位来宾', '各位领导', '同志们'))):
                matched = '签约致辞'
            if matched:
                detected_type = detected_type or matched
                signals.append('content')
                break
    return {
        'material': bool(detected_type or signals),
        'speech_type': detected_type,
        'signals': signals,
    }


def read_document_data(filepath):
    """读取正文段落及质量信息；DOCX 的段落边界直接来自文档。"""
    filepath = Path(filepath)
    suffix = filepath.suffix.lower()
    warnings = []
    table_count = 0
    if suffix in {'.txt', '.md'}:
        text = filepath.read_text(encoding='utf-8-sig')
        paragraphs = split_paragraphs(text)
    elif suffix == '.docx':
        from docx import Document
        doc = Document(filepath)
        paragraphs = [para.text.strip() for para in doc.paragraphs if para.text.strip()]
        table_count = len(doc.tables)
        if table_count:
            warnings.append('文档含表格；本学习器仅学习正文段落，表格未纳入风格统计。')
    else:
        raise ValueError(f'Unsupported format: {suffix}; .doc requires conversion to .docx')

    source_paragraph_count = len(paragraphs)
    cleaned = []
    for paragraph in paragraphs:
        paragraph = paragraph.replace('\r\n', '\n').replace('\r', '\n').strip()
        # 只清理独立的明显索引噪声，保留讲话标题和实际正文。
        if (not paragraph or paragraph in {'目录', '目 录'}
                or re.fullmatch(r'(?:第\s*)?\d+\s*(?:页)?', paragraph)
                or re.fullmatch(r'[^\n]+\.(?:docx?|txt|md)', paragraph, re.I)):
            continue
        cleaned.append(re.sub(r'^#{1,6}\s+', '', paragraph))
    if source_paragraph_count != len(cleaned):
        warnings.append('已移除独立目录标记、页码或文件名段落；仍需人工确认样本边界。')
    return {
        'text': '\n\n'.join(cleaned),
        'paragraphs': cleaned,
        'source_paragraph_count': source_paragraph_count,
        'removed_paragraph_count': source_paragraph_count - len(cleaned),
        'table_count': table_count,
        'paragraph_source': 'docx_paragraphs' if suffix == '.docx' else 'blank_lines',
        'warnings': warnings,
    }


def read_document(filepath):
    """兼容旧接口，使用空行序列化段落；学习流程直接使用结构化段落。"""
    if Path(filepath).suffix.lower() not in SUPPORTED_SUFFIXES:
        print(f'Warning: Unsupported file format: {filepath}; convert .doc to .docx first.')
        return None
    return read_document_data(filepath)['text']


def split_paragraphs(text):
    """将文本拆分为段落列表"""
    # 按空行分割
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    paragraphs = [p.strip() for p in re.split(r'\n\s*\n', text) if p.strip()]
    return paragraphs


def split_sentences(text):
    """将文本拆分为句子列表"""
    # 中文句子分隔符
    # 保留问号和感叹号，否则对应语气比例会永远为零。
    sentences = re.findall(r'[^。！？!?\n]+[。！？!?]?', text)
    sentences = [s.strip() for s in sentences if s.strip()]
    return sentences


def analyze_vocabulary(text, paragraphs):
    """分析词汇特征"""
    words = list(jieba.cut(text))
    filtered_words = [w for w in words if len(w) > 1 and w not in STOPWORDS
                      and re.fullmatch(r'[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9]+', w)]
    word_freq = Counter(filtered_words)
    top_words = word_freq.most_common(50)
    all_terms = POLITICAL_TERMS + STRATEGIC_TERMS + MANAGEMENT_TERMS + EXECUTION_TERMS
    term_count = sum(1 for w in words if any(t in w for t in all_terms))
    term_density = term_count / len(words) if words else 0

    # 在单个连续中文片段内生成候选，禁止跨标点、段落或文件拼接短语。
    phrase_counts = Counter()
    for paragraph in paragraphs:
        for span in re.findall(r'[\u4e00-\u9fff]{3,}', paragraph):
            tokens = list(jieba.cut(span))
            for length in range(2, 5):
                for index in range(len(tokens) - length + 1):
                    window = tokens[index:index + length]
                    phrase = ''.join(window)
                    if 3 <= len(phrase) <= 12 and not any(w in STOPWORDS for w in window):
                        phrase_counts[phrase] += 1
    signature_phrases = sorted(
        ((phrase, count) for phrase, count in phrase_counts.items() if count >= 2),
        key=lambda item: (-item[1], item[0]),
    )
    return {
        'high_freq_words': [w[0] for w in top_words[:20]],
        'signature_phrases': [p[0] for p in signature_phrases[:10]],
        'term_density': round(term_density, 4),
        'total_words': len(words),
        'unique_words': len(set(filtered_words)),
        '_word_counts': dict(word_freq),
        '_phrase_counts': dict(phrase_counts),
    }


def analyze_sentences(sentences):
    """分析句式特征"""
    if not sentences:
        return {}
    
    lengths = [len(s) for s in sentences]
    
    # 排比句检测（连续使用相同句式开头）
    parallelism_count = 0
    for i in range(len(sentences) - 1):
        # 检测"一是...二是...三是..."模式
        if re.match(r'^一是', sentences[i]) and re.match(r'^二是', sentences[i+1]):
            parallelism_count += 1
    
    # 设问句检测
    rhetorical_count = sum(1 for s in sentences if '？' in s or '?' in s)
    
    # 感叹句检测
    exclamation_count = sum(1 for s in sentences if '！' in s or '!' in s)
    
    # 长句检测（>80字）
    long_sentence_count = sum(1 for l in lengths if l > 80)
    
    return {
        'avg_sentence_length': round(sum(lengths) / len(lengths), 1),
        'max_sentence_length': max(lengths) if lengths else 0,
        'parallelism_ratio': round(parallelism_count / len(sentences), 4),
        'rhetorical_question_ratio': round(rhetorical_count / len(sentences), 4),
        'exclamation_ratio': round(exclamation_count / len(sentences), 4),
        'long_sentence_ratio': round(long_sentence_count / len(sentences), 4),
        'total_sentences': len(sentences)
    }


def analyze_paragraphs(paragraphs):
    """分析段落特征"""
    if not paragraphs:
        return {}
    
    lengths = [len(p) for p in paragraphs]
    
    # 检测标题层级模式
    heading_patterns = {
        'level1': 0,  # 一、二、三
        'level2': 0,  # （一）（二）（三）
        'level3': 0,  # 1. 2. 3. 或 一是 二是 三是
        'level4': 0   # 1） 2） 3）
    }
    
    for p in paragraphs:
        if re.match(r'^[一二三四五六七八九十]+[、\.．]', p):
            heading_patterns['level1'] += 1
        elif re.match(r'^（[一二三四五六七八九十]+）', p):
            heading_patterns['level2'] += 1
        elif re.match(r'^(一是|二是|三是|四是|五是|六是|七是|八是|九是|十是)', p):
            heading_patterns['level3'] += 1
        elif re.match(r'^\d+[\.、）]', p):
            heading_patterns['level4'] += 1
    
    # 段落结构分析（论点-论据-结论）
    argument_evidence_conclusion = [0, 0, 0]  # 论点、论据、结论
    for p in paragraphs:
        sentences = split_sentences(p)
        if len(sentences) >= 2:
            argument_evidence_conclusion[0] += 1  # 首句论点
            argument_evidence_conclusion[1] += max(0, len(sentences) - 2)  # 中间论据
            argument_evidence_conclusion[2] += 1 if len(sentences) > 1 else 0  # 尾句结论
    
    total_ae = sum(argument_evidence_conclusion)
    if total_ae > 0:
        aec_ratio = [round(x/total_ae, 2) for x in argument_evidence_conclusion]
    else:
        aec_ratio = [0.33, 0.33, 0.34]
    
    return {
        'avg_paragraph_length': round(sum(lengths) / len(lengths), 1),
        'max_paragraph_length': max(lengths) if lengths else 0,
        'heading_patterns': heading_patterns,
        'argument_evidence_conclusion_ratio': aec_ratio,
        'total_paragraphs': len(paragraphs)
    }


def analyze_rhetoric(paragraphs, sentences):
    """分析修辞特征"""
    text = '\n'.join(paragraphs)
    
    # 对仗检测（并列结构）
    antithesis_patterns = [
        r'坚持.*?，.*?',
        r'以.*?为.*?，以.*?为.*?',
        r'.*?与.*?',
        r'统筹.*?与.*?'
    ]
    antithesis_count = sum(len(re.findall(p, text)) for p in antithesis_patterns)
    
    # 比喻检测
    metaphor_markers = ['如同', '仿佛', '犹如', '好比']
    metaphor_count = sum(text.count(m) for m in metaphor_markers)
    
    # 数字概括检测（"三要""五抓""六字诀"）
    numerical_summary = []
    for pattern in [r'([一二三四五六七八九十]+)要', r'([一二三四五六七八九十]+)抓', r'([一二三四五六七八九十]+)个']:
        matches = re.findall(pattern, text)
        if matches:
            numerical_summary.extend(matches)
    
    # 提取金句模板（高频率出现的句式）
    golden_templates = []
    common_patterns = [
        r'以(.{2,8})为(.{2,8})',
        r'坚持(.{2,8})不动摇',
        r'锚定(.{2,8})抓(.{2,8})',
        r'(.{2,8})再上新台阶',
        r'为(.{2,10})贡献力量',
        r'(.{2,8})再(.{2,8})',
        r'(.{2,8})与(.{2,8})同频共振',
    ]
    
    template_counts = {}
    for pattern in common_patterns:
        for match in re.finditer(pattern, text):
            key = match.group(0)
            template_counts[key] = template_counts.get(key, 0) + 1
    
    golden_templates = sorted(template_counts.items(), key=lambda x: x[1], reverse=True)[:10]
    
    return {
        'antithesis_ratio': round(antithesis_count / len(sentences), 4) if sentences else 0,
        'metaphor_ratio': round(metaphor_count / len(sentences), 4) if sentences else 0,
        'numerical_summary': sorted(set(numerical_summary)),
        'golden_sentence_templates': [t[0] for t in golden_templates]
    }


def analyze_data_style(paragraphs, sentences):
    """分析数据引用风格"""
    text = '\n'.join(paragraphs)
    
    # 数据模式检测
    data_patterns = [
        r'累计.*?\d+',  # 累计完成X
        r'同比.*?\d+[%％]?',  # 同比增长X%
        r'覆盖.*?\d+',  # 覆盖X
        r'完成率.*?\d+[%％]?',  # 完成率X%
        r'\d+[%％]',  # 百分比
        r'\d+项',  # X项
        r'\d+次',  # X次
        r'\d+个',  # X个
    ]
    
    data_count = sum(len(re.findall(p, text)) for p in data_patterns)
    
    # 数据呈现方式判断
    if '累计' in text and '同比增长' in text:
        presentation = '累计型'
    elif '同比增长' in text or '同比下降' in text:
        presentation = '增长型'
    elif '对标' in text or '差距' in text:
        presentation = '对比型'
    else:
        presentation = '描述型'
    
    return {
        'data_density': round(data_count / len(sentences), 4) if sentences else 0,
        'data_presentation': presentation,
        'data_count': data_count
    }


def analyze_political_density(text):
    """分析政治表述密度"""
    political_count = sum(1 for term in POLITICAL_TERMS if term in text)
    strategic_count = sum(1 for term in STRATEGIC_TERMS if term in text)
    
    total_chars = max(len(text), 1)
    
    return {
        'central_spirit_ratio': round(sum(len(t) for t in POLITICAL_TERMS if t in text) / total_chars, 4),
        'group_strategy_ratio': round(sum(len(t) for t in STRATEGIC_TERMS if t in text) / total_chars, 4),
        'political_mention_count': political_count,
        'strategic_mention_count': strategic_count
    }


def analyze_tone(paragraphs):
    """分析语气特征"""
    text = '\n'.join(paragraphs)
    
    # 语气标记词
    strong_markers = ['必须', '坚决', '严格', '强化', '确保', '狠抓', '不容']
    mild_markers = ['建议', '希望', '争取', '力争', '努力', '积极']
    friendly_markers = ['大家', '我们', '一起', '共同', '携手']
    authoritative_markers = ['要求', '部署', '安排', '指示', '强调']
    
    strong_count = sum(text.count(m) for m in strong_markers)
    mild_count = sum(text.count(m) for m in mild_markers)
    friendly_count = sum(text.count(m) for m in friendly_markers)
    auth_count = sum(text.count(m) for m in authoritative_markers)
    
    scores = {
        '强硬型': strong_count,
        '温和型': mild_count,
        '亲和型': friendly_count,
        '权威型': auth_count
    }
    
    dominant = max(scores, key=scores.get) if any(scores.values()) else '未识别'
    
    return {
        'dominant_tone': dominant,
        'tone_scores': scores,
        'mood_variation': '待分析'  # 需要更复杂的段落级分析
    }


def deep_analyze_signature_phrases(text, paragraphs):
    """深度提取标志性表达 - 识别真正的人话而非markdown噪音"""
    signatures = []
    
    patterns_to_check = [
        (r'下面[，,]请.{2,15}发言', "议程过渡语"),
        (r'下面[，,]请.{2,15}讲话', "议程过渡语"),
        (r'下面[，,]请.{2,15}作', "议程过渡语"),
        (r'同志们[，,]', "开场/过渡语"),
        (r'各位领导[、,]同事', "开场问候"),
        (r'大家好[！!]', "开场问候"),
        (r'很(高兴|荣幸|荣幸)参加', "开场表达"),
        (r'一是.{5,30}[。；]', "排比结构-一是"),
        (r'二是.{5,30}[。；]', "排比结构-二是"),
        (r'三是.{5,30}[。；]', "排比结构-三是"),
        (r'四是.{5,30}[。；]', "排比结构-四是"),
        (r'五是.{5,30}[。；]', "排比结构-五是"),
        (r'(一要|二要|三要).{5,30}', "要求结构"),
        (r'以.{2,10}为.{2,10}[，,]', "方针句式"),
        (r'坚持.{2,10}[，,].{2,10}', "对仗句式"),
        (r'配合.{2,15}', "配合型表达"),
        (r'参与.{2,15}', "参与型表达"),
        (r'支撑.{2,15}', "支撑型表达"),
        (r'协同.{2,15}', "协同型表达"),
        (r'如果说.{2,20}那么.{2,20}', "类比句式"),
        (r'这意味着.{2,20}', "推论句式"),
        (r'对.{2,8}而言', "视角切换"),
        (r'值得.{2,10}关注', "重点提示"),
        (r'累计.{2,15}\d+', "数据引用"),
        (r'实现[\"""].{2,10}[\"""]', "成果引用"),
        (r'谢谢大家[！!]?', "结尾语"),
        (r'表个态', "表态语"),
        (r'让我们.{2,15}', "号召语"),
    ]
    
    for pattern, label in patterns_to_check:
        matches = [match.group(0) for match in re.finditer(pattern, text)]
        if matches:
            examples = list(dict.fromkeys(matches))[:3]
            signatures.append({
                "type": label,
                "pattern": pattern,
                "count": len(matches),
                "examples": examples
            })
    
    return signatures


def analyze_role_specific_features(text, role_tag, document_type):
    """分析角色和文体特有特征"""
    features = {}
    
    if document_type == "主持词":
        agenda_transitions = len(re.findall(r'下面[，,]请', text))
        welcome_phrases = len(re.findall(r'欢迎|掌声|热烈', text))
        summary_points = len(re.findall(r'[一二三]要', text))
        features["host_features"] = {
            "agenda_transitions": agenda_transitions,
            "welcome_phrases": welcome_phrases,
            "summary_points": summary_points,
            "meeting_control_language": True
        }
    elif document_type == "领导讲话":
        commendation = len(re.findall(r'成果丰硕|令人振奋|令人鼓舞|备受鼓舞|倍感振奋|倍增干劲', text))
        deployment = len(re.findall(r'要(?:突出|夯实|筑牢|创新|坚决)', text))
        parallelism_count = len(re.findall(r'[一二三四五六]是.{5,30}[。；]', text))
        features["leader_speech_features"] = {
            "commendation_phrases": commendation,
            "deployment_imperatives": deployment,
            "parallelism_count": parallelism_count,
            "high_level_positioning": True
        }
    elif document_type == "发言备参":
        tech_terms = len(re.findall(r'大模型|智能体|DeepSeek|OpenClaw|Palantir|多模态|推理|感知', text))
        analogy_count = len(re.findall(r'如果说|好比|像是|就像|仿佛|如同', text))
        question_count = len(re.findall(r'[？?]', text))
        features["expert_features"] = {
            "tech_term_density": tech_terms,
            "analogy_count": analogy_count,
            "question_count": question_count,
            "knowledge_sharing_mode": True
        }
    elif document_type == "工作发言":
        support_verbs = len(re.findall(r'配合|参与|支撑|协同|协助', text))
        project_listing = len(re.findall(r'ERP|加管|物联网|云梦泽|网电|商城|发票', text))
        features["support_features"] = {
            "support_verb_density": support_verbs,
            "project_listing_count": project_listing,
            "collaborative_positioning": True
        }
    elif document_type == "工作汇报":
        data_points = len(re.findall(r'\d+[项个次条%％万余场座台倍]', text))
        achievement_verbs = len(re.findall(r'实现|完成|建成|搭建|构建|建成|斩获|突破', text))
        problem_oriented = len(re.findall(r'问题|短板|差距|不足|薄弱|弱项', text))
        features["report_features"] = {
            "data_point_density": data_points,
            "achievement_verb_count": achievement_verbs,
            "problem_oriented_count": problem_oriented,
            "data_driven_style": True
        }
    
    return features


def analyze_deep_style(text, paragraphs, sentences):
    """深度风格分析 - 超越基础统计"""
    deep = {}
    
    # 标题、署名、日期可能占据开头数段，仍在当前文件的起始窗口内识别。
    opening_text = '\n'.join(paragraphs[:5])[:800]
    
    opening_patterns = []
    if re.search(r'同志们', opening_text):
        opening_patterns.append("同志们开场")
    if re.search(r'各位领导', opening_text):
        opening_patterns.append("各位领导开场")
    if re.search(r'大家好', opening_text):
        opening_patterns.append("大家好问候")
    if re.search(r'很(高兴|荣幸)', opening_text):
        opening_patterns.append("荣幸表达")
    if re.search(r'根据会议安排', opening_text):
        opening_patterns.append("会议安排引入")
    if re.search(r'下面[，,](我|围绕)', opening_text):
        opening_patterns.append("直入主题")
    
    deep["opening_pattern"] = opening_patterns
    
    last_para = '\n'.join(paragraphs[-3:])[-800:]
    ending_patterns = []
    if re.search(r'谢谢大家', last_para):
        ending_patterns.append("谢谢大家结尾")
    if re.search(r'表个态', last_para):
        ending_patterns.append("表态结尾")
    if re.search(r'让我们', last_para):
        ending_patterns.append("号召结尾")
    if re.search(r'贡献力量|贡献河南力量', last_para):
        ending_patterns.append("贡献宣言结尾")
    if re.search(r'散会', last_para):
        ending_patterns.append("散会指令")
    
    deep["ending_pattern"] = ending_patterns
    
    structure_patterns = []
    if re.search(r'一[、\.].*?二[、\.].*?三[、\.]', text, re.S):
        structure_patterns.append("一二三级标题")
    if re.search(r'[（(]一[）)].*?[（(]二[）)]', text, re.S):
        structure_patterns.append("（一）（二）子标题")
    if re.search(r'一是.*?二是.*?三是', text, re.S):
        structure_patterns.append("一是二是三是排比")
    if re.search(r'第一[，,].*?第二[，,]', text, re.S):
        structure_patterns.append("第一第二序列")
    
    deep["structure_pattern"] = structure_patterns
    
    data_usage = {
        "exact_numbers": len(re.findall(r'\d+[项个次条座台台份篇份项场人余倍]', text)),
        "percentages": len(re.findall(r'\d+[%％]', text)),
        "large_numbers": len(re.findall(r'\d+万', text)),
        "comparisons": len(re.findall(r'同比|环比|提升.*?倍|减少.*?%', text)),
        "achievements_in_quotes": len(re.findall(r'[\"""].{2,10}[\"""]', text)),
    }
    deep["data_usage_pattern"] = data_usage
    
    perspective = {
        "first_person_singular": len(re.findall(r'(?<![大家我们])我[^们是]', text)),
        "first_person_plural": len(re.findall(r'我们', text)),
        "representative_voice": len(re.findall(r'代表.{2,10}[，,]', text)),
        "imperative_voice": len(re.findall(r'要(?:突出|坚持|强化|推动|确保|坚决|深入|积极)', text)),
    }
    deep["narrative_perspective"] = perspective
    
    return deep


def _aggregate_features(values, field=''):
    """计数相加、最大值取最大；比例和均值按有效文件等权汇总。"""
    if not values:
        return {}
    first = values[0]
    if isinstance(first, dict):
        keys = dict.fromkeys(key for item in values for key in item)
        return {key: _aggregate_features([item[key] for item in values if key in item], key)
                for key in keys}
    if isinstance(first, bool):
        return any(values)
    if isinstance(first, (int, float)):
        if field.startswith('max_'):
            return max(values)
        if field.startswith('avg_') or 'ratio' in field or 'density' in field:
            return round(sum(values) / len(values), 4)
        return sum(values)
    if isinstance(first, list):
        if first and all(isinstance(item, (int, float)) for item in first):
            return [round(sum(item[index] for item in values) / len(values), 4)
                    for index in range(len(first))]
        support = Counter(item for items in values for item in set(items))
        return sorted(support, key=lambda item: (-support[item], str(item)))
    support = Counter(values)
    return sorted(support, key=lambda item: (-support[item], str(item)))[0]


def _aggregate_rhetoric_metrics(samples):
    """各样本等权平均，得到一份“典型单篇”的可比口径。

    计数项不做跨篇求和：两篇讲话的分号数相加后，无法再与单篇目标比较。
    比例、密度、段落数、中位数等均取样本平均；布尔命中转为命中样本占比。
    """
    rows = [sample['features']['rhetoric_metrics'] for sample in samples]
    out = {}
    for key, value in rows[0].items():
        if isinstance(value, bool):
            out[key + '_rate'] = round(sum(bool(r.get(key)) for r in rows) / len(rows), 4)
        elif isinstance(value, (int, float)):
            out[key] = round(sum(r.get(key, 0) or 0 for r in rows) / len(rows), 4)
        elif isinstance(value, list) and value and isinstance(value[0], (int, float)):
            out[key] = [round(sum((r.get(key) or [])[i] if i < len(r.get(key) or []) else 0
                                  for r in rows) / len(rows), 2)
                        for i in range(max(len(r.get(key) or []) for r in rows))]
        # 文本命中示例只属于某一篇，不写进汇总档案。
    out['aggregation_policy'] = '各有效样本等权平均（典型单篇口径）；布尔项转为命中样本占比。'
    return out


def _aggregate_vocabulary(samples):
    word_rates = Counter()
    word_support = Counter()
    phrase_rates = Counter()
    phrase_support = Counter()
    phrase_counts = Counter()
    for sample in samples:
        vocab = sample['features']['vocabulary_fingerprint']
        counts = vocab['_word_counts']
        denominator = max(sum(counts.values()), 1)
        word_rates.update({word: count / denominator for word, count in counts.items()})
        word_support.update(counts.keys())
        phrases = vocab['_phrase_counts']
        phrase_rates.update({phrase: count * 1000 / sample['char_count']
                             for phrase, count in phrases.items()})
        phrase_support.update(phrases.keys())
        phrase_counts.update(phrases)
    words = sorted(word_rates, key=lambda word: (-word_rates[word], -word_support[word], word))[:20]
    # 多篇样本时，稳定短语至少跨两篇出现；单篇只保留篇内重复候选。
    phrases = [phrase for phrase in phrase_rates
               if (phrase_support[phrase] >= 2 if len(samples) > 1 else phrase_counts[phrase] >= 2)]
    phrases.sort(key=lambda phrase: (-phrase_support[phrase], -phrase_rates[phrase], phrase))
    phrase_details = [{
        'phrase': phrase,
        'sample_count': phrase_support[phrase],
        'count': phrase_counts[phrase],
        'mean_occurrences_per_1000_chars': round(phrase_rates[phrase] / len(samples), 4),
    } for phrase in phrases[:10]]
    return {
        'high_freq_words': words,
        'signature_phrases': [item['phrase'] for item in phrase_details],
        'term_density': round(sum(sample['features']['vocabulary_fingerprint']['term_density']
                                  for sample in samples) / len(samples), 4),
        'total_words': sum(sample['features']['vocabulary_fingerprint']['total_words'] for sample in samples),
        'unique_words': len(word_support),
        'word_document_frequency': {word: word_support[word] for word in words},
        'signature_phrase_support': phrase_details,
        'aggregation': '词频按每篇有效词数归一化后等权平均；短语按跨篇覆盖和篇内频率排序。',
    }


def _aggregate_signatures(samples):
    merged = {}
    for sample in samples:
        for signature in sample['features']['signature_expressions']:
            key = (signature['type'], signature['pattern'])
            result = merged.setdefault(key, {
                'type': signature['type'], 'pattern': signature['pattern'],
                'count': 0, 'sample_count': 0, 'examples': [],
                'mean_occurrences_per_1000_chars': 0.0,
            })
            result['count'] += signature['count']
            result['sample_count'] += 1
            result['mean_occurrences_per_1000_chars'] += signature['count'] * 1000 / sample['char_count']
            result['examples'] = list(dict.fromkeys(result['examples'] + signature['examples']))[:3]
    for result in merged.values():
        result['mean_occurrences_per_1000_chars'] = round(
            result['mean_occurrences_per_1000_chars'] / len(samples), 4)
    return sorted(merged.values(), key=lambda item: (-item['sample_count'], -item['count'], item['type']))


def _existing_metadata(leader_name, base_profile=None):
    root = Path(__file__).resolve().parent.parent / 'references' / 'style_profiles'
    canonical = next((path for path in (root / f'{leader_name}_profile.json',
                                       root / f'{leader_name}.json') if path.is_file()), None)
    sources = [canonical] if canonical else []
    if base_profile is not None:
        sources.append(base_profile)
    merged = {}
    for source in sources:
        profile = (source if isinstance(source, dict) else
                   json.loads(Path(source).read_text(encoding='utf-8-sig')))
        if not isinstance(profile, dict):
            raise ValueError('已有画像必须是 JSON 对象。')
        if profile.get('leader_name') and profile['leader_name'] != leader_name:
            raise ValueError('已有档案的领导姓名与本次学习不一致，不能继承其身份信息。')
        # 候选画像中的待补字段不能抹掉规范画像中已确认的身份信息。
        for key in ('organization', 'title', 'level', 'speech_type', 'role_tag',
                    'document_type', 'scene_context'):
            value = profile.get(key)
            if isinstance(value, str) and value.strip() not in {'', '待补充', '待判断'}:
                merged[key] = value.strip()
    return merged


def _confidence_summary(samples, input_count):
    """保守的资料充分度启发值，不是风格准确率或概率。"""
    count = len(samples)
    text_adequacy = sum(min(sample['char_count'] / 1500, 1.0) for sample in samples) / count
    paragraph_coverage = sum(len(sample['paragraphs']) >= 3 for sample in samples) / count
    word_support = Counter()
    for sample in samples:
        word_support.update(sample['features']['vocabulary_fingerprint']['_word_counts'].keys())
    recurring = min(sum(value >= 2 for value in word_support.values()) / 20, 1.0) if count > 1 else 0.0
    factors = {
        'unique_sample_coverage': min(count / 5, 1.0),
        'text_adequacy': round(text_adequacy, 4),
        'paragraph_coverage': round(paragraph_coverage, 4),
        'cross_sample_vocabulary_support': round(recurring, 4),
        'accepted_input_ratio': round(count / max(input_count, 1), 4),
    }
    score = (0.15 + 0.15 * factors['unique_sample_coverage'] + 0.2 * text_adequacy
             + 0.2 * paragraph_coverage + 0.1 * recurring + 0.1 * factors['accepted_input_ratio'])
    cap = 0.85
    if count == 1:
        cap = 0.55
    if any(sample['possible_compilation'] for sample in samples):
        cap = min(cap, 0.6)
    return round(min(score, cap), 4), factors


def _enforce_material_style_guard(profile):
    """Keep measured facts about an old draft, but do not teach its bad habits.

    A historical signing speech can still contain a call to action.  Its
    sentence-length and document statistics are useful observations; its
    “让我们…共同打造…” phrasing and “号召结尾” are not valid generation
    targets for the new material/talking-points template.  Drop those from the
    generation-facing targets and leave an explicit audit trail.
    """
    removed = []
    signatures = []
    for item in profile.get("signature_expressions") or []:
        examples = " ".join(str(x) for x in (item.get("examples") or []))
        descriptor = f"{item.get('type', '')} {item.get('pattern', '')} {examples}"
        if item.get("type") == "号召语" or is_unsuitable_material_expression(descriptor):
            removed.append({"field": "signature_expressions", "value": item})
        else:
            signatures.append(item)
    profile["signature_expressions"] = signatures

    vocab = profile.setdefault("vocabulary_fingerprint", {})
    good_phrases = []
    for phrase in vocab.get("signature_phrases") or []:
        if is_unsuitable_material_expression(phrase):
            removed.append({"field": "vocabulary_fingerprint.signature_phrases", "value": phrase})
        else:
            good_phrases.append(phrase)
    vocab["signature_phrases"] = good_phrases
    if isinstance(vocab.get("signature_phrase_support"), list):
        kept_support = []
        for entry in vocab["signature_phrase_support"]:
            if is_unsuitable_material_expression(entry.get("phrase", "")):
                continue
            kept_support.append(entry)
        vocab["signature_phrase_support"] = kept_support

    deep = profile.setdefault("deep_style_analysis", {})
    old_ending = list(deep.get("ending_pattern") or [])
    deep["ending_pattern"] = ["原则表态＋简短祝语（材料型）"]
    deep["opening_pattern"] = ["称呼＋仪式名＋一句致谢（材料型）"]
    rhetoric = profile.setdefault("rhetoric_style", {})
    old_templates = list(rhetoric.get("golden_sentence_templates") or [])
    rhetoric["golden_sentence_templates"] = []
    if old_templates:
        removed.append({"field": "rhetoric_style.golden_sentence_templates", "value": old_templates})

    tone = profile.setdefault("tone_profile", {})
    old_tone = tone.get("dominant_tone")
    if old_tone and old_tone != "材料务实型":
        removed.append({"field": "tone_profile.dominant_tone（仅生成目标）", "value": old_tone})
    tone["dominant_tone"] = "材料务实型"
    overrides = dict(profile.get("style_overrides") or {})
    overrides.update({
        "closing_pattern": "原则表态＋简短祝语（材料型）",
        "opening_pattern": "称呼＋仪式名＋一句致谢（材料型）",
        "call_to_action": "",
        "auto_call_to_action": False,
        "forbid_auto_golden_sentence": True,
        "rhetoric_policy": "material",
    })
    profile["style_overrides"] = overrides
    profile.setdefault("learning_metadata", {})["material_style_guard"] = {
        "policy": "保留对源稿的统计测量；不把口号、号召式结尾和夸张金句列为生成目标。",
        "removed_from_generation_targets": removed,
    }
    return profile


def learn_style(input_dir, leader_name, title='', level='', speech_type='',
                role_tag='', document_type='', scene_context='', organization='',
                base_profile=None, min_sample_chars=100):
    """逐文件提取后等权汇总；旧参数位置兼容，新增参数均为可选。

    每个有效文件暂按一篇讲话计数。汇编检测仅告警，不拆分源文件；
    base_profile 或规范目录下同名画像只继承身份/场景信息，不复用旧特征。
    """
    input_path = Path(input_dir)
    if not input_path.exists():
        raise ValueError(f'Input path does not exist: {input_dir}')
    if min_sample_chars < 1:
        raise ValueError('min_sample_chars must be positive')
    docs = ([input_path] if input_path.is_file() else
            sorted(path for path in input_path.rglob('*')
                   if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES | {'.doc'}
                   and not path.name.startswith('~$')))
    if not docs:
        raise ValueError(f'No supported documents found in {input_dir}')

    speech_type = normalize_speech_type(speech_type)
    existing = _existing_metadata(leader_name, base_profile)
    metadata = {}
    metadata_sources = {}
    explicit = dict(title=title, level=level, speech_type=speech_type, role_tag=role_tag,
                    document_type=document_type, scene_context=scene_context, organization=organization)
    for key, value in explicit.items():
        previous = existing.get(key, '')
        previous = previous if previous not in {'待补充', '待判断', None} else ''
        default = '待判断' if key in {'level', 'speech_type', 'role_tag', 'document_type'} else '待补充'
        metadata[key] = value or previous or default
        metadata_sources[key] = 'argument' if value else ('existing_profile' if previous else 'default')

    input_root = input_path if input_path.is_dir() else input_path.parent
    print(f'Found {len(docs)} input files; analyzing each file independently')
    samples = []
    reading_summary = []
    hashes = {}
    for doc in docs:
        try:
            source_name = doc.relative_to(input_root).as_posix()
        except ValueError:
            source_name = doc.name
        summary = {'file_path': source_name, 'status': 'skipped', 'warnings': []}
        reading_summary.append(summary)
        if doc.stem.casefold() in {'index', 'readme', 'changelog'}:
            summary['reason'] = '资料索引或说明文件，不作为讲话样本。'
            continue
        try:
            data = read_document_data(doc)
        except Exception as exc:
            # 单个损坏文件/格式错误不会计入有效样本，原因写入摘要。
            summary['reason'] = f'{type(exc).__name__}: {exc}'
            continue
        text, paragraphs = data['text'], data['paragraphs']
        char_count = len(re.sub(r'\s', '', text))
        sentences = split_sentences(text)
        summary.update({key: data[key] for key in (
            'source_paragraph_count', 'removed_paragraph_count', 'table_count', 'paragraph_source', 'warnings')})
        summary.update(char_count=char_count, paragraph_count=len(paragraphs), sentence_count=len(sentences))
        if char_count < min_sample_chars or not re.search(r'[\u4e00-\u9fffA-Za-z]', text):
            summary['reason'] = f'正文不足 {min_sample_chars} 个非空白字符，或没有可分析文字。'
            continue
        fingerprint = hashlib.sha256(re.sub(r'\s+', '', text).encode('utf-8')).hexdigest()
        if fingerprint in hashes:
            summary.update(status='duplicate', duplicate_of=hashes[fingerprint])
            continue
        hashes[fingerprint] = summary['file_path']
        greetings = sum(bool(re.match(r'^(同志们|各位领导|大家好)[：:，,！!、]', p)) for p in paragraphs)
        possible_compilation = any(word in doc.stem for word in ('汇总', '汇编', '合集')) or greetings > 1
        if possible_compilation:
            summary['warnings'].append('可能是多篇汇编；当前按一个文件计样本，需人工拆分后重新学习。')
        if len(paragraphs) < 3:
            summary['warnings'].append('段落过少，结构统计可能失真；请检查换行或文档解析。')
        summary.update(status='accepted', possible_compilation=possible_compilation)
        # 共用的 deterministic 指标先算一次；同时回填到旧的三个特征区，
        # 让只认识 sentence_features/rhetoric_style 的调用方也能读到材料型字段。
        rich = analyze_rhetoric_metrics(text)
        sentence_features = analyze_sentences(sentences)
        sentence_features.update({
            'avg_sentence_length': rich['avg_sentence_length'],
            'parallelism_ratio': rich['parallelism_ratio'],
            'rhetorical_question_ratio': rich['rhetorical_question_ratio'],
            'exclamation_ratio': rich['exclamation_ratio'],
            'total_sentences': rich['total_sentences'],
            'quote_count': rich['quote_count'],
            'semicolon_count': rich['semicolon_count'],
            'dunhao_count': rich['dunhao_count'],
            'semicolon_to_dunhao_ratio': rich['semicolon_to_dunhao_ratio'],
            'proper_noun_density': rich['proper_noun_density'],
            'number_density': rich['number_density'],
            'enumeration_group_count': rich['enumeration_group_count'],
            'enumeration_max_items': rich['enumeration_max_items'],
            'verifiable_fact_sentence_ratio': rich['verifiable_fact_sentence_ratio'],
        })
        paragraph_features = analyze_paragraphs(paragraphs)
        paragraph_features.update({
            'paragraph_count': rich['paragraph_count'],
            'avg_paragraph_length': rich['paragraph_length_avg'],
            'median_paragraph_length': rich['paragraph_length_median'],
            'paragraph_length_median': rich['paragraph_length_median'],
        })
        rhetoric_style = analyze_rhetoric(paragraphs, sentences)
        rhetoric_style.update({
            'metaphor_ratio': rich['metaphor_ratio'],
            'parallelism_ratio': rich['parallelism_ratio'],
            'slogan_density': rich['slogan_density'],
            'four_char_density': rich['four_char_density'],
            'quote_count': rich['quote_count'],
            'semicolon_count': rich['semicolon_count'],
            'dunhao_count': rich['dunhao_count'],
            'semicolon_to_dunhao_ratio': rich['semicolon_to_dunhao_ratio'],
            'proper_noun_density': rich['proper_noun_density'],
            'number_density': rich['number_density'],
            'enumeration_group_count': rich['enumeration_group_count'],
            'enumeration_max_items': rich['enumeration_max_items'],
            'wishes_count': rich['wishes_count'],
            'three_wishes_detected': rich['three_wishes_detected'],
            'common_phrases_count': rich['common_phrases_count'],
            'four_commons_detected': rich['four_commons_detected'],
            'verifiable_fact_sentence_ratio': rich['verifiable_fact_sentence_ratio'],
        })
        features = {
            'vocabulary_fingerprint': analyze_vocabulary(text, paragraphs),
            'sentence_features': sentence_features,
            'paragraph_features': paragraph_features,
            'rhetoric_style': rhetoric_style,
            'data_style': analyze_data_style(paragraphs, sentences),
            'political_density': analyze_political_density(text),
            'tone_profile': analyze_tone(paragraphs),
            'signature_expressions': deep_analyze_signature_phrases(text, paragraphs),
            'role_specific_features': analyze_role_specific_features(text, metadata['role_tag'], metadata['document_type']),
            'deep_style_analysis': analyze_deep_style(text, paragraphs, sentences),
            # 与 quality_checker/speech_humanizer 共用同一套口径，避免学习值、
            # 目标值与校验值各算各的。
            'rhetoric_metrics': rich,
        }
        summary['feature_summary'] = {
            'high_freq_words': features['vocabulary_fingerprint']['high_freq_words'][:10],
            'avg_sentence_length': features['sentence_features'].get('avg_sentence_length', 0),
            'avg_paragraph_length': features['paragraph_features'].get('avg_paragraph_length', 0),
            'dominant_tone': features['tone_profile']['dominant_tone'],
            'opening_pattern': features['deep_style_analysis']['opening_pattern'],
            'ending_pattern': features['deep_style_analysis']['ending_pattern'],
            'structure_pattern': features['deep_style_analysis']['structure_pattern'],
        }
        samples.append(dict(features=features, paragraphs=paragraphs, char_count=char_count,
                            possible_compilation=possible_compilation))
    if not samples:
        reasons = '; '.join(f"{item['file_path']}: {item.get('reason', item['status'])}" for item in reading_summary)
        raise ValueError(f'No valid unique samples: {reasons}')

    profile = {'leader_name': leader_name, **metadata}
    material_context = classify_material_context(
        speech_type=profile.get('speech_type', ''),
        document_type=profile.get('document_type', ''),
        scene_context=profile.get('scene_context', ''),
        file_names=[item['file_path'] for item in reading_summary if item.get('status') == 'accepted'],
        texts=['\n'.join(sample.get('paragraphs', [])) for sample in samples],
    )
    if material_context['material']:
        profile['style_mode'] = 'material'
        inferred_type = material_context.get('speech_type') or '签约致辞'
        if profile.get('speech_type') in {'', '待判断'}:
            profile['speech_type'] = inferred_type
            metadata_sources['speech_type'] = 'auto_inference'
    else:
        profile.setdefault('style_mode', 'speech')
    for key in ('sentence_features', 'paragraph_features', 'rhetoric_style', 'data_style',
                'political_density', 'role_specific_features', 'deep_style_analysis'):
        profile[key] = _aggregate_features([sample['features'][key] for sample in samples])
    profile['rhetoric_metrics'] = _aggregate_rhetoric_metrics(samples)
    profile['vocabulary_fingerprint'] = _aggregate_vocabulary(samples)
    profile['signature_expressions'] = _aggregate_signatures(samples)
    tone_rates = Counter()
    raw_tone_counts = Counter()
    for sample in samples:
        counts = sample['features']['tone_profile']['tone_scores']
        raw_tone_counts.update(counts)
        tone_rates.update({tone: count * 1000 / sample['char_count'] for tone, count in counts.items()})
    rates = {tone: round(value / len(samples), 4) for tone, value in tone_rates.items()}
    profile['tone_profile'] = {
        'dominant_tone': max(rates, key=rates.get) if any(rates.values()) else '未识别',
        'tone_scores': rates,
        'tone_score_unit': '每千非空白字符的命中次数，按有效文件等权平均',
        'raw_marker_counts': dict(raw_tone_counts),
        'mood_variation': '待分析',
    }
    confidence, factors = _confidence_summary(samples, len(docs))
    profile['learning_metadata'] = {
        'sample_count': len(samples),
        'learning_date': datetime.now(timezone(timedelta(hours=8))).date().isoformat(),
        'confidence_score': confidence,
        'confidence_kind': '资料充分度启发值；不是风格还原准确率或统计置信概率',
        'confidence_factors': factors,
        'sample_unit': '去重后的有效输入文件；单文件是否恰为一篇讲话仍需人工确认',
        'aggregation_policy': '逐文件分析；比例、均值和词频按文件等权，原始计数相加，最大值取全样本最大。',
        'metadata_sources': metadata_sources,
        'style_mode_inference': {
            'mode': profile.get('style_mode', 'speech'),
            'method': ' / '.join(material_context.get('signals', [])) or 'no_material_signal',
            'note': '由类型、文档属性、文件名或开头内容的保守规则判定；需人工复核。',
        },
        'quality_summary': {
            'input_file_count': len(docs),
            'accepted_file_count': len(samples),
            'duplicate_file_count': sum(item['status'] == 'duplicate' for item in reading_summary),
            'skipped_file_count': sum(item['status'] == 'skipped' for item in reading_summary),
            'possible_compilation_count': sum(sample['possible_compilation'] for sample in samples),
            'total_characters': sum(sample['char_count'] for sample in samples),
            'total_paragraphs': sum(len(sample['paragraphs']) for sample in samples),
            'min_sample_chars': min_sample_chars,
        },
        'reading_summary': reading_summary,
    }
    if profile.get("style_mode") == "material":
        _enforce_material_style_guard(profile)
    return profile


def save_profile(profile, output_path):
    """保存风格档案"""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    
    print(f"Style profile saved to: {output_path}")


def load_profile(leader_name, profiles_dir=None):
    """加载已有风格档案"""
    if profiles_dir is None:
        # 基于当前脚本位置计算绝对路径
        profiles_dir = Path(__file__).parent.parent / 'references' / 'style_profiles'
    else:
        profiles_dir = Path(profiles_dir)
    
    # 档案文件命名: {leader_name}.json
    profile_path = Path(profiles_dir) / f"{leader_name}.json"
    
    if not profile_path.exists():
        # 尝试模糊匹配（如 "领导A" 匹配 "领导A_profile.json"）
        if profiles_dir.exists():
            candidates = list(profiles_dir.glob('*.json'))
            for candidate in candidates:
                if leader_name in candidate.stem:
                    profile_path = candidate
                    break
    
    if not profile_path.exists():
        print(f"Error: Profile not found for leader: {leader_name}")
        print(f"Searched in: {profiles_dir}")
        sys.exit(1)
    
    with open(profile_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def main():
    parser = argparse.ArgumentParser(description='领导讲话风格学习器：逐文件提取、去重与质量摘要')
    parser.add_argument('--input', help='历史讲话稿文件或目录路径（目录递归读取；一篇讲话一个文件）')
    parser.add_argument('--leader-name', help='领导姓名')
    parser.add_argument('--output', help='输出文件路径')
    parser.add_argument('--load-profile', help='加载已有风格档案')
    parser.add_argument('--title', default='', help='职务（如"销售公司党委书记"）')
    parser.add_argument('--organization', default='', help='所属单位；省略时继承同名已有画像')
    parser.add_argument('--base-profile', help='仅继承身份和场景字段的已有画像 JSON 路径')
    parser.add_argument('--min-sample-chars', type=int, default=100,
                        help='有效样本的最少非空白字符数，默认 100')
    parser.add_argument('--level', default='', help='层级（company_leader/group_leader/department_head）')
    parser.add_argument('--speech-type', default='',
                        help='讲话类型（host_speech/leader_speech/expert_speech/support_speech/work_report/签约致辞/谈参；也接受 signing_speech、negotiation_talk 别名）')
    parser.add_argument('--role-tag', default='', help='角色标签（如"会议主持人"）')
    parser.add_argument('--document-type', default='', help='文体类型（如"主持词""领导讲话"）')
    parser.add_argument('--scene-context', default='', help='场景上下文描述')
    
    args = parser.parse_args()
    
    if args.load_profile:
        profile = load_profile(args.load_profile)
        output = args.output or f"{args.load_profile}_profile.json"
        save_profile(profile, output)
    elif args.input and args.leader_name:
        output = args.output or f"{args.leader_name}_profile.json"
        # 显式基档案优先；同路径重学时保留人工元数据；否则使用规范目录同名画像。
        base_profile = args.base_profile or (output if Path(output).is_file() else None)
        try:
            profile = learn_style(
                args.input, args.leader_name,
                title=args.title, level=args.level, speech_type=args.speech_type,
                role_tag=args.role_tag, document_type=args.document_type,
                scene_context=args.scene_context, organization=args.organization,
                base_profile=base_profile, min_sample_chars=args.min_sample_chars,
            )
        except (ValueError, OSError, json.JSONDecodeError) as exc:
            parser.error(str(exc))
        save_profile(profile, output)
        
        print("\n" + "="*60)
        print("风格学习完成！摘要如下：")
        print("="*60)
        print(f"领导姓名: {profile['leader_name']}")
        print(f"所属单位: {profile['organization']}")
        print(f"职务: {profile['title']}")
        print(f"文体: {profile['document_type']}")
        print(f"角色标签: {profile['role_tag']}")
        print(f"样本数量: {profile['learning_metadata']['sample_count']}")
        print(f"资料充分度启发值: {profile['learning_metadata']['confidence_score']}（不是准确率）")
        quality = profile['learning_metadata']['quality_summary']
        print(f"读取摘要: 输入 {quality['input_file_count']}，有效 {quality['accepted_file_count']}，"
              f"重复 {quality['duplicate_file_count']}，跳过 {quality['skipped_file_count']}")
        print(f"正文段落: {quality['total_paragraphs']}；疑似汇编文件: {quality['possible_compilation_count']}")
        for item in profile['learning_metadata']['reading_summary']:
            for warning in item.get('warnings', []):
                print(f"  [质量提示] {Path(item['file_path']).name}: {warning}")
            if item['status'] != 'accepted':
                print(f"  [{item['status']}] {Path(item['file_path']).name}: "
                      f"{item.get('reason') or item.get('duplicate_of', '')}")
        print(f"\n词汇特征:")
        print(f"  高频词: {', '.join(profile['vocabulary_fingerprint']['high_freq_words'][:5])}")
        print(f"  术语密度: {profile['vocabulary_fingerprint']['term_density']}")
        print(f"\n句式特征:")
        print(f"  平均句长: {profile['sentence_features']['avg_sentence_length']}字")
        print(f"  排比比例: {profile['sentence_features']['parallelism_ratio']}")
        print(f"\n语气特征:")
        print(f"  主导语气: {profile['tone_profile']['dominant_tone']}")
        print(f"\n深度分析:")
        print(f"  开篇模式: {profile['deep_style_analysis']['opening_pattern']}")
        print(f"  结尾模式: {profile['deep_style_analysis']['ending_pattern']}")
        print(f"  结构模式: {profile['deep_style_analysis']['structure_pattern']}")
        print(f"  标志性表达: {len(profile['signature_expressions'])}个")
    else:
        parser.print_help()
        sys.exit(1)


if __name__ == '__main__':
    main()
