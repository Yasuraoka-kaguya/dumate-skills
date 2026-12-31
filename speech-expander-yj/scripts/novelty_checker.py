"""
novelty_checker.py - 创新度评估/套话密度检测（v1.4.4 P2-2 实现）

对应技能详细设计文档 §3.3.1 InnovationScoreRule（priority=5, weight=0.15）。
功能: 检测扩写草稿中常见公文套话的密度，评估内容实质新意，避免套话堆砌。

评估逻辑:
  1. 统计正文中命中套话词库的次数
  2. 按正文长度归一化为套话密度（次/千字）
  3. 输出创新度评分（0-100）：密度越低创新度越高
  4. 套话密度超标时列出命中词与其位置，供人工处理

人机协同边界: 创新度判断属维度3（标准创造）+维度5（具身经验），AI仅提供
可量化的套话密度指标（维度1辨别力辅助），是否调整由人决策，不自动改写。
"""

import re

# 常见公文套话词库（高频模板化表述，按场景分组）
CLICHE_PHRASES = {
    "政治站位类": [
        "以习近平新时代", "党的创新理论", "两个维护", "四个意识",
        "四个自信", "五位一体", "四个全面", "两个确立",
    ],
    "泛化表态类": [
        "高度重视", "狠抓落实", "扎实推进", "取得实效", "走深走实",
        "落地见效", "持续发力", "久久为功", "真抓实干", "务求实效",
        "全力以赴", "攻坚克难", "砥砺前行", "踔厉奋发", "笃行不怠",
        "凝聚共识", "汇聚力量", "形成合力", "同频共振", "同向发力",
    ],
    "空泛总结类": [
        "成效显著", "成绩斐然", "硕果累累", "稳步提升", "大幅提升",
        "显著提升", "明显增强", "持续向好", "态势良好", "稳中向好",
        "再上新台阶", "迈上新台阶", "实现新突破", "取得新成效",
        "谱写新篇章", "开创新局面", "展现新作为",
    ],
    "模板化结构类": [
        "在……的坚强领导下", "在……的有力指导下",
        "以……为抓手", "以……为主线", "以……为统领",
        "围绕……中心", "聚焦……重点", "坚持……导向",
        "不断增强", "不断深化", "不断优化", "进一步强化",
    ],
}

# 汇总词表（用于统计）
_ALL_PHRASES = []
for _group, _phrases in CLICHE_PHRASES.items():
    _ALL_PHRASES.extend(_phrases)

# 密度阈值（次/千字）
DENSITY_WARN_THRESHOLD = 8.0   # >= 8 次/千字 → 警告
DENSITY_FAIL_THRESHOLD = 15.0  # >= 15 次/千字 → 失败（建议重写）


def detect_cliches(text, show_positions=True):
    """
    检测文本中的套话命中情况。

    Args:
        text: 待检测文本（扩写草稿或提纲）
        show_positions: 是否输出命中位置（字符偏移）

    Returns:
        list[dict]: [{'phrase': str, 'group': str, 'count': int, 'positions': [int,...]}, ...]
    """
    if not text:
        return []
    text = str(text)
    results = []
    for group, phrases in CLICHE_PHRASES.items():
        for phrase in phrases:
            # 通配处理：『……』→ 非贪婪匹配块（1-8个任意字符），其余字面部分单独转义
            parts = phrase.split("……")
            escaped_parts = [re.escape(p) for p in parts]
            pattern = ".{1,8}?".join(escaped_parts)
            try:
                matches = list(re.finditer(pattern, text))
            except re.error:
                continue
            if not matches:
                continue
            results.append({
                'phrase': phrase,
                'group': group,
                'count': len(matches),
                'positions': [m.start() for m in matches] if show_positions else [],
            })
    results.sort(key=lambda r: r['count'], reverse=True)
    return results


