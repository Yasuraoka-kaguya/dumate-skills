# -*- coding: utf-8 -*-
"""
语音转写前置处理器 - 支持语音文件→结构化提纲
版本: v1.2.0
设计方法: 系统循环图分析 + 六维分工-维度1/4

功能:
1. 语音文件格式检测与验证
2. 语音时长预估与分段建议
3. 百度语音API集成框架（在线转写）
4. 降级路径：语音不可用时提供手动转写引导
5. 转写后结构化解析（段落切分、主题标注）

配置:
- 环境变量 BAIDU_SPEECH_API_KEY / BAIDU_SPEECH_SECRET_KEY
- 或 config.json 中的 speech.api_key / speech.secret_key
"""

import os
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class VoiceProcessor:
    """
    语音输入处理器
    
    将语音文件转换为结构化讲话提纲。
    支持真实API集成和降级模拟两种模式。
    """
    
    # 支持的音频格式
    SUPPORTED_FORMATS = ['.mp3', '.wav', '.m4a', '.aac', '.wma', '.flac']
    
    # 语速估算（字/分钟）
    SPEECH_RATE = {
        'slow': 120,      # 较慢语速
        'normal': 160,    # 正常语速
        'fast': 200,      # 较快语速
    }
    
    # 百度语音API配置
    BAIDU_SPEECH_API_URL = "https://vop.baidu.com/server_api"
    BAIDU_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    
    def __init__(self, config_path: Optional[str] = None):
        """
        初始化语音处理器
        
        Args:
            config_path: 配置文件路径（可选，默认从环境变量读取）
        """
        self.config = self._load_config(config_path)
        self.api_key = self.config.get('api_key', '')
        self.secret_key = self.config.get('secret_key', '')
        self.has_credentials = bool(self.api_key and self.secret_key)
    
    def _load_config(self, config_path: Optional[str] = None) -> Dict:
        """加载配置：优先环境变量，其次config.json"""
        config = {}
        
        # 1. 尝试从环境变量读取
        config['api_key'] = os.environ.get('BAIDU_SPEECH_API_KEY', '')
        config['secret_key'] = os.environ.get('BAIDU_SPEECH_SECRET_KEY', '')
        
        # 2. 尝试从config.json读取（如果环境变量为空）
        if not (config['api_key'] and config['secret_key']):
            if config_path is None:
                # 默认查找技能根目录的config.json
                skill_root = Path(__file__).parent.parent
                config_path = skill_root / 'config.json'
            
            path = Path(config_path)
            if path.exists():
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        file_config = json.load(f)
                        speech_config = file_config.get('speech', {})
                        if not config['api_key']:
                            config['api_key'] = speech_config.get('api_key', '')
                        if not config['secret_key']:
                            config['secret_key'] = speech_config.get('secret_key', '')
                except Exception as e:
                    print(f"[警告] 读取config.json失败: {e}")
        
        return config
    
    def validate_audio_file(self, file_path: str) -> Dict:
        """
        验证音频文件格式和基本属性
        
        Args:
            file_path: 音频文件路径
        
        Returns:
            验证结果字典
        """
        path = Path(file_path)
        result = {
            'valid': False,
            'path': str(path.absolute()),
            'exists': path.exists(),
            'format': path.suffix.lower(),
            'supported': False,
            'size_mb': 0,
            'estimated_duration_min': 0,
            'estimated_word_count': 0,
            'segment_suggestion': [],
            'error': None,
        }
        
        if not result['exists']:
            result['error'] = f'文件不存在: {file_path}'
            return result
        
        if result['format'] not in self.SUPPORTED_FORMATS:
            result['error'] = f'不支持的格式: {result["format"]}，支持: {", ".join(self.SUPPORTED_FORMATS)}'
            return result
        
        result['supported'] = True
        
        # 估算文件大小
        size_bytes = path.stat().st_size
        result['size_mb'] = round(size_bytes / (1024 * 1024), 2)
        
        # 估算时长（基于mp3平均码率128kbps估算）
        # 更精确的估算需要读取音频元数据，这里用粗略估算
        bitrate = 128000  # 128 kbps default
        duration_sec = size_bytes * 8 / bitrate
        result['estimated_duration_min'] = round(duration_sec / 60, 1)
        
        # 估算字数（正常语速160字/分钟）
        result['estimated_word_count'] = int(result['estimated_duration_min'] * self.SPEECH_RATE['normal'])
        
        # 分段建议（超过10分钟建议分段）
        if result['estimated_duration_min'] > 10:
            segments = int(result['estimated_duration_min'] / 10) + 1
            result['segment_suggestion'] = [
                f"建议将音频分为{segments}段处理（每段约10分钟）",
                "分段处理可提高转写准确率",
            ]
        
        result['valid'] = True
        return result
    
    def process(self, file_path: str, auto_transcribe: bool = False) -> Dict:
        """
        处理语音文件
        
        Args:
            file_path: 音频文件路径
            auto_transcribe: 是否自动调用API转写（需要配置API Key）
        
        Returns:
            处理结果字典
        """
        # Step 1: 验证文件
        validation = self.validate_audio_file(file_path)
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': validation['error'],
                'validation': validation,
            }
        
        # Step 2: 检查API凭证
        if auto_transcribe and not self.has_credentials:
            return {
                'type': 'error',
                'stage': 'credentials',
                'error': '未配置百度语音API凭证。请在环境变量设置 BAIDU_SPEECH_API_KEY 和 BAIDU_SPEECH_SECRET_KEY，或在 config.json 中配置 speech.api_key 和 speech.secret_key',
                'validation': validation,
                'config_guide': self._get_config_guide(),
            }
        
        # Step 3: 转写
        if auto_transcribe:
            return self._transcribe_with_api(file_path, validation)
        else:
            # 降级路径：提供手动转写引导
            return self._provide_transcribe_guide(file_path, validation)
    
    def _transcribe_with_api(self, file_path: str, validation: Dict) -> Dict:
        """
        调用百度语音API进行转写
        
        注意: 需要真实的API Key和有效的网络连接
        """
        try:
            import requests
            
            # 1. 获取Access Token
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
            import base64
            with open(file_path, 'rb') as f:
                audio_data = base64.b64encode(f.read()).decode('utf-8')
            
            # 3. 调用语音识别API
            api_payload = {
                'format': validation['format'].lstrip('.'),
                'rate': 16000,
                'channel': 1,
                'cuid': 'speech_expander_v120',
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
                'confidence': api_data.get('sn', [{}])[0].get('confidence', 'N/A'),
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
                'error': f'转写异常: {str(e)}',
                'validation': validation,
            }
    
    def _parse_transcribed_text(self, text: str) -> List[Dict]:
        """
        将转写后的文本解析为结构化提纲
        
        识别模式:
        - "第一""第二" → 一级条目
        - "一是""二是" → 二级条目
        - 句号分段 → 段落
        """
        structured = []
        
        # 按句号分段
        segments = re.split(r'[。！？\n]', text)
        
        for segment in segments:
            segment = segment.strip()
            if not segment:
                continue
            
            # 判断层级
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
    
    def _provide_transcribe_guide(self, file_path: str, validation: Dict) -> Dict:
        """
        提供手动转写引导（降级路径）
        """
        guide = f"""
【语音文件处理引导】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB
- 预估时长: {validation['estimated_duration_min']} 分钟
- 预估字数: {validation['estimated_word_count']} 字

处理建议:
{"".join([f"\n- {s}" for s in validation['segment_suggestion']]) if validation['segment_suggestion'] else "- 时长适中，可直接处理"}

您有以下选择:
1. 【自动转写】(推荐): 配置百度语音API后自动转写
   - 设置环境变量: set BAIDU_SPEECH_API_KEY=your_key
   - 设置环境变量: set BAIDU_SPEECH_SECRET_KEY=your_secret
   - 重新运行，设置 auto_transcribe=True

2. 【手动转写】: 使用其他工具转写后粘贴文本
   - 推荐工具: 如流会议助手、讯飞听见、飞书妙记
   - 转写后使用 outline 参数直接输入文本

3. 【上传转写文本】: 如果已有转写文本，直接粘贴到 outline 字段
"""
        
        return {
            'type': 'guide',
            'stage': 'manual_transcription',
            'guide': guide,
            'validation': validation,
            'config_guide': self._get_config_guide(),
        }
    
    def _get_config_guide(self) -> str:
        """获取配置指南"""
        return """
【百度语音API配置指南】

方式1 - 环境变量（推荐，适合团队协作）:
```bash
# Windows
set BAIDU_SPEECH_API_KEY=your_api_key
set BAIDU_SPEECH_SECRET_KEY=your_secret_key

# Linux/Mac
export BAIDU_SPEECH_API_KEY=your_api_key
export BAIDU_SPEECH_SECRET_KEY=your_secret_key
```

方式2 - config.json（适合个人使用）:
在技能根目录创建 config.json:
```json
{
  "speech": {
    "api_key": "your_api_key",
    "secret_key": "your_secret_key"
  }
}
```

获取API Key:
1. 访问 https://ai.baidu.com/
2. 注册/登录百度AI开放平台账号
3. 创建应用，选择"语音识别"服务
4. 获取 API Key 和 Secret Key
"""


