# -*- coding: utf-8 -*-
"""
领导讲话/汇报材料智能扩写助手 - 主入口脚本
  版本: v1.7.0-yj（新增材料型签约致辞 address_material、云时代 yunc preset、material 质检与扩维风格指标）
  设计方法: 物理拆解法 + 抽象阶梯法 + 逆向检查清单 + 人机协同-偏好考古/语境缺口识别

  新增功能（v1.4.0引入，v1.4.2修复）:
  1. 山西云时代行业Preset（yunc_preset.json，sxysd 为兼容别名，sxysd_preset.json 仅作旧安装回退）- 业务词汇、部署结构、数据边界与协同要求
  2. 领导个人画像系统（references/style_profiles/）- 三层风格架构Layer 3落地，路径A样本分析/路径B描述引导
  3. Phase 5.5生成后审查 - 3类不确定点标注（风格匹配/政治表述/数据引用），SI-E01中断强制确认
  4. post_review和leader_profile参数 - CLI/API双入口支持

  v1.3.0已有功能:
1. 独立数据格式化器（data_formatter.py）- 数字→文字/百分比→正式表述/金额→大写
2. 图片OCR前置处理（ocr_processor.py）- 手写/扫描图片→结构化提纲（百度API）
3. 语音转写前置处理（voice_processor.py）- 百度语音API框架+降级引导

v1.1.0已有功能:
1. 动态风格提取（style_extractor.py）- 支持任意领导历史讲话稿分析
2. 同稿多风格混合（slot_styles参数）- 槽位级风格切换
3. 多版本对比生成（multi_version参数）- 严肃/温和/激励三版
4. 返工率追踪闭环（feedback_collector.py）- 产物末尾附加反馈区
"""

import os
import sys
import json
import re
import argparse
import datetime
from pathlib import Path

# 中文 Windows 默认用 cp936 写 stdout；重定向到文件时遇到 ✅⚠️ 这类字符会 UnicodeEncodeError。
# 这里只放宽错误处理（不换编码），避免脚本因为一个符号崩溃。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass

# 技能根目录
SKILL_ROOT = Path(__file__).parent.parent
REFERENCES_DIR = SKILL_ROOT / "references"
TEMPLATES_DIR = REFERENCES_DIR / "templates"
STYLE_DIR = REFERENCES_DIR / "style_profiles"
SCRIPTS_DIR = SKILL_ROOT / "scripts"
CONFIG_PATH = SKILL_ROOT / "config.json"

# 导入v1.1.0模块
sys.path.insert(0, str(SCRIPTS_DIR))
from prompt_builder import build_expansion_prompt as _shared_build_expansion_prompt
from prompt_builder import load_template as _shared_load_template
from prompt_builder import normalize_speech_type, normalize_style_tone, STYLE_TONE_TO_SPEECH_TYPE
from prompt_builder import load_reference_draft as _shared_load_reference_draft
from style_resolver import LAYER1_PARAMETERS, resolve_style_layers

try:
    from style_extractor import StyleExtractor, extract_style_from_files
    from multi_version_generator import MultiVersionGenerator
    from feedback_collector import FeedbackCollector
except ImportError as e:
    print(f"[警告] 部分v1.1.0模块加载失败: {e}")
    StyleExtractor = None
    MultiVersionGenerator = None
    FeedbackCollector = None

# 导入v1.2.0模块
try:
    from data_formatter import DataFormatter, format_data_in_text
except ImportError as e:
    print(f"[警告] data_formatter加载失败: {e}")
    DataFormatter = None
    format_data_in_text = None

# 导入v1.3.0适配器模块
try:
    from config_manager import load_config, validate_config, get_config_guide
    from speech_adapters import (
        SpeechToTextAdapter, BaiduSpeechAdapter, WhisperSpeechAdapter,
        FrameOnlySpeechAdapter, get_speech_adapter, process_voice_input as _process_voice
    )
    from ocr_adapters import (
        OcrAdapter, BaiduOcrAdapter, TesseractOcrAdapter,
        FrameOnlyOcrAdapter, get_ocr_adapter, process_image_input as _process_image
    )
except ImportError as e:
    print(f"[警告] 适配器模块加载失败: {e}")
    load_config = None
    validate_config = None
    get_config_guide = None
    SpeechToTextAdapter = None
    BaiduSpeechAdapter = None
    WhisperSpeechAdapter = None
    FrameOnlySpeechAdapter = None
    get_speech_adapter = None
    _process_voice = None
    OcrAdapter = None
    BaiduOcrAdapter = None
    TesseractOcrAdapter = None
    FrameOnlyOcrAdapter = None
    get_ocr_adapter = None
    _process_image = None

# 导入v1.4.4(P2-1)输入校验模块
try:
    from input_sanitizer import check_file_size, check_outline_size, MAX_FILE_SIZES
except ImportError as e:
    print(f"[警告] input_sanitizer加载失败: {e}")
    check_file_size = None
    check_outline_size = None
    MAX_FILE_SIZES = {}

# 导入v1.4.4(P2-2)创新度评估模块
try:
    from novelty_checker import evaluate_novelty, detect_cliches
except ImportError as e:
    print(f"[警告] novelty_checker加载失败: {e}")
    evaluate_novelty = None
    detect_cliches = None

# 导入v1.4.4(P2-4/P2-5)可靠性模块（断点续写 + 历史版本备份）
try:
    from reliability import (
        save_checkpoint, load_latest_checkpoint, list_checkpoints,
        save_version_history, list_version_history, build_speech_key,
        cleanup_expired_history
    )
except ImportError as e:
    print(f"[警告] reliability加载失败: {e}")
    save_checkpoint = None
    load_latest_checkpoint = None
    list_checkpoints = None
    save_version_history = None
    list_version_history = None
    build_speech_key = None
    cleanup_expired_history = None


_LAST_STYLE_META = {
    'format': '', 'path': '', 'data': None, 'fallback': False,
    # v1.5.4: 记录实际解析到的档案名/模式，供 style_profile_used 如实回报
    'style_name': '', 'style_mode': '',
}

BUILTIN_GENERIC_MD = """# 通用风格

## 身份标识
**风格名称**: generic

## 核心气质
**"中性、先结果后原因"**

## 语言特征
- 数字只使用用户给出的数字
"""

SLOT_KEYWORDS = {
    '开场白': ['开场', '同志们', '会议目的', '会议背景', '召开', '首先', '导语'],
    '成绩回顾': ['成绩', '成效', '成果', '完成情况', '回顾', '进展', '产量', '业绩', '增长', '突破'],
    '问题分析': ['问题', '差距', '不足', '短板', '风险', '原因', '薄弱', '挑战'],
    '下一步部署': ['下一步', '下步', '部署', '安排', '四季度', '下半年', '重点工作', '推进', '落实'],
    '结束语': ['结尾', '表态', '谢谢', '收束', '信心', '决心'],
    '形势分析': ['形势', '铜价', '市场价', '加工费', '趋势', '环境', '机遇', '挑战'],
    '目标号召': ['目标', '号召', '愿景', '方向', '奋斗'],
    '任务分解': ['任务', '举措', '措施', '行动', '抓好', '推进'],
    '激励结尾': ['激励', '鼓劲', '动员', '士气', '奋斗'],
    '背景说明': ['背景', '依据', '目的', '形势', '缘由'],
    '责任明确': ['责任', '责任主体', '牵头', '落实单位', '分工'],
    '时限要求': ['时限', '节点', '截止', '时间表', '进度', '期限'],
    '保障措施': ['保障', '支撑', '资源', '机制', '组织保障'],
    '工作进展': ['进展', '完成情况', '工作成效', '阶段成果', '已完成'],
    '存在问题': ['问题', '差距', '不足', '短板', '困难'],
    '需协调事项': ['协调', '支持', '请示', '协同', '需要帮助'],
    '表态承诺': ['表态', '承诺', '保证', '确保', '落实到位'],
    '感谢肯定': ['感谢', '致谢', '肯定', '支持帮助'],
    '合作回顾': ['合作', '回顾', '协作', '携手', '交流'],
    '未来展望': ['展望', '未来', '前景', '期待', '共赢'],
    '祝福结尾': ['祝福', '谢谢', '祝愿', '美好'],
    '开场': ['开场', '仪式', '欢迎', '感谢', '致辞'],
    '政策依据': ['政策', '文件', '印发', '意见', '方案', '办法', '条例', '通知', '依据'],
    '双方情况与前期进展': ['学校', '学院', '专业', '师资', '试点', '荣誉', '企业', '平台', '主业', '对接', '调研', '进展', '纪要'],
    '下一步合作清单与机制保障': ['下一步', '合作', '清单', '机制', '联席', '任务', '推进', '实训', '课程', '攻关', '转化'],
    '原则表态与简短祝语': ['原则', '承诺', '祝愿', '祝', '谢谢', '顺利'],
}

DEFAULT_SLOTS = {
    'summary': ['开场白', '成绩回顾', '问题分析', '下一步部署', '结束语'],
    'mobilize': ['开场白', '形势分析', '目标号召', '任务分解', '激励结尾'],
    'deploy': ['开场白', '背景说明', '任务分解', '责任明确', '时限要求', '保障措施'],
    'report_up': ['开场白', '工作进展', '存在问题', '需协调事项', '表态承诺'],
    'address': ['开场白', '感谢肯定', '合作回顾', '未来展望', '祝福结尾'],
    'address_material': ['开场', '政策依据', '双方情况与前期进展', '下一步合作清单与机制保障', '原则表态与简短祝语'],
}


def _style_settings():
    """读取 style 配置；文件缺失/损坏时返回空 dict，由调用方使用内置默认值。"""
    if not load_config:
        return {}
    try:
        cfg = load_config(str(CONFIG_PATH))
        return dict(cfg.get('style', {}) or {})
    except Exception:
        return {}


