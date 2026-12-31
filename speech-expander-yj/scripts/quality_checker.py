#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
质量校验器 (Quality Checker)

对生成的讲话稿进行多维度质量检查，输出校验报告。

用法:
    python3 quality_checker.py \
        --input <output.docx> \
        --style-profile <profile.json> \
        --checklist <checklist.json> \
        --report <qc_report.json>
"""

import os
import sys
import json
import argparse
import re
import copy
from pathlib import Path

try:
    from .rhetoric_metrics import (
        MATERIAL_STYLE, analyze_rhetoric_metrics, material_metric_violations,
        summarize_rhetoric_metrics,
    )
except ImportError:
    from rhetoric_metrics import (  # type: ignore
        MATERIAL_STYLE, analyze_rhetoric_metrics, material_metric_violations,
        summarize_rhetoric_metrics,
    )

try:
    from docx import Document
except ImportError:
            print("Error: python-docx not installed. Run: pip install python-docx", file=sys.stderr)
            sys.exit(1)


# 默认校验规则
DEFAULT_CHECKLIST = {
    "structure": {
        "has_opening": {
            "description": "开场白是否包含会议定性/政治站位导入",
            "patterns": [
                r"为深入贯彻",
                r"根据会议安排",
                r"很荣幸参加",
                r"同志们"
            ],
            "required": True,
            "section": "开场白"
        },
        "has_review": {
            "description": "工作回顾部分是否有具体成绩/数据",
            "patterns": [
                r"(?:累计|完成|实现|取得).*?\d+",
                r"同比增长.*?\d+[%％]?",
                r"覆盖.*?\d+"
            ],
            "required": True,
            "section": "工作回顾"
        },
        "has_problems": {
            "description": "问题分析是否体现'清醒认识'",
            "patterns": [
                r"清醒认识",
                r"对照.*?要求",
                r"还存在.*?差距",
                r"短板弱项"
            ],
            "required": True,
            "section": "问题分析"
        },
        "has_deployment": {
            "description": "工作部署是否有'一要二要三要'结构",
            "patterns": [
                r"一要.*?二要.*?三要",
                r"一是.*?二是.*?三是",
                r"一是要.*?二是要.*?三是要",
                r"（一）.*?（二）.*?（三）",
                r"第一.*?第二.*?第三",
                r"首先.*?其次.*?再次"
            ],
            "required": True,
            "section": "工作部署"
        },
        "has_ending": {
            "description": "结束语是否有号召动员/表态决心",
            "patterns": [
                r"让我们",
                r"为.*?贡献力量",
                r"站在新起点",
                r"谢谢大家"
            ],
            "required": True,
            "section": "结束语"
        }
    },
    "style": {
        "term_density": {
            "description": "术语密度是否适中（0.01-0.15）",
            "min": 0.01,
            "max": 0.15,
            "weight": 1.0
        },
        "political_accuracy": {
            "description": "政治表述是否规范",
            "required_terms": [
                "习近平",
                "党中央",
                "党组"
            ],
            "forbidden_patterns": [
                r"习.*?主席",  # 不规范称呼
                r"总书记.*?指示"  # 需谨慎
            ],
            "weight": 2.0
        },
        "data_consistency": {
            "description": "数据引用格式是否一致",
            "patterns": [
                r"累计.*?\d+",
                r"同比增长.*?\d+[%％]?",
                r"覆盖.*?\d+"
            ],
            "weight": 1.0
        }
    },
    "format": {
        "heading_levels": {
            "description": "标题层级是否正确（一→（一）→1.→一是）",
            "expected_pattern": "^[一二三四五六七八九十]+[、\\.]|^（[一二三四五六七八九十]+）|^\\d+[\\.、]|^一是",
            "weight": 1.0
        },
        "paragraph_indent": {
            "description": "正文首行缩进是否为2字符（约0.74cm/21pt）",
            "expected_indent_pt": 21,
            "tolerance_pt": 5,
            "weight": 0.5
        }
    },
    "risk": {
        "sensitive_content": {
            "description": "是否包含敏感表述需人工复核",
            "flag_patterns": [
                r"涉密",
                r"机密",
                r"内部资料",
                r"请勿外传"
            ],
            "weight": 3.0
        },
        "data_verification": {
            "description": "关键数据是否标注来源或需核实",
            "flag_patterns": [
                r"约\d+",
                r"预计.*?\d+",
                r"有望.*?\d+"
            ],
            "weight": 1.5
        },
        "logic_gaps": {
            "description": "是否有逻辑断层（问题无对应措施/措施无对应问题）",
            "check_pairs": [
                ["问题", "措施"],
                ["目标", "任务"]
            ],
            "weight": 2.0
        }
    },
    "data_accuracy": {
        "data_source": {
            "description": "数据是否有来源标注",
            "patterns": [
                "(?:来源|据|根据).*?(?:统计|测算|核算|监测)",
                "(?:截至|截止|到).*?(?:年底|月末|日)"
            ],
            "weight": 1.5
        },
        "growth_calc": {
            "description": "同比/环比计算格式是否规范",
            "patterns": [
                "同比增长[\\d\\.]+[%％]",
                "环比[升降].*?[\\d\\.]+[%％]",
                "较上年[增减].*?[\\d\\.]+[%％]"
            ],
            "weight": 2.0
        },
        "data_missing": {
            "description": "关键数据是否有缺失提示",
            "flag_patterns": [
                "XX[万千亿]",
                "约\\d+[万千亿]",
                "预计.*?[\\d\\.]+.*?(?:未明确|待确认|待核实)"
            ],
            "weight": 1.5
        }
    }
}


def read_docx(filepath):
    """读取Word文档内容"""
    doc = Document(filepath)
    paragraphs = []
    
    for para in doc.paragraphs:
        if para.text.strip():
            # 提取缩进信息
            indent_info = {}
            pf = para.paragraph_format
            if pf.first_line_indent is not None:
                indent_info['first_line'] = round(pf.first_line_indent.pt, 1)
            if pf.left_indent is not None:
                indent_info['left'] = round(pf.left_indent.pt, 1)
            
            paragraphs.append({
                'text': para.text.strip(),
                'style': para.style.name if para.style else 'Normal',
                'alignment': str(para.alignment) if para.alignment else 'LEFT',
                'is_heading': para.style.name.startswith('Heading') if para.style else False,
                'indent': indent_info
            })
    
    return paragraphs


def _is_material_profile(style_profile=None, style_mode=None):
    """统一判断材料型，避免 QC / humanizer / resolver 各自解释。"""
    if style_mode in ("material", MATERIAL_STYLE):
        return True
    if style_mode == "speech":
        return False
    p = style_profile or {}
    if p.get("style_mode") in ("material", MATERIAL_STYLE):
        return True
    return any(k in str(p.get("speech_type") or "") for k in ("签约致辞", "谈参", "签约谈参", "材料型"))


def material_structure_rules(rules):
    """签约致辞按文体拆规则：不考工作回顾/问题剖析/号召式结尾。"""
    material = copy.deepcopy(rules)
    for inapplicable in ("has_review", "has_problems"):
        material.pop(inapplicable, None)
    if "has_opening" in material:
        material["has_opening"]["description"] = "开场是否为称呼+仪式名+一句致谢（≤80字由修辞硬指标/文体校验约束）"
        material["has_opening"]["patterns"] = [
            r"尊敬的.{0,50}(?:领导|来宾|嘉宾|各位|同志)",
            r"各位(?:领导|来宾|嘉宾|同志)", r"大家(?:上午|下午|晚上)好",
        ]
    if "has_deployment" in material:
        material["has_deployment"]["description"] = "下一步是否用“一是…二是…”列出 2–6 项动宾清单"
        material["has_deployment"]["patterns"] = [
            r"一是.{0,160}?二是",
            r"一是要.{0,160}?二是要",
        ]
    # “原则表态 + 简短祝语”是两个都要有的部分；不用“谢谢大家”或一句祝愿
    # 掩盖没有原则/承诺句，也不再把“让我们…贡献力量”当成结束语。
    material["has_principle_statement"] = {
        "description": "结尾是否有一句原则/承诺（按协议、约定、程序、清单推进）",
        "patterns": [
            r"(?:按照|按|依据|根据|遵循|坚持|本着|依照).{0,50}(?:协议|约定|原则|程序|要求|章程|规定|清单)",
            r"(?:以|按).{0,20}(?:协议|约定|程序).{0,25}(?:推进|办理|执行|协商|落实)",
        ],
        "required": True,
        "section": "原则表态",
    }
    if "has_ending" in material:
        material["has_ending"]["description"] = "结尾是否有一句简短祝语（原则表态另查），不写号召排比"
        material["has_ending"]["patterns"] = [
            r"谢谢大家", r"祝愿.{0,30}", r"预祝.{0,30}",
            r"祝(?:大会|会议|活动|论坛|双方|学校|学院|企业|大家|各位|合作).{0,30}",
        ]
        material["has_ending"]["forbid_patterns"] = [r"让我们.{0,30}(?:共同|一起)", r"为.{0,30}贡献力量"]
    return material


def check_structure(paragraphs, rules, style_mode=None):
    """检查结构完整性"""
    results = {}
    full_text = '\n'.join([p['text'] for p in paragraphs])
    if style_mode == "material":
        rules = material_structure_rules(rules)
    
    for rule_name, rule in rules.items():
        patterns = rule.get('patterns', [])
        required = rule.get('required', False)
        section = rule.get('section', '')
        
        found = False
        matched_patterns = []
        
        # 使用替换换行符后的文本进行跨段落匹配
        # 因为"一是...二是...三是"可能分布在不同段落中
        full_text_normalized = full_text.replace('\n', ' ')
        
        for pattern in patterns:
            # 先尝试原始文本匹配，再尝试归一化文本匹配
            if re.search(pattern, full_text) or re.search(pattern, full_text_normalized):
                found = True
                matched_patterns.append(pattern)
        
        forbidden_hits = []
        if rule.get('forbid_patterns'):
            forbidden_hits = [pat for pat in rule['forbid_patterns'] if re.search(pat, full_text.replace('\n', ' '))]
        results[rule_name] = {
            'description': rule['description'],
            'section': section,
            'required': required,
            'passed': (found if required else True) and not forbidden_hits,
            'matched_patterns': matched_patterns,
            'forbidden_matched': forbidden_hits,
            'severity': 'error' if (required and not found) or forbidden_hits else 'warning' if not found else 'pass'
        }
        if style_mode == "material":
            results[rule_name]['style_mode'] = 'material'
    
    return results


def check_rhetoric_metrics(full_text, style_profile=None, material_mode=False):
    """把档案均值/比例和材料型硬指标真正变成可拦截的检查结果。

    非材料档案：avg_sentence_length / parallelism_ratio / metaphor_ratio /
    rhetorical_question_ratio / exclamation_ratio 与档案目标比较。允许 35%
    句长偏差、比例绝对上浮 0.03（或目标两倍）的更宽阈值；档案可显式设置
    ``strict_metrics:true`` 使其成为 error，并可用 ``quality_thresholds`` 覆写。
    材料型：使用 fixed hard metrics，任何违背都是 error（文体偏离）。
    """
    m = analyze_rhetoric_metrics(full_text)
    if material_mode:
        issues = material_metric_violations(m)
        has_error = any(i.get('severity', 'error') == 'error' for i in issues)
        return {
            'description': '材料型致辞文体偏离/硬指标校验',
            'passed': not issues, 'issues': issues,
            'severity': 'error' if has_error else ('warning' if issues else 'pass'),
            'style_mode': 'material', 'actual_value': {
                k: m[k] for k in (
                    'paragraph_count', 'paragraph_length_median', 'opening_length',
                    'closing_sentence_count', 'metaphor_count', 'rhetorical_question_count',
                    'slogan_count', 'slogan_density', 'quote_count', 'semicolon_count', 'dunhao_count',
                    'wishes_count', 'common_phrases_count', 'enumeration_group_count',
                    'enumeration_max_items', 'enumeration_marker_count',
                    'proper_noun_count', 'proper_noun_density', 'number_count',
                    'number_density', 'semicolon_to_dunhao_ratio', 'parallelism_ratio',
                    'parallelism_group_count', 'three_wishes_detected', 'four_commons_detected',
                    'banned_phrase_hit_count', 'four_char_phrase_count', 'four_char_density',
                    'verifiable_fact_sentence_count', 'verifiable_fact_sentence_ratio',
                )
            },
            'metrics': m, 'metrics_summary': summarize_rhetoric_metrics(m),
        }

    p = style_profile or {}
    sf = p.get('sentence_features') or {}
    rs = p.get('rhetoric_style') or {}
    pm = p.get('rhetoric_metrics') or {}
    targets = {
        'avg_sentence_length': pm.get('avg_sentence_length', sf.get('avg_sentence_length')),
        'parallelism_ratio': pm.get('parallelism_ratio', sf.get('parallelism_ratio', rs.get('parallelism_ratio'))),
        'metaphor_ratio': pm.get('metaphor_ratio', rs.get('metaphor_ratio')),
        'rhetorical_question_ratio': pm.get('rhetorical_question_ratio', sf.get('rhetorical_question_ratio')),
        'exclamation_ratio': pm.get('exclamation_ratio', sf.get('exclamation_ratio')),
    }
    thresholds = p.get('quality_thresholds') or {}
    strict = bool(p.get('strict_metrics'))
    issues = []
    for key, target in targets.items():
        if not isinstance(target, (int, float)):
            continue
        actual = m.get(key, 0)
        if isinstance(thresholds.get(key), dict):
            lo, hi = thresholds[key].get('min'), thresholds[key].get('max')
        elif key == 'avg_sentence_length':
            lo, hi = round(target * 0.65, 2), round(target * 1.35, 2)
        else:
            lo, hi = 0.0, round(target * 2 + 0.03, 4)
        if (lo is not None and actual < lo) or (hi is not None and actual > hi):
            issues.append({
                'code': 'STYLE_DEVIATION_' + key.upper(),
                'message': f"与档案目标偏离：{key} 实际 {actual}，目标 {target}，参考区间 [{lo}, {hi}]；按文体判断，勿机械凑数。",
                'actual': actual, 'target': target, 'accepted_range': [lo, hi],
                'severity': 'error' if strict else 'warning',
            })
    return {
        'description': '档案句式/修辞指标偏离（文体偏离）',
        'passed': not issues, 'issues': issues,
        'severity': ('error' if strict else 'warning') if issues else 'pass',
        'actual_value': {k: m[k] for k in targets if isinstance(targets[k], (int, float))},
        'targets': targets, 'metrics': m, 'metrics_summary': summarize_rhetoric_metrics(m),
    }


def check_style(paragraphs, rules, style_profile=None, style_mode=None):
    """检查风格一致性；材料型自动关闭不适用规则并启用文体偏离校验。"""
    results = {}
    full_text = '\n'.join([p['text'] for p in paragraphs])
    material = _is_material_profile(style_profile, style_mode)
    
    # 术语密度检查
    if 'term_density' in rules and not material:
        rule = rules['term_density']
        # 简单计算：专业术语出现频率
        term_markers = [
            '战略', '工程', '体系', '机制', '平台', '模型',
            '智能', '数字', '数据', '网络', '安全', '风险',
            '赋能', '协同', '闭环', '精益', '提质', '增效',
            '转型', '升级', '创新', '驱动', '融合', '应用',
            '建设', '管理', '改革', '发展', '落实', '推进',
            '部署', '考核', '监督', '保障', '支撑', '优化',
            '场景', '方案', '能力', '中心', '基地', '示范'
        ]
        term_count = sum(full_text.count(t) for t in term_markers)
        total_chars = len(full_text)
        density = term_count / total_chars if total_chars > 0 else 0
        
        passed = rule['min'] <= density <= rule['max']
        
        results['term_density'] = {
            'description': rule['description'],
            'actual_value': round(density, 4),
            'expected_range': [rule['min'], rule['max']],
            'passed': passed,
            'severity': 'warning' if not passed else 'pass'
        }
    
    # 政治准确性检查
    if 'political_accuracy' in rules:
        rule = rules['political_accuracy']
        issues = []
        
        # 检查禁用表述
        for pattern in rule.get('forbidden_patterns', []):
            matches = re.findall(pattern, full_text)
            if matches:
                issues.append({
                    'type': 'forbidden_phrase',
                    'code': 'political_forbidden_phrase',
                    'severity': 'error',
                    'matches': matches,
                    'message': '出现需人工核验的禁用/不规范政治表述',
                    'suggestion': '请使用规范政治表述，避免不当措辞'
                })
        # 材料型签约致辞只把政治表述要求作为“可选/禁用项”，不强迫出现
        # 习近平/党中央/党组等指定称谓；常规讲话稿保留必需词校验。
        required_terms = rule.get('required_terms', [])
        if required_terms and not material:
            missing = [w for w in required_terms if w not in full_text]
            if missing:
                issues.append({
                    'type': 'missing_required_terms',
                    'code': 'political_missing_required_terms',
                    'severity': 'error',
                    'matches': missing,
                    'message': '常规讲话稿缺少要求核验的必要政治表述称谓',
                    'suggestion': '常规讲话稿应包含的必要政治表述；如文体确不需要，请改用材料型档案。'
                })
        
        results['political_accuracy'] = {
            'description': rule['description'] + ('（材料型：指定政治称谓为可选项）' if material else ''),
            'issues': issues,
            'passed': len(issues) == 0,
            'severity': 'error' if issues else 'pass'
        }
    
    # 数据一致性检查
    if 'data_consistency' in rules:
        rule = rules['data_consistency']
        data_patterns = rule.get('patterns', [])
        data_found = []
        
        for pattern in data_patterns:
            matches = re.findall(pattern, full_text)
            if matches:
                data_found.extend(matches[:5])  # 只取前5个
        
        has_data = len(data_found) > 0
        
        results['data_consistency'] = {
            'description': rule['description'],
            'data_samples': data_found[:3],
            'passed': has_data,
            'severity': 'warning' if not has_data else 'pass'
        }
    
    # 风格档案对比（如果提供）
    if style_profile:
        # 对比高频词
        if 'vocabulary_fingerprint' in style_profile:
            profile_words = style_profile['vocabulary_fingerprint'].get('high_freq_words', [])
            # 简单匹配：检查风格档案中的高频词是否出现在文本中
            matched_words = [w for w in profile_words[:10] if w in full_text]
            
            coverage = round(len(matched_words) / len(profile_words[:10]), 2) if profile_words else 0
            
            if not material:
                results['style_match'] = {
                    'description': '与领导风格档案的匹配度',
                    'matched_words': matched_words,
                    'coverage': coverage,
                    'passed': coverage >= 0.3,
                    'severity': 'pass' if coverage >= 0.3 else 'warning'
                }
    # 真实修辞/句式指标校验（材料型为硬门槛；其他为档案偏离预警）。
    results['rhetoric_metrics'] = check_rhetoric_metrics(
        full_text, style_profile=style_profile, material_mode=material)
    
    return results


def check_format(paragraphs, rules):
    """检查格式合规性"""
    results = {}
    
    # 标题层级检查
    if 'heading_levels' in rules:
        rule = rules['heading_levels']
        expected_pattern = rule.get('expected_pattern', '')
        
        heading_issues = []
        for i, para in enumerate(paragraphs):
            if para.get('is_heading'):
                text = para['text']
                # 检查标题格式是否符合预期
                if not re.match(expected_pattern, text):
                    heading_issues.append({
                        'index': i,
                        'text': text[:50],
                        'issue': '标题格式不符合规范'
                    })
        
        results['heading_levels'] = {
            'description': rule['description'],
            'issues': heading_issues[:5],  # 只显示前5个
            'passed': len(heading_issues) == 0,
            'severity': 'warning' if heading_issues else 'pass'
        }
    
    # 段落缩进检查（实际实现）
    if 'paragraph_indent' in rules:
        rule = rules['paragraph_indent']
        expected_indent_pt = rule.get('expected_indent_pt', 21)
        tolerance = rule.get('tolerance_pt', 5)
        
        indent_issues = []
        
        for i, para in enumerate(paragraphs):
            text = para['text']
            style = para.get('style', 'Normal')
            indent = para.get('indent', {})
            
            # 跳过标题、空段落
            if not text.strip() or para.get('is_heading', False):
                continue
            
            # 跳过居中段落（标题通常居中，不需要首行缩进）
            alignment = para.get('alignment', '')
            if 'CENTER' in alignment:
                continue
            
            # 跳过短文本段落（可能是标题或署名，不超过20字且无句号）
            if len(text.strip()) <= 20 and '。' not in text:
                continue
            
            # 跳过列表项（列表项不需要首行缩进）
            if re.match(r'^[一二三四五六七八九十]+[、\.]|^（[一二三四五六七八九十]+）|^\d+[\.、]|^一是|^二是|^三是', text):
                continue
            
            # 检查首行缩进
            first_line = indent.get('first_line', None)
            # 如果没有设置首行缩进信息（None），跳过该项不作为问题
            if first_line is not None and abs(first_line - expected_indent_pt) > tolerance:
                indent_issues.append({
                    'index': i,
                    'text': text[:30],
                    'actual_indent': round(first_line, 1),
                    'expected_indent': expected_indent_pt
                })
        
        results['paragraph_indent'] = {
            'description': rule['description'],
            'issues': indent_issues[:5],
            'passed': len(indent_issues) == 0,
            'severity': 'warning' if indent_issues else 'pass'
        }
    
    return results


def check_risks(paragraphs, rules):
    """检查风险提示"""
    results = {}
    full_text = '\n'.join([p['text'] for p in paragraphs])
    
    # 敏感内容检查
    if 'sensitive_content' in rules:
        rule = rules['sensitive_content']
        flags = []
        
        for pattern in rule.get('flag_patterns', []):
            matches = re.findall(pattern, full_text)
            if matches:
                flags.extend(matches)
        
        results['sensitive_content'] = {
            'description': rule['description'],
            'flags': list(set(flags)),
            'passed': len(flags) == 0,
            'severity': 'error' if flags else 'pass'
        }
    
    # 数据核实提示
    if 'data_verification' in rules:
        rule = rules['data_verification']
        flags = []
        
        for pattern in rule.get('flag_patterns', []):
            matches = re.findall(pattern, full_text)
            if matches:
                flags.extend(matches)
        
        results['data_verification'] = {
            'description': rule['description'],
            'flags': list(set(flags))[:10],
            'passed': len(flags) == 0,
            'severity': 'warning' if flags else 'pass'
        }
    
    # 逻辑断层检查
    if 'logic_gaps' in rules:
        rule = rules['logic_gaps']
        # 简化检查：查找问题-措施对
        issues = []
        
        # 检查是否有问题描述但无对应措施
        problem_sections = []
        solution_sections = []
        
        for i, para in enumerate(paragraphs):
            text = para['text']
            if '问题' in text or '差距' in text or '不足' in text:
                problem_sections.append((i, text[:30]))
            if '措施' in text or '举措' in text or '下一步' in text or '部署' in text:
                solution_sections.append((i, text[:30]))
        
        if problem_sections and not solution_sections:
            issues.append({
                'type': 'missing_solution',
                'message': f'发现{len(problem_sections)}处问题描述，但未找到对应措施/部署'
            })
        
        results['logic_gaps'] = {
            'description': rule['description'],
            'issues': issues,
            'passed': len(issues) == 0,
            'severity': 'warning' if issues else 'pass'
        }
    
    return results


def check_data_accuracy(paragraphs, rules):
    """检查数据准确性"""
    results = {}
    full_text = '\n'.join([p['text'] for p in paragraphs])
    
    # 数据来源标注
    if 'data_source' in rules:
        rule = rules['data_source']
        patterns = rule.get('patterns', [])
        found = any(re.search(p, full_text) for p in patterns)
        
        results['data_source'] = {
            'description': rule['description'],
            'passed': found,
            'severity': 'warning' if not found else 'pass'
        }
    
    # 同比环比格式
    if 'growth_calc' in rules:
        rule = rules['growth_calc']
        patterns = rule.get('patterns', [])
        matches = []
        for p in patterns:
            matches.extend(re.findall(p, full_text))
        
        has_growth = len(matches) > 0
        results['growth_calc'] = {
            'description': rule['description'],
            'data_samples': matches[:3],
            'passed': has_growth,
            'severity': 'warning' if not has_growth else 'pass'
        }
    
    # 数据缺失提示
    if 'data_missing' in rules:
        rule = rules['data_missing']
        flags = []
        for pattern in rule.get('flag_patterns', []):
            matches = re.findall(pattern, full_text)
            if matches:
                flags.extend(matches)
        
        results['data_missing'] = {
            'description': rule['description'],
            'flags': list(set(flags))[:5],
            'passed': len(flags) == 0,
            'severity': 'warning' if flags else 'pass'
        }
    
    return results


def identify_weak_areas(report):
    """
    识别质量报告中的薄弱环节，按严重程度排序
    
    Returns:
        list of dict: [{"area", "issue", "severity", "detail", "fix_priority"}]
    """
    weak_areas = []
    
    # 遍历所有检查维度
    categories = ['structure', 'style', 'format', 'risk', 'data_accuracy']
    
    for category in categories:
        if category not in report:
            continue
        
        for check_name, result in report[category].items():
            severity = result.get('severity', 'pass')
            if severity == 'pass':
                continue
            
            # 确定修复优先级
            if severity == 'error':
                priority = 'P0'
            elif category == 'structure' and result.get('required'):
                priority = 'P1'
            elif category == 'risk':
                priority = 'P1'
            else:
                priority = 'P2'
            
            # 收集具体详情
            detail_parts = []
            if 'section' in result:
                detail_parts.append(f"章节: {result['section']}")
            if 'actual_value' in result:
                detail_parts.append(f"当前值: {result['actual_value']}")
            if 'expected_range' in result:
                detail_parts.append(f"期望范围: {result['expected_range']}")
            if 'issues' in result and result['issues']:
                for issue in result['issues'][:2]:
                    if isinstance(issue, dict):
                        detail_parts.append(f"问题: {issue.get('issue', issue.get('message', str(issue)[:50]))}")
                    else:
                        detail_parts.append(f"问题: {str(issue)[:50]}")
            if 'flags' in result and result['flags']:
                detail_parts.append(f"标记: {', '.join(result['flags'][:3])}")
            if 'matched_words' in result:
                detail_parts.append(f"已匹配: {result.get('matched_words', [])[:5]}")
            if 'coverage' in result:
                detail_parts.append(f"覆盖率: {result['coverage']}")
            
            weak_areas.append({
                'area': f"{category}.{check_name}",
                'issue': result.get('description', check_name),
                'severity': severity,
                'priority': priority,
                'detail': '; '.join(detail_parts) if detail_parts else '无详细信息',
                'category': category,
                'check_name': check_name,
                'full_result': result
            })
    
    # 按优先级排序
    priority_order = {'P0': 0, 'P1': 1, 'P2': 2}
    weak_areas.sort(key=lambda x: priority_order.get(x['priority'], 3))
    
    return weak_areas


def generate_actionable_suggestions(weak_areas, paragraphs, style_profile=None):
    """
    基于薄弱环节生成可执行的优化建议
    
    Returns:
        list of dict: [{"priority", "area", "problem", "suggestion", "example"}]
    """
    suggestions = []
    full_text = '\n'.join([p['text'] for p in paragraphs])
    
    for weak in weak_areas:
        category = weak['category']
        check_name = weak['check_name']
        result = weak['full_result']
        
        suggestion = {
            'priority': weak['priority'],
            'area': weak['area'],
            'problem': weak['issue'],
            'suggestion': '',
            'example': ''
        }
        
        # 结构类问题
        if category == 'structure':
            section = result.get('section', '相关部分')
            material = result.get('style_mode') == 'material' or _is_material_profile(style_profile)
            if check_name == 'has_opening':
                if material:
                    suggestion['suggestion'] = "开场改为称呼+仪式名+一句致谢，控制在80字内；不用表态式浓情开场。"
                    suggestion['example'] = "如：'尊敬的各位领导、各位来宾，老师们、同学们：大家好！今天，我们在这里举行校企合作协议签约仪式，首先向各位来宾表示欢迎和感谢。'"
                else:
                    suggestion['suggestion'] = f"在开头补充会议定性或政治站位导入语"
                    suggestion['example'] = "如：'为深入贯彻落实集团公司关于数字化转型的战略部署，根据会议安排，我作如下汇报。'"
            elif check_name == 'has_review':
                suggestion['suggestion'] = f"在工作回顾部分补充具体成绩和数据"
                suggestion['example'] = "如：'累计完成XX项任务，同比增长XX%，覆盖XX个基层单位。'"
            elif check_name == 'has_problems':
                suggestion['suggestion'] = f"增加'清醒认识'式的问题分析段落"
                suggestion['example'] = "如：'在清醒认识成绩的同时，我们也要看到，对照上级要求还存在明显差距。'"
            elif check_name == 'has_deployment':
                if material:
                    suggestion['suggestion'] = "下一步用“一是…二是…”列2–6项合作清单，每项动宾开头，写清事项、责任与节点。"
                    suggestion['example'] = "如：'一是共建实训基地，二是开发课程资源，三是互聘产业导师，四是开展成果转化。'"
                else:
                    suggestion['suggestion'] = f"使用'一要二要三要'或'一是二是三是'结构部署工作"
                    suggestion['example'] = "如：'一要抓好XX建设，二要推进XX应用，三要完善XX机制。'"
            elif check_name == 'has_ending':
                if material:
                    suggestion['suggestion'] = "结尾保留一句简短祝语；若已有原则表态则只删号召/排比句，不扩写三个祝愿。"
                    suggestion['example'] = "如：'祝本次合作顺利推进，谢谢大家。'"
                else:
                    suggestion['suggestion'] = f"补充号召动员或表态决心式结束语"
                    suggestion['example'] = "如：'让我们在党组的坚强领导下，为XX贡献更大力量。谢谢大家。'"
            elif check_name == 'has_principle_statement':
                suggestion['suggestion'] = "在祝语前补一句可兑现的原则/承诺，写清按协议、约定或程序推进，不喊口号。"
                suggestion['example'] = "如：'学校将按协议约定和任务清单推进，涉及调整的事项由双方按程序协商。'"
        
        # 风格类问题
        elif category == 'style':
            if check_name == 'rhetoric_metrics':
                issues = result.get('issues', [])
                suggestion['area'] = '文体偏离'
                suggestion['problem'] = f"检测到文体偏离（{len(issues)}项）"
                suggestion['suggestion'] = '按下列问题逐项删改；材料型致辞优先保留政策、事实、合作事项，不为通过指标硬凑修辞。'
                suggestion['example'] = '；'.join(i.get('message', '')[:120] for i in issues[:4])
                suggestion['details'] = issues
            elif check_name == 'term_density':
                actual = result.get('actual_value', 0)
                expected = result.get('expected_range', [0.01, 0.15])
                if actual < expected[0]:
                    suggestion['suggestion'] = f"术语密度偏低（{actual}），建议增加专业术语使用频率"
                    suggestion['example'] = "如增加：战略、体系、机制、平台、赋能、闭环、精益等术语"
                else:
                    suggestion['suggestion'] = f"术语密度偏高（{actual}），建议减少专业术语堆砌，增加解释性表述"
                    suggestion['example'] = "将部分术语替换为通俗表述，或增加解释性短句"
            elif check_name == 'style_match':
                coverage = result.get('coverage', 0)
                matched = result.get('matched_words', [])
                suggestion['suggestion'] = f"风格匹配度仅{coverage}，建议融入更多领导标志性表达"
                if style_profile and 'vocabulary_fingerprint' in style_profile:
                    profile_words = style_profile['vocabulary_fingerprint'].get('high_freq_words', [])
                    unmatched = [w for w in profile_words[:15] if w not in matched]
                    if unmatched:
                        suggestion['example'] = f"可尝试融入：{', '.join(unmatched[:8])}"
            elif check_name == 'political_accuracy':
                suggestion['suggestion'] = "修正不规范政治表述"
                suggestion['example'] = "使用'习近平总书记'而非'习主席'，使用'党中央决策部署'而非'总书记指示'"
        
        # 格式类问题
        elif category == 'format':
            if check_name == 'heading_levels':
                suggestion['suggestion'] = "修正标题层级格式，确保符合公文规范"
                suggestion['example'] = "一级：一、二、三... 二级：（一）（二）（三）... 三级：1. 2. 3. ..."
            elif check_name == 'paragraph_indent':
                issues = result.get('issues', [])
                if issues:
                    suggestion['suggestion'] = f"修正{len(issues)}处段落首行缩进为2字符（约21pt）"
                    suggestion['example'] = f"如段落'{issues[0].get('text', '')[:20]}...' 当前缩进{issues[0].get('actual_indent', '?')}pt"
        
        # 风险类问题
        elif category == 'risk':
            if check_name == 'sensitive_content':
                flags = result.get('flags', [])
                suggestion['suggestion'] = f"删除或替换{len(flags)}处敏感表述"
                suggestion['example'] = f"敏感词：{', '.join(flags[:3])}"
            elif check_name == 'data_verification':
                flags = result.get('flags', [])
                suggestion['suggestion'] = f"核实{len(flags)}处不确定数据，补充来源或删除估算"
                suggestion['example'] = f"待核实：{', '.join(flags[:3])}"
            elif check_name == 'logic_gaps':
                issues = result.get('issues', [])
                suggestion['suggestion'] = "补充与问题对应的解决措施，确保问题-措施逻辑闭环"
                suggestion['example'] = "每个'问题'后应跟对应的'措施/下一步'"
        
        # 数据准确性类
        elif category == 'data_accuracy':
            if check_name == 'data_source':
                suggestion['suggestion'] = "为关键数据补充来源标注"
                suggestion['example'] = "如：'据统计部门数据，截至2026年6月底...'"
            elif check_name == 'growth_calc':
                suggestion['suggestion'] = "规范同比/环比数据表述格式"
                suggestion['example'] = "如：'同比增长15.2%'而非'增长了不少'"
            elif check_name == 'data_missing':
                flags = result.get('flags', [])
                suggestion['suggestion'] = f"补充{len(flags)}处缺失数据的具体数值"
                suggestion['example'] = f"待补充：{', '.join(flags[:3])}"
        
        suggestions.append(suggestion)
    
    return suggestions


def calculate_dimension_scores(report):
    """
    计算各维度的子分数，用于效果评估
    
    Returns:
        dict: {"structure": score, "style": score, "format": score, "risk": score, "data_accuracy": score}
    """
    dimension_scores = {}
    categories = ['structure', 'style', 'format', 'risk', 'data_accuracy']
    
    for category in categories:
        if category not in report:
            continue
        
        checks = report[category]
        if not checks:
            continue
        
        total = len(checks)
        passed = sum(1 for r in checks.values() if r.get('severity') == 'pass')
        warnings = sum(1 for r in checks.values() if r.get('severity') == 'warning')
        errors = sum(1 for r in checks.values() if r.get('severity') == 'error')
        
        # 加权评分：pass=1.0, warning=0.5, error=0.0
        weighted_score = (passed * 1.0 + warnings * 0.5) / total * 100
        dimension_scores[category] = round(weighted_score, 1)
    
    return dimension_scores


def evaluate_effectiveness(report, paragraphs, style_profile=None):
    """
    效果评估：综合评估讲话稿的实际效果
    
    Returns:
        dict: 包含效果评分、薄弱环节、优化建议
    """
    # 1. 计算各维度子分数
    dimension_scores = calculate_dimension_scores(report)
    
    # 2. 识别薄弱环节
    weak_areas = identify_weak_areas(report)
    
    # 3. 生成可执行优化建议
    suggestions = generate_actionable_suggestions(weak_areas, paragraphs, style_profile)
    
    # 4. 计算综合效果评分（加权平均）
    weights = {
        'structure': 0.25,
        'style': 0.20,
        'format': 0.10,
        'risk': 0.25,
        'data_accuracy': 0.20
    }
    
    total_weight = 0
    weighted_sum = 0
    for dim, score in dimension_scores.items():
        w = weights.get(dim, 0)
        weighted_sum += score * w
        total_weight += w
    
    effectiveness_score = round(weighted_sum / total_weight, 1) if total_weight > 0 else 0
    
    # 5. 判断是否需要迭代优化
    needs_iteration = effectiveness_score < 85 or any(w['priority'] == 'P0' for w in weak_areas)
    
    # 6. 生成迭代建议
    iteration_advice = ""
    if needs_iteration:
        p0_count = sum(1 for w in weak_areas if w['priority'] == 'P0')
        p1_count = sum(1 for w in weak_areas if w['priority'] == 'P1')
        if p0_count > 0:
            iteration_advice = f"存在{p0_count}个严重问题(P0)，必须修复后再生成"
        elif p1_count > 0:
            iteration_advice = f"存在{p1_count}个重要问题(P1)，建议优化后重新校验"
        else:
            iteration_advice = f"综合评分{effectiveness_score}低于85，建议迭代优化"
    else:
        iteration_advice = "质量评估通过，可交付"
    
    # 7. 统计段落信息
    para_count = len(paragraphs)
    total_chars = sum(len(p['text']) for p in paragraphs)
    avg_para_length = round(total_chars / para_count, 1) if para_count > 0 else 0
    
    return {
        'effectiveness_score': effectiveness_score,
        'dimension_scores': dimension_scores,
        'weak_areas': weak_areas,
        'optimization_suggestions': suggestions,
        'style_deviation': {
            'label': '文体偏离',
            'detected': bool(any(
                s.get('area') == '文体偏离' or s.get('area', '').endswith('rhetoric_metrics')
                for s in suggestions)),
            'issues': list((report.get('style', {}).get('rhetoric_metrics') or {}).get('issues', [])),
        },
        'needs_iteration': needs_iteration,
        'iteration_advice': iteration_advice,
        'document_stats': {
            'paragraph_count': para_count,
            'total_characters': total_chars,
            'avg_paragraph_length': avg_para_length
        },
        'overall_quality': (
            '优秀' if effectiveness_score >= 90 else
            '良好' if effectiveness_score >= 80 else
            '合格' if effectiveness_score >= 70 else
            '需改进'
        )
    }


def generate_report(structure_results, style_results, format_results, risk_results, data_accuracy_results=None):
    """生成质量校验报告（增强版：含效果评估）"""
    report = {
        'summary': {
            'total_checks': 0,
            'passed': 0,
            'warnings': 0,
            'errors': 0,
            'score': 0.0
        },
        'structure': structure_results,
        'style': style_results,
        'format': format_results,
        'risk': risk_results,
        'recommendations': []
    }
    
    if data_accuracy_results:
        report['data_accuracy'] = data_accuracy_results
    
    # 统计
    all_results = [structure_results, style_results, format_results, risk_results]
    if data_accuracy_results:
        all_results.append(data_accuracy_results)
    total = 0
    passed = 0
    warnings = 0
    errors = 0
    
    for category in all_results:
        for check_name, check_result in category.items():
            total += 1
            severity = check_result.get('severity', 'pass')
            if severity == 'pass':
                passed += 1
            elif severity == 'warning':
                warnings += 1
            elif severity == 'error':
                errors += 1
    
    report['summary'] = {
        'total_checks': total,
        'passed': passed,
        'warnings': warnings,
        'errors': errors,
        'score': round((passed / total * 100) if total > 0 else 0, 1)
    }
    
    # 生成建议（基础版，保留向后兼容）
    recommendations = []
    
    # 结构建议
    for check_name, result in structure_results.items():
        if result.get('severity') in ['warning', 'error']:
            recommendations.append({
                'category': '结构完整性',
                'issue': result['description'],
                'suggestion': f"补充或完善{result.get('section', '相关部分')}内容"
            })
    
    # 风格建议
    if 'term_density' in style_results:
        td = style_results['term_density']
        if not td.get('passed'):
            recommendations.append({
                'category': '风格一致性',
                'issue': '术语密度异常',
                'suggestion': f"当前术语密度{td['actual_value']}，建议调整至{td['expected_range'][0]}-{td['expected_range'][1]}范围"
            })
    rm = style_results.get('rhetoric_metrics')
    if rm and rm.get('issues'):
        recommendations.append({
            'category': '文体偏离',
            'issue': f"{rm['description']}（{len(rm['issues'])}项）",
            'suggestion': '；'.join(i.get('message', '')[:160] for i in rm['issues'][:4]),
        })
    
    # 风险建议
    for check_name, result in risk_results.items():
        if result.get('severity') in ['warning', 'error']:
            if check_name == 'sensitive_content':
                recommendations.append({
                    'category': '风险提示',
                    'issue': '检测到敏感表述',
                    'suggestion': '请人工复核并修改敏感内容'
                })
            elif check_name == 'data_verification':
                recommendations.append({
                    'category': '数据核实',
                    'issue': '部分数据需核实',
                    'suggestion': '请确认以下数据的准确性：' + ', '.join(result.get('flags', [])[:3])
                })
    
    report['recommendations'] = recommendations
    
    return report


def print_report(report, effectiveness=None):
    """打印校验报告（增强版：含效果评估）"""
    summary = report['summary']
    
    print("\n" + "="*60)
    print("讲话稿质量校验报告 v2.0")
    print("="*60)
    
    print(f"\n总体评分: {summary['score']}/100")
    print(f"检查项: {summary['total_checks']}")
    print(f"通过: {summary['passed']}  警告: {summary['warnings']}  错误: {summary['errors']}")
    
    # 结构检查结果
    print("\n【结构完整性】")
    for check_name, result in report['structure'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        print(f"  [{symbol}] {result['description']} - {status}")
    
    # 风格检查结果
    print("\n【风格一致性】")
    for check_name, result in report['style'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        if 'actual_value' in result:
            print(f"  [{symbol}] {result['description']} - {status} (当前值: {result['actual_value']})")
        else:
            print(f"  [{symbol}] {result['description']} - {status}")
    
    # 格式检查结果
    print("\n【格式合规性】")
    for check_name, result in report['format'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "信息"
        symbol = " " if result['severity'] == 'pass' else "i"
        print(f"  [{symbol}] {result['description']} - {status}")
    
    # 数据准确性检查结果
    if 'data_accuracy' in report:
        print("\n【数据准确性】")
        for check_name, result in report['data_accuracy'].items():
            status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
            symbol = " " if result['severity'] == 'pass' else "!"
            print(f"  [{symbol}] {result['description']} - {status}")
            if 'data_samples' in result and result['data_samples']:
                for sample in result['data_samples'][:3]:
                    print(f"      - 样例: {sample}")
            if 'flags' in result and result['flags']:
                for flag in result['flags'][:3]:
                    print(f"      - 标记: {flag}")
    
    # 风险提示
    print("\n【风险提示】")
    for check_name, result in report['risk'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        if 'flags' in result and result['flags']:
            print(f"  [{symbol}] {result['description']} - {status}")
            for flag in result['flags'][:3]:
                print(f"      - 标记: {flag}")
        else:
            print(f"  [{symbol}] {result['description']} - {status}")
    
    # 效果评估（新增）
    if effectiveness:
        print("\n" + "-"*60)
        print("【效果评估】")
        print(f"  效果评分: {effectiveness['effectiveness_score']}/100 ({effectiveness['overall_quality']})")
        print(f"  是否需要迭代: {'是' if effectiveness['needs_iteration'] else '否'}")
        print(f"  迭代建议: {effectiveness['iteration_advice']}")
        
        # 各维度子分数
        print("\n  维度子分数:")
        for dim, score in effectiveness['dimension_scores'].items():
            dim_name = {
                'structure': '结构完整性',
                'style': '风格一致性', 
                'format': '格式合规性',
                'risk': '风险控制',
                'data_accuracy': '数据准确性'
            }.get(dim, dim)
            bar = "" * int(score / 5) + "" * (20 - int(score / 5))
            print(f"    {dim_name}: {score:>5.1f} {bar}")
        
        # 薄弱环节
        if effectiveness['weak_areas']:
            print(f"\n  薄弱环节（{len(effectiveness['weak_areas'])}项）:")
            for i, weak in enumerate(effectiveness['weak_areas'][:5], 1):
                print(f"    {i}. [{weak['priority']}] {weak['issue']}")
                print(f"       详情: {weak['detail'][:80]}")
        
        # 优化建议
        if effectiveness['optimization_suggestions']:
            print(f"\n  优化建议（{len(effectiveness['optimization_suggestions'])}项）:")
            for i, sug in enumerate(effectiveness['optimization_suggestions'][:5], 1):
                print(f"    {i}. [{sug['priority']}] {sug['suggestion']}")
                if sug['example']:
                    print(f"       示例: {sug['example'][:80]}")
        
        # 文档统计
        stats = effectiveness['document_stats']
        print(f"\n  文档统计:")
        print(f"    段落数: {stats['paragraph_count']}")
        print(f"    总字数: {stats['total_characters']}")
        print(f"    平均段落长度: {stats['avg_paragraph_length']}字")
    
    # 基础建议
    if report['recommendations']:
        print("\n【基础改进建议】")
        for i, rec in enumerate(report['recommendations'], 1):
            print(f"  {i}. [{rec['category']}] {rec['issue']}")
            print(f"      建议: {rec['suggestion']}")
    
    print("\n" + "="*60)
    print("讲话稿质量校验报告")
    print("="*60)
    print(f"\n总体评分: {summary['score']}/100")
    print(f"检查项: {summary['total_checks']}")
    print(f"通过: {summary['passed']}  警告: {summary['warnings']}  错误: {summary['errors']}")
    
    # 结构检查结果
    print("\n【结构完整性】")
    for check_name, result in report['structure'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        print(f"  [{symbol}] {result['description']} - {status}")
    
    # 风格检查结果
    print("\n【风格一致性】")
    for check_name, result in report['style'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        if 'actual_value' in result:
            print(f"  [{symbol}] {result['description']} - {status} (当前值: {result['actual_value']})")
        else:
            print(f"  [{symbol}] {result['description']} - {status}")
    
    # 格式检查结果
    print("\n【格式合规性】")
    for check_name, result in report['format'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "信息"
        symbol = " " if result['severity'] == 'pass' else "i"
        print(f"  [{symbol}] {result['description']} - {status}")
    
    # 数据准确性检查结果
    if 'data_accuracy' in report:
        print("\n【数据准确性】")
        for check_name, result in report['data_accuracy'].items():
            status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
            symbol = " " if result['severity'] == 'pass' else "!"
            print(f"  [{symbol}] {result['description']} - {status}")
            if 'data_samples' in result and result['data_samples']:
                for sample in result['data_samples'][:3]:
                    print(f"      - 样例: {sample}")
            if 'flags' in result and result['flags']:
                for flag in result['flags'][:3]:
                    print(f"      - 标记: {flag}")
    
    # 风险提示
    print("\n【风险提示】")
    for check_name, result in report['risk'].items():
        status = "通过" if result['severity'] == 'pass' else "警告" if result['severity'] == 'warning' else "错误"
        symbol = " " if result['severity'] == 'pass' else "!"
        if 'flags' in result and result['flags']:
            print(f"  [{symbol}] {result['description']} - {status}")
            for flag in result['flags'][:3]:
                print(f"      - 标记: {flag}")
        else:
            print(f"  [{symbol}] {result['description']} - {status}")
    
    # 建议
    if report['recommendations']:
        print("\n【改进建议】")
        for i, rec in enumerate(report['recommendations'], 1):
            print(f"  {i}. [{rec['category']}] {rec['issue']}")
            print(f"      建议: {rec['suggestion']}")
    
    print("\n" + "="*60)


def main():
    parser = argparse.ArgumentParser(description='讲话稿质量校验器 v2.0')
    parser.add_argument('--input', required=True, help='输入docx文件路径')
    parser.add_argument('--style-profile', help='领导风格档案路径')
    parser.add_argument('--style-mode', choices=['auto', 'material', 'speech'], default='auto',
                        help='auto=按档案识别；material=材料型签约致辞/谈参；speech=讲话/致辞')
    parser.add_argument('--checklist', help='自定义校验规则文件路径')
    parser.add_argument('--report', help='输出校验报告路径')
    parser.add_argument('--effectiveness', action='store_true', help='启用效果评估（薄弱环节识别+优化建议）')
    parser.add_argument('--max-iterations', type=int, default=2, help='最大迭代优化轮次（默认2轮）')
    
    args = parser.parse_args()
    
    # 读取文档
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)
    
    paragraphs = read_docx(args.input)
    print(f"Loaded {len(paragraphs)} paragraphs from document")
    
    # 加载校验规则
    checklist = DEFAULT_CHECKLIST
    if args.checklist:
        checklist_path = Path(args.checklist)
        if checklist_path.exists():
            with open(checklist_path, 'r', encoding='utf-8') as f:
                checklist = json.load(f)
    
    # 加载风格档案
    style_profile = None
    if args.style_profile:
        profile_path = Path(args.style_profile)
        if profile_path.exists():
            with open(profile_path, 'r', encoding='utf-8') as f:
                style_profile = json.load(f)
    
    requested_mode = None if args.style_mode == 'auto' else args.style_mode
    effective_mode = MATERIAL_STYLE if _is_material_profile(style_profile, requested_mode) else 'speech'
    print(f"Checking structure... [文体模式: {effective_mode}]")
    structure_results = check_structure(paragraphs, checklist.get('structure', {}), style_mode=effective_mode)
    
    print("Checking style...")
    style_results = check_style(paragraphs, checklist.get('style', {}), style_profile, style_mode=effective_mode)
    
    print("Checking format...")
    format_results = check_format(paragraphs, checklist.get('format', {}))
    
    print("Checking risks...")
    risk_results = check_risks(paragraphs, checklist.get('risk', {}))
    
    print("Checking data accuracy...")
    data_accuracy_results = check_data_accuracy(paragraphs, checklist.get('data_accuracy', {}))
    
    # 生成报告
    report = generate_report(structure_results, style_results, format_results, risk_results, data_accuracy_results)
    
    # 效果评估（新增）
    effectiveness = None
    if args.effectiveness:
        print("\nRunning effectiveness evaluation...")
        effectiveness = evaluate_effectiveness(report, paragraphs, style_profile)
        report['effectiveness'] = effectiveness
    
    # 打印报告
    print_report(report, effectiveness)
    
    # 保存报告
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\nReport saved to: {report_path}")
    
    # 返回退出码（如果有错误或需要迭代则返回1）
    if report['summary']['errors'] > 0:
        sys.exit(1)
    elif effectiveness and effectiveness.get('needs_iteration'):
        sys.exit(1)
    else:
        sys.exit(0)


if __name__ == '__main__':
    main()
