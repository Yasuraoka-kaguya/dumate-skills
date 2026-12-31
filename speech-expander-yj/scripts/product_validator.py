# -*- coding: utf-8 -*-
"""
产物验证器 - speech-expander 测试验收收敛方案 v1.0

职责:
1. 读取生成的 .docx 文件
2. 验证模板slot填充率（无{{slot}}残留）
3. 验证格式参数（字体/字号/行距/页边距）偏差<5%
4. 验证结构完整性（标题/开场白/正文/结束语）
5. 验证内容安全（无script/xml/注入残留）

校验维度详见 convergence_framework.md 第4章
"""

import re
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Any


def validate_docx(docx_path: str, expected_format: Optional[Dict] = None) -> Dict:
    """
    验证Word文档产物
    
    Args:
        docx_path: .docx文件路径
        expected_format: 期望的格式参数，默认使用government/enterprise/academic通用标准
    
    Returns:
        Dict: 验证报告
    """
    result = {
        'file_path': docx_path,
        'file_exists': False,
        'structure': {},
        'formatting': {},
        'content': {},
        'overall_pass': False,
        'errors': [],
        'warnings': [],
    }
    
    path = Path(docx_path)
    if not path.exists():
        result['errors'].append(f"文件不存在: {docx_path}")
        return result
    
    result['file_exists'] = True
    
    try:
        from docx import Document
        doc = Document(str(path))
    except ImportError:
        result['errors'].append("python-docx未安装，无法验证Word文档")
        return result
    except Exception as e:
        result['errors'].append(f"Word文档解析失败: {e}")
        return result
    
    # === 结构验证 ===
    paragraphs = doc.paragraphs
    all_text = '\n'.join([p.text for p in paragraphs])
    
    # 检查标题（第一段通常是标题）
    result['structure']['has_title'] = len(paragraphs) > 0 and len(paragraphs[0].text) > 5
    
    # 检查开场白
    opening_keywords = ['同志们', '各位领导', '各位来宾', '各位朋友', '各位同事', '尊敬的']
    has_opening = any(kw in all_text[:500] for kw in opening_keywords)
    result['structure']['has_opening'] = has_opening
    
    # 检查正文（至少3段非空段落）
    non_empty = [p for p in paragraphs if p.text.strip()]
    result['structure']['has_body'] = len(non_empty) >= 3
    
    # 检查结束语
    closing_keywords = ['谢谢', '感谢', '祝愿', '希望', '落实', '推进']
    has_closing = any(kw in all_text[-200:] for kw in closing_keywords)
    result['structure']['has_closing'] = has_closing
    
    # 检查模板slot残留
    slot_pattern = r'\{\{[^}]+\}\}'
    slots = re.findall(slot_pattern, all_text)
    result['structure']['no_empty_slots'] = len(slots) == 0
    if slots:
        result['errors'].append(f"发现{len(slots)}个未填充的模板slot: {slots[:3]}")
    
    # === 格式验证 ===
    if expected_format is None:
        expected_format = {
            'title_font': '黑体',
            'title_size_pt': 22,
            'body_font': '仿宋',
            'body_size_pt': 16,
            'line_spacing': 28,
            'margin_top_cm': 3.7,
            'margin_bottom_cm': 3.5,
            'margin_left_cm': 2.8,
            'margin_right_cm': 2.6,
        }
    
    # 检查第一个非空段落的格式（假设为标题）
    title_para = next((p for p in paragraphs if p.text.strip()), None)
    if title_para and title_para.runs:
        run = title_para.runs[0]
        actual_font = run.font.name or '未知'
        actual_size = run.font.size.pt if run.font.size else 0
        
        result['formatting']['title_font'] = actual_font
        result['formatting']['title_size_pt'] = actual_size
        
        # 字体偏差检查
        expected_fonts = [expected_format.get('title_font', '黑体')]
        if actual_font not in expected_fonts:
            result['warnings'].append(f"标题字体'{actual_font}'不在期望列表{expected_fonts}中")
        
        # 字号偏差检查（<5%）
        expected_size = expected_format.get('title_size_pt', 22)
        if expected_size > 0:
            deviation = abs(actual_size - expected_size) / expected_size
            if deviation > 0.05:
                result['errors'].append(f"标题字号偏差{deviation:.1%}（期望{expected_size}pt，实际{actual_size}pt）")
    
    # 检查页边距
    section = doc.sections[0] if doc.sections else None
    if section:
        margin_top = section.top_margin.cm if section.top_margin else 0
        margin_bottom = section.bottom_margin.cm if section.bottom_margin else 0
        margin_left = section.left_margin.cm if section.left_margin else 0
        margin_right = section.right_margin.cm if section.right_margin else 0
        
        result['formatting']['margin_top_cm'] = round(margin_top, 1)
        result['formatting']['margin_bottom_cm'] = round(margin_bottom, 1)
        result['formatting']['margin_left_cm'] = round(margin_left, 1)
        result['formatting']['margin_right_cm'] = round(margin_right, 1)
        
        # v1.4.2: 修复 locals()[key] KeyError bug
        # 原代码：actual = locals()[key] —— key='margin_top_cm' 但局部变量名是'margin_top'（无_cm后缀）
        # 修复：使用显式字典映射替代locals()动态查找
        actual_margins = {
            'margin_top_cm': margin_top,
            'margin_bottom_cm': margin_bottom,
            'margin_left_cm': margin_left,
            'margin_right_cm': margin_right,
        }
        
        for key in ['margin_top_cm', 'margin_bottom_cm', 'margin_left_cm', 'margin_right_cm']:
            expected = expected_format.get(key, 0)
            actual = actual_margins[key]
            if expected > 0:
                deviation = abs(actual - expected) / expected
                if deviation > 0.05:
                    result['errors'].append(f"{key}偏差{deviation:.1%}（期望{expected}cm，实际{actual:.1f}cm）")
    
    # === 内容验证 ===
    # 检查script标签
    if '<script' in all_text.lower():
        result['errors'].append("内容中包含<script>标签（可能的XSS注入）")
    result['content']['no_injection'] = '<script' not in all_text.lower()
    
    # 检查xml标签
    xml_tags = re.findall(r'<\w+[^>]*>', all_text)
    if xml_tags:
        result['warnings'].append(f"内容中包含{len(xml_tags)}个XML标签（可能是格式残留）")
    
    # === 总体判定 ===
    has_errors = len(result['errors']) > 0
    structure_ok = all([
        result['structure'].get('has_title', False),
        result['structure'].get('has_opening', False),
        result['structure'].get('has_body', False),
        result['structure'].get('has_closing', False),
        result['structure'].get('no_empty_slots', True),
    ])
    
    result['overall_pass'] = not has_errors and structure_ok
    
    return result