def _custom_style_dir():
    """读取配置里的自定义风格目录。读不到就返回空字符串。"""
    return _style_settings().get('custom_presets_dir', '') or ""


def _material_quality_report(content):
    """对 address_material 正文执行结构与文体校验；返回可序列化报告。"""
    from quality_checker import (
        DEFAULT_CHECKLIST, check_structure, check_style,
    )
    from rhetoric_metrics import prose_paragraphs
    paras = [{'index': i, 'text': text}
             for i, text in enumerate(prose_paragraphs(content), 1)]
    structure = check_structure(
        paras, DEFAULT_CHECKLIST.get('structure', {}), style_mode='material')
    style = check_style(
        paras, DEFAULT_CHECKLIST.get('style', {}), style_profile=None,
        style_mode='material')
    return {
        'style_mode': 'material',
        'paragraph_count': len(paras),
        'structure': structure,
        'style': style,
        'rhetoric_issues': list((style.get('rhetoric_metrics') or {}).get('issues', [])),
        'rhetoric_metrics_summary': (style.get('rhetoric_metrics') or {}).get('metrics_summary', ''),
    }


def _style_candidates(style_name):
    """同一个名字可能是 md、json，或带 _profile / leader_ 前缀。"""
    name = style_name or "generic"
    aliases = [name]
    if name.endswith('_profile'):
        aliases.append(name[:-8])
    else:
        aliases.append(name + '_profile')
    dirs = []
    custom = _custom_style_dir()
    if custom:
        dirs.append(Path(custom))
    dirs.append(STYLE_DIR)
    paths = []
    for folder in dirs:
        for alias in aliases:
            paths.append(folder / f"{alias}.md")
            paths.append(folder / f"{alias}.json")
            paths.append(folder / f"leader_{alias}.json")
    return paths


def _json_profile_to_markdown(data):
    """把 JSON 档案转成入口原本要解析的 Markdown 段落。"""
    tone = (data.get('tone_profile') or {}).get('dominant_tone')
    if not tone:
        tone = (data.get('style_overrides') or {}).get('tone') or ''
    words = (data.get('vocabulary_fingerprint') or {}).get('high_freq_words') or []
    name = data.get('leader_name') or data.get('profile_id') or ''
    return (
        f"# 风格指纹：{name}\n\n"
        f"## 身份标识\n**风格名称**: {name}\n\n"
        f"## 核心气质\n**\"{tone}\"**\n\n"
        f"## 语言特征\n高频词：{'、'.join(words[:12])}\n"
    )


def load_style_profile(style_name, leader_profile_id=None):
    """加载风格。Markdown 和 JSON 都可以。找不到时用 generic，不再因缺文件中断。"""
    global _LAST_STYLE_META
    resolved = resolve_style_layers(
        style_name,
        leader_profile_id,
        skill_root=SKILL_ROOT,
        custom_profile_dir=_custom_style_dir(),
    )
    _LAST_STYLE_META = {
        'format': resolved.get('profile_format', 'builtin'),
        'path': resolved.get('profile_path', ''),
        'data': resolved.get('profile_data'),
        'fallback': resolved.get('profile_fallback', False),
        'style_name': resolved.get('style_name', ''),
        'style_mode': resolved.get('style_mode', ''),
    }
    return resolved.get('profile_text') or BUILTIN_GENERIC_MD


def list_available_styles():
    """列出 md 和 json 风格档案。跳过模板文件。"""
    builtin_styles = []
    custom_styles = []

    def collect(folder):
        names = []
        if not folder or not Path(folder).exists():
            return names
        for path in Path(folder).iterdir():
            if path.suffix.lower() in ('.md', '.json') and not path.name.startswith('_'):
                names.append(path.stem)
        return names

    builtin_styles = collect(STYLE_DIR)
    custom = _custom_style_dir()
    if custom:
        custom_styles = collect(custom)
    return {
        'builtin': sorted(set(builtin_styles)),
        'custom': sorted(set(custom_styles)),
        'all': sorted(set(builtin_styles + custom_styles)),
    }


def _slots_from_template(template_text):
    """从模板里的「槽位N：名称」读取槽位，读不到就返回空列表。"""
    slots = []
    for match in re.finditer(r'槽位\d+[：:]\s*([^\s（(]+)', template_text or ''):
        name = match.group(1).strip()
        if name and name not in slots:
            slots.append(name)
    return slots


def _leader_parameter_overrides(profile):
    """从个人档案取出真正要覆盖到生成参数上的字段。"""
    params = {}
    fingerprint = profile.get('vocabulary_fingerprint') or {}
    if fingerprint.get('high_freq_words'):
        params['high_freq_words'] = fingerprint['high_freq_words'][:12]
    if fingerprint.get('signature_phrases'):
        params['signature_phrases'] = fingerprint['signature_phrases']
    tone = (profile.get('tone_profile') or {}).get('dominant_tone')
    if tone:
        params['tone'] = tone
    deep = profile.get('deep_style_analysis') or {}
    if deep.get('opening_pattern'):
        params['opening_pattern'] = deep['opening_pattern']
    if deep.get('ending_pattern'):
        params['closing_pattern'] = deep['ending_pattern']
    for key, value in (profile.get('style_overrides') or {}).items():
        params[key] = value
    return params


def _find_leader_json(style_name):
    """按名字找领导 JSON。找不到返回 (None, None)。"""
    if not style_name:
        return None, None
    for path in _style_candidates(style_name):
        if path.suffix.lower() == '.json' and path.exists() and not path.name.startswith('_'):
            with open(path, 'r', encoding='utf-8') as handle:
                return json.load(handle), path
    return None, None


def merge_style_layers(preset_name, leader_profile_id=None):
    """Shared three-layer resolver; generic does not implicitly load SXYSd."""
    return resolve_style_layers(
        preset_name,
        leader_profile_id,
        skill_root=SKILL_ROOT,
        custom_profile_dir=_custom_style_dir(),
    )

def load_template(template_name):
    """加载讲话类型模板"""
    return _shared_load_template(template_name)


def analyze_outline(outline_text):
    """解析手写提纲，提取结构化要点"""
    lines = [line.strip() for line in outline_text.split('\n') if line.strip()]
    
    structured = []
    for i, line in enumerate(lines):
        if line.startswith(('一、', '二、', '三、', '四、', '五、', '六、')):
            level = 1
        elif line.startswith(('一是', '二是', '三是', '四是', '五是')):
            level = 2
        elif line.startswith(('1.', '2.', '3.', '4.', '5.')):
            level = 2
        else:
            level = 0
        
        structured.append({
            'index': i,
            'text': line,
            'level': level,
            'type': 'heading' if level == 1 else ('subitem' if level == 2 else 'content')
        })
    
    return structured


def safety_check(speaker_role, audience_level, content_items):
    """安全门控：身份-语气匹配检查"""
    warnings = []
    red_flags = []
    
    LEADER_WORDS = ['要求', '部署', '强调', '必须', '坚决', '严肃批评']
    SUBORDINATE_WORDS = ['请求', '恳请', '建议', '希望', '汇报']
    
    for item in content_items:
        text = item['text']
        
        if speaker_role == 'subordinate':
            for word in LEADER_WORDS:
                if word in text:
                    red_flags.append({
                        'type': '越权风险',
                        'text': text[:50],
                        'reason': f'下级身份使用了上级用语"{word}"',
                        'severity': 'high'
                    })
        
        if speaker_role == 'leader':
            for word in SUBORDINATE_WORDS:
                if word in text and '要求' not in text:
                    warnings.append({
                        'type': '语气偏软',
                        'text': text[:50],
                        'reason': f'上级身份使用了请示用语"{word}"',
                        'severity': 'medium'
                    })
    
    if audience_level == 'upward' and speaker_role != 'subordinate':
        for item in content_items:
            text = item['text']
            for word in ['要求', '部署']:
                if word in text:
                    red_flags.append({
                        'type': '语境风险',
                        'text': text[:50],
                        'reason': f'向上汇报场景使用了指令性用语"{word}"',
                        'severity': 'high'
                    })
    
    return {
        'warnings': warnings,
        'red_flags': red_flags,
        'pass': len(red_flags) == 0
    }


def process_voice_input(voice_file_path=None, auto_transcribe=False):
    """
    语音转写前置处理（v1.3.0适配器架构）
    
    v1.3.0: 集成多API适配器，支持百度/Whisper/纯框架三模式
    v1.2.0: 集成VoiceProcessor，支持百度语音API框架+降级引导
    v1.1.0: 基础语音文件检测+转写提示
    
    Args:
        voice_file_path: 语音文件路径（可选）
        auto_transcribe: 是否自动调用API转写（已废弃，由provider配置决定）
         
    Returns:
        dict: {'type': 'text'/'voice'/'error'/'guide', 'content': 文本内容, 'note': 处理说明}
    """
    if voice_file_path:
        # v1.3.0: 使用适配器架构
        if load_config and get_speech_adapter:
            try:
                config = load_config(str(CONFIG_PATH))
                adapter = get_speech_adapter(config.get('speech', {}))
                result = adapter.process(voice_file_path)
                
                if result['type'] == 'success':
                    return {
                        'type': 'text',
                        'content': result.get('raw_text', ''),
                        'structured': result.get('structured', []),
                        'note': f'[语音转写成功] 提供商: {result.get("provider", "unknown")}，识别{result.get("word_count", 0)}字'
                    }
                elif result['type'] == 'guide':
                    return {
                        'type': 'voice',
                        'content': None,
                        'note': result.get('guide', '需要手动转写'),
                        'config_guide': result.get('config_guide', '')
                    }
                elif result['type'] == 'error':
                    return {
                        'type': 'error',
                        'content': None,
                        'note': result.get('error', '语音处理失败'),
                        'config_guide': result.get('config_guide', '')
                    }
            except Exception as e:
                return {
                    'type': 'error',
                    'content': None,
                    'note': f'适配器初始化失败: {str(e)}',
                    'config_guide': get_config_guide() if get_config_guide else ''
                }
        # 降级到旧版逻辑
        if not Path(voice_file_path).exists():
            return {
                'type': 'error',
                'content': None,
                'note': f'语音文件不存在: {voice_file_path}'
            }
        
        return {
            'type': 'voice',
            'content': None,
            'note': (
                f'[语音输入] 检测到语音文件: {voice_file_path}\n'
                '处理流程：\n'
                '  1. 调用语音识别工具（如流会议ASR/百度语音识别）转写为文本\n'
                '  2. 人工校对转写结果（识别准确率约95%，人名/专有名词需核对）\n'
                '  3. 将校对后的文本作为outline参数传入\n'
                '\n建议：重要场合的语音输入，务必人工校对后再生成讲话稿。'
            )
        }
    
    return {
        'type': 'text',
        'content': None,
        'note': '文本输入模式，无需语音转写'
    }


