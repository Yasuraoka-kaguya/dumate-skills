#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
文档生成器 (DOCX Generator)

将扩写后的Markdown文本转换为符合山西云时代规范的Word文档。

用法:
    python3 docx_generator.py \
        --content <input.md> \
        --template <template_id> \
        --style-profile <profile.json> \
        --output <output.docx>
"""

import os
import sys
import json
import argparse
import re
from pathlib import Path

# 字体映射（优先使用）
FONT_MAPPING = {
    'title': '黑体',
    'heading1': '黑体',
    'heading2': '楷体_GB2312',
    'heading3': '仿宋_GB2312',
    'body': '仿宋_GB2312',
    'emphasis': '楷体_GB2312',  # 用于数据引用和强调
    'western': 'Times New Roman'
}

# 字号映射（磅值）
FONT_SIZE_MAPPING = {
    'title': 18,      # 小二号
    'heading1': 16,   # 三号
    'heading2': 15,   # 小三号
    'heading3': 16,   # 三号（加粗）
    'body': 16,       # 三号
    'emphasis': 16    # 三号
}

# 仅移除输出文档最末尾的生成标识，不改动正文或任何其他内容。
AI_GENERATED_FOOTER_RE = re.compile(
    r'(?:\s*【\s*AI\s*生成\s*】\s*)+$',
    re.IGNORECASE
)


def strip_ai_generated_footer(md_content):
    """移除文档最末尾的【AI生成】标识；没有该标识时原样返回。"""
    return AI_GENERATED_FOOTER_RE.sub('', md_content)


def setup_font(run, font_name, font_size, bold=False, italic=False):
    """设置字体样式"""
    run.font.name = font_name
    run.font.size = Pt(font_size)
    run.bold = bold
    run.italic = italic
    
    # 设置中文字体
    from docx.oxml.ns import qn
    run._element.rPr.rFonts.set(qn('w:eastAsia'), font_name)


def parse_markdown(md_content):
    """解析Markdown内容，提取结构化段落"""
    md_content = strip_ai_generated_footer(md_content)
    lines = md_content.strip().split('\n')
    paragraphs = []
    
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        
        if not line:
            i += 1
            continue
        
        # 一级标题 (# 标题)
        if line.startswith('# ') and not line.startswith('## '):
            paragraphs.append({
                'type': 'title',
                'level': 1,
                'content': line[2:].strip(),
                'bold': True
            })
        
        # 二级标题 (## 标题 或 一、标题)
        elif line.startswith('## ') or re.match(r'^[一二三四五六七八九十]+[、\.]', line):
            content = line[3:].strip() if line.startswith('## ') else line
            paragraphs.append({
                'type': 'heading',
                'level': 2,
                'content': content,
                'bold': True
            })
        
        # 三级标题 (### 标题 或 （一）标题)
        elif line.startswith('### ') or re.match(r'^（[一二三四五六七八九十]+）', line):
            content = line[4:].strip() if line.startswith('### ') else line
            paragraphs.append({
                'type': 'heading',
                'level': 3,
                'content': content,
                'bold': True
            })
        
        # 列表项 (1. 或 一是 或 - )
        elif re.match(r'^\d+[\.、）]', line) or re.match(r'^(一是|二是|三是|四是|五是|六是|七是|八是|九是|十是)', line) or line.startswith('- '):
            content = re.sub(r'^\d+[\.、）]\s*', '', line)
            content = re.sub(r'^-\s*', '', content)
            paragraphs.append({
                'type': 'list_item',
                'level': 1,
                'content': content,
                'bold': False
            })
        
        # 加粗文本 (**文本**)
        elif line.startswith('**') and line.endswith('**'):
            paragraphs.append({
                'type': 'paragraph',
                'content': line.strip('*'),
                'bold': True
            })
        
        # 普通段落
        else:
            # 处理行内加粗
            paragraphs.append({
                'type': 'paragraph',
                'content': line,
                'bold': False
            })
        
        i += 1
    
    return paragraphs


def detect_golden_sentences(text):
    """检测金句并标记加粗"""
    golden_patterns = [
        r'以.*?为.*?',
        r'坚持.*?不动摇',
        r'锚定.*?抓.*?',
        r'.*?再上新台阶',
        r'为.*?贡献力量',
        r'站在新起点.*?',
        r'面对新征程.*?',
        r'深受鼓舞.*?倍感振奋.*?倍增干劲',
        r'时不我待.*?只争朝夕',
    ]
    
    # 返回需要加粗的金句片段
    golden_segments = []
    for pattern in golden_patterns:
        matches = re.findall(pattern, text)
        golden_segments.extend(matches)
    
    return golden_segments


def apply_cnpetro_style(doc, style_profile=None):
    """应用山西云时代汇报风格到文档"""
    from docx.shared import Pt, Cm, Inches
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.section import WD_ORIENT
    
    # 页面设置
    section = doc.sections[0]
    section.page_width = Cm(21.0)  # A4宽度
    section.page_height = Cm(29.7)  # A4高度
    section.top_margin = Cm(2.54)
    section.bottom_margin = Cm(2.54)
    section.left_margin = Cm(3.17)
    section.right_margin = Cm(3.17)
    
    return doc


def generate_docx(paragraphs, output_path, style_profile=None):
    """生成Word文档"""
    try:
        from docx import Document
        from docx.shared import Pt, Cm, Inches, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_LINE_SPACING
        from docx.oxml.ns import qn
    except ImportError:
        print("Error: python-docx not installed. Run: pip install python-docx", file=sys.stderr)
        sys.exit(1)
    
    doc = Document()
    
    # 应用山西云时代页面样式
    doc = apply_cnpetro_style(doc, style_profile)
    
    # 设置默认段落样式
    style = doc.styles['Normal']
    style.font.name = FONT_MAPPING['body']
    style.font.size = Pt(FONT_SIZE_MAPPING['body'])
    style._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['body'])
    
    # 处理每个段落
    for para_data in paragraphs:
        para_type = para_data.get('type', 'paragraph')
        content = para_data.get('content', '')
        is_bold = para_data.get('bold', False)
        
        if not content.strip():
            continue
        
        # 创建段落
        paragraph = doc.add_paragraph()
        
        # 设置段落格式
        paragraph_format = paragraph.paragraph_format
        paragraph_format.line_spacing_rule = WD_LINE_SPACING.EXACTLY
        paragraph_format.line_spacing = Pt(28)  # 28磅行距
        paragraph_format.space_before = Pt(0)
        paragraph_format.space_after = Pt(0)
        paragraph_format.first_line_indent = Cm(0.74)  # 2字符缩进
        
        if para_type == 'title':
            # 一级标题：黑体/小二号/居中
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph_format.first_line_indent = Cm(0)
            
            run = paragraph.add_run(content)
            run.font.name = FONT_MAPPING['title']
            run.font.size = Pt(FONT_SIZE_MAPPING['title'])
            run.bold = True
            run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['title'])
            
        elif para_type == 'heading' and para_data.get('level') == 2:
            # 二级标题：黑体/三号/左对齐
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph_format.first_line_indent = Cm(0)
            
            run = paragraph.add_run(content)
            run.font.name = FONT_MAPPING['heading1']
            run.font.size = Pt(FONT_SIZE_MAPPING['heading1'])
            run.bold = True
            run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['heading1'])
            
        elif para_type == 'heading' and para_data.get('level') == 3:
            # 三级标题：楷体_GB2312/小三号/加粗/左对齐
            paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
            paragraph_format.first_line_indent = Cm(0)
            
            run = paragraph.add_run(content)
            run.font.name = FONT_MAPPING['heading2']
            run.font.size = Pt(FONT_SIZE_MAPPING['heading2'])
            run.bold = True
            run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['heading2'])
            
        elif para_type == 'list_item':
            # 列表项：仿宋_GB2312/三号/首行缩进
            paragraph_format.first_line_indent = Cm(0.74)
            
            run = paragraph.add_run(content)
            run.font.name = FONT_MAPPING['body']
            run.font.size = Pt(FONT_SIZE_MAPPING['body'])
            run.bold = is_bold
            run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['body'])
            
        else:
            # 普通段落
            # 检测金句并分段加粗
            golden_segments = detect_golden_sentences(content)
            
            if golden_segments and len(golden_segments) > 0:
                # 分段处理：金句加粗
                remaining = content
                for golden in golden_segments:
                    if golden in remaining:
                        parts = remaining.split(golden, 1)
                        if parts[0]:
                            run = paragraph.add_run(parts[0])
                            run.font.name = FONT_MAPPING['body']
                            run.font.size = Pt(FONT_SIZE_MAPPING['body'])
                            run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['body'])
                        
                        run = paragraph.add_run(golden)
                        run.font.name = FONT_MAPPING['emphasis']
                        run.font.size = Pt(FONT_SIZE_MAPPING['emphasis'])
                        run.bold = True
                        run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['emphasis'])
                        
                        remaining = parts[1] if len(parts) > 1 else ''
                
                if remaining:
                    run = paragraph.add_run(remaining)
                    run.font.name = FONT_MAPPING['body']
                    run.font.size = Pt(FONT_SIZE_MAPPING['body'])
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['body'])
            else:
                run = paragraph.add_run(content)
                run.font.name = FONT_MAPPING['body']
                run.font.size = Pt(FONT_SIZE_MAPPING['body'])
                run.bold = is_bold
                run._element.rPr.rFonts.set(qn('w:eastAsia'), FONT_MAPPING['body'])
    
    # 保存文档
    doc.save(output_path)
    print(f"Document saved to: {output_path}")
    return output_path


def main():
    parser = argparse.ArgumentParser(description='山西云时代风格Word文档生成器')
    parser.add_argument('--content', required=True, help='输入Markdown文件路径')
    parser.add_argument('--style-profile', help='领导风格档案路径')
    parser.add_argument('--output', required=True, help='输出docx文件路径')
    
    args = parser.parse_args()
    
    # 读取Markdown内容
    content_path = Path(args.content)
    if not content_path.exists():
        print(f"Error: Content file not found: {args.content}", file=sys.stderr)
        sys.exit(1)
    
    with open(content_path, 'r', encoding='utf-8') as f:
        md_content = f.read()
    
    # 读取风格档案（可选）
    style_profile = None
    if args.style_profile:
        profile_path = Path(args.style_profile)
        if profile_path.exists():
            with open(profile_path, 'r', encoding='utf-8') as f:
                style_profile = json.load(f)
    
    # 解析Markdown
    paragraphs = parse_markdown(md_content)
    
    print(f"Parsed {len(paragraphs)} paragraphs")
    
    # 生成文档
    generate_docx(paragraphs, args.output, style_profile)


if __name__ == '__main__':
    main()
