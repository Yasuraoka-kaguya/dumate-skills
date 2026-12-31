# -*- coding: utf-8 -*-
"""
动态风格提取器 - 从任意历史讲话稿自动分析并生成风格指纹
版本: v1.1.0
设计方法: 风格偏好考古分析 + 系统循环图分析

人机分工:
- AI辅助(维度1/2): 语言特征提取、统计模式识别
- 人判断(维度3/4/5/6): 风格命名、适用场景确认、语境适配、文化敏感性
"""

import os
import sys
import json
import re
from pathlib import Path
from collections import Counter, defaultdict

try:
    from .rhetoric_metrics import analyze_rhetoric_metrics
    from .rhetoric_metrics import is_unsuitable_material_expression
except ImportError:
    from rhetoric_metrics import analyze_rhetoric_metrics
    from rhetoric_metrics import is_unsuitable_material_expression

# 技能根目录
SKILL_ROOT = Path(__file__).parent.parent
STYLE_DIR = SKILL_ROOT / "references" / "style_profiles"


class StyleExtractor:
    """
    动态风格提取器
    
    输入: 任意数量的历史讲话稿文本（Word/txt/md/语音转写文本）
    输出: 风格指纹文件 (.md)，可直接用于扩写时风格注入
    """
    
    # 通用公文/讲话标志性四字格特征库（v1.3.0通用化）
    JINJU_PATTERNS = [
        # 落实类
        r'落实落地', r'落地见效', r'压紧压实', r'见行见效', r'抓好落实',
        # 推进类
        r'扎实推进', r'深入推进', r'统筹推进', r'稳步推进', r'持续推进',
        # 协同类
        r'同频共振', r'协同配合', r'形成合力', r'深度融合', r'齐抓共管',
        # 建设类
        r'筑牢基础', r'夯实根基', r'健全机制', r'完善体系', r'筑牢底座',
        # 成效类
        r'丰硕成果', r'显著成效', r'务实成效', r'持续改善', r'稳步提高',
        # 作风类
        r'担当作为', r'真抓实干', r'务求实效', r'久久为功', r'善作善成',
        # 创新类
        r'积极探索', r'大胆创新', r'百花齐放', r'守正创新',
        # 通用动词类
        r'全力保障', r'全力以赴', r'攻坚克难', r'赋能增效',
    ]
    
    # 语气标记词库
    TONE_MARKERS = {
        'directive': ['要求', '强调', '部署', '必须', '坚决', '严肃', '确保', '抓紧'],
        'supportive': ['配合', '协同', '支持', '协助', '落实', '执行', '贯彻'],
        'analytical': ['分析', '研判', '梳理', '总结', '归纳', '提炼', '把握'],
        'motivational': ['希望', '期待', '相信', '祝愿', '号召', '动员', '激励'],
        'humble': ['汇报', '请示', '恳请', '建议', '学习', '借鉴', '参考'],
    }
    
    # 开场白模式
    OPENING_PATTERNS = [
        r'同志们[:：]',
        r'各位领导[、，]',
        r'很荣幸',
        r'很高兴',
        r'为深入',
        r'按照',
        r'根据',
    ]
    
    # 结构标记
    STRUCTURE_MARKERS = [
        r'一[、，]',
        r'二[、，]',
        r'三[、，]',
        r'四[、，]',
        r'五[、，]',
        r'一是',
        r'二是',
        r'三是',
        r'一要',
        r'二要',
        r'三要',
    ]
    
    def __init__(self):
        self.jinju_freq = Counter()
        self.style_mode = "speech"
        self.tone_freq = defaultdict(Counter)
        self.sentence_lengths = []
        self.paragraph_lengths = []
        self.opening_style = None
        self.structure_preference = None
        self.closing_style = None
        self.vocab_richness = set()
        self.rhetoric_metrics = {}
        
    def analyze(self, speech_texts, material=False):
        """
        分析一篇或多篇讲话稿，提取风格指纹
        
        Args:
            speech_texts: 字符串或字符串列表（多篇讲话稿合并分析）
            material: 是否按材料型谈参的受控语境标注指纹
            
        Returns:
            dict: 风格指纹数据
        """
        if isinstance(speech_texts, str):
            speech_texts = [speech_texts]
        self.style_mode = "material" if material else "speech"
        
        all_text = '\n\n'.join(speech_texts)
        paragraphs = [p.strip() for p in all_text.split('\n\n') if p.strip()]
        
        # 1. 分析金句/四字格使用频率
        self._analyze_jinju(all_text)
        
        # 2. 分析语气标记词频率
        self._analyze_tone(all_text)
        
        # 3. 分析句子长度分布
        self._analyze_sentence_length(all_text)
        
        # 4. 分析段落长度分布
        self._analyze_paragraph_length(paragraphs)
        
        # 5. 分析开场白风格
        self._analyze_opening(paragraphs)
        
        # 6. 分析结构偏好
        self._analyze_structure(all_text)
        
        # 7. 分析结尾风格
        self._analyze_closing(paragraphs)
        
        # 8. 词汇丰富度
        self._analyze_vocabulary(all_text)
        # 9. v1.7.0：材料型签约致辞/谈参所需的可比较文体指标
        self.rhetoric_metrics = analyze_rhetoric_metrics(all_text)
        
        return self._build_fingerprint()
    
    def _analyze_jinju(self, text):
        """分析可参考的短语；禁止把高风险套话学成扩写金句目标。

        这些表达仍会进入原始修辞指标供审计，但不会进入可供扩写注入的
        “标志性短语”候选，即使调用方尚未显式声明 material 模式也一样。
        """
        for pattern in self.JINJU_PATTERNS:
            if is_unsuitable_material_expression(pattern):
                continue
            count = len(re.findall(pattern, text))
            if count > 0:
                self.jinju_freq[pattern] += count
    
    def _analyze_tone(self, text):
        """分析语气标记词频率"""
        for tone_type, markers in self.TONE_MARKERS.items():
            for marker in markers:
                count = len(re.findall(marker, text))
                if count > 0:
                    self.tone_freq[tone_type][marker] += count
    
    def _analyze_sentence_length(self, text):
        """分析句子长度分布"""
        sentences = re.split(r'[。！？；]', text)
        for sent in sentences:
            length = len(sent.strip())
            if 10 < length < 200:  # 过滤异常值
                self.sentence_lengths.append(length)
    
    def _analyze_paragraph_length(self, paragraphs):
        """分析段落长度分布"""
        for para in paragraphs:
            length = len(para)
            if 20 < length < 1000:
                self.paragraph_lengths.append(length)
    
    def _analyze_opening(self, paragraphs):
        """分析开场白风格"""
        if not paragraphs:
            return
        
        opening = paragraphs[0]
        
        # 检测称呼方式
        if re.search(r'同志们[:：]', opening):
            self.opening_style = 'comrades'
        elif re.search(r'各位领导', opening):
            self.opening_style = 'formal_leaders'
        elif re.search(r'很荣幸|很高兴', opening):
            self.opening_style = 'grateful'
        else:
            self.opening_style = 'direct'
    
    def _analyze_structure(self, text):
        """分析结构偏好"""
        counts = {}
        for marker in self.STRUCTURE_MARKERS:
            counts[marker] = len(re.findall(marker, text))
        
        # 判断偏好
        yishi_count = counts.get(r'一是', 0) + counts.get(r'二是', 0) + counts.get(r'三是', 0)
        yao_count = counts.get(r'一要', 0) + counts.get(r'二要', 0) + counts.get(r'三要', 0)
        
        if yao_count > yishi_count:
            self.structure_preference = 'imperative'  # 命令式（一要/二要）
        else:
            self.structure_preference = 'descriptive'  # 描述式（一是/二是）
    
    def _analyze_closing(self, paragraphs):
        """分析结尾风格"""
        if not paragraphs:
            return
        
        closing = paragraphs[-1]
        
        if re.search(r'谢谢|感谢', closing):
            self.closing_style = 'grateful'
        elif re.search(r'祝|祝愿|希望', closing):
            self.closing_style = 'blessing'
        elif re.search(r'落实|执行|贯彻', closing):
            self.closing_style = 'directive'
        else:
            self.closing_style = 'neutral'
    
    def _analyze_vocabulary(self, text):
        """分析词汇丰富度"""
        words = re.findall(r'[\u4e00-\u9fff]{2,4}', text)
        self.vocab_richness = set(words)
    
    def _build_fingerprint(self):
        """构建风格指纹数据"""
        total_jinju = sum(self.jinju_freq.values())
        total_tone = sum(sum(c.values()) for c in self.tone_freq.values())
        
        # 计算语气倾向
        tone_scores = {}
        for tone_type, counter in self.tone_freq.items():
            tone_scores[tone_type] = sum(counter.values())
        
        dominant_tone = max(tone_scores.items(), key=lambda x: x[1])[0] if tone_scores else 'neutral'
        
        # 句子长度统计
        avg_sentence = sum(self.sentence_lengths) / len(self.sentence_lengths) if self.sentence_lengths else 50
        
        # 段落长度统计
        avg_paragraph = sum(self.paragraph_lengths) / len(self.paragraph_lengths) if self.paragraph_lengths else 200
        
        fingerprint = {
            'version': '1.1.0',
            'style_mode': self.style_mode,
            'extraction_method': 'dynamic_analysis',
            'analysis_samples': len(self.sentence_lengths) > 0,
            'jinju_frequency': dict(self.jinju_freq.most_common(10)),
            'jinju_total': total_jinju,
            'tone_distribution': tone_scores,
            'dominant_tone': dominant_tone,
            'sentence_stats': {
                'avg_length': round(avg_sentence, 1),
                'min_length': min(self.sentence_lengths) if self.sentence_lengths else 0,
                'max_length': max(self.sentence_lengths) if self.sentence_lengths else 0,
            },
            'paragraph_stats': {
                'avg_length': round(avg_paragraph, 1),
                'min_length': min(self.paragraph_lengths) if self.paragraph_lengths else 0,
                'max_length': max(self.paragraph_lengths) if self.paragraph_lengths else 0,
            },
            'opening_style': self.opening_style,
            'structure_preference': self.structure_preference,
            'closing_style': self.closing_style,
            'vocab_richness': len(self.vocab_richness),
            'rhetoric_metrics': self.rhetoric_metrics,
        }
        
        return fingerprint
    
    def generate_profile_md(self, fingerprint, leader_name="未命名领导", output_path=None):
        """
        生成风格指纹Markdown文件
        
        Args:
            fingerprint: 风格指纹数据（analyze()的输出）
            leader_name: 领导姓名（用于文件命名）
            output_path: 输出路径（默认保存到style_profiles目录）
            
        Returns:
            str: 生成的文件路径
        """
        if output_path is None:
            # 生成风格ID（拼音化），动态提取的风格添加 _extracted 后缀避免覆盖预置风格
            pinyin = self._pinyin_name(leader_name) or "unknown"
            style_id = pinyin + "_extracted"
            # 检查文件是否已存在，存在则添加时间戳
            base_path = STYLE_DIR / f"{style_id}.md"
            if base_path.exists():
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                style_id = f"{style_id}_{timestamp}"
            output_path = STYLE_DIR / f"{style_id}.md"
        else:
            output_path = Path(output_path)
        
        # 确保目录存在
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        # 构建语气描述
        tone_desc = {
            'directive': '指令性强，善于部署和要求',
            'supportive': '配合度高，强调协同和支持',
            'analytical': '分析型，注重逻辑和梳理',
            'motivational': '激励型，善于号召和鼓舞',
            'humble': '谦逊型，多用汇报和请示',
            'neutral': '中性，语气均衡',
        }
        
        # 生成金句列表（前5个高频）
        top_jinju = fingerprint.get('jinju_frequency', {})
        jinju_lines = []
        for jinju, freq in list(top_jinju.items())[:5]:
            jinju_lines.append(f"- \"{jinju}\"（出现{freq}次）")
        
        if not jinju_lines:
            jinju_lines = ["- [未检测到标志性金句，可能样本不足]"]
        
        # 构建Markdown内容
        is_material = fingerprint.get('style_mode') == 'material'
        scope_line = (
            "材料型签约致辞/谈参（受控参考，仅用于事实与节奏对照）"
            if is_material else "所有讲话类型，作为动态风格参考"
        )
        jinju_heading = (
            "受控表达参考（高风险套话已从学习目标中排除）"
            if is_material else "可参考的标志性短语"
        )
        jinju_block = "\n".join(jinju_lines)
        md_content = f"""# 风格指纹：{leader_name}（动态提取）

> 提取方式：动态分析（StyleExtractor v1.1.0）
> 文体模式：{'材料型谈参（material）' if is_material else '讲话/致辞（speech）'}
> 角色定位：待用户确认
> 置信度：中（基于自动分析，建议人工复核后使用）
> 适用场景：{scope_line}

## 人机分工标注

| 维度 | 内容 | 分工 |
|------|------|------|
| 1.辨别力 | 语言特征提取、统计模式识别 | AI辅助 |
| 2.偏好形成 | 风格标签命名、适用场景判断 | 人确认 |
| 3.标准创造 | 风格是否达标、是否可用 | 人判断 |
| 4.语境判断 | 场合适配、听众匹配 | 人判断 |
| 5.具身经验 | 现场氛围、领导情绪感知 | 人判断 |
| 6.文化参与 | 政治敏感性、组织文化契合 | 人判断 |

**使用建议**：本风格指纹由AI自动提取，使用前请人工确认"语气描述"和"适用场景"是否准确。

## 身份标识

- **风格名称**: {self._pinyin_name(leader_name)}
- **样本来源**: 用户上传的历史讲话稿（动态分析）
- **置信度**: 中（自动提取，需人工复核）
- **适用场景**: 待确认（建议根据领导实际角色标注）

## 核心气质

**"{tone_desc.get(fingerprint['dominant_tone'], '待描述')}"**

## 语言特征

### 1. 语气倾向
| 类型 | 得分 | 特征 |
|------|------|------|
"""
        
        for tone, score in fingerprint.get('tone_distribution', {}).items():
            md_content += f"| {tone_desc.get(tone, tone)} | {score} | {'★' * min(score, 5)} |\n"
        
        md_content += f"""
### 2. {jinju_heading}
{jinju_block}

### 3. 句式特征
- **平均句长**: {fingerprint['sentence_stats']['avg_length']}字
- **平均段长**: {fingerprint['paragraph_stats']['avg_length']}字
- **结构偏好**: {"命令式（一要/二要/三要）" if fingerprint['structure_preference'] == 'imperative' else "描述式（一是/二是/三是）"}
- **开场风格**: {"\"同志们：\"开场" if fingerprint['opening_style'] == 'comrades' else "\"各位领导\"开场" if fingerprint['opening_style'] == 'formal_leaders' else "谦逊开场（很荣幸/很高兴）" if fingerprint['opening_style'] == 'grateful' else "直接进入主题"}
- **结尾风格**: {"感谢式（谢谢大家）" if fingerprint['closing_style'] == 'grateful' else "祝愿式（祝...）" if fingerprint['closing_style'] == 'blessing' else "指令式（落实/执行）" if fingerprint['closing_style'] == 'directive' else "中性结尾"}

### 4. 材料型可量化文体指标（v1.7.0）
- **引号/引文数**: {(fingerprint.get('rhetoric_metrics') or {}).get('quote_count', 0)}
- **分号/顿号比**: {(fingerprint.get('rhetoric_metrics') or {}).get('semicolon_count', 0)}/{(fingerprint.get('rhetoric_metrics') or {}).get('dunhao_count', 0)} = {(fingerprint.get('rhetoric_metrics') or {}).get('semicolon_to_dunhao_ratio', 0)}
- **专名密度 / 数字密度**: {(fingerprint.get('rhetoric_metrics') or {}).get('proper_noun_density', 0)} / {(fingerprint.get('rhetoric_metrics') or {}).get('number_density', 0)}
- **“一是/二是/三是”枚举组数 / 最大项数**: {(fingerprint.get('rhetoric_metrics') or {}).get('enumeration_group_count', 0)} / {(fingerprint.get('rhetoric_metrics') or {}).get('enumeration_max_items', 0)}
- **段落数 / 段长中位数**: {(fingerprint.get('rhetoric_metrics') or {}).get('paragraph_count', 0)} / {(fingerprint.get('rhetoric_metrics') or {}).get('paragraph_length_median', 0)}
- **口号密度 / 四字格密度**: {(fingerprint.get('rhetoric_metrics') or {}).get('slogan_density', 0)} / {(fingerprint.get('rhetoric_metrics') or {}).get('four_char_density', 0)}
- **可核查事实句占比（启发式）**: {(fingerprint.get('rhetoric_metrics') or {}).get('verifiable_fact_sentence_ratio', 0)}

### 5. 与通用风格的差异
[待人工补充：与山西云时代通用风格相比，该领导有何独特表达习惯？]

## 使用提示

1. **置信度说明**: 本指纹基于AI自动分析，可能存在误判，建议上传3-5篇讲话稿以提高准确度
2. **人工复核项**: 请确认"语气倾向"是否准确，"标志性金句"是否为该领导真实常用表达
3. **迭代优化**: 使用后收集反馈（风格准确度评分），数据将回流优化本指纹
4. **跨场景验证**: 当前分析基于已有样本，不同场合（表彰/检查/动员）风格可能不同

## 数据来源
- 提取时间: 自动
- 样本数量: {len(fingerprint.get('jinju_frequency', {}))} 篇
- 词汇丰富度: {fingerprint['vocab_richness']} 个独特词汇
"""
        
        with open(output_path, 'w', encoding='utf-8') as f:
            f.write(md_content)
        
        return str(output_path)
    
    def _pinyin_name(self, name):
        """将名称转为安全的文件名ID（v1.3.0通用化）"""
        # 尝试使用pypinyin（如果安装了的话）
        try:
            from pypinyin import lazy_pinyin
            result = ''.join(lazy_pinyin(name))
            return result.lower().replace(' ', '_')
        except ImportError:
            # fallback: 保留原名，清理不安全字符
            import re
            safe = re.sub(r'[^\w\u4e00-\u9fff]', '_', name.lower())
            return safe or "unknown"


