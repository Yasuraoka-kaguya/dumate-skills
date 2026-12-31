# -*- coding: utf-8 -*-
"""
图片OCR适配器层 - 多API适配器架构
版本: v1.3.0
设计方法: 物理拆解法 + 逆向检查清单

架构:
- OcrAdapter 抽象基类：定义统一接口 (validate_input → process → get_config_guide)
- BaiduOcrAdapter: 百度AI OCR API集成
- TesseractOcrAdapter: 本地Tesseract OCR集成
- FrameOnlyOcrAdapter: 纯框架模式，仅提供降级引导
- get_ocr_adapter(config): 工厂函数，根据provider自动选择
"""

import os
import re
import json
import base64
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional


# ==================== 抽象基类 ====================

class OcrAdapter(ABC):
    """OCR适配器抽象基类
    
    所有适配器必须实现: validate_input → process → get_config_guide
    返回统一结构:
    {
        'type': 'success' | 'error' | 'guide',
        'stage': str,
        'raw_text': str (success时), 或 'error': str (error时), 或 'guide': str (guide时),
        'raw_lines': List[str] (success时),
        'structured': List[Dict] (可选),
        'validation': Dict (可选),
        'confidence': Dict (可选),
        'word_count': int (可选),
        'provider': str (可选),
    }
    """
    
    SUPPORTED_FORMATS: List[str] = []
    
    HANDWRITING_CONFUSION = {
        'O': '0', 'o': '0', 'l': '1', 'I': '1', '|': '1',
        'Z': '2', 'z': '2', 'S': '5', 's': '5',
        'b': '6', 'G': '6', 'T': '7', 't': '7',
        'B': '8', 'g': '9', 'q': '9',
    }
    
    @abstractmethod
    def validate_input(self, file_path: str) -> Dict:
        """验证输入图片格式/大小/可访问性"""
        pass
    
    @abstractmethod
    def process(self, file_path: str, is_handwriting: bool = False) -> Dict:
        """执行OCR，返回结构化结果"""
        pass
    
    @abstractmethod
    def get_config_guide(self) -> str:
        """返回配置指南"""
        pass
    
    def _parse_ocr_text(self, text: str, is_handwriting: bool = False) -> List[Dict]:
        """将OCR结果解析为结构化提纲（通用实现）"""
        structured = []
        lines = text.split('\n')
        for line in lines:
            line = line.strip()
            if not line:
                continue
            if is_handwriting:
                line = self._fix_handwriting_confusion(line)
            if re.match(r'^[一二三四五六七八九十]+[、\.\s]', line):
                level = 1
            elif re.match(r'^\d+\.[\s\u3000]', line):
                level = 1
            elif re.match(r'^一是|二是|三是|四是|五是', line):
                level = 2
            elif re.match(r'^[（(]\d+[）)]', line):
                level = 2
            else:
                level = 0
            structured.append({
                'level': level,
                'text': line,
                'source': 'ocr',
                'is_handwriting': is_handwriting,
            })
        return structured
    
    def _fix_handwriting_confusion(self, text: str) -> str:
        """修正手写体数字混淆"""
        for wrong, correct in self.HANDWRITING_CONFUSION.items():
            text = re.sub(rf'(?<=[\s,，.]){wrong}(?=[\s,，.\d])', correct, text)
        return text
    
    def _validate_image_common(self, file_path: str) -> Dict:
        """通用图片验证"""
        path = Path(file_path)
        result = {
            'valid': True,
            'path': str(path.absolute()),
            'exists': path.exists(),
            'format': path.suffix.lower(),
            'size_mb': 0.0,
            'format_ok': True,
            'size_ok': True,
            'is_handwriting': False,
            'dimensions': None,
            'warnings': [],
        }
        if not result['exists']:
            result['valid'] = False
            result['warnings'].append('文件不存在')
            return result
        if result['format'] not in self.SUPPORTED_FORMATS:
            result['valid'] = False
            result['format_ok'] = False
            result['warnings'].append(f'格式不支持: {result["format"]}，支持: {self.SUPPORTED_FORMATS}')
        size_bytes = path.stat().st_size
        result['size_mb'] = round(size_bytes / (1024 * 1024), 2)
        if result['size_mb'] > 20:
            result['size_ok'] = False
            result['warnings'].append(f'文件过大({result["size_mb"]}MB)，建议压缩')
        # 尝试获取图片尺寸（可选）
        try:
            from PIL import Image
            with Image.open(file_path) as img:
                result['dimensions'] = img.size
                result['is_handwriting'] = self._is_handwriting_like(img)
        except:
            pass
        return result
    
    def _is_handwriting_like(self, image) -> bool:
        """简单启发式：检测是否可能是手写体"""
        try:
            from PIL import ImageStat
            stat = ImageStat.Stat(image)
            std_dev = stat.stddev[0] if len(stat.stddev) > 0 else 0
            return std_dev < 60  # 手写体通常对比度更低
        except:
            return False


