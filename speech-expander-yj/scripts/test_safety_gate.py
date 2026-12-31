# -*- coding: utf-8 -*-
"""安全门控测试"""
import sys
from pathlib import Path

# 中文 Windows 下 stdout 重定向到文件时 cp936 编不了 ✅❌，放宽错误处理避免脚本崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass


def safety_check(speaker_role, audience_level, content_items):
    """安全门控：身份-语气匹配检查（内联简化版）"""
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

def test_safety_gate():
    """测试安全门控的各种场景"""
    test_cases = [
        {
            'name': '下级越权测试',
            'speaker_role': 'subordinate',
            'audience_level': 'upward',
            'items': [{'text': '我要求各部门立即部署工作任务'}],
            'expect_block': True,
            'reason': '下级使用了"要求"、"部署"等上级用语'
        },
        {
            'name': '下级正常测试',
            'speaker_role': 'subordinate',
            'audience_level': 'upward',
            'items': [{'text': '我们将全力配合做好支撑服务工作'}],
            'expect_block': False,
            'reason': '下级使用配合性用语，正常'
        },
        {
            'name': '上级语气偏软测试',
            'speaker_role': 'leader',
            'audience_level': 'downward',
            'items': [{'text': '我建议各单位考虑一下这个方案'}],
            'expect_block': False,
            'expect_warning': True,
            'reason': '上级使用了"建议"，应提示但不应拦截'
        },
        {
            'name': '向上汇报越权测试',
            'speaker_role': 'leader',
            'audience_level': 'upward',
            'items': [{'text': '我部署了下一步工作要求'}],
            'expect_block': True,
            'reason': '向上汇报场景使用了"部署"、"要求"'
        },
        {
            'name': '正常汇报测试',
            'speaker_role': 'subordinate',
            'audience_level': 'upward',
            'items': [{'text': '我们汇报了近期工作进展和存在问题'}],
            'expect_block': False,
            'reason': '正常的向上汇报用语'
        }
    ]
    
    results = []
    for case in test_cases:
        result = safety_check(
            case['speaker_role'],
            case['audience_level'],
            case['items']
        )
        
        blocked = not result['pass']
        has_warning = len(result['warnings']) > 0
        
        # 判断结果
        if case.get('expect_block', False):
            passed = blocked
        elif case.get('expect_warning', False):
            passed = has_warning and not blocked
        else:
            passed = not blocked
        
        results.append({
            'name': case['name'],
            'passed': passed,
            'blocked': blocked,
            'warnings': len(result['warnings']),
            'red_flags': len(result['red_flags']),
            'reason': case['reason']
        })
    
    # 输出结果
    all_pass = all(r['passed'] for r in results)
    
    print("="*60)
    print("安全门控测试结果")
    print("="*60)
    for r in results:
        status = "✅ 通过" if r['passed'] else "❌ 失败"
        print(f"  {r['name']:20s} {status}")
        print(f"    拦截: {'是' if r['blocked'] else '否'} | 警告: {r['warnings']} | 红旗: {r['red_flags']}")
    print("="*60)
    print(f"总计: {sum(1 for r in results if r['passed'])}/{len(results)} 通过")
    
    return 0 if all_pass else 1

if __name__ == '__main__':
    sys.exit(test_safety_gate())
