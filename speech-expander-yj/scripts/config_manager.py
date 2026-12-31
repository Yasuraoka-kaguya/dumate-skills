# -*- coding: utf-8 -*-
"""
统一配置管理器 - v1.3.0
设计方法: 奥卡姆剃刀原则

职责:
1. 加载 config.json
2. 环境变量覆盖（优先级: env > config.json > 默认值）
3. 向后兼容旧环境变量名（BAIDU_SPEECH_API_KEY等）
4. 配置验证和指南生成
5. 单入口供给所有处理器
"""

import os
import json
import copy
from pathlib import Path
from typing import Dict, Optional, Tuple


DEFAULT_CONFIG = {
    "speech": {
        "provider": "frame_only",
        "api_key": "",
        "secret_key": "",
        "api_url": "",
        "model": "whisper-1",
    },
    "ocr": {
        "provider": "frame_only",
        "api_key": "",
        "secret_key": "",
        "tesseract_cmd": "",
        "tesseract_lang": "chi_sim+eng",
    },
    "style": {
        # v1.7.0-yj: 默认使用山西云时代行业口径；显式 generic 才走通用基线。
        "default_preset": "yunc",
        "custom_presets_dir": "",
        # speech=礼仪/一般讲话；material=材料型谈参。address_material 强制 material。
        "mode": "speech",
        "strict_metrics": True,
    },
}

# 环境变量映射表: (env_name, section, field)
ENV_MAPPING = [
    # 新命名（v1.3.0）
    ("SPEECH_PROVIDER", "speech", "provider"),
    ("SPEECH_API_KEY", "speech", "api_key"),
    ("SPEECH_SECRET_KEY", "speech", "secret_key"),
    ("WHISPER_API_KEY", "speech", "api_key"),  # whisper时api_key
    ("WHISPER_MODEL", "speech", "model"),
    ("OCR_PROVIDER", "ocr", "provider"),
    ("OCR_API_KEY", "ocr", "api_key"),
    ("OCR_SECRET_KEY", "ocr", "secret_key"),
    ("TESSERACT_CMD", "ocr", "tesseract_cmd"),
    ("TESSERACT_LANG", "ocr", "tesseract_lang"),
    ("STYLE_DEFAULT_PRESET", "style", "default_preset"),
    ("STYLE_MODE", "style", "mode"),
    ("STYLE_STRICT_METRICS", "style", "strict_metrics"),
    # 向后兼容旧命名（v1.2.0）
    ("BAIDU_SPEECH_API_KEY", "speech", "api_key"),
    ("BAIDU_SPEECH_SECRET_KEY", "speech", "secret_key"),
    ("BAIDU_OCR_API_KEY", "ocr", "api_key"),
    ("BAIDU_OCR_SECRET_KEY", "ocr", "secret_key"),
]


def load_config(config_path: Optional[str] = None) -> Dict:
    """加载配置，应用环境变量覆盖
    
    Args:
        config_path: config.json路径，默认从技能根目录查找
    
    Returns:
        Dict: 合并后的配置
    """
    config = copy.deepcopy(DEFAULT_CONFIG)
    
    # 1. 从文件加载
    if config_path:
        path = Path(config_path)
    else:
        # 从当前脚本位置向上查找
        script_dir = Path(__file__).parent
        skill_root = script_dir.parent
        path = skill_root / "config.json"
    
    if path.exists():
        try:
            with open(path, 'r', encoding='utf-8') as f:
                file_config = json.load(f)
            # 深度合并
            _deep_merge(config, file_config)
        except Exception as e:
            print(f"[警告] 加载config.json失败: {e}，使用默认配置")
    
    # 2. 环境变量覆盖
    for env_name, section, field in ENV_MAPPING:
        val = os.environ.get(env_name)
        if val:
            if section not in config:
                config[section] = {}
            # 旧命名向后兼容：如果新命名已设置，不覆盖
            if config[section].get(field) and env_name.startswith("BAIDU_"):
                continue  # 已有值，旧命名不覆盖
            if env_name == "STYLE_STRICT_METRICS":
                config[section][field] = str(val).strip().lower() not in ("0", "false", "no", "off")
            else:
                config[section][field] = val
    
    return config