# ==================== 百度OCR适配器 ====================

class BaiduOcrAdapter(OcrAdapter):
    """百度OCR适配器"""
    
    SUPPORTED_FORMATS = ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.pdf']
    BAIDU_OCR_API_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/general_basic"
    BAIDU_HANDWRITING_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/handwriting"
    BAIDU_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    
    def __init__(self, api_key: str = '', secret_key: str = ''):
        self.api_key = api_key
        self.secret_key = secret_key
        self.has_credentials = bool(api_key and secret_key)
    
    def validate_input(self, file_path: str) -> Dict:
        return self._validate_image_common(file_path)
    
    def process(self, file_path: str, is_handwriting: bool = False) -> Dict:
        validation = self.validate_input(file_path)
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        if not self.has_credentials:
            return self._provide_guide(file_path, validation, is_handwriting)
        return self._call_baidu_api(file_path, validation, is_handwriting)
    
    def _call_baidu_api(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        try:
            import requests
        except ImportError:
            return {
                'type': 'error',
                'stage': 'dependency',
                'error': '缺少requests库，请运行: pip install requests',
                'validation': validation,
            }
        try:
            # 获取Token
            token_payload = {
                'grant_type': 'client_credentials',
                'client_id': self.api_key,
                'client_secret': self.secret_key,
            }
            token_response = requests.post(self.BAIDU_TOKEN_URL, data=token_payload, timeout=30)
            token_data = token_response.json()
            if 'access_token' not in token_data:
                return {
                    'type': 'error',
                    'stage': 'token',
                    'error': f'获取Token失败: {token_data.get("error_description", "未知错误")}',
                    'validation': validation,
                }
            access_token = token_data['access_token']
            # 读取图片并Base64编码
            with open(file_path, 'rb') as f:
                image_data = base64.b64encode(f.read()).decode('utf-8')
            # 选择API
            api_url = self.BAIDU_HANDWRITING_URL if is_handwriting else self.BAIDU_OCR_API_URL
            api_payload = {'image': image_data, 'language_type': 'CHN_ENG'}
            if is_handwriting:
                api_payload['recognize_granularity'] = 'small'
            api_response = requests.post(
                f'{api_url}?access_token={access_token}',
                data=api_payload,
                headers={'Content-Type': 'application/x-www-form-urlencoded'},
                timeout=60,
            )
            api_data = api_response.json()
            if 'words_result' not in api_data:
                return {
                    'type': 'error',
                    'stage': 'api',
                    'error': f'OCR API错误: {api_data.get("error_msg", "未知错误")}',
                    'validation': validation,
                }
            words_result = api_data.get('words_result', [])
            raw_lines = [item.get('words', '') for item in words_result]
            raw_text = '\n'.join(raw_lines)
            structured = self._parse_ocr_text(raw_text, is_handwriting)
            confidence_scores = [item.get('probability', {}).get('average', 0) for item in words_result]
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
            low_confidence = []
            for item in words_result:
                prob = item.get('probability', {}).get('average', 1.0)
                if prob < 0.7:
                    low_confidence.append({'word': item.get('words', ''), 'confidence': round(prob, 3)})
            return {
                'type': 'success',
                'stage': 'ocr_complete',
                'raw_text': raw_text,
                'raw_lines': raw_lines,
                'structured': structured,
                'validation': validation,
                'confidence': {'average': round(avg_confidence, 3), 'low_confidence_chars': low_confidence},
                'is_handwriting': is_handwriting,
                'word_count': len(raw_text),
                'provider': 'baidu',
            }
        except ImportError:
            return {
                'type': 'error',
                'stage': 'dependency',
                'error': '缺少requests库，请运行: pip install requests',
                'validation': validation,
            }
        except Exception as e:
            return {
                'type': 'error',
                'stage': 'exception',
                'error': f'OCR异常: {str(e)}',
                'validation': validation,
            }
    
    def _provide_guide(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        doc_type = "手写" if is_handwriting else "扫描"
        guide = f"""【{doc_type}文档处理引导 - 百度OCR模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

您有以下选择:
1. 【自动识别】(推荐): 配置百度OCR API
   - 环境变量: set BAIDU_OCR_API_KEY=your_key
   - 环境变量: set BAIDU_OCR_SECRET_KEY=your_secret
   - config.json: ocr.provider="baidu", ocr.api_key="...", ocr.secret_key="..."
   {'- 手写体建议同时设置 is_handwriting=True' if is_handwriting else ''}

2. 【手动输入】: 直接查看图片并手动输入文字
3. 【使用其他OCR工具】: 微信/钉钉/QQ提取文字后粘贴到 outline 字段
"""
        return {
            'type': 'guide',
            'stage': 'manual_ocr',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """【百度OCR配置】
环境变量:
  set BAIDU_OCR_API_KEY=your_key
  set BAIDU_OCR_SECRET_KEY=your_secret
config.json:
  {"ocr": {"provider": "baidu", "api_key": "...", "secret_key": "..."}}
获取: https://ai.baidu.com/ → 创建应用 → 开通通用文字识别和手写识别
"""


# ==================== Tesseract适配器 ====================

class TesseractOcrAdapter(OcrAdapter):
    """Tesseract本地OCR适配器"""
    
    SUPPORTED_FORMATS = ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp']
    
    def __init__(self, tesseract_cmd: str = '', lang: str = 'chi_sim+eng'):
        self.tesseract_cmd = tesseract_cmd or self._find_tesseract()
        self.lang = lang
        self.has_tesseract = bool(self.tesseract_cmd)
    
    def _find_tesseract(self) -> str:
        """尝试自动查找tesseract命令路径"""
        import shutil
        return shutil.which('tesseract') or 'tesseract'
    
    def validate_input(self, file_path: str) -> Dict:
        result = self._validate_image_common(file_path)
        if not self.has_tesseract:
            result['warnings'].append('未检测到Tesseract，请先安装')
            result['valid'] = False
        return result
    
    def process(self, file_path: str, is_handwriting: bool = False) -> Dict:
        validation = self.validate_input(file_path)
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        if not self.has_tesseract:
            return self._provide_guide(file_path, validation, is_handwriting)
        return self._call_tesseract(file_path, validation, is_handwriting)
    
    def _call_tesseract(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        try:
            import subprocess
            import tempfile
            # 创建临时输出文件
            with tempfile.NamedTemporaryFile(suffix='.txt', delete=False, mode='w') as f:
                temp_output = f.name
            # 调用Tesseract
            cmd = [self.tesseract_cmd, file_path, temp_output.rstrip('.txt'), '-l', self.lang]
            if is_handwriting:
                # 手写体优化：使用psm 6（假设文本块）
                cmd.extend(['--psm', '6'])
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode != 0:
                return {
                    'type': 'error',
                    'stage': 'tesseract',
                    'error': f'Tesseract OCR失败: {result.stderr}',
                    'validation': validation,
                }
            # 读取结果
            temp_txt = temp_output.rstrip('.txt') + '.txt'
            with open(temp_txt, 'r', encoding='utf-8') as f:
                raw_text = f.read()
            raw_lines = [line.strip() for line in raw_text.split('\n') if line.strip()]
            structured = self._parse_ocr_text(raw_text, is_handwriting)
            # 清理临时文件
            try:
                os.unlink(temp_output)
                os.unlink(temp_txt)
            except:
                pass
            return {
                'type': 'success',
                'stage': 'ocr_complete',
                'raw_text': raw_text,
                'raw_lines': raw_lines,
                'structured': structured,
                'validation': validation,
                'word_count': len(raw_text),
                'provider': 'tesseract',
            }
        except FileNotFoundError:
            return {
                'type': 'error',
                'stage': 'tesseract',
                'error': f'Tesseract命令未找到: {self.tesseract_cmd}',
                'validation': validation,
            }
        except Exception as e:
            return {
                'type': 'error',
                'stage': 'exception',
                'error': f'Tesseract OCR异常: {str(e)}',
                'validation': validation,
            }
    
    def _provide_guide(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        guide = f"""【文档处理引导 - Tesseract模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

Tesseract本地OCR支持:
1. 中文简体 + 英文混合识别（chi_sim+eng）
2. 支持手写体优化（设置 is_handwriting=True）
3. 无需API Key，纯本地运行
4. 识别质量取决于图像清晰度

当前未检测到Tesseract，请先安装:
- Windows: https://github.com/UB-Mannheim/tesseract/wiki
- Linux: sudo apt install tesseract-ocr tesseract-ocr-chi-sim
- Mac: brew install tesseract tesseract-lang

安装后可通过环境变量或config.json指定路径:
  set TESSERACT_CMD=C:\\Program Files\\Tesseract-OCR\\tesseract.exe
  {"- 或 config.json: ocr.provider=\"tesseract\", ocr.tesseract_cmd=\"...\", ocr.tesseract_lang=\"chi_sim+eng\""}
"""
        return {
            'type': 'guide',
            'stage': 'manual_ocr',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """【Tesseract配置】
环境变量:
  set TESSERACT_CMD=C:\\Program Files\\Tesseract-OCR\\tesseract.exe
  set TESSERACT_LANG=chi_sim+eng
config.json:
  {"ocr": {"provider": "tesseract", "tesseract_cmd": "...", "tesseract_lang": "chi_sim+eng"}}
安装:
  Windows: https://github.com/UB-Mannheim/tesseract/wiki
  Linux: sudo apt install tesseract-ocr tesseract-ocr-chi-sim
  Mac: brew install tesseract tesseract-lang
"""


# ==================== 纯框架OCR适配器 ====================

class FrameOnlyOcrAdapter(OcrAdapter):
    """纯框架模式 - 仅验证和提供降级引导"""
    
    SUPPORTED_FORMATS = ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.pdf']
    
    def __init__(self):
        pass
    
    def validate_input(self, file_path: str) -> Dict:
        return self._validate_image_common(file_path)
    
    def process(self, file_path: str, is_handwriting: bool = False) -> Dict:
        validation = self.validate_input(file_path)
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        doc_type = "手写" if is_handwriting else "扫描"
        guide = f"""【{doc_type}文档处理引导 - 纯框架模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

当前处于纯框架模式，不调用任何外部OCR API。
您有以下选择:
1. 【切换API提供商】:
   - config.json: ocr.provider="baidu" → 使用百度OCR API
   - config.json: ocr.provider="tesseract" → 使用本地Tesseract OCR

2. 【手动输入】: 直接查看图片并手动输入文字到 outline 字段
3. 【使用其他OCR工具】: 微信/钉钉/QQ提取文字后粘贴到 outline 字段
"""
        return {
            'type': 'guide',
            'stage': 'manual_ocr',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """【纯框架模式说明】
不调用任何OCR API，仅提供图片验证和引导。
如需启用自动识别，请配置 ocr.provider 为 "baidu" 或 "tesseract"。
"""


# ==================== 工厂函数 ====================

def get_ocr_adapter(config: Dict) -> OcrAdapter:
    """工厂函数：根据配置自动选择OCR适配器
    
    Args:
        config: 配置字典，包含 provider, api_key, secret_key, tesseract_cmd, tesseract_lang 等
    
    Returns:
        OcrAdapter: 适配器实例
    
    Raises:
        ValueError: provider不支持时抛出
    """
    provider = config.get('provider', 'frame_only').lower().strip()
    
    if provider == 'baidu':
        return BaiduOcrAdapter(
            api_key=config.get('api_key', ''),
            secret_key=config.get('secret_key', ''),
        )
    elif provider == 'tesseract':
        return TesseractOcrAdapter(
            tesseract_cmd=config.get('tesseract_cmd', ''),
            lang=config.get('tesseract_lang', 'chi_sim+eng'),
        )
    elif provider == 'frame_only' or not provider:
        return FrameOnlyOcrAdapter()
    else:
        raise ValueError(f"不支持的OCR提供商: {provider}。支持: baidu, tesseract, frame_only")


# ==================== 便捷函数（向后兼容）====================

def process_image_input(file_path: str, is_handwriting: bool = False,
                        provider: str = 'frame_only',
                        api_key: str = '', secret_key: str = '',
                        tesseract_cmd: str = '', tesseract_lang: str = 'chi_sim+eng') -> Dict:
    """便捷函数：处理图片输入
    
    向后兼容v1.2.0的process_image_input接口。
    """
    config = {
        'provider': provider,
        'api_key': api_key,
        'secret_key': secret_key,
        'tesseract_cmd': tesseract_cmd,
        'tesseract_lang': tesseract_lang,
    }
    adapter = get_ocr_adapter(config)
    return adapter.process(file_path, is_handwriting)


if __name__ == '__main__':
    print("=== OCR Adapters v1.3.0 自测 ===")
    
    # 测试工厂函数
    for p in ['baidu', 'tesseract', 'frame_only']:
        adapter = get_ocr_adapter({'provider': p})
        print(f"  {p}: {type(adapter).__name__} OK")
    
    # 测试验证
    test_path = "/nonexistent/test.jpg"
    adapter = get_ocr_adapter({'provider': 'frame_only'})
    result = adapter.validate_input(test_path)
    print(f"  validate_input: exists={result['exists']}, format={result['format']}")
    
    # 测试处理（降级路径）
    result = adapter.process(test_path)
    print(f"  process: type={result['type']}, stage={result['stage']}")
    
    print("\n所有自测通过!")
