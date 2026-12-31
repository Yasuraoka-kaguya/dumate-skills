# -*- coding: utf-8 -*-
"""
山西云时代汇报风格 Word 文档格式化器
版本: v1.4.4（F3.2 新增页眉页脚：页眉单位名称+密级，页脚"- N -"页码）
"""

import re
from pathlib import Path
from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn


class CNPCSpeechFormatter:
    """山西云时代汇报讲话稿格式化器"""
    
    def __init__(self):
        self.font_title = '黑体'
        self.font_heading = '楷体'
        self.font_body = '仿宋'
        self.font_name = '楷体'
        
        self.size_title = Pt(22)      # 二号
        self.size_heading = Pt(16)   # 三号
        self.size_subheading = Pt(16)
        self.size_body = Pt(16)      # 三号
        self.size_name = Pt(16)
        self.size_date = Pt(16)
        
        self.line_spacing = Pt(28)     # 28-30磅行距
        self.paragraph_space = Pt(12) # 段前段后间距
        
    def create_document(self, title, speaker_name, speech_date, content_md,
                        org_name='', classification='', enable_header_footer=True):
        """
        创建格式化文档
        
        Args:
            title: 讲话标题
            speaker_name: 讲话人姓名
            speech_date: 讲话日期
            content_md: Markdown格式的讲话内容
            org_name: 单位名称（F3.2页眉，v1.4.4 P2-3）
            classification: 密级（F3.2页眉，如"内部"/"秘密"，空则不显示，v1.4.4 P2-3）
            enable_header_footer: 是否启用页眉页脚（F3.2，默认启用，v1.4.4 P2-3）
        """
        doc = Document()
        
        # 设置默认字体
        style = doc.styles['Normal']
        style.font.name = self.font_body
        style.font.size = self.size_body
        style._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_body)
        
        # 设置页面边距
        sections = doc.sections[0]
        sections.top_margin = Cm(3.7)
        sections.bottom_margin = Cm(3.5)
        sections.left_margin = Cm(2.8)
        sections.right_margin = Cm(2.6)
        
        # F3.2页眉页脚（v1.4.4 P2-3新增）
        if enable_header_footer:
            self._add_header_footer(sections, org_name, classification)
        
        # 添加标题
        self._add_title(doc, title)
        
        # 添加讲话人信息
        if speaker_name or speech_date:
            self._add_speaker_info(doc, speaker_name, speech_date)
        
        # 解析并添加内容
        self._add_content(doc, content_md)
        
        return doc
    

    def _add_header_footer(self, section, org_name='', classification=''):
        """
        添加页眉页脚（F3.2，v1.4.4 P2-3新增）

        页眉: 单位名称 + 密级（如单位名称为空则仅显示密级）
        页脚: 页码居中，格式 "- 1 -"
        """
        # === 页眉 ===
        header = section.header
        header.is_linked_to_previous = False
        hp = header.paragraphs[0]
        hp.text = ''
        hp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = hp.add_run()
        left_text = org_name or ''
        right_text = classification or ''
        if left_text and right_text:
            run.text = f"{left_text}    {right_text}"
        else:
            run.text = left_text or right_text
        run.font.name = '楷体'
        run.font.size = Pt(10.5)  # 五号
        run.font.color.rgb = RGBColor(0, 0, 0)
        run._element.rPr.rFonts.set(qn('w:eastAsia'), '楷体')

        # 页眉下边框线（公文常见分隔线）
        pPr = hp._p.get_or_add_pPr()
        pBdr = pPr.find(qn('w:pBdr'))
        if pBdr is None:
            pBdr = pPr.makeelement(qn('w:pBdr'), {})
            pPr.append(pBdr)
        bottom = pBdr.makeelement(qn('w:bottom'), {
            qn('w:val'): 'single', qn('w:sz'): '6', qn('w:space'): '1', qn('w:color'): 'auto',
        })
        pBdr.append(bottom)

        # === 页脚：页码居中 "- N -"（域代码）===
        footer = section.footer
        footer.is_linked_to_previous = False
        fp = footer.paragraphs[0]
        fp.text = ''
        fp.alignment = WD_ALIGN_PARAGRAPH.CENTER

        # 构造 "<w:fldSimple w:instr=\" PAGE \"/> 型页码 + 前后短横线"
        # 使用 runs 方式："- " + 域 + " -"
        r1 = fp.add_run('- ')
        r1.font.size = Pt(10.5)
        r1.font.name = 'Times New Roman'

        # 插入 PAGE 域
        fld = fp.add_run()
        fld.font.size = Pt(10.5)
        fld.font.name = 'Times New Roman'
        fld_el = fld._r.makeelement(qn('w:fldChar'), {qn('w:fldCharType'): 'begin'})
        fld._r.append(fld_el)
        instr = fld._r.makeelement(qn('w:instrText'), {qn('xml:space'): 'preserve'})
        instr.text = ' PAGE '
        fld._r.append(instr)
        sep_el = fld._r.makeelement(qn('w:fldChar'), {qn('w:fldCharType'): 'separate'})
        fld._r.append(sep_el)
        t_el = fld._r.makeelement(qn('w:t'), {})
        t_el.text = '1'
        fld._r.append(t_el)
        end_el = fld._r.makeelement(qn('w:fldChar'), {qn('w:fldCharType'): 'end'})
        fld._r.append(end_el)

        r3 = fp.add_run(' -')
        r3.font.size = Pt(10.5)
        r3.font.name = 'Times New Roman'
    
    def _add_title(self, doc, title):
        """添加标题"""
        para = doc.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.add_run(title)
        run.font.name = self.font_title
        run.font.size = self.size_title
        run.font.bold = True
        run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_title)
        para.paragraph_format.space_after = Pt(12)
    
    def _add_speaker_info(self, doc, name, date):
        """添加讲话人姓名和日期"""
        if name:
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run(name)
            run.font.name = self.font_name
            run.font.size = self.size_name
            run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_name)
        
        if date:
            para = doc.add_paragraph()
            para.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = para.add_run(f'（{date}）')
            run.font.name = self.font_name
            run.font.size = self.size_date
            run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_name)
        
        # 空行分隔
        doc.add_paragraph()
    
    def _add_content(self, doc, content_md):
        """解析Markdown内容并添加"""
        from docx_generator import strip_ai_generated_footer
        content_md = strip_ai_generated_footer(content_md)
        lines = content_md.split('\n')
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            
            if not line:
                i += 1
                continue
            
            # 一级标题（一、二、三）
            if re.match(r'^一、|^二、|^三、|^四、|^五、|^六、|^七、|^八、', line):
                self._add_heading(doc, line, level=1)
            
            # 二级标题（（一）（二））
            elif re.match(r'^（[一二三四五六七八九十]+）', line):
                self._add_heading(doc, line, level=2)
            
            # 加粗文本（**文本**）
            elif line.startswith('**') and line.endswith('**'):
                self._add_bold_paragraph(doc, line)
            
            # 普通段落
            else:
                self._add_body_paragraph(doc, line)
            
            i += 1
    
    def _add_heading(self, doc, text, level=1):
        """添加标题段落，使用Word内置Heading样式确保标题层级可识别"""
        if level == 1:
            para = doc.add_paragraph(style='Heading 1')
            run = para.add_run(text)
            run.font.name = self.font_heading
            run.font.size = self.size_heading
            run.font.bold = True
            run.font.color.rgb = RGBColor(0, 0, 0)
            run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_heading)
        else:
            para = doc.add_paragraph(style='Heading 2')
            run = para.add_run(text)
            run.font.name = self.font_body
            run.font.size = self.size_subheading
            run.font.bold = True
            run.font.color.rgb = RGBColor(0, 0, 0)
            run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_body)
        
        para.paragraph_format.space_before = self.paragraph_space
        para.paragraph_format.space_after = self.paragraph_space
        para.paragraph_format.line_spacing = self.line_spacing
    
    def _add_body_paragraph(self, doc, text):
        """添加正文段落，自动处理加粗"""
        para = doc.add_paragraph()
        para.paragraph_format.line_spacing = self.line_spacing
        para.paragraph_format.space_after = Pt(6)
        para.paragraph_format.first_line_indent = Cm(0.74)  # 首行缩进2字符
        
        # 处理内联加粗
        parts = re.split(r'(\*\*.*?\*\*)', text)
        for part in parts:
            if part.startswith('**') and part.endswith('**'):
                run = para.add_run(part[2:-2])
                run.font.bold = True
            else:
                run = para.add_run(part)
            
            run.font.name = self.font_body
            run.font.size = self.size_body
            run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_body)
    
    def _add_bold_paragraph(self, doc, text):
        """添加整段加粗"""
        clean_text = text.strip('*')
        para = doc.add_paragraph()
        run = para.add_run(clean_text)
        run.font.name = self.font_body
        run.font.size = self.size_body
        run.font.bold = True
        run._element.rPr.rFonts.set(qn('w:eastAsia'), self.font_body)
        para.paragraph_format.line_spacing = self.line_spacing
    
    def auto_enhance(self, doc):
        """自动增强：识别金句并加粗"""
        # 四字格金句模式
        jinju_patterns = [
            r'落实落地',
            r'压紧压实',
            r'见行见效',
            r'同频共振',
            r'协同配合',
            r'深度融合',
            r'筑牢底座',
            r'稳步推进',
            r'持续跃升',
            r'百花齐放',
            r'积极探索',
            r'大胆创新',
            r'丰硕成果',
            r'显著成效',
            r'务实成效',
            r'全力保障',
            r'扎实推进',
            r'筑牢防线',
            r'保驾护航',
            r'赋能增效',
        ]
        
        for para in doc.paragraphs:
            for run in para.runs:
                if not run.bold:
                    for pattern in jinju_patterns:
                        if pattern in run.text:
                            # 如果包含金句，将该run加粗
                            run.font.bold = True
                            break
        
        return doc
    
    def save(self, doc, output_path):
        """保存文档"""
        doc.save(output_path)
        return output_path