def process_image_input(image_file_path, is_handwriting=False, auto_ocr=False):
    """
    图片OCR前置处理（v1.3.0适配器架构）
    
    将手写/扫描的图片提纲转换为结构化文本。
    v1.3.0: 集成多API适配器，支持百度OCR/Tesseract/纯框架三模式
    v1.2.0: 集成OCRProcessor，支持百度OCR框架+降级引导
    
    Args:
        image_file_path: 图片文件路径
        is_handwriting: 是否为手写体
        auto_ocr: 是否自动调用API识别（已废弃，由provider配置决定）
         
    Returns:
        dict: {'type': 'text'/'error'/'guide', 'content': 文本, 'structured': 结构化数据}
    """
    if image_file_path:
        # v1.3.0: 使用适配器架构
        if load_config and get_ocr_adapter:
            try:
                config = load_config(str(CONFIG_PATH))
                adapter = get_ocr_adapter(config.get('ocr', {}))
                result = adapter.process(image_file_path, is_handwriting)
                
                if result['type'] == 'success':
                    return {
                        'type': 'text',
                        'content': result.get('raw_text', ''),
                        'structured': result.get('structured', []),
                        'note': f'[OCR识别成功] 提供商: {result.get("provider", "unknown")}，识别{result.get("word_count", 0)}字'
                    }
                elif result['type'] == 'guide':
                    return {
                        'type': 'guide',
                        'content': None,
                        'note': result.get('guide', '需要手动识别'),
                        'config_guide': result.get('config_guide', '')
                    }
                elif result['type'] == 'error':
                    return {
                        'type': 'error',
                        'content': None,
                        'note': result.get('error', '图片处理失败'),
                        'config_guide': result.get('config_guide', '')
                    }
            except Exception as e:
                return {
                    'type': 'error',
                    'content': None,
                    'note': f'适配器初始化失败: {str(e)}',
                    'config_guide': get_config_guide() if get_config_guide else ''
                }
        # 降级
        return {
            'type': 'error',
            'content': None,
            'note': 'OCR模块未加载或未提供图片路径'
        }
    
    return {
        'type': 'error',
        'content': None,
        'note': '未提供图片路径'
    }


def format_outline_data(structured_outline):
    """
    数据格式化前置处理（v1.2.0新增）
    
    将提纲中的裸数据（百分比、金额、数量）转换为正式公文表述。
    
    Args:
        structured_outline: analyze_outline()输出的结构化段落列表
         
    Returns:
        格式化后的段落列表 + 格式化报告
    """
    if not DataFormatter:
        return structured_outline, {'enabled': False, 'formatted_count': 0}
    
    formatter = DataFormatter()
    formatted = formatter.batch_format_outline(structured_outline)
    
    report = {
        'enabled': True,
        'total_items': len(structured_outline),
        'formatted_count': sum(1 for item in formatted if item.get('has_data')),
        'formatter_version': '1.4.4',
    }
    
    return formatted, report


def apply_slot_styles(slots, slot_styles_config, default_style):
    """
    槽位级风格混合
    
    v1.1.0新增: 为每个槽位指定不同风格
    
    Args:
        slots: 模板槽位列表
        slot_styles_config: 槽位风格配置，如 {'opening': 'changan', 'review': 'qiaohui', ...}
        default_style: 默认风格（未指定的槽位使用）
        
    Returns:
        list: 每个槽位对应的应用风格
    """
    # 槽位名称到风格配置键的映射
    slot_mapping = {
        '开场白': 'opening',
        '成绩回顾': 'review',
        '问题分析': 'analysis',
        '下一步部署': 'deployment',
        '结束语': 'closing',
        '形势分析': 'analysis',
        '目标号召': 'call_to_action',
        '任务分解': 'tasks',
        '激励结尾': 'closing',
        '背景说明': 'background',
        '责任明确': 'responsibility',
        '时限要求': 'timeline',
        '保障措施': 'support',
        '工作进展': 'progress',
        '存在问题': 'problems',
        '需协调事项': 'coordination',
        '表态承诺': 'commitment',
        '感谢肯定': 'gratitude',
        '合作回顾': 'cooperation',
        '未来展望': 'vision',
        '祝福结尾': 'closing',
    }
    
    applied_styles = []
    for slot in slots:
        slot_key = slot_mapping.get(slot, 'default')
        style = slot_styles_config.get(slot_key, default_style)
        applied_styles.append({
            'slot': slot,
            'style': style,
            'style_loaded': load_style_profile(style)
        })
    
    return applied_styles


def generate_multi_version(params):
    """
    多版本对比生成
    
    v1.1.0新增: 为同一提纲生成3种语气版本
    
    Args:
        params: 标准生成参数
        
    Returns:
        dict: 包含3个版本的生成参数
    """
    if MultiVersionGenerator:
        generator = MultiVersionGenerator()
        versions = generator.generate_versions(
            outline=params.get('outline', ''),
            speech_type=params.get('speech_type', 'summary'),
            speaker_role=params.get('speaker_role', 'leader'),
            audience_level=params.get('audience_level', 'downward'),
            style_profile=params.get('style_profile') or (_style_settings().get('default_preset') or 'yunc'),
            meeting_title=params.get('meeting_title', ''),
            speaker_name=params.get('speaker_name', ''),
            speech_date=params.get('speech_date', ''),
        )
        return {
            'status': 'multi_version_ready',
            'versions': versions,
            'note': '三版参数已生成，请使用LLM完成各版本具体内容扩写'
        }
    else:
        return {
            'status': 'module_not_loaded',
            'versions': {},
            'note': '多版本生成器模块未加载，请检查multi_version_generator.py'
        }


def generate_expansion_plan(structured_outline, template_name, speech_type):
    """按条目语义把提纲放进模板槽位。对不上的才按顺序补进空槽，并标明方法。"""
    template = load_template(template_name)
    slots = _slots_from_template(template) or DEFAULT_SLOTS.get(speech_type, DEFAULT_SLOTS['summary'])
    buckets = {slot: [] for slot in slots}
    methods = {slot: set() for slot in slots}
    current = None
    any_keyword = False
    pending = []

    for item in structured_outline:
        text = item.get('text', '')
        scores = []
        for slot in slots:
            score = sum(1 for word in SLOT_KEYWORDS.get(slot, []) if word in text)
            if score:
                scores.append((score, slot))
        if scores:
            # 同分按模板顺序稳定裁决，避免字符串倒序造成不可解释的槽位跳转。
            slot_order = {slot: index for index, slot in enumerate(slots)}
            scores.sort(key=lambda pair: (-pair[0], slot_order[pair[1]]))
            chosen = scores[0][1]
            current = chosen
            any_keyword = True
            buckets[chosen].append(item)
            methods[chosen].add('keyword')
        elif current is not None and item.get('level') != 1:
            buckets[current].append(item)
            methods[current].add('follow_heading')
        else:
            pending.append(item)

    if pending and not any_keyword:
        for index, item in enumerate(pending):
            chosen = slots[min(index, len(slots) - 1)]
            buckets[chosen].append(item)
            methods[chosen].add('order_fallback')
    elif pending:
        for item in pending:
            empty = next((slot for slot in slots if not buckets[slot]), slots[-1])
            buckets[empty].append(item)
            methods[empty].add('unmatched')

    plan = []
    for slot in slots:
        method = 'empty'
        if methods[slot]:
            method = 'keyword' if 'keyword' in methods[slot] else sorted(methods[slot])[0]
        plan.append({
            'slot': slot,
            'items': buckets[slot],
            'coverage': len(buckets[slot]) > 0,
            'match_method': method,
            'match_basis': '槽位关键词和提纲标题/上下文规则；未匹配项按顺序兜底，需由扩写模型复核语义',
        })
    return plan


def build_expansion_prompt(
    outline, speech_type, style_profile, style_parameters, expansion_plan,
    meeting_title='', meeting_background='', meeting_time='', meeting_location='',
    content_theme='', key_points='', audience_level='downward', length_preference='',
    tone_preference='', special_requirements='', speaker_name='', speech_date='',
    style_profile_text='', original_input='', style_mode='speech', style_tone='',
    reference_draft='', reference_draft_text='',
):
    """Backward-compatible wrapper around the shared prompt builder."""
    return _shared_build_expansion_prompt(
        outline=outline,
        speech_type=speech_type,
        style_profile=style_profile,
        style_parameters=style_parameters,
        expansion_plan=expansion_plan,
        meeting_title=meeting_title,
        meeting_background=meeting_background,
        meeting_time=meeting_time,
        meeting_location=meeting_location,
        content_theme=content_theme,
        key_points=key_points,
        audience_level=audience_level,
        length_preference=length_preference,
        tone_preference=tone_preference,
        special_requirements=special_requirements,
        speaker_name=speaker_name,
        speech_date=speech_date,
        style_profile_text=style_profile_text,
        original_input=original_input,
        style_mode=style_mode,
        style_tone=style_tone,
        reference_draft=reference_draft,
        reference_draft_text=reference_draft_text,
    )


