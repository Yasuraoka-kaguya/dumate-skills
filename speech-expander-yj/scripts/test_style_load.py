# -*- coding: utf-8 -*-
"""风格库加载测试"""
import sys
from pathlib import Path

# 中文 Windows 下 stdout 重定向到文件时 cp936 编不了 ✅❌，放宽错误处理避免脚本崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass

SKILL_ROOT = Path(__file__).parent.parent
STYLE_DIR = SKILL_ROOT / "references" / "style_profiles"

def test_all_styles():
    """测试通用风格和行业风格文件能否加载"""
    styles = ['generic', 'sxysd']
    results = []
    
    for style in styles:
        style_file = STYLE_DIR / f"{style}.md"
        exists = style_file.exists()
        size = style_file.stat().st_size if exists else 0
        
        # 检查关键内容
        has_content = False
        if exists:
            content = style_file.read_text(encoding='utf-8')
            has_content = '## 身份标识' in content and '## 语言特征' in content
        
        results.append({
            'style': style,
            'exists': exists,
            'size': size,
            'valid': exists and has_content
        })
    
    # 输出结果
    all_pass = all(r['valid'] for r in results)
    
    print("="*60)
    print("风格库加载测试结果")
    print("="*60)
    for r in results:
        status = "✅ 通过" if r['valid'] else "❌ 失败"
        print(f"  {r['style']:15s} {status} (大小: {r['size']} bytes)")
    print("="*60)
    print(f"总计: {sum(1 for r in results if r['valid'])}/{len(styles)} 通过")
    
    return 0 if all_pass else 1

if __name__ == '__main__':
    sys.exit(test_all_styles())
