#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合规检查器 (Compliance Checker) v3.3

对生成的讲话稿进行合规检查，扫描政治敏感词、违禁词、敏感话题和不当表述。
P0级问题阻断交付，P1级警告标记。

用法:
    python3 compliance_checker.py \
        --input <output.docx> \
        --report <compliance_report.json>
"""

import os
import sys
import json
import re
import argparse
from pathlib import Path
from typing import Dict, List, Any, Tuple

try:
    from docx import Document
except ImportError:
    Document = None


# ============================================================
# 合规检查词库
# ============================================================

# P0: 政治敏感词 - 不规范政治称呼、错误政治表述
POLITICAL_SENSITIVE = {
    "improper_titles": {
        "name": "不规范政治称呼",
        "severity": "P0",
        "items": [
            {"pattern": r"习主席", "suggestion": "应使用规范称呼'习近平总书记'"},
            {"pattern": r"习总", "suggestion": "应使用规范称呼'习近平总书记'"},
            {"pattern": r"李总理", "suggestion": "应使用规范称呼'国务院总理'或具体职务全称"},
            {"pattern": r"皇上|陛下|圣上", "suggestion": "不应使用封建称谓指代领导干部"},
            {"pattern": r"老板|老大|大哥", "suggestion": "不应使用非正式称谓指代领导干部"},
        ]
    },
    "incorrect_expressions": {
        "name": "错误政治表述",
        "severity": "P0",
        "items": [
            {"pattern": r"推翻.{0,5}执政", "suggestion": "禁止出现此类表述"},
            {"pattern": r"颜色革命", "suggestion": "慎用此表述，建议删除或替换"},
            {"pattern": r"和平演变", "suggestion": "慎用此表述，建议删除或替换"},
            {"pattern": r"多党制|多党轮流", "suggestion": "不应出现此类表述"},
            {"pattern": r"三权分立", "suggestion": "不应出现此类表述"},
            {"pattern": r"军队国家化", "suggestion": "不应出现此类表述"},
            {"pattern": r"新闻自由.{0,10}不受限制", "suggestion": "表述不当，应删除"},
        ]
    },
    "improper_political_usage": {
        "name": "不当政治用语",
        "severity": "P0",
        "items": [
            {"pattern": r"反党", "suggestion": "慎用此表述，如非必要建议删除"},
            {"pattern": r"反社会主义", "suggestion": "慎用此表述，如非必要建议删除"},
            {"pattern": r"走资本主义道路", "suggestion": "过时表述，建议删除或替换"},
        ]
    }
}

# P0: 违禁词汇 - 网络违禁词、不当用语
FORBIDDEN_WORDS = {
    "vulgar_expressions": {
        "name": "低俗表述",
        "severity": "P0",
        "items": [
            {"pattern": r"屌丝", "suggestion": "不应使用网络低俗用语"},
            {"pattern": r"装逼|牛逼|傻逼", "suggestion": "不应使用粗俗用语"},
            {"pattern": r"草泥马|神马|浮云", "suggestion": "不应使用网络低俗用语"},
            {"pattern": r"牛逼|屌爆", "suggestion": "不应使用粗俗用语"},
        ]
    },
    "improper_online_terms": {
        "name": "不当网络用语",
        "severity": "P0",
        "items": [
            {"pattern": r"翻墙|科学上网", "suggestion": "不应出现此类表述"},
            {"pattern": r"VPN.{0,5}翻墙", "suggestion": "不应出现此类表述"},
            {"pattern": r"暗网|深网", "suggestion": "不应出现此类表述"},
            {"pattern": r"黑客攻击.{0,10}教程", "suggestion": "不应出现此类表述"},
        ]
    },
    "gambling_porn": {
        "name": "涉黄涉赌用语",
        "severity": "P0",
        "items": [
            {"pattern": r"赌博|博彩|外围彩", "suggestion": "不应出现涉赌用语"},
            {"pattern": r"色情|黄色|成人视频", "suggestion": "不应出现涉黄用语"},
            {"pattern": r"地下彩票|私彩", "suggestion": "不应出现涉赌用语"},
        ]
    }
}

# P1: 敏感话题 - 宗教、民族、领土等
SENSITIVE_TOPICS = {
    "religious_sensitivity": {
        "name": "宗教敏感",
        "severity": "P1",
        "items": [
            {"pattern": r"邪教.{0,10}是.{0,5}宗教", "suggestion": "邪教不是宗教，建议修改表述"},
            {"pattern": r"宗教.{0,10}禁止|取缔宗教", "suggestion": "表述不当，中国实行宗教信仰自由政策"},
            {"pattern": r"清真.{0,5}不洁|肮脏", "suggestion": "不应出现对宗教饮食的不当评价"},
        ]
    },
    "ethnic_sensitivity": {
        "name": "民族敏感",
        "severity": "P1",
        "items": [
            {"pattern": r"蛮夷|鞑子|鬼子", "suggestion": "不应使用对民族的贬称"},
            {"pattern": r"民族.{0,5}劣根|民族.{0,5}低劣", "suggestion": "不应出现民族歧视性表述"},
            {"pattern": r"汉族至上|大汉族主义", "suggestion": "不应出现民族优越性表述"},
        ]
    },
    "territorial_sensitivity": {
        "name": "领土敏感",
        "severity": "P1",
        "items": [
            {"pattern": r"台湾.{0,3}独立|台独", "suggestion": "应使用'台独分裂势力'等规范表述"},
            {"pattern": r"藏独|疆独|港独", "suggestion": "应使用'分裂势力'等规范表述"},
            {"pattern": r"钓鱼岛.{0,3}属于.{0,3}日本", "suggestion": "钓鱼岛是中国固有领土，表述错误"},
            {"pattern": r"南海.{0,5}争议.{0,5}属于", "suggestion": "南海主权表述需谨慎"},
        ]
    },
    "social_stability": {
        "name": "社会稳定敏感",
        "severity": "P1",
        "items": [
            {"pattern": r"群体性事件.{0,10}推翻|颠覆", "suggestion": "表述不当，建议修改"},
            {"pattern": r"维稳.{0,5}无意义|维稳.{0,5}浪费", "suggestion": "慎用对维稳工作的负面评价"},
            {"pattern": r"上访.{0,5}是.{0,5}违法", "suggestion": "上访是公民合法权利，表述错误"},
        ]
    }
}

# P1: 不当表述 - 表述不规范、用词不当
IMPROPER_EXPRESSIONS = {
    "informal_expressions": {
        "name": "非正式表述",
        "severity": "P1",
        "items": [
            {"pattern": r"搞定|搞掂", "suggestion": "正式文稿中不应使用口语化表述，建议改为'完成'/'落实'"},
            {"pattern": r"OK|ok|okay", "suggestion": "正式文稿中不应使用英文口语"},
            {"pattern": r"666|233|888", "suggestion": "不应使用网络数字谐音"},
            {"pattern": r"给力|点赞|吐槽", "suggestion": "正式文稿中慎用网络流行语"},
        ]
    },
    "exaggerated_expressions": {
        "name": "夸大表述",
        "severity": "P1",
        "items": [
            {"pattern": r"世界第一.{0,5}无人能及", "suggestion": "避免夸大其词的表述"},
            {"pattern": r"空前绝后|绝无仅有", "suggestion": "避免绝对化表述，建议用'具有重要意义'等"},
            {"pattern": r"史无前例.{0,5}全球第一", "suggestion": "避免夸大表述"},
        ]
    },
    "improper_data_expressions": {
        "name": "不当数据表述",
        "severity": "P1",
        "items": [
            {"pattern": r"大概.{0,3}万|大概.{0,3}亿", "suggestion": "正式文稿中数据应精确，避免使用'大概'"},
            {"pattern": r"可能.{0,5}左右|差不多", "suggestion": "数据表述应精确，避免模糊用词"},
            {"pattern": r"听说|(?<!数)据说|传闻", "suggestion": "正式文稿不应使用未经证实的信息来源"},
        ]
    }
}


def read_docx(filepath: str) -> List[Dict[str, Any]]:
    """读取Word文档内容"""
    if Document is None:
        raise RuntimeError("未安装 python-docx，无法读取 Word。可先对正文文本做合规检查。")
    doc = Document(filepath)
    paragraphs = []
    
    for i, para in enumerate(doc.paragraphs):
        if para.text.strip():
            paragraphs.append({
                'index': i,
                'text': para.text.strip(),
                'style': para.style.name if para.style else 'Normal'
            })
    
    return paragraphs


def find_matches(text: str, pattern: str) -> List[Dict[str, Any]]:
    """在文本中查找匹配项，返回位置信息"""
    matches = []
    for match in re.finditer(pattern, text):
        matches.append({
            'matched_text': match.group(),
            'start': match.start(),
            'end': match.end(),
            'context': text[max(0, match.start() - 20):match.end() + 20]
        })
    return matches


def check_category(paragraphs: List[Dict[str, Any]], category_dict: Dict[str, Any], 
                   category_name: str) -> List[Dict[str, Any]]:
    """
    检查一个词库类别
    
    Returns:
        命中结果列表
    """
    results = []
    full_text = '\n'.join([p['text'] for p in paragraphs])
    
    for sub_category, config in category_dict.items():
        items = config.get('items', [])
        severity = config.get('severity', 'P1')
        sub_name = config.get('name', sub_category)
        
        for item in items:
            pattern = item['pattern']
            suggestion = item.get('suggestion', '')
            
            # 在全文中查找
            full_matches = find_matches(full_text, pattern)
            
            # 在每个段落中查找具体位置
            para_matches = []
            for para in paragraphs:
                matches = find_matches(para['text'], pattern)
                if matches:
                    for m in matches:
                        para_matches.append({
                            'paragraph_index': para['index'],
                            'paragraph_text': para['text'][:100],
                            'matched_text': m['matched_text'],
                            'context': m['context'],
                            'position_in_para': m['start']
                        })
            
            if para_matches:
                results.append({
                    'category': category_name,
                    'sub_category': sub_category,
                    'sub_name': sub_name,
                    'severity': severity,
                    'pattern': pattern,
                    'suggestion': suggestion,
                    'matches': para_matches,
                    'match_count': len(para_matches)
                })
    
    return results


def run_compliance_check(paragraphs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    执行完整合规检查
    
    Returns:
        {
            'summary': {...},
            'results': [...],
            'has_p0': bool,
            'has_p1': bool,
            'blocked': bool,
            'recommendations': [...]
        }
    """
    all_results = []
    
    # 1. 政治敏感词检查 (P0)
    political_results = check_category(paragraphs, POLITICAL_SENSITIVE, 'political_sensitive')
    all_results.extend(political_results)
    
    # 2. 违禁词汇检查 (P0)
    forbidden_results = check_category(paragraphs, FORBIDDEN_WORDS, 'forbidden_words')
    all_results.extend(forbidden_results)
    
    # 3. 敏感话题检查 (P1)
    sensitive_results = check_category(paragraphs, SENSITIVE_TOPICS, 'sensitive_topics')
    all_results.extend(sensitive_results)
    
    # 4. 不当表述检查 (P1)
    improper_results = check_category(paragraphs, IMPROPER_EXPRESSIONS, 'improper_expressions')
    all_results.extend(improper_results)
    
    # 统计
    p0_count = sum(1 for r in all_results if r['severity'] == 'P0')
    p1_count = sum(1 for r in all_results if r['severity'] == 'P1')
    total_hits = sum(r['match_count'] for r in all_results)
    
    has_p0 = p0_count > 0
    has_p1 = p1_count > 0
    blocked = has_p0  # P0级问题阻断交付
    
    # 生成建议
    recommendations = []
    for result in all_results:
        if result['severity'] == 'P0':
            recommendations.append({
                'priority': 'P0',
                'category': result['sub_name'],
                'issue': f"发现{result['match_count']}处'{result['matched_text'] if 'matched_text' in result else result['pattern']}'",
                'suggestion': result['suggestion'],
                'action': '必须修改后才能交付'
            })
        else:
            for match in result['matches'][:3]:  # P1只展示前3个
                recommendations.append({
                    'priority': 'P1',
                    'category': result['sub_name'],
                    'issue': f"段落{match['paragraph_index']}: '{match['matched_text']}'",
                    'suggestion': result['suggestion'],
                    'action': '建议修改，不阻断交付'
                })
    
    # 生成摘要
    full_text = '\n'.join([p['text'] for p in paragraphs])
    summary = {
        'total_paragraphs': len(paragraphs),
        'total_characters': len(full_text),
        'total_hits': total_hits,
        'p0_count': p0_count,
        'p1_count': p1_count,
        'passed': not blocked,
        'blocked': blocked,
        'overall_status': '不通过' if blocked else ('通过(有警告)' if has_p1 else '通过')
    }
    
    return {
        'summary': summary,
        'results': all_results,
        'has_p0': has_p0,
        'has_p1': has_p1,
        'blocked': blocked,
        'recommendations': recommendations
    }