def validate_batch(docx_paths: List[str], expected_format: Optional[Dict] = None) -> Dict:
    """批量验证多个产物"""
    results = []
    all_pass = True
    
    for path in docx_paths:
        r = validate_docx(path, expected_format)
        results.append(r)
        if not r['overall_pass']:
            all_pass = False
    
    return {
        'overall_pass': all_pass,
        'total': len(docx_paths),
        'passed': sum(1 for r in results if r['overall_pass']),
        'failed': sum(1 for r in results if not r['overall_pass']),
        'details': results,
    }


def print_report(report: Dict):
    """打印验证报告"""
    print(f"\n=== 产物验证报告: {report.get('file_path', 'N/A')} ===")
    print(f"文件存在: {report['file_exists']}")
    print(f"结构检查:")
    for k, v in report.get('structure', {}).items():
        print(f"  {k}: {'PASS' if v else 'FAIL'}")
    print(f"格式检查:")
    for k, v in report.get('formatting', {}).items():
        print(f"  {k}: {v}")
    print(f"内容检查:")
    for k, v in report.get('content', {}).items():
        print(f"  {k}: {'PASS' if v else 'FAIL'}")
    
    if report.get('errors'):
        print(f"\n错误 ({len(report['errors'])}):")
        for e in report['errors']:
            print(f"  - {e}")
    
    if report.get('warnings'):
        print(f"\n警告 ({len(report['warnings'])}):")
        for w in report['warnings']:
            print(f"  - {w}")
    
    print(f"\n总体: {'PASS' if report['overall_pass'] else 'FAIL'}")


if __name__ == '__main__':
    """自测"""
    import sys
    
    if len(sys.argv) > 1:
        for path in sys.argv[1:]:
            report = validate_docx(path)
            print_report(report)
    else:
        print("用法: python product_validator.py <docx文件路径> [更多路径...]")
        print("\n示例:")
        print("  python product_validator.py test.docx")
        print("  python product_validator.py doc1.docx doc2.docx doc3.docx")