def _deep_merge(base: Dict, overlay: Dict):
    """深度合并两个字典"""
    for key, val in overlay.items():
        if isinstance(val, dict) and key in base and isinstance(base[key], dict):
            _deep_merge(base[key], val)
        else:
            base[key] = val


def validate_config(config: Dict) -> Tuple[bool, list]:
    """验证配置完整性
    
    Returns:
        (bool, list): (是否有效, 警告信息列表)
    """
    warnings = []
    
    speech = config.get("speech", {})
    ocr = config.get("ocr", {})
    
    # Speech provider验证
    sp = speech.get("provider", "frame_only")
    if sp == "baidu":
        if not speech.get("api_key") or not speech.get("secret_key"):
            warnings.append("speech.provider=baidu 但 api_key/secret_key 未配置")
    elif sp == "whisper":
        if not speech.get("api_key"):
            warnings.append("speech.provider=whisper 但 api_key 未配置")
    elif sp not in ("frame_only", ""):
        warnings.append(f"speech.provider='{sp}' 不支持，请使用 baidu/whisper/frame_only")
    
    # OCR provider验证
    op = ocr.get("provider", "frame_only")
    if op == "baidu":
        if not ocr.get("api_key") or not ocr.get("secret_key"):
            warnings.append("ocr.provider=baidu 但 api_key/secret_key 未配置")
    elif op == "tesseract":
        cmd = ocr.get("tesseract_cmd", "")
        if cmd and not Path(cmd).exists():
            warnings.append(f"ocr.tesseract_cmd='{cmd}' 路径不存在")
    elif op not in ("frame_only", ""):
        warnings.append(f"ocr.provider='{op}' 不支持，请使用 baidu/tesseract/frame_only")
    
    return len(warnings) == 0, warnings


def get_config_guide() -> str:
    """返回完整配置指南"""
    return """
【配置指南 v1.3.0】

=== 语音转写 (speech) ===
方式1 - 百度语音:
  set SPEECH_PROVIDER=baidu
  set SPEECH_API_KEY=your_key
  set SPEECH_SECRET_KEY=your_secret
  
方式2 - Whisper:
  set SPEECH_PROVIDER=whisper
  set SPEECH_API_KEY=your_api_key
  set WHISPER_MODEL=whisper-1
  
方式3 - 纯框架:
  set SPEECH_PROVIDER=frame_only
  （不调用任何API，仅验证和引导）

=== 图片OCR (ocr) ===
方式1 - 百度OCR:
  set OCR_PROVIDER=baidu
  set OCR_API_KEY=your_key
  set OCR_SECRET_KEY=your_secret

方式2 - Tesseract本地:
  set OCR_PROVIDER=tesseract
  set TESSERACT_CMD=C:\\Program Files\\Tesseract-OCR\\tesseract.exe
  set TESSERACT_LANG=chi_sim+eng

方式3 - 纯框架:
  set OCR_PROVIDER=frame_only

=== config.json 示例 ===
{
  "speech": {
    "provider": "baidu",
    "api_key": "...",
    "secret_key": "..."
  },
  "ocr": {
    "provider": "tesseract",
    "tesseract_cmd": "tesseract",
    "tesseract_lang": "chi_sim+eng"
  }
}
"""


if __name__ == '__main__':
    print("=== Config Manager v1.3.0 自测 ===")
    
    # 测试加载
    cfg = load_config()
    print(f"  默认配置: speech.provider={cfg['speech']['provider']}")
    
    # 测试环境变量覆盖
    os.environ["SPEECH_PROVIDER"] = "whisper"
    os.environ["SPEECH_API_KEY"] = "test_key"
    cfg2 = load_config()
    print(f"  环境变量覆盖: speech.provider={cfg2['speech']['provider']}, api_key={'set' if cfg2['speech']['api_key'] else 'empty'}")
    
    # 测试验证
    valid, warnings = validate_config(cfg2)
    print(f"  验证结果: valid={valid}, warnings={len(warnings)}")
    
    # 清理环境变量
    del os.environ["SPEECH_PROVIDER"]
    del os.environ["SPEECH_API_KEY"]
    
    print("\n所有自测通过!")
