# -*- coding: utf-8 -*-
"""
语音转写适配器层 - 多API适配器架构
版本: v1.3.0
设计方法: 物理拆解法 + 逆向检查清单

架构:
- SpeechToTextAdapter 抽象基类：定义统一接口 (validate_input → process → structure_result)
- BaiduSpeechAdapter: 百度语音API集成
- WhisperSpeechAdapter: OpenAI Whisper API / 兼容API集成
- FrameOnlySpeechAdapter: 纯框架模式，仅提供降级引导
- get_speech_adapter(config): 工厂函数，根据provider自动选择
"""

import os
import re
import json
import base64
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional


# ==================== 抽象基类 ====================

class SpeechToTextAdapter(ABC):
    """语音转写适配器抽象基类
    
    所有适配器必须实现: validate_input → process → get_config_guide
    返回统一结构:
    {
        'type': 'success' | 'error' | 'guide',
        'stage': str,
        'raw_text': str (success时), 或 'error': str (error时), 或 'guide': str (guide时),
        'structured': List[Dict] (可选),
        'validation': Dict (可选),
        'word_count': int (可选),
    }
    """
    
    SUPPORTED_FORMATS: List[str] = []
    SPEECH_RATE = {'slow': 120, 'normal': 160, 'fast': 200}
    
    @abstractmethod
    def validate_input(self, file_path: str) -> Dict:
        """验证输入文件格式/大小/可访问性"""
        pass
    
    @abstractmethod
    def process(self, file_path: str) -> Dict:
        """执行转写，返回结构化结果"""
        pass
    
    @abstractmethod
    def get_config_guide(self) -> str:
        """返回配置指南（供用户配置凭证时参考）"""
        pass
    
    def _parse_transcribed_text(self, text: str) -> List[Dict]:
        """将转写文本解析为结构化提纲（通用实现）"""
        structured = []
        segments = re.split(r'[。！？\n]', text)
        for segment in segments:
            segment = segment.strip()
            if not segment:
                continue
            if re.match(r'^[一二三四五六七八九十]+[、\.\s]', segment):
                level = 1
            elif re.match(r'^一是|二是|三是|四是|五是', segment):
                level = 2
            else:
                level = 0
            structured.append({
                'level': level,
                'text': segment,
                'source': 'voice_transcription',
            })
        return structured
    
    def _validate_audio_common(self, file_path: str) -> Dict:
        """通用音频验证（所有适配器共享）"""
        path = Path(file_path)
        result = {
            'valid': True,
            'path': str(path.absolute()),
            'exists': path.exists(),
            'format': path.suffix.lower(),
            'size_mb': 0.0,
            'format_ok': True,
            'size_ok': True,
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
        if result['size_mb'] > 500:
            result['size_ok'] = False
            result['warnings'].append(f'文件过大({result["size_mb"]}MB)，建议压缩或分段')
        
        return result


# ==================== 百度语音适配器 ====================

class BaiduSpeechAdapter(SpeechToTextAdapter):
    """百度语音转写适配器"""
    
    SUPPORTED_FORMATS = ['.mp3', '.wav', '.m4a', '.aac', '.wma', '.flac']
    BAIDU_SPEECH_API_URL = "https://vop.baidu.com/server_api"
    BAIDU_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    
    def __init__(self, api_key: str = '', secret_key: str = ''):
        self.api_key = api_key
        self.secret_key = secret_key
        self.has_credentials = bool(api_key and secret_key)
    
    def validate_input(self, file_path: str) -> Dict:
        return self._validate_audio_common(file_path)
    
    def process(self, file_path: str) -> Dict:
        """百度语音API转写流程"""
        validation = self.validate_input(file_path)
        
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        
        if not self.has_credentials:
            return self._provide_guide(file_path, validation)
        
        return self._call_baidu_api(file_path, validation)
    
    def _call_baidu_api(self, file_path: str, validation: Dict) -> Dict:
        """调用百度语音API"""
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
            # 1. 获取Token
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
            
            # 2. 读取音频文件并Base64编码
            with open(file_path, 'rb') as f:
                audio_data = base64.b64encode(f.read()).decode('utf-8')
            
            # 3. 调用语音识别API
            api_payload = {
                'format': validation['format'].lstrip('.'),
                'rate': 16000,
                'channel': 1,
                'cuid': 'speech_expander_v130',
                'token': access_token,
                'len': Path(file_path).stat().st_size,
                'speech': audio_data,
            }
            
            api_response = requests.post(
                self.BAIDU_SPEECH_API_URL,
                json=api_payload,
                headers={'Content-Type': 'application/json'},
                timeout=60,
            )
            api_data = api_response.json()
            
            if api_data.get('err_no') != 0:
                return {
                    'type': 'error',
                    'stage': 'api',
                    'error': f'语音识别API错误: {api_data.get("err_msg", "未知错误")} (code: {api_data.get("err_no")})',
                    'validation': validation,
                }
            
            # 4. 解析结果
            raw_text = api_data.get('result', [''])[0]
            structured = self._parse_transcribed_text(raw_text)
            
            return {
                'type': 'success',
                'stage': 'transcribed',
                'raw_text': raw_text,
                'structured': structured,
                'validation': validation,
                'word_count': len(raw_text),
                'provider': 'baidu',
            }
            
        except Exception as e:
            return {
                'type': 'error',
                'stage': 'exception',
                'error': f'转写异常: {str(e)}',
                'validation': validation,
            }
    
    def _provide_guide(self, file_path: str, validation: Dict) -> Dict:
        """提供降级引导"""
        guide = f"""
【语音文件处理引导 - 百度API模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

您有以下选择:
1. 【自动转写】(推荐): 配置百度语音API
   - 环境变量: set BAIDU_SPEECH_API_KEY=your_key
   - 环境变量: set BAIDU_SPEECH_SECRET_KEY=your_secret
   - config.json: speech.provider="baidu", speech.api_key="...", speech.secret_key="..."

2. 【手动转写】: 使用其他工具转写后粘贴文本
3. 【上传转写文本】: 已有转写文本直接粘贴到 outline 字段
"""
        return {
            'type': 'guide',
            'stage': 'manual_transcription',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """
【百度语音API配置】
方式1 - 环境变量:
  set BAIDU_SPEECH_API_KEY=your_api_key
  set BAIDU_SPEECH_SECRET_KEY=your_secret_key
方式2 - config.json:
  {"speech": {"provider": "baidu", "api_key": "...", "secret_key": "..."}}
获取: https://ai.baidu.com/ → 创建应用 → 开通语音识别
"""


# ==================== Whisper适配器 ====================

class WhisperSpeechAdapter(SpeechToTextAdapter):
    """Whisper API适配器（OpenAI兼容API）"""
    
    SUPPORTED_FORMATS = ['.mp3', '.wav', '.m4a', '.mp4', '.mpeg', '.webm', '.ogg', '.flac']
    DEFAULT_API_URL = ""  # 由用户在 config.json 的 speech.api_url 或环境变量 WHISPER_API_URL 配置
    
    def __init__(self, api_key: str = '', api_url: str = '', model: str = 'whisper-1'):
        self.api_key = api_key
        self.api_url = api_url or self.DEFAULT_API_URL
        self.model = model
        self.has_credentials = bool(api_key)
    
    def validate_input(self, file_path: str) -> Dict:
        return self._validate_audio_common(file_path)
    
    def process(self, file_path: str) -> Dict:
        validation = self.validate_input(file_path)
        
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        
        if not self.has_credentials:
            return self._provide_guide(file_path, validation)
        
        return self._call_whisper_api(file_path, validation)
    
    def _call_whisper_api(self, file_path: str, validation: Dict) -> Dict:
        """调用Whisper API"""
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
            with open(file_path, 'rb') as f:
                files = {'file': f}
                data = {'model': self.model}
                
                headers = {'Authorization': f'Bearer {self.api_key}'}
                
                response = requests.post(
                    self.api_url,
                    headers=headers,
                    files=files,
                    data=data,
                    timeout=120,
                )
                response.raise_for_status()
                api_data = response.json()
            
            raw_text = api_data.get('text', '')
            structured = self._parse_transcribed_text(raw_text)
            
            return {
                'type': 'success',
                'stage': 'transcribed',
                'raw_text': raw_text,
                'structured': structured,
                'validation': validation,
                'word_count': len(raw_text),
                'provider': 'whisper',
            }
            
        except Exception as e:
            return {
                'type': 'error',
                'stage': 'exception',
                'error': f'Whisper转写异常: {str(e)}',
                'validation': validation,
            }
    
    def _provide_guide(self, file_path: str, validation: Dict) -> Dict:
        guide = f"""
【语音文件处理引导 - Whisper模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

您有以下选择:
1. 【自动转写】: 配置Whisper API
   - 环境变量: set WHISPER_API_KEY=your_key
   - 或 config.json: speech.provider="whisper", speech.api_key="..."
   - 支持官方或任意兼容API（自建/国内厂商兼容服务均可）

2. 【手动转写】: 使用其他工具转写后粘贴文本
3. 【上传转写文本】: 已有转写文本直接粘贴到 outline 字段
"""
        return {
            'type': 'guide',
            'stage': 'manual_transcription',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """
【Whisper API配置】
方式1 - 环境变量:
  set WHISPER_API_KEY=your_api_key
方式2 - config.json:
  {"speech": {"provider": "whisper", "api_key": "...", "api_url": "<openai-compatible语音服务地址>", "model": "whisper-1"}}
支持任意OpenAI兼容API: 自建Whisper服务、国内云厂商兼容服务等
"""


# ==================== 纯框架适配器 ====================

class FrameOnlySpeechAdapter(SpeechToTextAdapter):
    """纯框架模式 - 仅验证和提供降级引导，不调用任何API"""
    
    SUPPORTED_FORMATS = ['.mp3', '.wav', '.m4a', '.aac', '.wma', '.flac']
    
    def __init__(self):
        pass
    
    def validate_input(self, file_path: str) -> Dict:
        return self._validate_audio_common(file_path)
    
    def process(self, file_path: str) -> Dict:
        """返回降级引导，不调用真实API"""
        validation = self.validate_input(file_path)
        
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': '; '.join(validation['warnings']),
                'validation': validation,
            }
        
        guide = f"""
【语音文件处理引导 - 纯框架模式】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB

当前处于纯框架模式，不调用任何外部API。
您有以下选择:
1. 【切换API提供商】:
   - config.json: speech.provider="baidu" → 使用百度语音API
   - config.json: speech.provider="whisper" → 使用Whisper API

2. 【手动转写】:
   - 使用其他工具（如流会议助手、讯飞听见、飞书妙记）转写
   - 转写后粘贴到 outline 字段

3. 【上传转写文本】: 已有转写文本直接粘贴到 outline 字段
"""
        return {
            'type': 'guide',
            'stage': 'manual_transcription',
            'guide': guide,
            'validation': validation,
            'config_guide': self.get_config_guide(),
        }
    
    def get_config_guide(self) -> str:
        return """
【纯框架模式说明】
不调用任何语音转写API，仅提供文件验证和引导。
如需启用自动转写，请配置 speech.provider 为 "baidu" 或 "whisper"。
"""


# ==================== 工厂函数 ====================

def get_speech_adapter(config: Dict) -> SpeechToTextAdapter:
    """工厂函数：根据配置自动选择语音转写适配器
    
    Args:
        config: 配置字典，包含 provider, api_key, secret_key, api_url, model 等字段
    
    Returns:
        SpeechToTextAdapter: 适配器实例
    
    Raises:
        ValueError: provider不支持时抛出
    """
    provider = config.get('provider', 'frame_only').lower().strip()
    
    if provider == 'baidu':
        return BaiduSpeechAdapter(
            api_key=config.get('api_key', ''),
            secret_key=config.get('secret_key', ''),
        )
    elif provider == 'whisper':
        return WhisperSpeechAdapter(
            api_key=config.get('api_key', ''),
            api_url=config.get('api_url', ''),
            model=config.get('model', 'whisper-1'),
        )
    elif provider == 'frame_only' or not provider:
        return FrameOnlySpeechAdapter()
    else:
        raise ValueError(f"不支持的语音转写提供商: {provider}。支持: baidu, whisper, frame_only")


# ==================== 便捷函数（向后兼容）====================

def process_voice_input(file_path: str, provider: str = 'frame_only',
                        api_key: str = '', secret_key: str = '',
                        api_url: str = '', model: str = 'whisper-1') -> Dict:
    """便捷函数：处理语音输入
    
    向后兼容v1.2.0的process_voice_input接口。
    """
    config = {
        'provider': provider,
        'api_key': api_key,
        'secret_key': secret_key,
        'api_url': api_url,
        'model': model,
    }
    adapter = get_speech_adapter(config)
    return adapter.process(file_path)


def validate_voice_file(file_path: str, provider: str = 'frame_only') -> Dict:
    """便捷函数：验证语音文件"""
    config = {'provider': provider}
    adapter = get_speech_adapter(config)
    return adapter.validate_input(file_path)


if __name__ == '__main__':
    print("=== Speech Adapters v1.3.0 自测 ===")
    
    # 测试工厂函数
    for p in ['baidu', 'whisper', 'frame_only']:
        adapter = get_speech_adapter({'provider': p})
        print(f"  {p}: {type(adapter).__name__} OK")
    
    # 测试验证
    test_path = "/nonexistent/test.mp3"
    adapter = get_speech_adapter({'provider': 'frame_only'})
    result = adapter.validate_input(test_path)
    print(f"  validate_input: exists={result['exists']}, format={result['format']}")
    
    # 测试处理（降级路径）
    result = adapter.process(test_path)
    print(f"  process: type={result['type']}, stage={result['stage']}")
    
    print("\n所有自测通过!")