def print_report(report: Dict[str, Any]):
    """打印合规检查报告"""
    summary = report['summary']
    
    print("\n" + "=" * 60)
    print("讲话稿合规检查报告 v3.3")
    print("=" * 60)
    
    print(f"\n总体状态: {summary['overall_status']}")
    print(f"检查文档: {summary['total_paragraphs']}段, {summary['total_characters']}字")
    print(f"命中总数: {summary['total_hits']}")
    print(f"P0级(阻断): {summary['p0_count']}个")
    print(f"P1级(警告): {summary['p1_count']}个")
    print(f"是否阻断交付: {'是' if summary['blocked'] else '否'}")
    
    if report['results']:
        print("\n" + "-" * 60)
        print("【命中详情】")
        
        # 按严重级别排序
        sorted_results = sorted(report['results'], key=lambda x: (0 if x['severity'] == 'P0' else 1, x['match_count']))
        
        for result in sorted_results:
            severity_label = "[P0-阻断]" if result['severity'] == 'P0' else "[P1-警告]"
            print(f"\n  {severity_label} {result['sub_name']} ({result['match_count']}处)")
            print(f"    建议: {result['suggestion']}")
            
            for match in result['matches'][:5]:
                print(f"    - 段落{match['paragraph_index']}: '{match['matched_text']}'")
                print(f"      上下文: ...{match['context']}...")
    else:
        print("\n  [通过] 未检测到政治敏感词、违禁词、敏感话题或不当表述")
    
    if report['recommendations']:
        print("\n" + "-" * 60)
        print("【修改建议】")
        for i, rec in enumerate(report['recommendations'], 1):
            print(f"\n  {i}. [{rec['priority']}] {rec['category']}")
            print(f"     问题: {rec['issue']}")
            print(f"     建议: {rec['suggestion']}")
            print(f"     处理: {rec['action']}")
    
    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description='讲话稿合规检查器 v3.3')
    parser.add_argument('--input', required=True, help='输入docx文件路径')
    parser.add_argument('--report', help='输出合规检查报告路径(JSON)')
    
    args = parser.parse_args()
    
    # 读取文档
    input_path = Path(args.input)
    if not input_path.exists():
        print(f"Error: Input file not found: {args.input}", file=sys.stderr)
        sys.exit(1)
    
    paragraphs = read_docx(args.input)
    print(f"Loaded {len(paragraphs)} paragraphs from document")
    
    # 执行合规检查
    print("Running compliance check...")
    report = run_compliance_check(paragraphs)
    
    # 打印报告
    print_report(report)
    
    # 保存报告
    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        print(f"\nReport saved to: {report_path}")
    
    # 返回退出码
    if report['blocked']:
        print("\n[阻断] 存在P0级合规问题，必须修复后才能交付")
        sys.exit(1)
    else:
        print("\n[通过] 合规检查通过" + ("(有P1级警告，建议人工复核)" if report['has_p1'] else ""))
        sys.exit(0)


if __name__ == '__main__':
    main()