def extract_style_from_files(file_paths, leader_name="未命名领导", material=False):
    """
    从文件列表中提取风格指纹（v1.4.4+支持目录输入）
    
    v1.4.4(P-01): 支持传入目录路径——目录会被递归展开为
    其中的 .txt/.md/.docx 文件后统一处理。SKILL.md集成测试
    命令中 dir 输入方式因此可用。
    
    Args:
        file_paths: 文件/目录路径列表（支持.txt/.md/.docx；目录自动展开）
        leader_name: 领导姓名
        
    Returns:
        tuple: (fingerprint_dict, output_md_path)
    """
    texts = []
    
    # v1.4.4(P-01): 递归展开目录为支持格式的文件列表
    SUPPORTED_SUFFIXES = {'.txt', '.md', '.docx'}
    
    def _collect_targets(input_path):
        """把单个输入（文件或目录）展开为目标文件列表"""
        path = Path(input_path)
        if path.is_dir():
            targets = []
            for suf in sorted(SUPPORTED_SUFFIXES):
                targets.extend(sorted(path.rglob(f'*{suf}')))
            return targets
        return [path]
    
    for input_path in file_paths:
        raw_path = Path(input_path)
        if not raw_path.exists():
            print(f"[警告] 路径不存在: {raw_path}")
            continue
        
        targets = _collect_targets(raw_path)
        if raw_path.is_dir() and not targets:
            print(f"[警告] 目录中无支持文件(txt/md/docx): {raw_path}")
            continue
        
        for path in targets:
            if path.suffix == '.txt' or path.suffix == '.md':
                with open(path, 'r', encoding='utf-8') as f:
                    texts.append(f.read())
            elif path.suffix == '.docx':
                try:
                    from docx import Document
                    doc = Document(str(path))
                    text = '\n'.join([p.text for p in doc.paragraphs if p.text.strip()])
                    texts.append(text)
                except Exception as e:
                    print(f"[错误] 读取docx失败 {path}: {e}")
            else:
                print(f"[跳过] 不支持的文件格式: {path.suffix}")
    
    if not texts:
        raise ValueError("没有成功读取任何讲话稿文本")
    
    extractor = StyleExtractor()
    fingerprint = extractor.analyze(texts, material=material)
    output_path = extractor.generate_profile_md(fingerprint, leader_name)
    # Keep machine-readable metadata next to dynamically extracted profiles.
    # The Markdown is for people; a later invocation with only ``--style``
    # needs the structured ``style_mode`` to enforce the material guard.
    # Write this sidecar only for dynamic extraction so the bundled presets
    # remain single-source and unchanged.
    if material:
        output_path = Path(output_path)
        output_path.with_suffix(".json").write_text(
            json.dumps(fingerprint, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    
    return fingerprint, output_path


def main():
    """命令行入口"""
    import argparse
    
    parser = argparse.ArgumentParser(description='动态风格提取器')
    parser.add_argument('files', nargs='+', help='历史讲话稿文件路径（支持.txt/.md/.docx）')
    parser.add_argument('--name', '-n', required=True, help='领导姓名')
    parser.add_argument('--output', '-o', help='输出路径（默认保存到style_profiles目录）')
    
    args = parser.parse_args()
    
    try:
        fingerprint, output_path = extract_style_from_files(args.files, args.name)
        print(f"\n风格指纹生成完成!")
        print(f"领导: {args.name}")
        print(f"输出文件: {output_path}")
        print(f"\n分析结果:")
        print(f"  主导语气: {fingerprint['dominant_tone']}")
        print(f"  平均句长: {fingerprint['sentence_stats']['avg_length']}字")
        print(f"  高频金句: {list(fingerprint['jinju_frequency'].keys())[:3]}")
        print(f"\n[提示] 本指纹由AI自动提取，使用前请人工复核语气描述和适用场景。")
        
    except Exception as e:
        print(f"[错误] {e}")
        return 1
    
    return 0


if __name__ == '__main__':
    sys.exit(main())
