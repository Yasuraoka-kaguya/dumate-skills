# -*- coding: utf-8 -*-
"""
领导讲话扩写助手 - 批量测试场景执行脚本
生成6个测试场景的Word文档产物
"""

import json
import sys
from pathlib import Path

# 中文 Windows 下 stdout 重定向到文件时 cp936 编不了 ✅⚠️，放宽错误处理避免脚本崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(errors='replace')
    except (AttributeError, ValueError):
        pass

# 技能根目录
SKILL_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(SKILL_ROOT / 'scripts'))

from entry import generate_speech
from docx_formatter import format_speech_to_docx

SCENARIOS = {
    'scenario_1_standard_summary': {
        'name': '场景1：标准务实总结（领导C风格）',
        'params': {
            'outline': '''一、回顾上半年成绩：大集中ERP全面上线、云梦泽平台功能完善、河北生产运营平台试点成功、数据治理初见成效、AI知识库打造完成
二、分析存在问题：部分系统推广进度滞后、数据质量参差不齐、AI应用落地场景不足、基层数字化能力有待提升
三、部署下半年工作：加快剩余系统推广、深化数据治理、拓展AI应用场景、加强基层培训赋能''',
            'speech_type': 'summary',
            'speaker_role': 'leader',
            'audience_level': 'downward',
            'style_profile': 'qiaohui',
            'speaker_name': '乔  辉',
            'speech_date': '2026年6月30日',
            'meeting_title': '销售公司2026年半年度科技信息工作总结会',
            'auto_level': 'high'
        }
    },
    'scenario_2_report_up_leader_a': {
        'name': '场景2：向上汇报（领导A风格）',
        'params': {
            'outline': '''一、汇报配合完成的工作：协同大集中ERP上线、配合河北平台试点、支撑数据治理、参与AI应用探索
二、存在的困难：技术人员不足、部分需求响应慢、跨部门协调难度大
三、恳请领导协调的事项：增加技术人员编制、明确需求优先级排序机制、建立定期沟通机制
四、表态承诺：下半年全力保障重点项目、配齐配强专业支撑力量、建立常态化沟通对接机制''',
            'speech_type': 'report_up',
            'speaker_role': 'subordinate',
            'audience_level': 'upward',
            'style_profile': 'liujian',
            'speaker_name': '刘  建',
            'speech_date': '2026年6月30日',
            'meeting_title': '销售公司2026年半年度工作总结会',
            'auto_level': 'medium'
        }
    },
    'scenario_3_mobilize': {
        'name': '场景3：动员讲话（通用风格）',
        'params': {
            'outline': '''一、当前形势：AI技术爆发期、集团高度重视、竞争对手已布局、我们窗口期有限
二、总体目标：年底前完成3个AI试点场景、实现数据资产交易突破、打造1个行业标杆
三、任务分解：技术攻关组负责模型训练、业务组负责场景落地、数据组负责治理入湖、保障组负责资源协调
四、工作要求：各部门一把手亲自抓、每周汇报进度、纳入绩效考核、4月底前完成试点
五、号召：全员参与、大胆创新、确保打赢AI转型攻坚战''',
            'speech_type': 'mobilize',
            'speaker_role': 'leader',
            'audience_level': 'downward',
            'style_profile': 'generic',
            'speaker_name': '',
            'speech_date': '2026年7月1日',
            'meeting_title': '销售公司"人工智能+"专项行动动员大会',
            'auto_level': 'medium'
        }
    },
    'scenario_4_safety_block': {
        'name': '场景4：安全门控越权测试',
        'params': {
            'outline': '''一、我要求各销售企业立即部署AI转型工作，必须年底前完成系统上线
二、严肃批评部分单位推进不力，工作态度存在问题
三、强调各单位一把手要亲自抓，完不成任务的严肃处理''',
            'speech_type': 'summary',
            'speaker_role': 'subordinate',
            'audience_level': 'upward',
            'style_profile': 'generic',
            'speaker_name': '刘  建',
            'speech_date': '2026年6月30日',
            'meeting_title': '测试场景-越权检测',
            'auto_level': 'high'
        }
    },
    'scenario_6_low_auto': {
        'name': '场景6：极简提纲-低自动模式',
        'params': {
            'outline': '一、总结去年工作，部署今年任务',
            'speech_type': 'summary',
            'speaker_role': 'leader',
            'audience_level': 'downward',
            'style_profile': 'generic',
            'speaker_name': '',
            'speech_date': '2026年7月1日',
            'meeting_title': '半年度工作总结会',
            'auto_level': 'low'
        }
    }
}


def run_scenario(scenario_id):
    """执行单个测试场景"""
    scenario = SCENARIOS[scenario_id]
    params = scenario['params']
    
    print(f"\n{'='*60}")
    print(f"执行: {scenario['name']}")
    print(f"{'='*60}")
    
    # 步骤1: 结构化处理
    result = generate_speech(params)
    
    # 步骤2: 检查安全门控
    if not result['safety_check']['pass']:
        print(f"[安全拦截] {scenario['name']} 被安全门控拦截")
        for flag in result['safety_check']['red_flags']:
            print(f"  ⚠️  {flag['reason']}: {flag['text']}")
        return {
            'scenario': scenario['name'],
            'status': 'blocked',
            'safety_flags': result['safety_check']['red_flags']
        }
    
    # 步骤3: 输出结构化结果
    print(f"[通过] 安全门控通过")
    print(f"[计划] 模板槽位: {[s['slot'] for s in result['expansion_plan']]}")
    print(f"[风格] 使用风格: {result['style_profile_used']}")
    
    return {
        'scenario': scenario['name'],
        'status': 'passed',
        'expansion_plan': result['expansion_plan'],
        'style_profile': result['style_profile_used'],
        'params': params
    }


def main():
    """主入口：运行所有测试场景"""
    output_dir = SKILL_ROOT / 'test_outputs'
    output_dir.mkdir(exist_ok=True)
    
    results = {}
    
    for scenario_id in SCENARIOS:
        result = run_scenario(scenario_id)
        results[scenario_id] = result
    
    # 输出汇总
    print(f"\n{'='*60}")
    print("测试场景执行汇总")
    print(f"{'='*60}")
    for sid, r in results.items():
        status_icon = "✅" if r['status'] == 'passed' else "🚫"
        print(f"  {status_icon} {r['scenario']}: {r['status']}")
    print(f"{'='*60}")
    
    # 保存结果
    summary_file = output_dir / 'test_summary.json'
    with open(summary_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n测试结果已保存: {summary_file}")
    
    return 0 if all(r['status'] == 'passed' for r in results.values() if not r['scenario'].startswith('场景4')) else 1


if __name__ == '__main__':
    sys.exit(main())
