#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
交互引擎组件 v1.7.0-yj（继承交互规则 v3.3.1）- 领导讲话扩写助手
核心改进：
  1. 输入类型检测：自动识别纯文本输入 vs 半成品Word文档输入
  2. 智能跳过：输入中语义明确的维度不弹窗，仅对未提及或模糊的维度弹窗
  3. 风格自动发现：自动搜索本地风格档案和历史文件
  4. 一轮收集：解析→发现→判定→弹窗→生成，全程不中断用户
  5. v1.7：新增「文体基调」与「参考原稿（路径）」收集；参考原稿只仿写风格、优先于领导档案，不复制事实。

用法：
  python3 interaction_engine.py --input "帮我按照领导A的风格，写一篇科技信息工作会议主持词"
  python3 interaction_engine.py --input "/path/to/half_done_speech.docx"
"""
import json
import re
import os
import sys
import glob
import argparse
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple

# 中文 Windows 下 stdout 重定向时 cp936 编不了 •、✅ 这类字符，放宽错误处理避免崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass

from prompt_builder import build_expansion_prompt as _shared_build_expansion_prompt
from prompt_builder import load_template as _shared_load_template
from prompt_builder import MATERIAL_SPEECH_TYPES, normalize_speech_type, normalize_style_tone
from style_resolver import resolve_style_layers


# 配置文件路径
DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "config" / "interaction_rules.json"


class InputTypeDetector:
    """v3.3新增：输入类型检测器 - 识别纯文本 vs 半成品Word文档"""
    
    WORD_EXTENSIONS = ['.docx', '.doc']
    
    @classmethod
    def detect(cls, user_input: str) -> Dict[str, Any]:
        """
        检测输入类型
        
        Returns:
            {
                "type": "text" | "word_half_done",
                "file_path": str | None,
                "extracted_text": str | None,  # Word文档提取的文本
                "message": str
            }
        """
        input_stripped = user_input.strip()
        
        # 检查是否为文件路径
        if cls._is_file_path(input_stripped):
            file_path = Path(input_stripped)
            if file_path.exists() and file_path.suffix.lower() in cls.WORD_EXTENSIONS:
                # 尝试提取Word文档文本
                extracted = cls._extract_docx_text(file_path)
                if extracted:
                    return {
                        "type": "word_half_done",
                        "file_path": str(file_path),
                        "extracted_text": extracted,
                        "message": f"检测到半成品Word文档（{len(extracted)}字），已提取内容进行维度解析"
                    }
                else:
                    return {
                        "type": "text",
                        "file_path": None,
                        "extracted_text": None,
                        "message": "Word文档无法解析，按文本输入处理"
                    }
        
        return {
            "type": "text",
            "file_path": None,
            "extracted_text": None,
            "message": "文本输入"
        }
    
    @classmethod
    def _is_file_path(cls, text: str) -> bool:
        """判断输入是否为文件路径"""
        if not text:
            return False
        # 检查是否包含路径特征
        if text.startswith('/') or text.startswith('~'):
            return True
        if '\\' in text and (':' in text):
            return True
        # 检查是否以.docx/.doc结尾
        for ext in cls.WORD_EXTENSIONS:
            if text.lower().endswith(ext):
                return True
        return False
    
    @classmethod
    def _extract_docx_text(cls, file_path: Path) -> Optional[str]:
        """从Word文档中提取文本"""
        try:
            from docx import Document
            doc = Document(str(file_path))
            paragraphs = []
            for para in doc.paragraphs:
                if para.text.strip():
                    paragraphs.append(para.text.strip())
            return '\n'.join(paragraphs) if paragraphs else None
        except ImportError:
            return None
        except Exception:
            return None


class StyleAutoDiscover:
    """风格自动发现器 v2.0 - 自动搜索本地风格档案和历史文件，支持多领导多文体匹配"""
    
    def __init__(self, skill_base_dir: Path = None):
        if skill_base_dir is None:
            self.skill_base_dir = Path(__file__).parent.parent
        else:
            self.skill_base_dir = skill_base_dir
        
        self.profiles_dir = self.skill_base_dir / "references" / "style_profiles"
        self.history_dirs = [
            self.skill_base_dir.parent.parent / ".dumate" / "inbox",
            self.skill_base_dir.parent.parent.parent / ".dumate" / "inbox",
            Path("/tmp"),
        ]
    
    def discover(self, leader_name: str) -> Dict[str, Any]:
        """
        自动搜索领导风格
        
        Returns:
            {
                "found": True/False,
                "profile_path": "...",
                "source_type": "profile"/"history_file",
                "history_files": [...],
                "profile_data": {...},  # 新增：直接返回档案数据
                "message": "..."
            }
        """
        result = {
            "found": False,
            "profile_path": None,
            "source_type": None,
            "history_files": [],
            "profile_data": None,
            "message": f"未找到'{leader_name}'的风格档案或历史文件"
        }
        
        # Step 1: 搜索已有的风格档案
        profile_path = self._search_profile(leader_name)
        if profile_path:
            result["found"] = True
            result["profile_path"] = str(profile_path)
            result["source_type"] = "profile"
            # 直接加载档案数据
            try:
                with open(profile_path, 'r', encoding='utf-8') as f:
                    result["profile_data"] = json.load(f)
            except Exception:
                pass
            result["message"] = f"已找到'{leader_name}'的风格档案"
            return result
        
        # Step 2: 搜索历史讲话稿文件
        history_files = self._search_history_files(leader_name)
        if history_files:
            result["found"] = True
            result["history_files"] = [str(f) for f in history_files]
            result["source_type"] = "history_file"
            result["message"] = f"找到'{leader_name}'的历史讲话稿文件: {len(history_files)}篇，可自动学习风格"
            return result
        
        return result
    
    def list_all_profiles(self) -> List[Dict[str, Any]]:
        """列出所有已注册的风格档案"""
        profiles = []
        if not self.profiles_dir.exists():
            return profiles
        
        for p in self.profiles_dir.glob("*_profile.json"):
            try:
                with open(p, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                profiles.append({
                    "name": data.get("leader_name", p.stem),
                    "title": data.get("title", ""),
                    "document_type": data.get("document_type", ""),
                    "role_tag": data.get("role_tag", ""),
                    "scene_context": data.get("scene_context", ""),
                    "file": str(p)
                })
            except Exception:
                continue
        
        return profiles
    
    def match_by_document_type(self, document_type: str) -> List[Dict[str, Any]]:
        """按文体类型匹配档案（用于用户未指定具体领导时匹配相似文体）"""
        matches = []
        all_profiles = self.list_all_profiles()
        
        for p in all_profiles:
            if p.get("document_type") == document_type:
                matches.append(p)
        
        return matches
    
    def match_by_role(self, role_tag: str) -> List[Dict[str, Any]]:
        """按角色标签匹配档案"""
        matches = []
        all_profiles = self.list_all_profiles()
        
        for p in all_profiles:
            if role_tag in p.get("role_tag", ""):
                matches.append(p)
        
        return matches
    
    def _search_profile(self, leader_name: str) -> Optional[Path]:
        """搜索已有的风格档案文件"""
        if not self.profiles_dir.exists():
            return None
        
        patterns = [
            f"{leader_name}_profile.json",
            f"{leader_name}*.json",
            f"*{leader_name}*.json"
        ]
        
        for pattern in patterns:
            matches = list(self.profiles_dir.glob(pattern))
            if matches:
                return matches[0]
        
        return None
    
    def _search_history_files(self, leader_name: str) -> List[Path]:
        """搜索历史讲话稿文件"""
        files = []
        
        for search_dir in self.history_dirs:
            if search_dir.exists() and search_dir.is_dir():
                for f in search_dir.rglob("*"):
                    if not f.is_file():
                        continue
                    if leader_name in f.name:
                        if f.suffix.lower() in ['.docx', '.doc', '.txt', '.md']:
                            files.append(f)
        
        return files
    
    def extract_leader_name_from_input(self, text: str) -> Optional[str]:
        """从用户输入中提取领导姓名"""
        patterns = [
            r"按照(.+?)(?:书记|总|经理|主任|的|风格)",
            r"参考(.+?)(?:书记|总|经理|主任|的|风格)",
            r"像(.+?)(?:书记|总|经理|主任|那样|风格)",
            r"以(.+?)(?:书记|总|经理|主任|的|风格)",
            r"模仿(.+?)(?:书记|总|经理|主任|的|风格)",
            r"用(.+?)(?:书记|总|经理|主任|的|风格)",
            r"帮(.+?)(?:书记|总|经理|主任)(?:写|发|讲)",
            r"(.+?)(?:书记|总|经理|主任)的(?:风格|语气|口吻)",
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text)
            if match:
                name = match.group(1).strip()
                name = re.sub(r"(书记|总|经理|主任|同志|领导)$", "", name).strip()
                if name and len(name) >= 2:
                    return name
        
        return None


class InputParser:
    """用户输入解析器 - 从文本中提取各个维度的信息，支持智能跳过"""
    
    # v3.3: 语义明确度阈值
    CLARITY_HIGH = 0.8      # 置信度>=0.8视为语义明确，直接采用不弹窗
    CLARITY_LOW = 0.3       # 置信度<0.3视为完全缺失，需弹窗收集
    
    # 风格档案默认由正式入口的 config.style.default_preset 决定（默认 yunc）；
    # 此交互收集层不硬编码某位领导，只在输入含模糊档案意图时才由普通规则追问。
    ALWAYS_POPUP = set()
    
    # v3.3: 即使检测到也弹窗确认的核心维度
    NEVER_AUTO_SKIP = {"content_theme", "outline"}
    
    def __init__(self, rules: Dict[str, Any]):
        self.dimensions = rules.get("input_parsing", {}).get("dimensions", [])
        self.popup_questions = rules.get("popup_questions", {})
        self.semantic_rules = rules.get("semantic_clarity_rules", {})
    
    def parse(self, user_input: str) -> Dict[str, Any]:
        """解析用户输入，返回各维度识别结果（含智能跳过标记）"""
        results = {}
        
        for dim in self.dimensions:
            dim_id = dim["id"]
            detected, value, confidence = self._detect_dimension(user_input, dim)
            
            # v3.3: 判定是否需要弹窗
            needs_popup = self._needs_popup(dim_id, detected, confidence)
            
            results[dim_id] = {
                "detected": detected,
                "value": value,
                "confidence": confidence,
                "name": dim["name"],
                "required": dim.get("required", False),
                "needs_popup": needs_popup,  # v3.3新增
                "clarity_level": self._get_clarity_level(confidence)  # v3.3新增
            }
        
        return results
    
    def _needs_popup(self, dim_id: str, detected: bool, confidence: float) -> bool:
        """
        v3.3核心逻辑：判定该维度是否需要弹窗
        
        规则：
        - 未指定 style_profile 时使用戎劲光默认档案
        - content_theme 和 outline 即使检测到也弹窗确认（核心内容不可猜）
        - 其他维度：置信度>=0.8 不弹窗，<0.3 弹窗，0.3-0.8 弹窗（预填充）
        """
        # 始终弹窗的维度
        if dim_id in self.ALWAYS_POPUP:
            return True
        
        # 核心维度即使检测到也弹窗确认
        if dim_id in self.NEVER_AUTO_SKIP:
            if not detected or confidence < self.CLARITY_HIGH:
                return True
            # 即使高置信度，核心维度仍需弹窗确认
            return True
        
        # 普通维度：高置信度跳过
        if detected and confidence >= self.CLARITY_HIGH:
            return False
        
        # 其他情况都需要弹窗
        return True
    
    def _get_clarity_level(self, confidence: float) -> str:
        """获取语义明确度等级"""
        if confidence >= self.CLARITY_HIGH:
            return "clear"          # 语义明确
        elif confidence >= self.CLARITY_LOW:
            return "partial"        # 部分识别
        else:
            return "missing"       # 完全缺失
    
    def _detect_dimension(self, text: str, dim: Dict[str, Any]) -> Tuple[bool, str, float]:
        """检测单个维度的信息"""
        keywords = dim.get("keywords", [])
        patterns = dim.get("patterns", [])
        
        # 先尝试正则匹配（精确度高）
        for pattern in patterns:
            try:
                matches = re.findall(pattern, text, re.IGNORECASE)
                if matches:
                    match = matches[0]
                    if isinstance(match, tuple):
                        match = match[0]
                    return True, match, 0.9
            except re.error:
                continue
        
        # 再尝试关键词匹配 + 选项匹配
        matched_keywords = []
        for kw in keywords:
            if kw in text:
                matched_keywords.append(kw)
        
        if matched_keywords:
            if dim["id"] in self.popup_questions:
                question_config = self.popup_questions[dim["id"]]
                for option in question_config.get("options", []):
                    option_label = option["label"]
                    if any(kw in option_label for kw in matched_keywords):
                        return True, option["value"], 0.7
                
                # 特殊处理：风格参考
                if dim["id"] == "style_reference":
                    style_match = re.search(r"(?:按照|参考|像)\s*(.+?)(?:书记|总|经理|主任|的风格|的|那样)", text)
                    if style_match:
                        return True, f"custom:{style_match.group(1)}", 0.8
            
            return True, matched_keywords[0], 0.6
        
        return False, None, 0.0


class MissingItemsDetector:
    """缺失项判定器 - 基于needs_popup标记判定需要弹窗的维度"""
    
    def __init__(self, rules: Dict[str, Any]):
        self.popup_rules = rules.get("popup_rules", {})
        self.priority_order = self.popup_rules.get("priority_order", [])
    
    def detect(self, parsed_results: Dict[str, Any]) -> Tuple[List[str], List[str]]:
        """
        判定需要弹窗的维度
        
        v3.3改动：基于 needs_popup 字段判定，而非简单的 detected/not-detected
        """
        popup_required = []
        popup_optional = []
        
        for dim_id in self.priority_order:
            if dim_id not in parsed_results:
                continue
            
            result = parsed_results[dim_id]
            
            # v3.3: 使用 needs_popup 字段判定
            if result.get("needs_popup", True):
                if result["required"]:
                    popup_required.append(dim_id)
                else:
                    popup_optional.append(dim_id)
        
        return popup_required, popup_optional


class SmartDefaultResolver:
    """智能默认值解析器 - 根据场景自动推断缺失项的默认值"""
    
    def __init__(self, rules: Dict[str, Any]):
        self.popup_questions = rules.get("popup_questions", {})
    
    def resolve(self, dim_id: str, collected_info: Dict[str, Any]) -> Tuple[Optional[str], float, str]:
        """
        根据已收集信息推断默认值
        
        Returns:
            (默认值, 置信度, 推断依据)
        """
        q_config = self.popup_questions.get(dim_id)
        if not q_config:
            return None, 0.0, "无配置"
        
        # 1. 尝试从关键词推断
        scene_info = collected_info.get("meeting_background") or collected_info.get("meeting_scene") or {}
        detected_scene = scene_info.get("value")
        detected_theme = collected_info.get("content_theme", {}).get("value")
        
        # 2. 检查是否有上下文映射
        context_map = q_config.get("context_mapping", {})
        
        # 根据已识别的场景推断其他维度
        if dim_id == "length_preference" and detected_scene:
            # 从会议场景推断篇幅
            scene_to_length = {
                "work_meeting": "brief",
                "deployment_meeting": "standard",
                "inspection_meeting": "standard",
                "summary_meeting": "detailed",
                "host_script": "brief"
            }
            if detected_scene in scene_to_length:
                return scene_to_length[detected_scene], 0.7, f"根据会议场景推断"
        
        # 3. 检查是否有default_value
        default_value = q_config.get("default_value")
        if default_value:
            return default_value, 0.5, "使用系统默认值"
        
        return None, 0.0, "无法推断"


class PopupSequencer:
    """弹窗序列编排器 - 将所有缺失项合并为1-2轮弹窗"""
    
    def __init__(self, rules: Dict[str, Any]):
        self.popup_rules = rules.get("popup_rules", {})
        self.popup_questions = rules.get("popup_questions", {})
        self.max_per_round = self.popup_rules.get("max_questions_per_round", 3)
        self.default_resolver = SmartDefaultResolver(rules)
    
    def generate_sequence(self, missing_required: List[str], missing_optional: List[str], 
                         collected_info: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """
        生成弹窗问题序列（合并为1-2轮）
        
        Returns:
            (弹窗序列, 智能默认值字典)
        """
        rounds = []
        smart_defaults = {}
        
        # Round 1: 必填缺失项（最多3个）
        if missing_required:
            round_1_questions = []
            for dim_id in missing_required[:self.max_per_round]:
                q_config = self.popup_questions.get(dim_id)
                if q_config:
                    # 尝试获取智能默认值
                    default_value, confidence, reason = self.default_resolver.resolve(dim_id, collected_info)
                    if default_value and confidence >= 0.5:
                        smart_defaults[dim_id] = {
                            "value": default_value,
                            "confidence": confidence,
                            "reason": reason
                        }
                    
                    question_data = {
                        "dimension_id": dim_id,
                        **q_config
                    }
                    
                    # 如果推断出默认值，标记为智能默认（不标注推荐，由用户自行选择）
                    if default_value:
                        for opt in question_data.get("options", []):
                            if opt.get("value") == default_value:
                                opt["smart_default"] = True
                                opt["default_reason"] = reason
                                break
                    
                    round_1_questions.append(question_data)
            
            if round_1_questions:
                note = "以下信息为生成讲话稿的必要条件，请补充"
                if smart_defaults:
                    note += f"\n（系统已根据场景推断{len(smart_defaults)}项默认值，可直接采用）"
                
                rounds.append({
                    "round": 1,
                    "focus": "required_missing",
                    "description": "必填信息补充",
                    "questions": round_1_questions,
                    "allow_skip": False,
                    "note": note,
                    "smart_defaults": smart_defaults
                })
        
        # Round 2: 所有选填项合并（最多3个，可跳过）
        if missing_optional:
            all_optional = missing_optional[:self.max_per_round]
            
            round_2_questions = []
            for dim_id in all_optional:
                q_config = self.popup_questions.get(dim_id)
                if q_config:
                    # 尝试获取智能默认值
                    default_value, confidence, reason = self.default_resolver.resolve(dim_id, collected_info)
                    if default_value and confidence >= 0.5:
                        smart_defaults[dim_id] = {
                            "value": default_value,
                            "confidence": confidence,
                            "reason": reason
                        }
                    
                    question_data = {
                        "dimension_id": dim_id,
                        **q_config
                    }
                    
                    # 如果推断出默认值，标记为智能默认（不标注推荐，由用户自行选择）
                    if default_value:
                        for opt in question_data.get("options", []):
                            if opt.get("value") == default_value:
                                opt["smart_default"] = True
                                opt["default_reason"] = reason
                                break
                    
                    round_2_questions.append(question_data)
            
            if round_2_questions:
                note = "以下信息有助于生成更精准的内容，可跳过"
                if smart_defaults:
                    auto_count = sum(1 for d in smart_defaults.values() if d.get("confidence", 0) >= 0.5)
                    if auto_count > 0:
                        note += f"\n（{auto_count}项已根据场景自动推断，可一键采用）"
                
                rounds.append({
                    "round": 2,
                    "focus": "optional_all",
                    "description": "选填信息补充",
                    "questions": round_2_questions,
                    "allow_skip": True,
                    "note": note,
                    "smart_defaults": smart_defaults
                })
        
        return rounds, smart_defaults


class InteractionEngine:
    """交互引擎主类；v3.3 指交互规则代际，包版本由 SKILL.md 维护。"""
    
    def __init__(self, config_path: str = None, skill_base_dir: Path = None):
        if config_path is None:
            config_path = DEFAULT_CONFIG_PATH
        
        self.config_path = config_path
        self.skill_base_dir = Path(skill_base_dir) if skill_base_dir else Path(__file__).parent.parent
        self.rules = self._load_config()
        
        self.parser = InputParser(self.rules)
        self.detector = MissingItemsDetector(self.rules)
        self.sequencer = PopupSequencer(self.rules)
        self.style_discoverer = StyleAutoDiscover(skill_base_dir)
    
    def _load_config(self) -> Dict[str, Any]:
        """加载交互规则配置"""
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            print(f"Error: Config file not found at {self.config_path}", file=sys.stderr)
            sys.exit(1)
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in config file: {e}", file=sys.stderr)
            sys.exit(1)
    
    def process_input(self, user_input: str) -> Dict[str, Any]:
        """
        处理用户输入，返回完整的交互分析结果
        
        v3.3流程：
        1. 检测输入类型（文本 vs Word文档）
        2. 如果是Word文档，先提取文本
        3. 解析输入，提取所有维度信息（含智能跳过标记）
        4. 自动发现领导风格
        5. 判定需要弹窗的维度
        6. 生成弹窗序列
        """
        # Step 0: v3.3 输入类型检测
        input_type_info = InputTypeDetector.detect(user_input)
        
        # 如果是Word文档，用提取的文本作为解析输入
        parse_input = user_input
        if input_type_info["type"] == "word_half_done" and input_type_info.get("extracted_text"):
            parse_input = input_type_info["extracted_text"]
        
        # Step 1: 解析输入
        parsed = self.parser.parse(parse_input)
        if parsed.get("style_tone", {}).get("detected"):
            canonical_tone = normalize_style_tone(parsed["style_tone"].get("value"))
            if canonical_tone:
                parsed["style_tone"]["value"] = canonical_tone
                parsed["style_tone"]["display"] = {
                    "material": "材料型谈参",
                    "ceremonial": "礼仪致辞",
                    "mobilizing": "动员演讲",
                }[canonical_tone]
        
        # Step 2: 自动发现风格
        style_info = self._auto_discover_style(parse_input)

        # 未指定风格时采用山西云时代行业层（yunc）；只有用户明确点名
        # 个人画像时才叠加该画像，不能把历史默认画像当作公共默认值。
        style_result = parsed.get("style_profile", {})
        selected_style = "yunc"
        if style_result.get("detected") and style_result.get("value"):
            selected_style = str(style_result["value"])
        if style_info and style_info.get("found"):
            profile_data = style_info.get("profile_data") or {}
            discovered_name = profile_data.get("leader_name") or Path(
                style_info.get("profile_path", "")
            ).stem
            if discovered_name.endswith("_profile"):
                discovered_name = discovered_name[:-8]
            selected_style = discovered_name or selected_style
        parsed["style_profile"] = {
            **style_result,
            "detected": True,
            "value": selected_style,
            "confidence": 1.0 if not style_result.get("detected") else style_result.get("confidence", 1.0),
            "name": style_result.get("name", "领导风格档案"),
            "required": False,
            "needs_popup": False,
            "defaulted": not style_result.get("detected") and not (style_info and style_info.get("found")),
            "clarity_level": "defaulted" if not style_result.get("detected") and not (style_info and style_info.get("found")) else "clear",
        }
        
        # Step 3: 判定需要弹窗的维度
        missing_required, missing_optional = self.detector.detect(parsed)
        
        # Step 3.5: 汇总已解析出的信息，供智能推断使用
        collected_info = {}
        for dim_id, result in parsed.items():
            if result.get("detected"):
                collected_info[dim_id] = {
                    "value": result.get("value"),
                    "confidence": result.get("confidence", 0)
                }
        # 如果风格发现成功，也加入已收集信息
        if style_info and style_info.get("found"):
            collected_info["style_profile"] = {
                "value": selected_style,
                "confidence": style_info.get("confidence", 0)
            }
        else:
            collected_info["style_profile"] = {
                "value": selected_style,
                "confidence": parsed["style_profile"].get("confidence", 1.0),
                "auto_defaulted": parsed["style_profile"].get("defaulted", False),
            }
        
        # Step 4: 先用智能默认值推断器获取默认值
        resolver = SmartDefaultResolver(self.rules)
        smart_defaults = {}
        
        # 计算已检测到的必填维度数量
        detected_required_count = sum(1 for d_id, r in parsed.items() 
                                      if r.get("detected") and r.get("required"))
        
        # 关键规则：哪些维度可以自动推断，哪些必须用户明确提供
        # content_theme 是核心内容维度，不能自动推断（用户没说主题就不能替用户决定写什么）
        # meeting_background 是必填会议背景，不按旧字段 meeting_scene 自动填掉
        # speaker_role 已移除，职务层级由风格档案 level 字段确定
        auto_inferable_required = set()
        never_auto_required = {"content_theme"}  # 绝不自动推断的必填项
        
        # 对每个缺失项尝试推断
        all_missing = list(missing_required) + list(missing_optional)
        for dim_id in all_missing:
            value, confidence, reason = resolver.resolve(dim_id, collected_info)
            if not value:
                continue
            
            # 核心规则：
            # 1. 如果是绝不自动推断的必填项（如content_theme），不自动填充
            if dim_id in never_auto_required and dim_id in missing_required:
                smart_defaults[dim_id] = {
                    "value": value,
                    "confidence": confidence * 0.1,  # 极低置信度，不自动应用
                    "reason": reason + "（内容主题必须由用户明确）"
                }
                continue
            
            # 2. 如果用户没有提供任何必填信息，则不对必填项使用默认值
            if dim_id in missing_required and detected_required_count == 0:
                smart_defaults[dim_id] = {
                    "value": value,
                    "confidence": confidence * 0.3,
                    "reason": reason + "（用户未提供足够上下文，建议确认）"
                }
                continue
            
            # 3. 可推断项在有部分上下文时可以自动推断。会议背景不在此列
            smart_defaults[dim_id] = {
                "value": value,
                "confidence": confidence,
                "reason": reason
            }
        
        # Step 5: 应用智能默认值（置信度 >= 0.5 的自动填充）
        auto_resolved = {}
        for dim_id, default_info in smart_defaults.items():
            if default_info.get("confidence", 0) >= 0.5:
                if dim_id in missing_required:
                    missing_required.remove(dim_id)
                    auto_resolved[dim_id] = default_info
                elif dim_id in missing_optional:
                    missing_optional.remove(dim_id)
                    auto_resolved[dim_id] = default_info
                
                collected_info[dim_id] = {
                    "value": default_info["value"],
                    "confidence": default_info["confidence"],
                    "auto_inferred": True,
                    "reason": default_info["reason"]
                }
        
        # Step 6: 应用默认值后重新生成弹窗序列（只针对仍未解决的维度）
        if missing_required or missing_optional:
            popup_sequence, _ = self.sequencer.generate_sequence(
                missing_required, missing_optional, collected_info
            )
        else:
            popup_sequence = []
        
        # Step 7: 判断是否可零弹窗
        can_zero_popup = len(missing_required) == 0
        
        # Step 8: 组装结果
        result = {
            "original_input": user_input,
            "input_type": input_type_info["type"],  # v3.3新增
            "input_type_info": input_type_info,      # v3.3新增
            "parsed_dimensions": parsed,
            "style_discovery": style_info,
            "missing_required": missing_required,
            "missing_optional": missing_optional,
            "popup_sequence": popup_sequence,
            "can_zero_popup": can_zero_popup,
            "collected_info": collected_info,
            "total_rounds": len(popup_sequence),
            "next_action": "generate" if can_zero_popup and not popup_sequence else "popup"
        }

        # Prompt 固定放在结构化结果中，供宿主 LLM 在收集完成后直接扩写。
        # 此模块负责整理上下文，不自行调用外部模型 API。
        if can_zero_popup:
            result["expansion_prompt"] = self.build_prompt_from_collected(
                collected_info,
                original_input=parse_input,
            )
        
        # 如果选填项存在但必填已完成，添加提示
        if can_zero_popup and missing_optional:
            result["optional_note"] = f"信息已完整（{len(collected_info)}项已提供），可直接生成。是否补充以下可选信息？"
        
        return result
    
    def _auto_discover_style(self, user_input: str) -> Dict[str, Any]:
        """自动发现领导风格"""
        # 尝试从输入中提取领导姓名
        leader_name = self.style_discoverer.extract_leader_name_from_input(user_input)
        
        if not leader_name:
            return {
                "searched": False,
                "message": "未检测到具体领导姓名，正式入口将按 config.style.default_preset 使用山西云时代行业层（默认 yunc）；不会自动叠加个人画像"
            }
        
        # 搜索本地档案和历史文件
        discovery = self.style_discoverer.discover(leader_name)
        
        return {
            "searched": True,
            "leader_name": leader_name,
            **discovery
        }
    
    def build_prompt_from_collected(
        self,
        collected_info: Dict[str, Any],
        original_input: str = "",
        template_text: str = "",
        style_parameters: Optional[Dict[str, Any]] = None,
    ) -> str:
        """用共享提示构造器生成提示，风格层由共享解析器统一解析。"""
        def value(key, default=""):
            item = collected_info.get(key, default)
            if isinstance(item, dict):
                return item.get("value", default)
            return item if item not in (None, "") else default

        style_name = str(value("style_profile", "yunc") or "yunc")
        if style_name.strip().lower() == "auto":
            style_name = "yunc"
        speech_type = normalize_speech_type(value("speech_type", "summary"))
        outline = value("outline", "")
        if isinstance(outline, (list, tuple)):
            outline = "\n".join(str(item) for item in outline)
        elif not isinstance(outline, str):
            outline = json.dumps(outline, ensure_ascii=False)

        resolved_style = resolve_style_layers(style_name, skill_root=self.skill_base_dir)
        effective_parameters = style_parameters or resolved_style["merged_parameters"]
        # The selected template and the writing rules must agree.  A material
        # template can arrive through a Chinese alias or through a learned
        # profile carrying style_mode=material; do not leave the default speech
        # rules in place for either route.
        profile_data = resolved_style.get("profile_data") or {}
        effective_mode = "material" if (
            speech_type in MATERIAL_SPEECH_TYPES
            or str(profile_data.get("style_mode") or "") == "material"
            or str(value("style_mode", "") or "") == "material"
        ) else "speech"
        return _shared_build_expansion_prompt(
            outline=outline,
            speech_type=speech_type,
            style_profile=resolved_style["style_name"],
            style_parameters=effective_parameters,
            expansion_plan=[],
            meeting_title=value("meeting_title"),
            meeting_background=value("meeting_background"),
            meeting_time=value("meeting_time"),
            meeting_location=value("meeting_location"),
            content_theme=value("content_theme"),
            key_points=value("key_points"),
            audience_level=value("audience_level", "downward"),
            length_preference=value("length_preference"),
            tone_preference=value("tone_preference"),
            special_requirements=value("special_requirements"),
            speaker_name=value("speaker_name"),
            speech_date=value("speech_date"),
            style_profile_text=resolved_style["profile_text"],
            original_input=original_input,
            template_text=template_text or _shared_load_template(speech_type),
            style_mode=effective_mode,
            style_tone=value("style_tone", ""),
            reference_draft=value("reference_draft", ""),
        )

def format_output(result: Dict[str, Any]) -> str:
    """格式化输出结果"""
    lines = []
    lines.append("=" * 60)
    lines.append("交互引擎分析结果 v1.7.0-yj")
    lines.append("=" * 60)
    lines.append("")
    
    # v3.3: 输入类型信息
    input_type = result.get("input_type", "text")
    input_info = result.get("input_type_info", {})
    lines.append(f"【输入类型】{input_type}")
    if input_info.get("message"):
        lines.append(f"  {input_info['message']}")
    if input_info.get("file_path"):
        lines.append(f"  文件: {input_info['file_path']}")
    lines.append("")
    
    # 用户输入
    lines.append(f"【用户输入】{result['original_input'][:200]}")
    lines.append("")
    
    # 风格自动发现
    style = result.get("style_discovery", {})
    if style.get("searched"):
        lines.append(f"【风格自动发现】{style.get('message', '')}")
        if style.get("found"):
            lines.append(f"  来源: {style.get('source_type', 'unknown')}")
            if style.get("profile_path"):
                lines.append(f"  档案: {style['profile_path']}")
            if style.get("history_files"):
                lines.append(f"  历史文件: {len(style['history_files'])}篇")
        lines.append("")
    
    # 已识别信息
    lines.append("【已识别信息】")
    for dim_id, info in result["parsed_dimensions"].items():
        status = "已识别" if info["detected"] else "未识别"
        value = info.get("value", "-") if info["detected"] else "-"
        conf = info.get("confidence", 0) if info["detected"] else 0
        req = "必填" if info["required"] else "选填"
        clarity = info.get("clarity_level", "missing")
        popup = "弹窗" if info.get("needs_popup", True) else "跳过"
        lines.append(f"  {info['name']} ({req}): {status} {value} (置信度: {conf:.1f}, 明确度: {clarity}, {popup})")
    lines.append("")
    
    # 缺失项
    parsed = result.get("parsed_dimensions") or {}
    names = {dim_id: info.get("name", dim_id) for dim_id, info in parsed.items()}
    lines.append(f"【需弹窗必填项】{len(result['missing_required'])}个")
    for dim_id in result["missing_required"]:
        lines.append(f"  - {names.get(dim_id, dim_id)}")
    
    lines.append(f"【需弹窗选填项】{len(result['missing_optional'])}个")
    for dim_id in result["missing_optional"]:
        lines.append(f"  - {names.get(dim_id, dim_id)}")
    lines.append("")
    
    # 弹窗序列
    lines.append(f"【弹窗轮次】{result['total_rounds']}轮")
    for round_config in result["popup_sequence"]:
        lines.append(f"\n  第{round_config['round']}轮 ({round_config['description']}) {'[可跳过]' if round_config['allow_skip'] else '[必填]'}:")
        if round_config.get("note"):
            lines.append(f"  提示: {round_config['note']}")
        for q in round_config["questions"]:
            q_name = names.get(q.get('dimension_id'), q.get('dimension_id'))
            lines.append(f"    - {q_name}：{q['question']}")
            for opt in q.get("options", []):
                lines.append(f"      • {opt['label']}")
    lines.append("")
    
    # 下一步行动
    next_action = result.get("next_action", "unknown")
    if next_action == "generate":
        lines.append("【下一步】信息已完整；将 expansion_prompt 交给宿主 LLM 扩写正文")
        if result.get("optional_note"):
            lines.append(f"  {result['optional_note']}")
    else:
        lines.append("【下一步】需要弹窗收集缺失信息")
    
    lines.append("")
    lines.append("=" * 60)
    
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="交互引擎 v1.7.0-yj - 输入类型检测+智能跳过+11基础维度/文体基调/参考原稿+扩写提示构造",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
使用示例:
  python3 interaction_engine.py --input "帮我写一份演讲稿"
  python3 interaction_engine.py --input "帮我按照领导A的风格，写一篇科技信息工作会议主持词"
  python3 interaction_engine.py --input "/path/to/half_done_speech.docx"
  python3 interaction_engine.py --input "季度总结，我是销售部门负责人，讲业绩和团队" --json
        """
    )
    parser.add_argument("--input", "-i", required=True, help="用户输入文本")
    parser.add_argument("--config", "-c", help="配置文件路径")
    parser.add_argument("--json", "-j", action="store_true", help="输出JSON格式结果")
    
    args = parser.parse_args()
    
    # 初始化引擎
    engine = InteractionEngine(config_path=args.config)
    
    # 处理输入
    result = engine.process_input(args.input)
    
    # 输出结果
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(format_output(result))
    
    # JSON 模式下提示已包含在 expansion_prompt 字段中，避免在 JSON 后追加文本破坏可解析性。
    if result.get("can_zero_popup") and not args.json:
        prompt = result.get("expansion_prompt") or engine.build_prompt_from_collected(result["collected_info"])
        print("\n【生成的扩写Prompt】")
        print(prompt)


if __name__ == "__main__":
    main()