def evaluate_novelty(text, show_positions=False):
    """
    创新度评估（F2.5 核心函数）。

    Args:
        text: 待评估文本
        show_positions: 是否在命中的明细中输出位置

    Returns:
        dict: {
            'score': float,          # 创新度评分 0-100
            'status': str,           # pass / warn / fail
            'total_matches': int,    # 套话命中总次数
            'text_length': int,      # 文本字符数
            'density_per_1000': float,  # 套话密度（次/千字）
            'matched_groups': list,  # 命中分组统计
            'details': list,         # 命中明细
            'suggestion': str,       # 处理建议（人机协同：由使用者决策）
        }
    """
    if not text:
        return {
            'score': 100, 'status': 'pass', 'total_matches': 0,
            'text_length': 0, 'density_per_1000': 0.0,
            'matched_groups': [], 'details': [],
            'suggestion': '无文本可评估',
        }

    text = str(text)
    text_len = len(text)
    details = detect_cliches(text, show_positions=show_positions)
    total = sum(d['count'] for d in details)

    # 分组统计
    group_stats = {}
    for d in details:
        group_stats[d['group']] = group_stats.get(d['group'], 0) + d['count']
    matched_groups = [{'group': g, 'count': c} for g, c in sorted(
        group_stats.items(), key=lambda kv: kv[1], reverse=True)]

    # 密度（次/千字）
    density = total / (text_len / 1000.0) if text_len else 0.0

    # 评分：满分 100，每 1 次/千字扣 5 分，下限 20
    score = max(20, round(100 - density * 5, 1))

    # 状态判定
    if density >= DENSITY_FAIL_THRESHOLD:
        status = 'fail'
        suggestion = (
            f'套话密度 {density:.1f}次/千字 超过失败阈值 {DENSITY_FAIL_THRESHOLD}，'
            '建议重写：删减模板化表述，补充具体举措、数据与场景细节'
        )
    elif density >= DENSITY_WARN_THRESHOLD:
        status = 'warn'
        suggestion = (
            f'套话密度 {density:.1f}次/千字 超过警告阈值 {DENSITY_WARN_THRESHOLD}，'
            '建议人工复核：将泛化表态替换为具体、可验证的内容'
        )
    else:
        status = 'pass'
        suggestion = f'套话密度 {density:.1f}次/千字 处于正常范围，创新度良好'

    return {
        'score': score,
        'status': status,
        'total_matches': total,
        'text_length': text_len,
        'density_per_1000': round(density, 1),
        'matched_groups': matched_groups,
        'details': details,
        'suggestion': suggestion,
        'collaboration_note': '套话密度为可量化指标（AI维度1辨别力辅助），'
                      '是否调整由人决策（维度3/5），本技能不自动改写',
    }


if __name__ == "__main__":
    # 自测断言（v1.4.4 P2-2）
    # 1. 正常文本 → pass
    normal = "上半年完成交付项目12个，覆盖华东区域3个省份，客户续约率达87%。"
    r = evaluate_novelty(normal)
    assert r['status'] == 'pass' and r['total_matches'] == 0, f"[FAIL] 正常文本: {r}"
    print("[PASS] 正常文本 pass")

    # 2. 套话密集文本 → fail
    cliche_text = (
        "我们高度重视，高度重视，狠抓落实，狠抓落实，扎实推进，扎实推进，"
        "取得实效，取得实效，走深走实，走深走实，落地见效，落地见效，"
        "久久为功，久久为功，攻坚克难，攻坚克难，踔厉奋发，踔厉奋发，"
        "再上新台阶，再上新台阶，谱写新篇章，谱写新篇章。"
    )
    r2 = evaluate_novelty(cliche_text)
    assert r2['status'] == 'fail', f"[FAIL] 套话密集应fail: {r2['status']}"
    assert r2['density_per_1000'] >= DENSITY_FAIL_THRESHOLD, f"[FAIL] 密度计算: {r2}"
    print("[PASS] 套话密集 fail")

    # 3. 分组统计正确
    assert r2['matched_groups'], "[FAIL] 分组统计为空"
    groups = {g['group'] for g in r2['matched_groups']}
    assert '泛化表态类' in groups, f"[FAIL] 分组统计: {groups}"
    print("[PASS] 分组统计")

    # 4. 通配符短语（……）正常匹配
    r3 = evaluate_novelty("在党中央的坚强领导下，我们以创新发展为抓手。")
    matched_phrases = [d['phrase'] for d in r3['details']]
    assert any('……' in p for p in matched_phrases), f"[FAIL] 通配短语: {matched_phrases}"
    print("[PASS] 通配符短语匹配")

    # 5. score 范围保护
    assert 20 <= r2['score'] <= 100, f"[FAIL] score 范围: {r2['score']}"
    print("[PASS] score 范围")

    # 6. 空文本安全
    r4 = evaluate_novelty("")
    assert r4['status'] == 'pass' and r4['score'] == 100, f"[FAIL] 空文本: {r4}"
    print("[PASS] 空文本安全")

    print("\n全部自测通过（6项）")