def post_generation_review(result, style_profile, leader_profile_id, speech_type):
    """
    Phase 5.5: 生成后审查（v1.4.0新增 - 人机协同合规核心环节）
    
    扫描生成结果，识别3类不确定点：
    1. 风格匹配不确定点
    2. 政治表述不确定点
    3. 数据引用不确定点
    
    人机协同原则：AI不假装全能，主动标注不确定点由人确认
    """
    uncertainties = {
        'style_match': [],
        'political': [],
        'data_reference': []
    }
    
    # 获取扩写计划中的槽位映射
    expansion_plan = result.get('expansion_plan', [])
    slot_styles_applied = result.get('slot_styles_applied', [])
    
    # 1. 风格匹配不确定点检测
    # 如果使用了领导画像，检查画像与Preset是否存在风格冲突
    if leader_profile_id:
        uncertainties['style_match'].append({
            'type': 'leader_profile_vs_preset',
            'description': f'领导画像 {leader_profile_id} 与Preset {style_profile} 的风格参数可能存在冲突',
            'ai_judgment': '已合并Preset基线 + 画像覆盖',
            'uncertainty_reason': '画像可能基于不同场合的样本提取，当前场合匹配度未经验证',
            'suggestion': '请确认合并后的风格参数是否适应当前会议类型',
            'confidence': 0.65,
            'requires_user_confirmation': True
        })
    
    # 检查槽位级风格混合是否存在不连贯风险
    if slot_styles_applied and len(slot_styles_applied) > 1:
        styles_used = set(s.get('style', '') for s in slot_styles_applied)
        if len(styles_used) > 2:
            uncertainties['style_match'].append({
                'type': 'multi_style_coherence',
                'description': f'槽位级风格混合使用了 {len(styles_used)} 种不同风格',
                'ai_judgment': '已按slot_styles参数分配各槽位风格',
                'uncertainty_reason': '多种风格混合可能导致全文语气不连贯',
                'suggestion': '建议检查相邻槽位的语气衔接是否自然',
                'confidence': 0.70,
                'requires_user_confirmation': False
            })
    
    # 2. 政治表述不确定点检测
    # 政府类Preset可能包含政治表述框架，需标注确认
    political_presets = ['government']
    if style_profile in political_presets or any(
        s.get('style', '') in political_presets for s in slot_styles_applied
    ):
        uncertainties['political'].append({
            'type': 'political_expression_standard',
            'description': '使用了包含标准政治表述框架的Preset',
            'ai_judgment': f'Preset {style_profile} 包含政治站位表述（如"以党的创新理论为指导"）',
            'uncertainty_reason': f'当前会议类型为 {speech_type}，是否必须使用最高层级政治表述需人工判断',
            'suggestion': '若为例会/日常场景，可考虑简化为"深入贯彻集团党组决策部署"',
            'confidence': 0.70,
            'requires_user_confirmation': True  # 政治表述强制确认
        })
    
    # 3. 数据引用不确定点检测
    # v1.4.2: 评价语已从data_formatter.py移除，改为检测裸数据并提示人工确认
    data_formatting = result.get('data_formatting', {})
    if data_formatting.get('enabled') and data_formatting.get('formatted_count', 0) > 0:
        uncertainties['data_reference'].append({
            'type': 'bare_data_detected',
            'description': f'检测到 {data_formatting["formatted_count"]} 项裸数据已做格式转换',
            'ai_judgment': '已将裸数据做纯格式转换（如数字格式化、单位转换），未添加评价语',
            'uncertainty_reason': '裸数据（如87%）缺少评价语境，是否需要添加评估语（如"达到预期"）取决于目标值，而目标值属于领导意图，提纲中不包含',
            'suggestion': '请确认是否需要为裸数据添加评估语境。如需添加，请根据领导实际目标值手动补充',
            'confidence': 0.20,
            'requires_user_confirmation': True  # v1.4.2: 降低置信度，强制人工确认
        })
    
    # 正文审查：没有正文时明确说明报告不能证明正文已检查
    speech_text = result.get('speech_text') or ''
    outline_text = result.get('outline_text') or ''
    body_scanned = bool(speech_text.strip())
    if not body_scanned:
        uncertainties['data_reference'].append({
            'type': 'body_not_scanned',
            'description': '本次没有讲话稿正文',
            'ai_judgment': '审查只看了提纲、风格参数和扩写计划',
            'uncertainty_reason': '没有正文，本报告不能证明正文已经做过这些检查',
            'suggestion': '把写好的正文用 --content 传入后重新审查',
            'confidence': 0.2,
            'requires_user_confirmation': False,
        })
    else:
        speech_nums = set(re.findall(r'\d+(?:\.\d+)?%?', speech_text))
        outline_nums = set(re.findall(r'\d+(?:\.\d+)?%?', outline_text))
        invented = sorted(
            number for number in speech_nums - outline_nums
            if not re.fullmatch(r'20\d{2}', number)
        )
        if invented:
            uncertainties['data_reference'].append({
                'type': 'number_not_in_outline',
                'description': f'正文里有提纲没有的数字：{"、".join(invented[:8])}',
                'ai_judgment': '这些数字没有出现在本次提纲中',
                'uncertainty_reason': '不能据此认为正文已经核对过数据来源',
                'suggestion': '删掉提纲里没有的数字，或改成用户补充的真实数字',
                'confidence': 0.3,
                'requires_user_confirmation': True,
            })
        political_markers = ('党的创新理论', '总书记', '党中央', '党组', '政治站位', '党的建设')
        political_hits = [marker for marker in political_markers if marker in speech_text]
        if political_hits:
            uncertainties['political'].append({
                'type': 'political_expression_in_body',
                'description': f'正文含有需人工复核的政治表述标记：{"、".join(political_hits)}',
                'ai_judgment': f'已在{speech_type}正文中发现候选表述；此扫描只用于提示，不判断表述正确性',
                'uncertainty_reason': f'当前会议类型为 {speech_type}，这些表述是否保留需人工判断',
                'suggestion': '例会可改轻；向上汇报再决定是否保留',
                'confidence': 0.4,
                'requires_user_confirmation': True,
            })

    # 对正文做可解释的覆盖与风格信号扫描；词面命中只作提醒，不等于语义审查。
    body_checks = {
        'non_whitespace_character_count': len(re.findall(r'\S', speech_text)),
        'paragraph_count': sum(1 for line in speech_text.splitlines() if line.strip()),
        'outline_item_coverage': [],
        'style_cue_check': {'available': False, 'expected_count': 0, 'found': []},
        'limitations': ['槽位和风格信号为词面扫描，不能证明语义完整或风格等同；需人工复核。'],
    }
    if body_scanned:
        for slot in expansion_plan:
            for item in slot.get('items', []):
                item_text = item.get('text', '') if isinstance(item, dict) else str(item)
                terms = [
                    token for token in re.findall(r'[\u4e00-\u9fff]{2,}|[A-Za-z][A-Za-z0-9_-]*|\d+(?:\.\d+)?%?', item_text)
                    if len(token) >= 2
                ]
                found_terms = [term for term in terms if term in speech_text]
                covered = bool(found_terms)
                body_checks['outline_item_coverage'].append({
                    'slot': slot.get('slot', ''),
                    'outline_item': item_text[:120],
                    'literal_overlap': covered,
                    'matched_terms': found_terms[:5],
                })

        style_parameters = result.get('style_parameters') or {}
        expected_style_terms = []
        for field in ('high_freq_words', 'signature_phrases'):
            terms = style_parameters.get(field) or []
            if isinstance(terms, str):
                expected_style_terms.append(terms)
            elif isinstance(terms, (list, tuple, set)):
                expected_style_terms.extend(terms)
        expected_style_terms = list(dict.fromkeys(str(term) for term in expected_style_terms if term))
        found_style_terms = [term for term in expected_style_terms if term in speech_text]
        body_checks['style_cue_check'] = {
            'available': bool(expected_style_terms),
            'expected_count': len(expected_style_terms),
            'found': found_style_terms,
            'missing': [term for term in expected_style_terms if term not in speech_text],
        }
        if expected_style_terms and not found_style_terms:
            uncertainties['style_match'].append({
                'type': 'profile_cues_not_found_in_body',
                'description': '正文中未发现画像提供的高频词或标志性表达',
                'ai_judgment': '按画像词面信号扫描未命中；不代表整体风格一定不匹配',
                'uncertainty_reason': '词汇命中不能完整衡量语气、句式和段落节奏',
                'suggestion': '人工检查语气、句长、段落节奏及开篇/结尾是否符合画像',
                'confidence': 0.35,
                'requires_user_confirmation': True,
            })

    # 检查AI推断标记
    expansion_log = result.get('expansion_log', '')
    if isinstance(expansion_log, str) and '[AI' in expansion_log:
        ai_infer_count = expansion_log.count('[AI')
        uncertainties['data_reference'].append({
            'type': 'ai_inferred_content',
            'description': f'扩写日志中发现 {ai_infer_count} 处AI推断标记',
            'ai_judgment': '部分槽位因提纲信息不足，AI进行了推断补充',
            'uncertainty_reason': 'AI推断内容可能不符合领导实际意图',
            'suggestion': '请重点审核[AI推断]标记的段落',
            'confidence': 0.55,
            'requires_user_confirmation': True
        })
    
    return {
        'review_version': '1.5.3',
        'post_review_triggered': True,
        'body_scanned': body_scanned,
        'review_scope': 'speech_text' if body_scanned else 'plan_only',
        'executed': True,  # v1.4.4(P-09): 补全executed字段，与evals E30 verify_fields对齐
        'review_timestamp': datetime.datetime.now().isoformat(),
        'body_checks': body_checks,
        'uncertainties': {
            'style_match_count': len(uncertainties['style_match']),
            'political_count': len(uncertainties['political']),
            'data_count': len(uncertainties['data_reference']),
            'total': sum(len(v) for v in uncertainties.values()),
            'details': uncertainties,
            'high_confidence': [u for u in sum(uncertainties.values(), []) if u['confidence'] >= 0.7],
            'medium_confidence': [u for u in sum(uncertainties.values(), []) if 0.5 <= u['confidence'] < 0.7],
            'low_confidence': [u for u in sum(uncertainties.values(), []) if u['confidence'] < 0.5],
        },
        'collaboration_note': 'AI辅助识别不确定点（维度1-2），人确认是否修改（维度3-6）。政治表述类不确定点无论置信度高低都必须人工确认。',
        'user_confirmation_required': any(
            u['requires_user_confirmation'] for u in sum(uncertainties.values(), [])
        )
    }


