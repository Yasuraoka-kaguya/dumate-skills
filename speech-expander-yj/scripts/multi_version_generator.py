# -*- coding: utf-8 -*-
"""
多版本对比生成器 - 同一提纲生成3种语气版本
版本: v1.1.0
设计方法: 魔鬼代言人 + 六维分工-维度3(标准创造)

生成3个版本供领导挑选，大幅降低返工率:
- 严肃版: 强调责任、时限、考核，语气坚定
- 温和版: 强调理解、支持、协作，语气亲和
- 激励版: 强调愿景、成就、突破，语气昂扬
"""

import os
import sys
import json
from pathlib import Path
from typing import List, Dict


class MultiVersionGenerator:
    """
    多版本对比生成器
    
    为同一提纲生成3种不同语气基调的完整讲话稿，
    输出为单一Word文档（分章节）或3个独立文档。
    """
    
    # 三版语气参数定义
    VERSION_CONFIGS = {
        'serious': {
            'name': '严肃版',
            'description': '强调责任、时限、考核，语气坚定',
            'tone_markers': ['必须', '坚决', '严格', '确保', '压实', '问责'],
            'sentence_patterns': [
                '要坚决打赢...攻坚战',
                '必须不折不扣落实...',
                '严格对照时间节点推进...',
                '层层压实责任，确保...',
            ],
            'ending_phrase': '全力以赴完成各项任务，以实干实绩交上满意答卷。',
            'emphasis': 'directive',  # 强调指令性
        },
        'gentle': {
            'name': '温和版',
            'description': '强调理解、支持、协作，语气亲和',
            'tone_markers': ['希望', '建议', '支持', '理解', '共同', '协同'],
            'sentence_patterns': [
                '希望大家共同努力...',
                '建议各单位结合实际...',
                '我们要相互支持、协同推进...',
                '充分理解基层实际困难，统筹兼顾...',
            ],
            'ending_phrase': '让我们携手并进，共同把各项工作做得更加扎实、更有成效。',
            'emphasis': 'supportive',  # 强调支持性
        },
        'motivational': {
            'name': '激励版',
            'description': '强调愿景、成就、突破，语气昂扬',
            'tone_markers': ['突破', '超越', '引领', '开创', '辉煌', '卓越'],
            'sentence_patterns': [
                '勇立潮头、敢为人先，开创...新局面',
                '以更大决心、更强力度，实现...新突破',
                '在新时代新征程上书写...新篇章',
                '让我们以昂扬斗志，铸就...新辉煌。',
            ],
            'ending_phrase': '让我们以饱满热情和坚定信念，向着更高目标奋勇前进！',
            'emphasis': 'motivational',  # 强调激励性
        },
    }
    
    def __init__(self):
        self.versions = []
    
    def generate_versions(self, outline, speech_type, speaker_role, audience_level,
                         style_profile, meeting_title, speaker_name, speech_date):
        """
        生成3个版本的讲话稿
        
        Args:
            outline: 原始提纲文本
            speech_type: 讲话类型
            speaker_role: 讲话人身份
            audience_level: 听众层级
            style_profile: 基础风格（用于结构+通用表达）
            meeting_title: 会议标题
            speaker_name: 讲话人姓名
            speech_date: 讲话日期
            
        Returns:
            dict: 包含3个版本的内容和元数据
        """
        versions = {}
        
        for version_key, config in self.VERSION_CONFIGS.items():
            # 为每个版本生成扩写提示词参数
            version_params = {
                'version_type': version_key,
                'version_name': config['name'],
                'tone_markers': config['tone_markers'],
                'sentence_patterns': config['sentence_patterns'],
                'ending_phrase': config['ending_phrase'],
                'emphasis': config['emphasis'],
                'outline': outline,
                'speech_type': speech_type,
                'speaker_role': speaker_role,
                'audience_level': audience_level,
                'style_profile': style_profile,
                'meeting_title': meeting_title,
                'speaker_name': speaker_name,
                'speech_date': speech_date,
            }
            
            versions[version_key] = {
                'config': config,
                'params': version_params,
                'note': f'本版本为"{config["name"]}"，语气基调: {config["description"]}。'
                       f'关键语气词: {"、".join(config["tone_markers"][:3])}。'
                       f'结尾固定用语: {config["ending_phrase"]}',
            }
        
        return versions
    
    def create_comparison_docx(self, versions_content, output_path, meeting_title, speaker_name):
        """
        将3个版本合并为单一对比文档
        
        Args:
            versions_content: 3个版本的Markdown内容
            output_path: 输出路径
            meeting_title: 会议标题
            speaker_name: 讲话人
            
        Returns:
            str: 输出文件路径
        """
        try:
            from docx import Document
            from docx.shared import Pt, RGBColor
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from docx.oxml.ns import qn
        except ImportError:
            print("[错误] 需要python-docx库: pip install python-docx")
            return None
        
        doc = Document()
        
        # 设置默认字体
        style = doc.styles['Normal']
        style.font.name = '仿宋'
        style.font.size = Pt(16)
        style._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        # 添加总标题
        title_para = doc.add_paragraph()
        title_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = title_para.add_run(f'《{meeting_title}》')
        run.font.name = '黑体'
        run.font.size = Pt(22)
        run.font.bold = True
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
        
        # 添加副标题
        subtitle_para = doc.add_paragraph()
        subtitle_para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = subtitle_para.add_run(f'讲话人：{speaker_name}（三版对比）')
        run.font.name = '楷体'
        run.font.size = Pt(16)
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '楷体')
        
        doc.add_paragraph()  # 空行
        
        # 添加版本说明
        intro_para = doc.add_paragraph()
        intro_run = intro_para.add_run(
            '【说明】本文档包含同一讲话提纲的三种语气版本，供领导选择或融合使用：\n'
            '  严肃版：强调责任与考核，适合正式部署场合\n'
            '  温和版：强调理解与支持，适合协商沟通场合\n'
            '  激励版：强调愿景与突破，适合动员表彰场合\n'
            '\n请根据会议性质、听众反应和领导偏好，选择最适合的版本，'
            '或取各版本之长融合为一稿。'
        )
        intro_run.font.name = '仿宋'
        intro_run.font.size = Pt(14)
        intro_run.font.color.rgb = RGBColor(128, 128, 128)
        intro_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        doc.add_paragraph()  # 空行
        
        # 添加每个版本
        for version_key, content in versions_content.items():
            config = self.VERSION_CONFIGS[version_key]
            
            # 版本标题（带颜色区分）
            version_title = doc.add_paragraph()
            version_run = version_title.add_run(
                f'━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n'
                f'【{config["name"]}】{config["description"]}\n'
                f'━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━'
            )
            version_run.font.name = '黑体'
            version_run.font.size = Pt(18)
            version_run.font.bold = True
            
            # 颜色区分
            color_map = {
                'serious': RGBColor(192, 0, 0),     # 深红
                'gentle': RGBColor(0, 112, 192),     # 蓝色
                'motivational': RGBColor(255, 127, 39),  # 橙色
            }
            version_run.font.color.rgb = color_map.get(version_key, RGBColor(0, 0, 0))
            version_run._element.rPr.rFonts.set(qn('w:eastAsia'), '黑体')
            
            # 添加内容
            self._add_content_to_doc(doc, content)
            
            # 版本间分页
            doc.add_page_break()
        
        # 添加反馈区
        feedback_para = doc.add_paragraph()
        feedback_run = feedback_para.add_run(
            '\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━\n'
            '【领导选择反馈】\n'
            '□ 选择严肃版    □ 选择温和版    □ 选择激励版\n'
            '□ 融合使用（请标注各段来源）\n'
            '\n修改意见：\n'
            '_________________________________________________________________\n'
            '_________________________________________________________________\n'
            '\n风格匹配度评分（1-5分）：_____\n'
            '意图传达准确度（1-5分）：_____\n'
            '\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━'
        )
        feedback_run.font.name = '仿宋'
        feedback_run.font.size = Pt(14)
        feedback_run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
        
        # 保存
        doc.save(output_path)
        return output_path
    
    def _add_content_to_doc(self, doc, content_md):
        """将Markdown内容添加到文档"""
        lines = content_md.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            para = doc.add_paragraph()
            
            if line.startswith('#'):
                # 标题
                text = line.lstrip('#').strip()
                run = para.add_run(text)
                run.font.name = '楷体'
                run.font.size = Pt(16)
                run.font.bold = True
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '楷体')
            elif line.startswith('**') and line.endswith('**'):
                # 加粗段落
                text = line.strip('*')
                run = para.add_run(text)
                run.font.bold = True
                run.font.name = '仿宋'
                run.font.size = Pt(16)
                run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
            else:
                # 普通段落，处理内联加粗
                import re
                parts = re.split(r'(\*\*.*?\*\*)', line)
                for part in parts:
                    if part.startswith('**') and part.endswith('**'):
                        run = para.add_run(part[2:-2])
                        run.font.bold = True
                    else:
                        run = para.add_run(part)
                    
                    run.font.name = '仿宋'
                    run.font.size = Pt(16)
                    run._element.rPr.rFonts.set(qn('w:eastAsia'), '仿宋')
            
            para.paragraph_format.line_spacing = Pt(28)
            para.paragraph_format.first_line_indent = Pt(32)
    
    def create_individual_docs(self, versions_content, output_dir, meeting_title, speaker_name, speech_date):
        """
        为每个版本生成独立Word文档
        
        Returns:
            list: 生成的文件路径列表
        """
        output_dir = Path(output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        
        generated = []
        
        for version_key, content in versions_content.items():
            config = self.VERSION_CONFIGS[version_key]
            filename = f"{meeting_title}_{config['name']}_{speaker_name}_{speech_date or 'draft'}.docx"
            filepath = output_dir / filename
            
            # 使用docx_formatter生成单个文档
            try:
                from docx_formatter import format_speech_to_docx
                format_speech_to_docx(
                    title=meeting_title,
                    speaker=speaker_name,
                    date=speech_date,
                    content=content,
                    output_path=str(filepath)
                )
                generated.append(str(filepath))
            except Exception as e:
                print(f"[错误] 生成{config['name']}失败: {e}")
        
        return generated


def main():
    """命令行入口"""
    import argparse
    
    parser = argparse.ArgumentParser(description='多版本对比生成器')
    parser.add_argument('--outline', '-o', required=True, help='讲话提纲')
    parser.add_argument('--type', '-t', default='summary', help='讲话类型')
    parser.add_argument('--role', '-r', default='leader', help='讲话人身份')
    parser.add_argument('--audience', '-a', default='downward', help='听众层级')
    parser.add_argument('--style', '-s', default='generic', help='基础风格')
    parser.add_argument('--title', required=True, help='会议标题')
    parser.add_argument('--name', '-n', required=True, help='讲话人姓名')
    parser.add_argument('--date', '-d', help='讲话日期')
    parser.add_argument('--output-dir', default='.', help='输出目录')
    parser.add_argument('--combined', action='store_true', help='生成合并对比文档')
    
    args = parser.parse_args()
    
    generator = MultiVersionGenerator()
    versions = generator.generate_versions(
        outline=args.outline,
        speech_type=args.type,
        speaker_role=args.role,
        audience_level=args.audience,
        style_profile=args.style,
        meeting_title=args.title,
        speaker_name=args.name,
        speech_date=args.date,
    )
    
    # 输出版本参数（实际扩写由LLM完成）
    print("多版本参数生成完成:")
    for key, ver in versions.items():
        print(f"\n【{ver['config']['name']}】")
        print(f"  语气词: {', '.join(ver['config']['tone_markers'][:3])}")
        print(f"  结尾语: {ver['config']['ending_phrase'][:30]}...")
        print(f"  说明: {ver['note'][:50]}...")
    
    print(f"\n[提示] 多版本对比生成已完成参数配置，请使用LLM完成各版本具体内容扩写。")
    print(f"[建议] 生成后收集领导选择反馈，用于优化版本参数。")
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
