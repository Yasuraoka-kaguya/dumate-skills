# -*- coding: utf-8 -*-
"""模板槽位完整性测试"""
import sys
from pathlib import Path

# 中文 Windows 下 stdout 重定向到文件时 cp936 编不了 ✅❌，放宽错误处理避免脚本崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass

SKILL_ROOT = Path(__file__).parent.parent
TEMPLATES_DIR = SKILL_ROOT / "references" / "templates"

def test_all_templates():
    """测试5种模板文件是否完整"""
    templates = ['summary', 'mobilize', 'deploy', 'report_up', 'address']
    results = []
    
    for tmpl in templates:
        tmpl_file = TEMPLATES_DIR / f"{tmpl}.md"
        exists = tmpl_file.exists()
        size = tmpl_file.stat().st_size if exists else 0
        
        # 检查关键内容
        has_slots = False
        slot_count = 0
        if exists:
            content = tmpl_file.read_text(encoding='utf-8')
            has_slots = '槽位' in content
            slot_count = content.count('### 槽位')
        
        results.append({
            'template': tmpl,
            'exists': exists,
            'size': size,
            'has_slots': has_slots,
            'slot_count': slot_count,
            'valid': exists and has_slots and slot_count >= 5
        })
    
    # 输出结果
    all_pass = all(r['valid'] for r in results)
    
    print("="*60)
    print("模板槽位完整性测试结果")
    print("="*60)
    for r in results:
        status = "✅ 通过" if r['valid'] else "❌ 失败"
        print(f"  {r['template']:15s} {status} (槽位数: {r['slot_count']}, 大小: {r['size']} bytes)")
    print("="*60)
    print(f"总计: {sum(1 for r in results if r['valid'])}/{len(templates)} 通过")
    
    return 0 if all_pass else 1

if __name__ == '__main__':
    sys.exit(test_all_templates())
