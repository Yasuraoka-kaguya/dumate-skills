# -*- coding: utf-8 -*-
"""
图片OCR前置处理器 - 支持手写/扫描提纲→结构化文本
版本: v1.4.4
设计方法: 系统循环图分析 + 六维分工-维度1/4

功能:
1. 图片格式检测与验证
2. 百度OCR API集成框架（通用文字识别/手写识别）
3. OCR结果结构化解析（序号/层级/关键词提取）
4. 降级路径：图片不可用时提供手动输入引导
5. 手写体优化（字迹模糊时的置信度标注）

配置:
- 环境变量 BAIDU_OCR_API_KEY / BAIDU_OCR_SECRET_KEY
- 或 config.json 中的 ocr.api_key / ocr.secret_key
"""

import os
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class OCRProcessor:
    """
    图片OCR处理器
    
    将手写/扫描的图片转换为结构化讲话提纲。
    支持真实API集成和降级模拟两种模式。
    """
    
    # 支持的图片格式
    SUPPORTED_FORMATS = ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.pdf']
    
    # 百度OCR API配置
    BAIDU_OCR_API_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/general_basic"
    BAIDU_HANDWRITING_URL = "https://aip.baidubce.com/rest/2.0/ocr/v1/handwriting"
    BAIDU_TOKEN_URL = "https://aip.baidubce.com/oauth/2.0/token"
    
    # 手写体常见混淆字符映射
    HANDWRITING_CONFUSION = {
        'O': '0', 'o': '0',
        'l': '1', 'I': '1', '|': '1',
        'Z': '2', 'z': '2',
        'S': '5', 's': '5',
        'b': '6', 'G': '6',
        'T': '7', 't': '7',
        'B': '8', 'g': '9', 'q': '9',
    }
    
    def __init__(self, config_path: Optional[str] = None):
        """
        初始化OCR处理器
        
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
        config['api_key'] = os.environ.get('BAIDU_OCR_API_KEY', '')
        config['secret_key'] = os.environ.get('BAIDU_OCR_SECRET_KEY', '')
        
        # 2. 尝试从config.json读取（如果环境变量为空）
        if not (config['api_key'] and config['secret_key']):
            if config_path is None:
                skill_root = Path(__file__).parent.parent
                config_path = skill_root / 'config.json'
            
            path = Path(config_path)
            if path.exists():
                try:
                    with open(path, 'r', encoding='utf-8') as f:
                        file_config = json.load(f)
                        ocr_config = file_config.get('ocr', {})
                        if not config['api_key']:
                            config['api_key'] = ocr_config.get('api_key', '')
                        if not config['secret_key']:
                            config['secret_key'] = ocr_config.get('secret_key', '')
                except Exception as e:
                    print(f"[警告] 读取config.json失败: {e}")
        
        return config
    
    def validate_image(self, file_path: str) -> Dict:
        """
        验证图片文件
        
        Args:
            file_path: 图片文件路径
        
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
            'dimensions': None,
            'is_handwriting': False,
            'error': None,
        }
        
        if not result['exists']:
            result['error'] = f'文件不存在: {file_path}'
            return result
        
        if result['format'] not in self.SUPPORTED_FORMATS:
            result['error'] = f'不支持的格式: {result["format"]}，支持: {", ".join(self.SUPPORTED_FORMATS)}'
            return result
        
        result['supported'] = True
        
        # 文件大小
        size_bytes = path.stat().st_size
        result['size_mb'] = round(size_bytes / (1024 * 1024), 2)
        
        # 尝试获取图片尺寸
        try:
            from PIL import Image
            with Image.open(path) as img:
                result['dimensions'] = img.size
                # 简单判断是否为手写：长宽比和分辨率特征
                width, height = img.size
                if height > width * 2:  # 细长图片可能是手写纸条
                    result['is_handwriting'] = True
        except ImportError:
            pass  # PIL不可用时不获取尺寸
        except Exception:
            pass
        
        # 文件大小过大警告
        if result['size_mb'] > 4:
            result['warning'] = '图片过大（>4MB），建议压缩后处理以提高识别速度'
        
        result['valid'] = True
        return result
    
    def process(self, file_path: str, is_handwriting: bool = False, auto_ocr: bool = False) -> Dict:
        """
        处理图片文件
        
        Args:
            file_path: 图片文件路径
            is_handwriting: 是否为手写体（影响API选择和后续处理）
            auto_ocr: 是否自动调用API识别（需要配置API Key）
        
        Returns:
            处理结果字典
        """
        # Step 1: 验证图片
        validation = self.validate_image(file_path)
        if not validation['valid']:
            return {
                'type': 'error',
                'stage': 'validation',
                'error': validation['error'],
                'validation': validation,
            }
        
        # Step 2: 检查API凭证
        if auto_ocr and not self.has_credentials:
            return {
                'type': 'error',
                'stage': 'credentials',
                'error': '未配置百度OCR API凭证。请在环境变量设置 BAIDU_OCR_API_KEY 和 BAIDU_OCR_SECRET_KEY，或在 config.json 中配置 ocr.api_key 和 ocr.secret_key',
                'validation': validation,
                'config_guide': self._get_config_guide(),
            }
        
        # Step 3: 识别
        if auto_ocr:
            return self._ocr_with_api(file_path, validation, is_handwriting)
        else:
            return self._provide_ocr_guide(file_path, validation, is_handwriting)
    
    def _ocr_with_api(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        """
        调用百度OCR API进行识别
        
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
            
            # 2. 读取图片并Base64编码
            import base64
            with open(file_path, 'rb') as f:
                image_data = base64.b64encode(f.read()).decode('utf-8')
            
            # 3. 选择API：手写体用手写识别，打印体用通用识别
            api_url = self.BAIDU_HANDWRITING_URL if is_handwriting else self.BAIDU_OCR_API_URL
            
            api_payload = {
                'image': image_data,
                'language_type': 'CHN_ENG',
            }
            
            # 手写识别额外参数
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
            
            # 4. 解析结果
            words_result = api_data.get('words_result', [])
            raw_lines = [item.get('words', '') for item in words_result]
            raw_text = '\n'.join(raw_lines)
            
            # 5. 结构化解析
            structured = self._parse_ocr_text(raw_text, is_handwriting)
            
            # 6. 置信度分析
            confidence_scores = [item.get('probability', {}).get('average', 0) for item in words_result]
            avg_confidence = sum(confidence_scores) / len(confidence_scores) if confidence_scores else 0
            
            return {
                'type': 'success',
                'stage': 'ocr_complete',
                'raw_text': raw_text,
                'raw_lines': raw_lines,
                'structured': structured,
                'validation': validation,
                'confidence': {
                    'average': round(avg_confidence, 3),
                    'low_confidence_chars': self._find_low_confidence_chars(words_result),
                },
                'is_handwriting': is_handwriting,
                'word_count': len(raw_text),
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
    
    def _parse_ocr_text(self, text: str, is_handwriting: bool = False) -> List[Dict]:
        """
        将OCR结果解析为结构化提纲
        
        手写体特殊处理:
        - 识别序号标记（一、二、三/1. 2. 3.）
        - 识别层级缩进（空格/Tab前缀）
        - 数字混淆修正（O→0, l→1等）
        """
        structured = []
        lines = text.split('\n')
        
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            # 手写体数字混淆修正
            if is_handwriting:
                line = self._fix_handwriting_confusion(line)
            
            # 判断层级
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
        """
        修正手写体数字混淆（v1.4.4 P-05修复）
        
        根因：HANDWRITING_CONFUSION 含 '|': '1'，而 '|' 是正则 alternation
        特殊字符，未转义时被解释为零宽断言，导致向所有匹配位置全局插入补字符
        （如 "87%"→"1817%1"、"1."→"111.1"）。
        
        v1.4.4修复：
        1. re.escape(wrong) 转义正则特殊字符，'|' 按字面匹配；
        2. 上下文限定为"数字上下文"——wrong 前后至少一侧是
           数字/标点/字符串边界，避免误伤正文中的字母。
        """
        # 首尾补空格标记字符串边界（lookbehind内不支持^|变宽断言）
        tmp = ' ' + text + ' '
        for wrong, correct in self.HANDWRITING_CONFUSION.items():
            escaped = re.escape(wrong)
            # 前后边界：空白、逗号/句号、数字（补空格使首尾字符也参与判断）
            tmp = re.sub(
                rf'(?<=[\s,，.\d]){escaped}(?=[\s,，.\d])',
                correct, tmp
            )
        return tmp[1:-1]
    
    def _find_low_confidence_chars(self, words_result: List[Dict]) -> List[Dict]:
        """找出低置信度的字符"""
        low_confidence = []
        for item in words_result:
            prob = item.get('probability', {})
            avg_prob = prob.get('average', 1.0)
            if avg_prob < 0.7:  # 置信度低于70%
                low_confidence.append({
                    'word': item.get('words', ''),
                    'confidence': round(avg_prob, 3),
                })
        return low_confidence
    
    def _provide_ocr_guide(self, file_path: str, validation: Dict, is_handwriting: bool) -> Dict:
        """
        提供手动OCR引导（降级路径）
        """
        doc_type = "手写" if is_handwriting else "扫描"
        
        guide = f"""
【{doc_type}文档处理引导】

文件信息:
- 路径: {validation['path']}
- 格式: {validation['format']}
- 大小: {validation['size_mb']} MB
{"- 尺寸: " + str(validation['dimensions'][0]) + "x" + str(validation['dimensions'][1]) if validation['dimensions'] else ""}
{"- 检测到可能为手写体" if validation['is_handwriting'] else ""}

处理建议:
{"- " + validation['warning'] if validation.get('warning') else "- 图片格式和大小符合要求"}

您有以下选择:
1. 【自动识别】(推荐): 配置百度OCR API后自动识别
   - 设置环境变量: set BAIDU_OCR_API_KEY=your_key
   - 设置环境变量: set BAIDU_OCR_SECRET_KEY=your_secret
   - 重新运行，设置 auto_ocr=True
   {"- 建议同时设置 is_handwriting=True 以启用手写体优化" if is_handwriting else ""}

2. 【手动输入】: 直接查看图片并手动输入文字
   - 将图片中的文字逐行输入到 outline 字段
   - 保持原有的层级结构（一、二、三 / 一是、二是）

3. 【使用其他OCR工具】: 使用微信/钉钉/QQ的提取文字功能
   - 将识别后的文本粘贴到 outline 字段
   - 注意检查数字和标点的准确性
"""
        
        return {
            'type': 'guide',
            'stage': 'manual_ocr',
            'guide': guide,
            'validation': validation,
            'config_guide': self._get_config_guide(),
        }
    
    def _get_config_guide(self) -> str:
        """获取配置指南"""
        return """
【百度OCR API配置指南】

方式1 - 环境变量（推荐，适合团队协作）:
```bash
# Windows
set BAIDU_OCR_API_KEY=your_api_key
set BAIDU_OCR_SECRET_KEY=your_secret_key

# Linux/Mac
export BAIDU_OCR_API_KEY=your_api_key
export BAIDU_OCR_SECRET_KEY=your_secret_key
```

方式2 - config.json（适合个人使用）:
在技能根目录创建 config.json:
```json
{
  "ocr": {
    "api_key": "your_api_key",
    "secret_key": "your_secret_key"
  }
}
```

获取API Key:
1. 访问 https://ai.baidu.com/
2. 注册/登录百度AI开放平台账号
3. 创建应用，选择"通用文字识别"和"手写文字识别"服务
4. 获取 API Key 和 Secret Key
"""


# ===== 便捷函数 =====

def process_image_input(file_path: str, is_handwriting: bool = False, auto_ocr: bool = False, config_path: Optional[str] = None) -> Dict:
    """便捷函数：处理图片输入"""
    processor = OCRProcessor(config_path)
    return processor.process(file_path, is_handwriting, auto_ocr)


def validate_image_file(file_path: str) -> Dict:
    """便捷函数：验证图片文件"""
    processor = OCRProcessor()
    return processor.validate_image(file_path)


if __name__ == '__main__':
    print("=== OCRProcessor v1.4.4 自测（P-05修复）===\n")
    
    # Test 1: 验证不存在的文件
    result1 = validate_image_file('/nonexistent/file.jpg')
    print(f"[Test 1] 不存在的文件: valid={result1['valid']}, error={result1['error']}")
    
    # Test 2: 验证格式不支持
    result2 = validate_image_file('/tmp/test.gif')
    print(f"[Test 2] 不支持格式: valid={result2['valid']}, error={result2['error']}")
    
    # Test 3: 处理不存在的文件
    result3 = process_image_input('/nonexistent/file.jpg')
    print(f"[Test 3] 处理不存在文件: type={result3['type']}, stage={result3['stage']}")
    
    # Test 4: 检查配置加载
    processor = OCRProcessor()
    print(f"[Test 4] 配置加载: has_credentials={processor.has_credentials}")
    if not processor.has_credentials:
        print("  未配置API Key，将使用手动识别引导模式")
    
    # Test 5: 手写体混淆修正（v1.4.4 P-05）
    test_text = "O1l项目完成率87%，覆盖B个省份。"
    fixed = processor._fix_handwriting_confusion(test_text)
    print(f"[Test 5] 手写体修正: '{test_text}' → '{fixed}'")
    # P-05断言: 87%/数字序列/编号不被破坏（原bug: 87%→1817%1, 1.→111.1）
    assert '87%' in fixed, f"P-05 FAIL: 87%被破坏 → {fixed}"
    # 合理的数字上下文修正保留：行首O→0（后随数字）
    assert fixed.startswith('01l'), f"P-05 FAIL: 行首O未修/误修 → {fixed}"
    # 非数字上下文字母不误伤（"覆盖B个"中B前后为中文，不修）
    assert 'B个' in fixed, f"P-05 FAIL: 非数字上下文B被误修 → {fixed}"
    print("  (PASS: 87%保持原样, 行首O→0, 非数字上下文不误伤)")
    
    # Test 6: OCR文本解析
    test_ocr = "一、上半年工作回顾\n一是项目推进顺利\n二是数据质量提升\n二、下半年部署\n1. 加强管理\n2. 推进二期"
    parsed = processor._parse_ocr_text(test_ocr, is_handwriting=True)
    print(f"[Test 6] OCR解析: {len(parsed)}段")
    for p in parsed:
        print(f"  L{p['level']}: {p['text'][:20]}...")
    
    print("\n=== 自测完成 ===")
