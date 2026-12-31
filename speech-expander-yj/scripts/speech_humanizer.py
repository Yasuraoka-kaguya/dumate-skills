#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
演讲稿AI痕迹消除器 (Speech Humanizer)

功能：
1. 检测并消除24种AI写作痕迹
2. 增强山西云时代化语言特征（术语密度、句式节奏、政治密度）
3. 金句自然植入（根据风格档案在合适位置插入标志性表达）
4. 段落节奏优化（长短句交替、语气转换、避免机械感）

用法:
    python3 speech_humanizer.py \
        --input <speech.md> \
        --style-profile <profile.json> \
        --output <humanized.md>
"""

import re
import json
import argparse
from pathlib import Path
from typing import Dict, List, Tuple, Optional

# 中文 Windows 下 stdout 重定向时 cp936 编不了 •、✅ 这类字符，放宽错误处理避免崩
import sys as _sys
for _stream in (_sys.stdout, _sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass


# === 第一层：AI模式检测词表 ===

# 一级AI词汇（高暴露词，必须消除）
TIER1_WORDS = [
    'delve', 'tapestry', 'vibrant', 'crucial', 'comprehensive', 'meticulous',
    'embark', 'robust', 'seamless', 'groundbreaking', 'leverage', 'synergy',
    'transformative', 'paramount', 'multifaceted', 'myriad', 'cornerstone',
    'reimagine', 'empower', 'catalyst', 'invaluable', 'bustling', 'nestled', 'realm',
    '深入探讨', '全面展示', '重要举措', '关键领域', '深度挖掘', '广泛覆盖',
    ' tapestry', ' vibrant', ' delve'
]

# 二级AI词汇（在密度过高时替换）
TIER2_WORDS = [
    'furthermore', 'moreover', 'paradigm', 'holistic', 'utilize', 'facilitate',
    'nuanced', 'illuminate', 'encompasses', 'catalyze', 'proactive', 'ubiquitous',
    'quintessential',
    '此外', '而且', '范式', '整体', '促进', '催化', '主动'
]

# AI短语模板
AI_PHRASES = [
    "In today's digital age", "It is worth noting", "plays a crucial role",
    "serves as a testament", "in the realm of", "delve into",
    "harness the power of", "embark on a journey", "without further ado",
    "在当今时代", "值得注意的是", "发挥重要作用", "在...领域",
    "深入探讨", "充分利用", "开启征程", "不言而喻"
]

# 填充词和空洞表达
FILLER_PHRASES = [
    ("In order to", "to"),
    ("Due to the fact that", "because"),
    ("At this point in time", "now"),
    ("It is important to note that", ""),
    ("The future looks bright", ""),
    ("Exciting times lie ahead", ""),
    ("In order to", "为了"),
    ("Due to the fact that", "因为"),
    ("It is worth mentioning", "值得一提的是"),
]


# === 第二层：山西云时代文风增强规则 ===

# 术语替换表（AI通用词 → 山西云时代专用词）
TERM_REPLACEMENTS = {
    '深入分析': '系统研判',
    '重要工作': '重点任务',
    '关键问题': '突出问题',
    '解决方案': '工作举措',
    '优化提升': '提质增效',
    '全面检查': '对标对表',
    '积极推进': '狠抓落实',
    '加强管理': '精益管理',
    '有效防范': '风险防控',
    '充分利用': '深度应用',
    '创新发展': '创新驱动',
    '数字技术': '数智技术',
    '人工智能': '昆仑大模型',
    '数据管理': '数据治理',
    '安全保障': '安全屏障',
    '协同合作': '协同联动',
    '高效推进': '挂图作战',
    '定期汇报': '节点控制',
    '现场指导': '现场办公',
    '基层调研': '一线调研',
}

# 句式节奏优化规则
RHYTHM_RULES = {
    # 检测连续长句（>80字），插入短句打断
    'long_sentence_threshold': 80,
    'max_consecutive_long': 2,
    
    # 检测连续排比句，避免过度整齐
    'parallelism_threshold': 3,
    'parallelism_variation': True,  # 在排比后插入变化句式
    
    # 语气转换标记
    'tone_markers': {
        'transition_soft': ['总的来说', '回过头来看', '实事求是地说'],
        'transition_hard': ['但是', '必须清醒认识到', '对照要求'],
        'call_to_action': ['让我们', '同志们', '为此'],
    }
}


# === 第三层：金句自然植入引擎 ===

class GoldenSentenceInjector:
    """金句自然植入器 - 在合适位置插入标志性表达"""
    
    def __init__(self, style_profile: Optional[Dict] = None):
        self.profile = style_profile or {}
        self.golden_templates = self._load_templates()
    
    def _load_templates(self) -> Dict[str, List[str]]:
        """加载金句模板库"""
        # 从风格档案中提取
        profile_templates = self.profile.get('rhetoric_style', {}).get(
            'golden_sentence_templates', [])
        
        # 默认山西云时代金句库
        default_templates = {
            'opening': [
                '为深入贯彻...精神，推动...落实落地',
                '根据会议安排，我代表...作简要汇报',
                '很荣幸参加本次...会议，刚才听了...',
            ],
            'transition': [
                '在...指引下，取得...成效',
                '坚持...导向，以...标准检验成效',
                '对照...要求，我们清醒认识到...',
            ],
            'deployment': [
                '一要...；二要...；三要...',
                '压紧压实责任，...',
                '强化组织保障，...',
            ],
            'closing': [
                '让我们...，为...贡献力量',
                '站在新起点，面对新征程...',
                '谢谢大家',
            ],
        }
        
        return default_templates
    
    def inject(self, text: str, section: str) -> str:
        """
        在指定段落中自然植入金句
        
        Args:
            text: 段落文本
            section: 段落类型 (opening/transition/deployment/closing)
        """
        if section not in self.golden_templates:
            return text
        
        templates = self.golden_templates[section]
        
        # 如果段落较短且没有金句特征，在最后一句前植入
        if len(text) < 200 and not self._has_golden_marker(text):
            # 找到最后一个句号前的位置
            last_period = text.rfind('。')
            if last_period > 0:
                # 随机选择一个模板（简化版：选第一个）
                template = templates[0]
                text = text[:last_period] + '。' + template + text[last_period:]
        
        return text
    
    def _has_golden_marker(self, text: str) -> bool:
        """检测是否已有金句特征"""
        markers = ['让我们', '同志们', '为...贡献力量', '站在新起点']
        return any(marker in text for marker in markers)


# === 第四层：AI痕迹消除器 ===

class AI_ArtifactRemover:
    """AI痕迹消除器"""
    
    def __init__(self):
        self.tier1_pattern = re.compile(
            r'\b(' + '|'.join(map(re.escape, TIER1_WORDS)) + r')\b',
            re.IGNORECASE
        )
        self.ai_phrase_pattern = re.compile(
            r'(' + '|'.join(map(re.escape, AI_PHRASES)) + r')',
            re.IGNORECASE
        )
    
    def remove(self, text: str) -> Tuple[str, List[str]]:
        """
        消除AI痕迹
        
        Returns:
            (清理后的文本, 修改记录列表)
        """
        changes = []
        original = text
        
        # Step 1: 消除一级AI词汇
        for word in TIER1_WORDS:
            if word in text:
                count = text.count(word)
                # 根据上下文替换为更自然的表达
                text = self._replace_ai_word(text, word)
                changes.append(f"替换AI词汇 '{word}' ({count}处)")
        
        # Step 2: 消除AI短语模板
        for phrase in AI_PHRASES:
            if phrase in text:
                text = text.replace(phrase, '')
                changes.append(f"删除AI短语 '{phrase}'")
        
        # Step 3: 消除填充词
        for filler, replacement in FILLER_PHRASES:
            if filler in text:
                text = text.replace(filler, replacement)
                changes.append(f"简化填充表达 '{filler}' → '{replacement}'")
        
        # Step 4: 消除过度整齐的结构
        text = self._break_mechanical_patterns(text)
        
        return text, changes
    
    def _replace_ai_word(self, text: str, word: str) -> str:
        """根据上下文替换AI词汇"""
        # 简化的替换逻辑：直接删除或用通用词替代
        # 实际应用中可以更智能
        replacements = {
            '深入探讨': '研究',
            '全面展示': '体现',
            '重要举措': '措施',
            '关键领域': '重点',
        }
        replacement = replacements.get(word, '')
        return text.replace(word, replacement)
    
    def _break_mechanical_patterns(self, text: str) -> str:
        """打破机械化的句式模式"""
        # 检测连续"坚持..."排比并插入变化
        lines = text.split('\n')
        result = []
        consecutive_parallel = 0
        
        for i, line in enumerate(lines):
            if re.match(r'^坚持.+?，', line):
                consecutive_parallel += 1
                if consecutive_parallel >= 3:
                    # 插入一个变化句式
                    result.append('在此基础上，我们还要看到...')
                    consecutive_parallel = 0
            else:
                consecutive_parallel = 0
            result.append(line)
        
        return '\n'.join(result)


# === 第五层：段落节奏优化器 ===

class RhythmOptimizer:
    """段落节奏优化器"""
    
    def optimize(self, text: str, style_profile: Optional[Dict] = None) -> Tuple[str, List[str]]:
        """
        优化段落节奏
        
        Returns:
            (优化后的文本, 优化记录)
        """
        changes = []
        paragraphs = text.split('\n\n')
        optimized = []
        
        for i, para in enumerate(paragraphs):
            if not para.strip():
                optimized.append(para)
                continue
            
            # 检测连续长句
            sentences = re.split(r'[。！？]', para)
            long_sentence_count = sum(1 for s in sentences if len(s) > 80)
            
            if long_sentence_count >= 3:
                # 拆分长句
                para = self._split_long_sentences(para)
                changes.append(f"段落{i+1}: 拆分{long_sentence_count}个长句")
            
            # 检测连续排比
            if self._has_excessive_parallelism(para):
                para = self._add_variation(para)
                changes.append(f"段落{i+1}: 添加句式变化，避免排比过度")
            
            # 添加语气转换标记（在段落之间）
            if i > 0 and i % 3 == 0:
                para = self._add_tone_transition(para)
            
            optimized.append(para)
        
        return '\n\n'.join(optimized), changes
    
    def _split_long_sentences(self, text: str) -> str:
        """拆分过长的句子"""
        sentences = re.split(r'([。！？])', text)
        result = []
        
        for i in range(0, len(sentences)-1, 2):
            sentence = sentences[i]
            punctuation = sentences[i+1] if i+1 < len(sentences) else ''
            
            if len(sentence) > 80:
                # 在逗号处拆分
                parts = sentence.split('，')
                if len(parts) >= 2:
                    # 前半句 + 后半句（添加过渡词）
                    mid = len(parts) // 2
                    first_half = '，'.join(parts[:mid]) + '。'
                    second_half = '在此基础上，' + '，'.join(parts[mid:])
                    result.append(first_half)
                    result.append(second_half)
                else:
                    result.append(sentence + punctuation)
            else:
                result.append(sentence + punctuation)
        
        return ''.join(result)
    
    def _has_excessive_parallelism(self, text: str) -> bool:
        """检测过度排比"""
        patterns = [
            r'(坚持|强化|推进|落实).{3,20}，',
            r'(一是|二是|三是|四是).{3,30}',
        ]
        count = sum(len(re.findall(p, text)) for p in patterns)
        return count >= 5
    
    def _add_variation(self, text: str) -> str:
        """在排比后添加变化句式"""
        # 在排比段落后插入一个转折句
        variation_phrases = [
            '当然，我们也要看到，',
            '需要指出的是，',
            '从另一面看，',
        ]
        # 简化：在最后一个排比句后添加
        return text + '\n' + variation_phrases[0]
    
    def _add_tone_transition(self, text: str) -> str:
        """添加语气转换标记"""
        # 根据内容判断使用软过渡还是硬过渡
        if '问题' in text or '差距' in text:
            return '但是，' + text
        else:
            return '总的来说，' + text


# === 主控类 ===

class SpeechHumanizer:
    """演讲稿AI痕迹消除器主控"""
    
    def __init__(self, style_profile_path: Optional[str] = None):
        self.profile = None
        if style_profile_path:
            self._load_profile(style_profile_path)
        
        self.remover = AI_ArtifactRemover()
        self.injector = GoldenSentenceInjector(self.profile)
        self.rhythm_optimizer = RhythmOptimizer()
    
    def _load_profile(self, path: str):
        """加载风格档案"""
        try:
            with open(path, 'r', encoding='utf-8') as f:
                self.profile = json.load(f)
        except Exception as e:
            print(f"Warning: Could not load style profile: {e}", file=sys.stderr)
            self.profile = {}
    
    def humanize(self, text: str, section_type: Optional[str] = None) -> Dict:
        """
        对演讲稿进行AI痕迹消除和文风增强
        
        Args:
            text: 原始演讲稿文本
            section_type: 段落类型（用于金句植入）
        
        Returns:
            {
                'original': 原文本,
                'humanized': 处理后文本,
                'changes': 修改记录,
                'ai_score_before': 处理前AI痕迹分数(0-100),
                'ai_score_after': 处理后AI痕迹分数(0-100),
            }
        """
        changes = []
        
        # Step 1: 消除AI痕迹
        cleaned_text, removal_changes = self.remover.remove(text)
        changes.extend(removal_changes)
        
        # Step 2: 术语替换（AI通用词→山西云时代专用词）
        cleaned_text, term_changes = self._replace_terms(cleaned_text)
        changes.extend(term_changes)
        
        # Step 3: 金句自然植入
        if section_type:
            cleaned_text = self.injector.inject(cleaned_text, section_type)
            changes.append(f"植入{section_type}类型金句")
        
        # Step 4: 段落节奏优化
        optimized_text, rhythm_changes = self.rhythm_optimizer.optimize(cleaned_text, self.profile)
        changes.extend(rhythm_changes)
        
        # Step 5: 计算AI痕迹分数
        ai_score_before = self._calculate_ai_score(text)
        ai_score_after = self._calculate_ai_score(optimized_text)
        
        return {
            'original': text,
            'humanized': optimized_text,
            'changes': changes,
            'ai_score_before': ai_score_before,
            'ai_score_after': ai_score_after,
            'improvement': ai_score_before - ai_score_after,
        }
    
    def _replace_terms(self, text: str) -> Tuple[str, List[str]]:
        """替换术语"""
        changes = []
        for old, new in TERM_REPLACEMENTS.items():
            if old in text:
                count = text.count(old)
                text = text.replace(old, new)
                changes.append(f"术语替换: '{old}' → '{new}' ({count}处)")
        return text, changes
    
    def _calculate_ai_score(self, text: str) -> int:
        """
        计算AI痕迹分数（0-100，越高越像AI）
        
        评分维度：
        1. AI词汇密度（40分）
        2. 句式均匀度（30分）
        3. 填充词密度（30分）
        """
        score = 0
        
        # 1. AI词汇密度
        ai_word_count = sum(1 for word in TIER1_WORDS + TIER2_WORDS if word in text)
        word_count = len(text)
        density = ai_word_count / word_count * 1000 if word_count > 0 else 0
        score += min(40, int(density * 10))
        
        # 2. 句式均匀度（检测句子长度变异系数）
        sentences = re.split(r'[。！？]', text)
        lengths = [len(s) for s in sentences if s.strip()]
        if len(lengths) > 1:
            avg = sum(lengths) / len(lengths)
            variance = sum((l - avg) ** 2 for l in lengths) / len(lengths)
            std = variance ** 0.5
            cv = std / avg if avg > 0 else 0
            # CV越低（越均匀）越像AI
            uniformity_score = max(0, 30 - int(cv * 100))
            score += uniformity_score
        
        # 3. 填充词密度
        filler_count = sum(1 for filler, _ in FILLER_PHRASES if filler in text)
        score += min(30, filler_count * 5)
        
        return min(100, score)


def main():
    parser = argparse.ArgumentParser(description='演讲稿AI痕迹消除器')
    parser.add_argument('--input', '-i', required=True, help='输入文件路径(.md)')
    parser.add_argument('--style-profile', '-p', help='风格档案路径(.json)')
    parser.add_argument('--section', '-s', help='段落类型 (opening/transition/deployment/closing)')
    parser.add_argument('--output', '-o', required=True, help='输出文件路径(.md)')
    
    args = parser.parse_args()
    
    # 读取输入
    with open(args.input, 'r', encoding='utf-8') as f:
        text = f.read()
    
    # 初始化humanizer
    humanizer = SpeechHumanizer(args.style_profile)
    
    # 处理
    result = humanizer.humanize(text, args.section)
    
    # 保存输出
    with open(args.output, 'w', encoding='utf-8') as f:
        f.write(result['humanized'])
    
    # 打印报告
    print("=" * 60)
    print("AI痕迹消除报告")
    print("=" * 60)
    print(f"AI痕迹分数: {result['ai_score_before']} → {result['ai_score_after']} (降低{result['improvement']}分)")
    print(f"\n修改记录 ({len(result['changes'])}项):")
    for change in result['changes']:
        print(f"  • {change}")
    print("=" * 60)
    print(f"输出已保存: {args.output}")


if __name__ == '__main__':
    main()