# ===== 便捷函数 =====

def process_voice_input(file_path: str, auto_transcribe: bool = False, config_path: Optional[str] = None) -> Dict:
    """便捷函数：处理语音输入"""
    processor = VoiceProcessor(config_path)
    return processor.process(file_path, auto_transcribe)


def validate_voice_file(file_path: str) -> Dict:
    """便捷函数：验证语音文件"""
    processor = VoiceProcessor()
    return processor.validate_audio_file(file_path)


if __name__ == '__main__':
    print("=== VoiceProcessor v1.2.0 自测 ===\n")
    
    # Test 1: 验证不存在的文件
    result1 = validate_voice_file('/nonexistent/file.mp3')
    print(f"[Test 1] 不存在的文件: valid={result1['valid']}, error={result1['error']}")
    
    # Test 2: 验证格式不支持
    result2 = validate_voice_file('/tmp/test.ogg')
    print(f"[Test 2] 不支持格式: valid={result2['valid']}, error={result2['error']}")
    
    # Test 3: 处理不存在的文件
    result3 = process_voice_input('/nonexistent/file.mp3')
    print(f"[Test 3] 处理不存在文件: type={result3['type']}, stage={result3['stage']}")
    
    # Test 4: 检查配置加载
    processor = VoiceProcessor()
    print(f"[Test 4] 配置加载: has_credentials={processor.has_credentials}")
    if not processor.has_credentials:
        print("  未配置API Key，将使用手动转写引导模式")
    
    # Test 5: 文本解析
    test_text = "第一，上半年工作回顾。一是项目推进顺利。二是数据质量提升。第二，下半年部署。一是加强管理。"
    parsed = processor._parse_transcribed_text(test_text)
    print(f"[Test 5] 文本解析: {len(parsed)}段")
    for p in parsed:
        print(f"  L{p['level']}: {p['text'][:20]}...")
    
    print("\n=== 自测完成 ===")