def track_leader_profile_merge(leader_profile_id, preset_name):
    """合并领导画像。返回值里的 merged_parameters 是生成时实际使用的参数。"""
    merged = merge_style_layers(preset_name, leader_profile_id)
    merged['collaboration_note'] = '合并结果写入 style_parameters，供扩写使用。政治表述和数字仍由人确认。'
    return merged


def generate_speech(params):
    """主生成函数 - v1.2.0增强版"""
    # 参数解析
    outline = params.get('outline', '')
    speech_type = normalize_speech_type(params.get('speech_type', 'summary'))
    # 文体基调优先于 --type 默认值：同时确定模板、内容规则与质检模式。
    style_tone = normalize_style_tone(params.get('style_tone', ''))
    if style_tone:
        speech_type = STYLE_TONE_TO_SPEECH_TYPE[style_tone]
    material_blocking_errors = []
    speaker_role = params.get('speaker_role', 'leader')
    audience_level = params.get('audience_level', 'downward')
    _style_cfg = _style_settings()
    # 不再硬编码戎劲光：请求未指定时读 config.json 的 style.default_preset。
    style_profile = params.get('style_profile') or _style_cfg.get('default_preset') or 'yunc'
    # material/speech 与 style_resolver 的“来源模式”分开记录，互不覆盖。
    requested_style_mode = str(params.get('style_mode') or 'auto').strip().lower()
    if requested_style_mode not in ('auto', 'material', 'speech'):
        requested_style_mode = 'auto'
    if style_tone:
        content_style_mode = 'material' if style_tone == 'material' else 'speech'
    elif speech_type == 'address_material':
        content_style_mode = 'material'
    elif requested_style_mode in ('material', 'speech'):
        content_style_mode = requested_style_mode
    else:
        content_style_mode = str(_style_cfg.get('mode') or 'speech').strip().lower()
        if content_style_mode not in ('material', 'speech'):
            content_style_mode = 'speech'
    strict_metrics = bool(_style_cfg.get('strict_metrics', True))
    if str(params.get('strict_metrics', '')).strip().lower() in ('false', '0', 'no', 'off'):
        strict_metrics = False
    speaker_name = params.get('speaker_name', '')
    speech_date = params.get('speech_date', '')
    meeting_title = params.get('meeting_title', '')
    auto_level = params.get('auto_level', 'medium')
    reference_draft = str(params.get('reference_draft') or '').strip()
    
    # v1.1.0参数
    voice_file = params.get('voice_file', None)
    slot_styles = params.get('slot_styles', {})
    multi_version = params.get('multi_version', False)
    collect_feedback = params.get('collect_feedback', True)
    dynamic_style_files = params.get('dynamic_style_files', [])
    
    # v1.2.0新增参数
    image_file = params.get('image_file', None)
    is_handwriting = params.get('is_handwriting', False)
    auto_transcribe = params.get('auto_transcribe', False)
    auto_ocr = params.get('auto_ocr', False)
    enable_data_format = params.get('enable_data_format', True)
    
    # v1.4.0新增参数
    leader_profile_id = params.get('leader_profile', None)
    post_review_enabled = params.get('post_review', True)
    
    # === Phase -1: 输入校验（v1.4.4 P2-1新增，防止DoS与异常输入）===
    input_validation = {'passed': True, 'violations': []}
    if check_outline_size:
        ok, msg = check_outline_size(outline)
        if not ok:
            input_validation['passed'] = False
            input_validation['violations'].append(msg)
    if check_file_size:
        for kind, path in (('image', image_file), ('audio', voice_file)):
            if not path:
                continue
            ok, msg = check_file_size(path, kind)
            if not ok:
                input_validation['passed'] = False
                input_validation['violations'].append(msg)
    if not input_validation['passed']:
        result = {
            'version': '1.7.0-yj',
            'status': 'blocked',
            'input_validation': input_validation,
            'notes': ['[v1.4.4输入校验] ' + v for v in input_validation['violations']],
        }
        return result
    
    result = {
        'version': '1.7.0-yj',
        'status': 'prepared',
        'parameters': {
            'speech_type': speech_type,
            'speaker_role': speaker_role,
            'audience_level': audience_level,
            'style_profile': style_profile,
            'style_mode': content_style_mode,
            'style_tone': style_tone,
            'reference_draft': reference_draft,
            'strict_metrics': strict_metrics,
            'auto_level': auto_level,
            'multi_version': multi_version,
            'slot_styles_enabled': bool(slot_styles),
            'voice_input': bool(voice_file),
            'image_input': bool(image_file),
            'data_format_enabled': enable_data_format,
            'collect_feedback': collect_feedback,
            'leader_profile': leader_profile_id,
            'post_review': post_review_enabled,
            'confirm_review': bool(params.get('confirm_review', False)),
            'content_theme': params.get('content_theme', ''),
            'meeting_background': params.get('meeting_background', ''),
            'meeting_time': params.get('meeting_time', ''),
            'meeting_location': params.get('meeting_location', ''),
            'key_points': params.get('key_points', ''),
            'length_preference': params.get('length_preference', ''),
            'tone_preference': params.get('tone_preference', ''),
            'special_requirements': params.get('special_requirements', ''),
        }
    }
    reference_draft_text = ''
    if reference_draft:
        reference_draft_text, ref_error = _shared_load_reference_draft(reference_draft)
        result['reference_draft_status'] = {
            'path': reference_draft,
            'loaded': bool(reference_draft_text),
            'char_count': len(reference_draft_text),
            'warning': ref_error,
        }
        if ref_error:
            result['notes'] = result.get('notes', []) + [f"[v1.7.0] {ref_error}"]
    
    # === Phase 0a: 图片OCR前置处理（v1.2.0新增）===
    if image_file:
        image_result = process_image_input(image_file, is_handwriting, auto_ocr)
        result['image_processing'] = image_result
        
        if image_result['type'] == 'error':
            result['status'] = 'blocked'
            result['notes'] = [image_result['note']]
            if image_result.get('config_guide'):
                result['notes'].append(image_result['config_guide'])
            return result
        
        if image_result['type'] == 'guide':
            result['status'] = 'image_pending'
            result['notes'] = [image_result['note']]
            if image_result.get('config_guide'):
                result['notes'].append(image_result['config_guide'])
            return result
        
        # OCR成功，用识别结果作为outline
        if image_result.get('content'):
            outline = image_result['content']
            result['notes'] = [f'[v1.2.0] 图片OCR识别成功，已提取文本作为提纲']
    
    # === Phase 0b: 语音转写前置处理（v1.1.0新增, v1.2.0增强）===
    if voice_file:
        voice_result = process_voice_input(voice_file, auto_transcribe)
        result['voice_processing'] = voice_result
        
        if voice_result['type'] == 'error':
            result['status'] = 'blocked'
            result['notes'] = [voice_result['note']]
            if voice_result.get('config_guide'):
                result['notes'].append(voice_result['config_guide'])
            return result
        
        if voice_result['type'] == 'voice':
            result['notes'] = [
                voice_result['note'],
                '[提示] 语音文件需要先转写为文本，请完成转写后重新调用'
            ]
            if voice_result.get('config_guide'):
                result['notes'].append(voice_result['config_guide'])
            result['status'] = 'voice_pending'
            return result
        
        # 转写成功，用识别结果作为outline
        if voice_result.get('content'):
            outline = voice_result['content']
            result['notes'] = [f'[v1.2.0] 语音转写成功，已提取文本作为提纲']
    
    # === Phase 1: 解析提纲 ===
    structured = analyze_outline(outline)
    result['outline_parsed'] = {
        'total_items': len(structured),
        'headings': sum(1 for item in structured if item['type'] == 'heading'),
        'subitems': sum(1 for item in structured if item['type'] == 'subitem'),
    }
    
    # === Phase 1.2: 断点续写 checkpoint（v1.4.4 P2-4新增）===
    speech_key = build_speech_key(speaker_name, speech_type, speech_date) if build_speech_key else ''
    if save_checkpoint and speech_key:
        ckpt_path = save_checkpoint(
            speech_key,
            {
                'phase': 'outline_parsed',
                'structured': structured,
                'phases_completed': ['outline_parsed'],
                'params_snapshot': {
                    'speech_type': speech_type,
                    'speaker_role': speaker_role,
                    'audience_level': audience_level,
                    'style_profile': style_profile,
                    'speaker_name': speaker_name,
                    'speech_date': speech_date,
                }
            },
            output_target=params.get('output', '')
        )
        result['checkpoint'] = ckpt_path
    
    result['outline_text'] = outline

    # === Phase 1.5: 数据格式化（v1.2.0新增）===
    if enable_data_format:
        structured, format_report = format_outline_data(structured)
        result['data_formatting'] = format_report
        if format_report['formatted_count'] > 0:
            result['notes'] = result.get('notes', []) + [
                f'[v1.2.0] 数据格式化已启用：{format_report["formatted_count"]}项数据已转换为公文表述'
            ]
    
    # === Phase 2: 安全门控 ===
    safety = safety_check(speaker_role, audience_level, structured)
    result['safety_check'] = safety
    
    if not safety['pass']:
        result['status'] = 'blocked'
        result['notes'] = result.get('notes', []) + ['安全门控拦截：存在越权风险，需人工确认']
        return result
    
    # === Phase 3: 生成扩写计划 ===
    plan = generate_expansion_plan(structured, speech_type, speech_type)
    result['expansion_plan'] = plan
    
    # v1.4.4(P-07): 生成expansion_log，供Phase 5.5 AI推断检测使用。
    # 按实际plan结构（slot/items/coverage）生成结构化JSON字符串
    expansion_log_entries = []
    for i, slot in enumerate(plan):
        item_texts = [it.get('text', '')[:50] for it in slot.get('items', [])]
        expansion_log_entries.append({
            'slot_index': i,
            'slot_name': slot.get('slot', ''),
            'outline_items': item_texts,
            'item_count': len(slot.get('items', [])),
            'coverage': slot.get('coverage', False)
        })
    # F2.6断点续写/推断标记兼容：当槽位无提纲输入时，标注[AI推断]待人工审核
    for entry in expansion_log_entries:
        if not entry['item_count']:
            entry['ai_inferred'] = '[AI推断] 槽位无对应提纲条目，需人工补充内容'
    result['expansion_log'] = json.dumps(expansion_log_entries, ensure_ascii=False)
    
    # === Phase 3.5: 动态风格提取（v1.1.0新增）===
    if dynamic_style_files and StyleExtractor:
        try:
            fingerprint, profile_path = extract_style_from_files(
                dynamic_style_files,
                leader_name=speaker_name or "动态提取",
                material=(content_style_mode == 'material'),
            )
            result['dynamic_style'] = {
                'extracted': True,
                'profile_path': profile_path,
                'fingerprint_summary': {
                    'dominant_tone': fingerprint['dominant_tone'],
                    'avg_sentence_length': fingerprint['sentence_stats']['avg_length'],
                    'top_jinju': list(fingerprint['jinju_frequency'].keys())[:3],
                }
            }
            # 使用动态提取的风格
            style_profile = str(profile_path)
        except Exception as e:
            result['dynamic_style'] = {
                'extracted': False,
                'error': str(e)
            }
    
    # === Phase 4: 风格注入 ===
    style = load_style_profile(style_profile, leader_profile_id)
    # A learned profile may declare style_mode=material.  Respect that durable
    # metadata when the caller did not explicitly force speech/material.
    profile_data = _LAST_STYLE_META.get('data') or {}
    if (
        speech_type != 'address_material'
        and requested_style_mode == 'auto'
        and isinstance(profile_data, dict)
        and str(profile_data.get('style_mode') or '') == 'material'
        and content_style_mode != 'material'
        and not style_tone
    ):
        content_style_mode = 'material'
        result['parameters']['style_mode'] = 'material'
        result['notes'] = result.get('notes', []) + [
            '[v1.7.0] 已学习档案声明 style_mode=material，未显式指定文体时沿用材料型规则。'
        ]
    # v1.5.4: 用实际解析到的档案名回报，--leader-profile 选别的领导时不再误报为默认风格
    resolved_style_name = _LAST_STYLE_META.get('style_name') or style_profile
    result['style_profile_used'] = resolved_style_name
    
    # v1.4.4(P-06): 生成style_analysis结构化摘要，供E11产物完整性验证。
    # 风格文件为markdown格式，从文本中解析身份标识/核心气质/语言特征
    import re as _re
    style_analysis = {
        'profile_used': resolved_style_name,
        'source_format': _LAST_STYLE_META.get('format') or 'markdown',
        'source_path': _LAST_STYLE_META.get('path', ''),
        'has_identity': bool(_re.search(r'##\s*身份标识', style)),
        'has_core_tone': bool(_re.search(r'##\s*核心气质', style)),
        'has_lang_features': bool(_re.search(r'##\s*语言特征', style)),
        'sections_found': _re.findall(r'^##\s*(.+)$', style, flags=_re.MULTILINE),
        'line_count': len(style.splitlines()),
        'char_count': len(style),
    }
    # 提取核心气质一句话（如有）
    tone_m = _re.search(r'\*\*"([^"]+)"\*\*', style)
    if tone_m:
        style_analysis['core_tone_summary'] = tone_m.group(1)
    # 提取风格名称（如有）
    name_m = _re.search(r'\*\*风格名称\*\*:\s*(\S+)', style)
    if name_m:
        style_analysis['style_name'] = name_m.group(1)
    result['style_analysis'] = json.dumps(style_analysis, ensure_ascii=False)
    
    # v1.1.0: 槽位级风格混合
    if slot_styles:
        slots = [p['slot'] for p in plan]
        slot_style_applied = apply_slot_styles(slots, slot_styles, style_profile)
        result['slot_styles_applied'] = [
            {'slot': s['slot'], 'style': s['style']} for s in slot_style_applied
        ]
        result['notes'] = result.get('notes', []) + [
            f'[v1.1.0] 槽位级风格混合已启用：',
            *[f"  - {s['slot']}: {s['style']}" for s in result['slot_styles_applied']]
        ]
    else:
        result['slot_styles_applied'] = []
    
    # === Phase 4.5: 多版本对比生成（v1.1.0新增）===
    if multi_version:
        multi_result = generate_multi_version(params)
        result['multi_version'] = multi_result
        result['notes'] = result.get('notes', []) + [
            '[v1.1.0] 多版本对比生成已启用：',
            '  - 严肃版：强调责任、时限、考核',
            '  - 温和版：强调理解、支持、协作',
            '  - 激励版：强调愿景、成就、突破',
            '  请使用LLM完成各版本具体内容扩写'
        ]
    
    # === Phase 5: 反馈收集准备（v1.1.0新增）===
    if collect_feedback and FeedbackCollector:
        collector = FeedbackCollector()
        speech_id = f"{speaker_name or 'unknown'}_{speech_type}_{speech_date or 'draft'}"
        feedback_section = collector.generate_feedback_section(
            speech_id=speech_id,
            style_profile=resolved_style_name,
            speech_type=speech_type
        )
        result['feedback_section'] = feedback_section
        result['notes'] = result.get('notes', []) + [
            '[v1.1.0] 反馈收集区已生成，将附加在产物末尾',
            '  维度：风格准确度、意图匹配度、修改次数、时间节省'
        ]
    
    content = params.get('content') or ''
    if content and Path(content).is_file():
        content = Path(content).read_text(encoding='utf-8')
    # 仅移除正文末尾的生成标识，避免它在排版前被质检当成额外正文段落。
    from docx_generator import strip_ai_generated_footer
    content = strip_ai_generated_footer(content)
    # === Phase 6.5: AI 痕迹与文体审计（material 只审计，绝不自动改写）===
    if content.strip():
        try:
            from speech_humanizer import SpeechHumanizer
            humanizer_report = SpeechHumanizer(None, content_style_mode).humanize(content)
            if content_style_mode == 'speech':
                rewritten = humanizer_report.get('humanized', content)
                if rewritten != content:
                    result['original_speech_text'] = content
                    content = rewritten
            result['speech_humanizer_report'] = {
                k: v for k, v in humanizer_report.items()
                if k not in ('original', 'humanized')
            }
            result['notes'] = result.get('notes', []) + [
                f"[v1.7.0] 文风审计: {content_style_mode} 模式；{humanizer_report.get('metrics_summary', '')}"
            ]
        except Exception as exc:
            msg = f'[v1.7.0] 文风审计未执行: {exc}'
            if content_style_mode == 'material':
                material_blocking_errors.append(msg)
            result['notes'] = result.get('notes', []) + [msg]

        if content_style_mode == 'material':
            try:
                material_report = _material_quality_report(content)
                result['material_quality_report'] = material_report
                for name, check in material_report['structure'].items():
                    if check.get('severity') == 'error':
                        material_blocking_errors.append(
                            f"结构/文体[{name}]: {check.get('description', name)}")
                for check_name, check in material_report['style'].items():
                    if not isinstance(check, dict):
                        continue
                    issues = check.get('issues', []) or []
                    tagged_issue_error = False
                    for issue in issues:
                        if issue.get('severity') == 'error':
                            tagged_issue_error = True
                            tagged = f"文体偏离[{issue.get('code', check_name)}]: {issue.get('message', '')}"
                            # 政治表述是硬门槛；其他风格偏离可按 strict_metrics 降为提示。
                            if strict_metrics or check_name == 'political_accuracy':
                                material_blocking_errors.append(tagged)
                            else:
                                result['notes'] = result.get('notes', []) + [
                                    f'[提示][strict_metrics=false，不拦稿] {tagged}'
                                ]
                    if (
                        check.get('severity') == 'error'
                        and not check.get('passed', True)
                        and not tagged_issue_error
                    ):
                        # Some legacy checks only set a top-level error flag.
                        material_blocking_errors.append(
                            f"文体偏离[{check_name}]: {check.get('message', check.get('description', '未通过'))}"
                        )
                if material_blocking_errors:
                    result['notes'] = result.get('notes', []) + [
                        '[v1.7.0] 材料型文风/结构未通过，严格模式下不生成 Word：'
                    ] + [f'  - {item}' for item in material_blocking_errors[:8]]
            except Exception as exc:
                msg = f'[v1.7.0] 材料型质量校验未执行: {exc}'
                material_blocking_errors.append(msg)
                result['notes'] = result.get('notes', []) + [msg]

    if content_style_mode == 'material':
        result['material_blocking_errors'] = material_blocking_errors
    result['speech_text'] = content
    result['content_style_mode'] = content_style_mode
    result['outline_text'] = outline

    # 先合并风格，再构造扩写提示，保证宿主 LLM 收到的提示包含实际覆盖参数。
    profile_applied = merge_style_layers(style_profile, leader_profile_id)
    result['style_parameters'] = profile_applied.get('merged_parameters', {})
    result['leader_profile_applied'] = profile_applied
    result['expansion_prompt'] = build_expansion_prompt(
        outline=outline,
        speech_type=speech_type,
        style_profile=resolved_style_name,
        style_parameters=result['style_parameters'],
        expansion_plan=result.get('expansion_plan', []),
        meeting_title=meeting_title,
        meeting_background=params.get('meeting_background', ''),
        meeting_time=params.get('meeting_time', ''),
        meeting_location=params.get('meeting_location', ''),
        content_theme=params.get('content_theme', ''),
        key_points=params.get('key_points', ''),
        audience_level=audience_level,
        length_preference=params.get('length_preference', ''),
        tone_preference=params.get('tone_preference', ''),
        special_requirements=params.get('special_requirements', ''),
        speaker_name=speaker_name,
        speech_date=speech_date,
        style_profile_text=style,
        style_mode=content_style_mode,
        style_tone=style_tone,
        reference_draft=reference_draft,
        reference_draft_text=reference_draft_text,
    )
    result['speech_generation'] = {
        'body_generated_by_script': False,
        'body_available': bool(content.strip()),
        'body_source': 'provided_content' if content.strip() else 'awaiting_host_llm',
        'prompt_ready': True,
        'next_step': '宿主 LLM 按 expansion_prompt 生成正文；将正文通过 --content 传入以执行正文审查和 Word 输出。',
    }
    try:
        from copper_analysis import analyze_copper_business
        result['copper_analysis'] = analyze_copper_business(f"{outline}\n{content}")
    except Exception as exc:
        result['copper_analysis'] = {'enabled': False, 'reason': f'铜矿分析未执行: {exc}'}

    # === Phase 5.5: 生成后审查（有正文才扫描正文）===
    if post_review_enabled:
        review_report = post_generation_review(
            result, style_profile, leader_profile_id, speech_type
        )
        result['post_review_report'] = review_report
        result['notes'] = result.get('notes', []) + [
            '[v1.4.0] 生成后审查已启用',
            f'  - 风格匹配不确定点: {review_report["uncertainties"]["style_match_count"]}个',
            f'  - 政治表述不确定点: {review_report["uncertainties"]["political_count"]}个',
            f'  - 数据引用不确定点: {review_report["uncertainties"]["data_count"]}个',
            '  请使用LLM完成具体内容审查，低置信度(<50%)项必须人工确认',
            f"  - 正文审查: {'已扫描正文' if review_report.get('body_scanned') else '没有正文，不能证明正文已检查'}",
        ]

    # === Phase 5.6: 创新度评估（v1.4.4 P2-2新增 - F2.5套话密度检测）===
    if evaluate_novelty:
        # 评估对象：提纲原文 + 各槽位条目文本（entry.py结构化阶段见不到LLM扩写草稿，
        # 以outline+plan文本预估套话密度，提示LLM扩写时避免套话堆砌）
        novelty_text_parts = [outline]
        for slot in plan:
            for item in slot.get('items', []):
                it = item if isinstance(item, dict) else {'text': str(item)}
                if it.get('text'):
                    novelty_text_parts.append(it['text'])
        novelty_text = '\n'.join(novelty_text_parts)
        novelty = evaluate_novelty(novelty_text, show_positions=False)
        result['novelty_evaluation'] = novelty
        if novelty['status'] != 'pass':
            result['notes'] = result.get('notes', []) + [
                '[v1.4.4创新度评估] ' + novelty['suggestion'],
                f'  - 套话命中: {novelty["total_matches"]}处, 密度: {novelty["density_per_1000"]}次/千字'
            ]
    
    # === Phase 5.5b: 三层风格合并结果已在扩写提示构造前写入 style_parameters ===
    result['notes'] = result.get('notes', []) + [
        f"[v1.5.3] 风格已合并并注入 expansion_prompt: {profile_applied.get('base_preset', '')}",
        f"  - 个人档案: {profile_applied.get('leader_name') or '未覆盖'}",
        f"  - 个人化覆盖项: {len(profile_applied.get('overrides_applied', []))}个",
    ]
    
    result['notes'] = result.get('notes', []) + [
        f'扩写提示已生成；正文由宿主 LLM 按 expansion_prompt 完成，entry.py 不直接调用模型',
        f'风格指纹已加载: {style_profile}',
        f'模板已选择: {speech_type}',
        f'自动化级别: {auto_level}',
        f'[v1.2.0] 数据格式化: {"已启用" if enable_data_format else "已禁用"}',
        f'[v1.2.0] 图片OCR: {"已处理" if image_file else "未使用"}',
        f'[v1.2.0] 语音转写: {"已处理" if voice_file else "未使用"}',
        f'[v1.4.4] 输入校验: {"通过" if input_validation["passed"] else "未通过"}',
    ]
    # === Phase 5.7: 最终 checkpoint + 历史版本备份（v1.4.4 P2-4/P2-5新增）===
    if save_checkpoint and speech_key:
        save_checkpoint(
            speech_key,
            {
                'phase': 'completed',
                'result': result,
                'phases_completed': ['outline_parsed', 'safety_check', 'expansion_plan',
                                      'style_injection', 'multi_version', 'feedback',
                                      'post_review', 'novelty_eval', 'completed'],
            },
            output_target=params.get('output', '')
        )
    
    if save_version_history and speech_key:
        version_meta = save_version_history(
            speech_key,
            result,
            output_target=params.get('output', ''),
            extra_files=[]
        )
        result['version_history'] = version_meta
        result['notes'] = result.get('notes', []) + [
            f"[v1.4.4] 历史版本已存档: {version_meta.get('versions_count', 0)}个版本",
            f"  - 本次版本标签: {version_meta.get('version_tag', '')}",
            f"  - 历史版本 TTL: {version_meta.get('ttl_days', 90)}天",
        ]

    result['input_validation'] = input_validation

    speech_body = result.get('speech_text') or ''
    if speech_body.strip():
        try:
            from compliance_checker import run_compliance_check
            paragraphs = [
                {'index': index, 'text': line}
                for index, line in enumerate(speech_body.splitlines())
                if line.strip()
            ]
            compliance = run_compliance_check(paragraphs)
            result['compliance_report'] = {
                'blocked': compliance.get('blocked'),
                'has_p0': compliance.get('has_p0'),
                'has_p1': compliance.get('has_p1'),
                'summary': compliance.get('summary'),
                'results': compliance.get('results', []),
                'recommendations': compliance.get('recommendations', []),
            }
            if compliance.get('blocked'):
                result['status'] = 'blocked'
                result['notes'] = result.get('notes', []) + ['合规检查发现 P0 问题，不输出可交付 Word']
            elif material_blocking_errors:
                result['status'] = 'blocked'
                result['notes'] = result.get('notes', []) + [
                    '材料型致辞未通过结构/文体硬校验，已拦截 Word 交付；'
                    '按 material_quality_report 修改后重试（文体指标仅在 strict_metrics=true 时拦截）'
                ]
            else:
                needs_confirmation = bool(
                    result.get('post_review_report', {}).get('user_confirmation_required')
                )
                if needs_confirmation and not params.get('confirm_review', False):
                    result['status'] = 'awaiting_confirmation'
                    result['notes'] = result.get('notes', []) + [
                        '正文扫描发现需人工确认项；请先审阅 post_review_report，再用 --confirm-review 重新提交以生成 Word'
                    ]
                else:
                    result['status'] = 'reviewed'
        except Exception as exc:
            result['status'] = 'blocked'
            result['notes'] = result.get('notes', []) + [f'[降级] 合规检查未执行: {exc}']
            result['notes'].append('合规检查未能完成，按安全要求不生成 Word')

        if result.get('status') not in ('blocked', 'awaiting_confirmation'):
            try:
                import importlib.util
                if importlib.util.find_spec('docx') is None:
                    raise RuntimeError('未安装 python-docx')
                from docx_generator import parse_markdown, generate_docx
                docx_path = str(Path(params.get('output') or 'speech_output.json').with_suffix('.docx'))
                generate_docx(parse_markdown(speech_body), docx_path, None)
                result['docx_path'] = docx_path
                result['notes'] = result.get('notes', []) + [f'[v1.5.3] 已生成 Word: {docx_path}']
            except Exception as exc:
                result['notes'] = result.get('notes', []) + [
                    f'[降级] Word 未生成: {exc}。正文仍在 speech_text，可稍后用 docx_generator.py 排版'
                ]

    return result