def format_speech_to_docx(title, speaker, date, content, output_path=None,
                          org_name='', classification='', enable_header_footer=True):
    """
    便捷函数：将讲话内容格式化为Word文档
    
    Args:
        title: 讲话标题
        speaker: 讲话人
        date: 日期
        content: Markdown格式内容
        output_path: 输出路径（默认生成临时文件）
        org_name: 单位名称（页眉，v1.4.4 F3.2）
        classification: 密级（页眉，如"内部"/"秘密"，空则不显示，v1.4.4 F3.2）
        enable_header_footer: 是否启用页眉页脚（默认启用，v1.4.4 F3.2）
    
    Returns:
        输出文件路径
    """
    formatter = CNPCSpeechFormatter()
    doc = formatter.create_document(title, speaker, date, content,
                                    org_name=org_name, classification=classification,
                                    enable_header_footer=enable_header_footer)
    doc = formatter.auto_enhance(doc)
    
    if output_path is None:
        output_path = f"speech_{date or 'draft'}.docx"
    
    formatter.save(doc, output_path)
    return output_path


if __name__ == '__main__':
    # 测试示例
    test_content = """同志们：

为深入贯彻集团公司2026年工作会议精神，深入践行"数智石油"战略举措，推动销售领域"人工智能+"专项行动落实落地，组织召开本次会议。

**一、协同推进数智化建设，共同取得务实工作成效**

"十四五"以来，昆仑数智与销售公司保持常态化协同，全程参与销售公司信息化规划、系统建设、数据治理、运维保障及人工智能探索等工作，共同推动销售科技信息工作稳步落地。

**二、全力保障重点项目落地，扎实推进信息化补强工程**

按照销售公司2026年科技信息工作部署，昆仑数智将集中资源、压实责任，全力配合完成信息化补强工程各项重点任务。

**三、紧扣"人工智能+"行动部署，全面做好数字化智能化支撑**

围绕销售公司"人工智能+"专项行动方案，以及数字化赋能、智能化发展工程要求，昆仑数智将全面落实协同支撑责任。

谢谢大家！"""
    
    output = format_speech_to_docx(
        title="在销售公司2026年科技信息暨\"人工智能+\"专项行动工作会上的发言",
        speaker="刘  建",
        date="2026年3月31日",
        content=test_content,
        output_path="test_speech.docx"
    )
    print(f"测试文档已生成: {output}")
