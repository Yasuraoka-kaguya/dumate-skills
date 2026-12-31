#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""排版自测：生成一份示例 docx 到系统临时目录。"""
import tempfile
from pathlib import Path

from docx_formatter import format_speech_to_docx

content = '''同志们：

为深入贯彻集团公司2026年工作会议精神，深入践行"数智石油"战略举措，推动销售领域"人工智能+"专项行动落实落地，组织召开本次会议。

**一、协同推进数智化建设，共同取得务实工作成效**

"十四五"以来，昆仑数智与销售公司保持常态化协同，全程参与销售公司信息化规划、系统建设、数据治理、运维保障及人工智能探索等工作，共同推动销售科技信息工作稳步落地。

**二、全力保障重点项目落地，扎实推进信息化补强工程**

按照销售公司2026年科技信息工作部署，昆仑数智将集中资源、压实责任，全力配合完成信息化补强工程各项重点任务。

**三、紧扣"人工智能+"行动部署，全面做好数字化智能化支撑**

围绕销售公司"人工智能+"专项行动方案，以及数字化赋能、智能化发展工程要求，昆仑数智将全面落实协同支撑责任。

谢谢大家！'''

output_path = str(Path(tempfile.gettempdir()) / 'speech_expander_docx_test.docx')

output = format_speech_to_docx(
    title='在销售公司2026年科技信息暨"人工智能+"专项行动工作会上的发言',
    speaker='张三',
    date='2026年8月12日',
    content=content,
    output_path=output_path
)
print(f'DOCX generated: {output}')