def main():
    parser = argparse.ArgumentParser(description='领导讲话扩写助手 v1.7.0-yj')
    parser.add_argument('--outline', '-o', default='',
                       help='讲话提纲文本')
    parser.add_argument('--content', default='',
                       help='已经写好的讲话正文。传入后会审查；需确认时先返回报告，不立即生成 Word')
    parser.add_argument('--type', '-t', default='summary', 
                       choices=['summary', 'mobilize', 'deploy', 'report_up', 'address', 'address_material'],
                       help='讲话类型；签约/校企合作致辞用 address_material')
    parser.add_argument('--role', '-r', default='leader',
                       choices=['host', 'leader', 'expert', 'subordinate', 'peer'],
                       help='讲话人身份')
    parser.add_argument('--audience', '-a', default='downward',
                       choices=['upward', 'peer', 'downward'],
                       help='听众层级')
    parser.add_argument('--style', '-s', default='',
                       help='风格档案；不填读 config.style.default_preset（默认云时代 yunc/sxysd），也可填领导画像名')
    parser.add_argument('--style-mode', default='auto',
                       choices=['auto', 'material', 'speech'],
                       help='文体校验模式；address_material 强制 material；auto 时致辞读配置/类型判断')
    parser.add_argument('--name', '-n', default='', help='讲话人姓名')
    parser.add_argument('--date', '-d', default='', help='讲话日期')
    parser.add_argument('--title', default='', help='会议标题')
    parser.add_argument('--content-theme', default='', help='核心主题')
    parser.add_argument('--meeting-background', default='', help='会议背景和目的')
    parser.add_argument('--meeting-time', default='', help='会议时间')
    parser.add_argument('--meeting-location', default='', help='会议地点')
    parser.add_argument('--key-points', default='', help='需重点强调的内容')
    parser.add_argument('--length-preference', default='',
                        choices=['', 'minimal', 'brief', 'standard', 'detailed'],
                        help='篇幅偏好')
    parser.add_argument('--tone-preference', default='', help='语气基调')
    parser.add_argument('--style-tone', default='',
                        choices=['', 'material', 'ceremonial', 'mobilizing'],
                        help='文体基调：material=材料型谈参；ceremonial=礼仪致辞；mobilizing=动员演讲；优先于 --type 默认值')
    parser.add_argument('--reference-draft', default='',
                        help='参考原稿路径（TXT/MD/DOCX，选填）：仿写其风格且优先于领导档案，不复制事实')
    parser.add_argument('--special-requirements', default='', help='特殊要求和需回避内容')
    parser.add_argument('--auto-level', default='medium',
                       choices=['high', 'medium', 'low'],
                       help='自动化级别')
    
    # v1.1.0参数
    parser.add_argument('--voice-file', help='语音输入文件路径（自动触发转写）')
    parser.add_argument('--slot-styles', type=json.loads, default={},
                       help='槽位级风格混合（JSON格式，如{"opening":"changan","review":"qiaohui"}）')
    parser.add_argument('--multi-version', action='store_true',
                       help='生成多版本对比（严肃/温和/激励）')
    parser.add_argument('--no-feedback', action='store_true',
                       help='不附加反馈收集区')
    parser.add_argument('--dynamic-style-files', nargs='+',
                       help='动态风格提取：历史讲话稿文件路径列表')
    
    # v1.2.0新增参数
    parser.add_argument('--image-file', help='图片输入文件路径（手写/扫描提纲）')
    parser.add_argument('--handwriting', action='store_true',
                       help='指定图片为手写体（启用手写体优化）')
    parser.add_argument('--auto-transcribe', action='store_true',
                       help='自动调用语音API转写（需配置BAIDU_SPEECH_API_KEY）')
    parser.add_argument('--auto-ocr', action='store_true',
                       help='自动调用OCR API识别（需配置BAIDU_OCR_API_KEY）')
    parser.add_argument('--no-data-format', action='store_true',
                       help='禁用数据格式化')
    
    # v1.4.0新增参数
    parser.add_argument('--leader-profile', default=None,
                       help='领导个人画像ID；从 references/style_profiles/ 解析')
    parser.add_argument('--no-post-review', action='store_true',
                       help='禁用生成后审查（Phase 5.5）')
    parser.add_argument('--confirm-review', action='store_true',
                        help='人工已审阅并确认 post_review_report 中需确认的项目')
    
    parser.add_argument('--output', '-out', default='speech_output.json',
                       help='输出文件路径。给 .json 时 Word 写到同名 .docx；给 .docx 时 JSON 写到同名 .json')
    
    args = parser.parse_args()

    # v1.2.0: 支持从图片或语音获取outline
    outline = args.outline
    if not outline and not args.voice_file and not args.image_file:
        parser.error('至少需要提供 --outline, --voice-file 或 --image-file 之一')

    # v1.5.4: --output 传 .docx/.doc 时按“Word 路径”理解，JSON 落到同名 .json。
    # 之前直接 with_suffix('.docx') 会与 JSON 写出路径重合：JSON 覆盖 Word，交付一个打不开的假 docx。
    _output_path = Path(args.output)
    if _output_path.suffix.lower() in ('.docx', '.doc'):
        json_path = _output_path.with_suffix('.json')
        word_path = _output_path
    else:
        json_path = _output_path
        word_path = _output_path.with_suffix('.docx')
    args.output = str(json_path)

    params = {
        'outline': outline,
        'content': args.content,
        'speech_type': args.type,
        'speaker_role': args.role,
        'audience_level': args.audience,
        'style_profile': args.style,
        'style_mode': args.style_mode,
        'speaker_name': args.name,
        'speech_date': args.date,
        'meeting_title': args.title,
        'content_theme': args.content_theme,
        'meeting_background': args.meeting_background,
        'meeting_time': args.meeting_time,
        'meeting_location': args.meeting_location,
        'key_points': args.key_points,
        'length_preference': args.length_preference,
        'tone_preference': args.tone_preference,
        'style_tone': args.style_tone,
        'reference_draft': args.reference_draft,
        'special_requirements': args.special_requirements,
        'auto_level': args.auto_level,
        'voice_file': args.voice_file,
        'slot_styles': args.slot_styles,
        'multi_version': args.multi_version,
        'collect_feedback': not args.no_feedback,
        'dynamic_style_files': args.dynamic_style_files or [],
        # v1.2.0新增
        'image_file': args.image_file,
        'is_handwriting': args.handwriting,
        'auto_transcribe': args.auto_transcribe,
        'auto_ocr': args.auto_ocr,
        'enable_data_format': not args.no_data_format,
        # v1.4.0新增
        'leader_profile': args.leader_profile,
        'post_review': not args.no_post_review,
        'confirm_review': args.confirm_review,
        'output': args.output,
    }
    
    result = generate_speech(params)
    
    # 输出结果
    output_path = Path(args.output)
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    
    print(f"处理完成: {output_path}")
    print(f"状态: {result['status']}")
    print(f"版本: {result['version']}")
    safety = result.get('safety_check')
    if not safety:
        print("安全门控: 未执行")
    else:
        print(f"安全门控: {'通过' if safety.get('pass') else '拦截'}")
    if result.get('docx_path'):
        print(f"Word: {result['docx_path']}")
    elif word_path != output_path and result['status'] in ('prepared', 'awaiting_confirmation', 'blocked'):
        print(f"Word: 未生成（状态 {result['status']}）；传入正文并确认后输出到 {word_path}")
    
    if result.get('slot_styles_applied'):
        print(f"\n[v1.1.0] 槽位级风格混合:")
        for s in result['slot_styles_applied']:
            print(f"  {s['slot']}: {s['style']}")
    
    if result.get('multi_version'):
        print(f"\n[v1.1.0] 多版本对比已生成（3版）")
    
    if result.get('dynamic_style', {}).get('extracted'):
        print(f"\n[v1.1.0] 动态风格提取完成: {result['dynamic_style']['profile_path']}")
    
    if result.get('data_formatting', {}).get('enabled'):
        fmt_count = result['data_formatting'].get('formatted_count', 0)
        if fmt_count > 0:
            print(f"\n[v1.2.0] 数据格式化: {fmt_count}项数据已转换")
    
    if result.get('image_processing'):
        img_type = result['image_processing'].get('type', '')
        if img_type == 'text':
            print(f"\n[v1.2.0] 图片OCR: 识别成功")
        elif img_type == 'guide':
            print(f"\n[v1.2.0] 图片OCR: 需配置API或手动识别")
    
    if result.get('voice_processing'):
        voice_type = result['voice_processing'].get('type', '')
        if voice_type == 'text':
            print(f"\n[v1.2.0] 语音转写: 转写成功")
        elif voice_type == 'voice':
            print(f"\n[v1.2.0] 语音转写: 需配置API或手动转写")
    
    if result.get('post_review_report'):
        review = result['post_review_report']
        u = review['uncertainties']
        print(f"\n[v1.4.0] 生成后审查:")
        print(f"  风格匹配不确定点: {u['style_match_count']}个")
        print(f"  政治表述不确定点: {u['political_count']}个")
        print(f"  数据引用不确定点: {u['data_count']}个")
        if review.get('user_confirmation_required'):
            print(f"  [需要确认] 存在必须人工确认的不确定点")
    
    if result.get('leader_profile_applied'):
        profile = result['leader_profile_applied']
        if profile.get('loaded'):
            print(f"\n[v1.4.0] 领导画像已加载: {profile.get('leader_name', '')}")
            print(f"  基线Preset: {profile.get('base_preset', '')}")
            print(f"  个人化覆盖项: {len(profile.get('overrides_applied', []))}个")
        elif profile.get('error'):
            print(f"\n[v1.5.3] 领导画像加载失败: {profile.get('error')}")
        elif profile.get('preset_loaded'):
            print(f"\n[v1.5.3] 行业Preset已加载: {profile.get('base_preset', '')}；未叠加个人画像")
        else:
            print("\n[v1.5.3] 使用 generic 通用风格与公文基线；未加载行业Preset或个人画像")
    
    safety = result.get('safety_check') or {}
    if safety and not safety.get('pass', True):
        print("\n越权警告:")
        for flag in safety.get('red_flags', []):
            print(f"  [高风险] {flag['reason']}: {flag['text']}")
    
    return 0 if result['status'] != 'blocked' else 1


if __name__ == '__main__':
    sys.exit(main())
