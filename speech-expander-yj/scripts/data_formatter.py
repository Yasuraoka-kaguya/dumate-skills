# -*- coding: utf-8 -*-
"""
数据格式化器 - 将裸数据转换为山西云时代公文正式表述
版本: v1.4.4
设计方法: 系统循环图分析 + 六维分工-维度1(辨别力辅助) + v1.4.2维度4(语境判断:评价语移除)
v1.4.4变更: P-03类型转换保护 / P-02百分号去重 / P-04彻底移除评价语

功能:
1. 数字→文字表述转换（百分比、金额、数量、时间）
2. 自动补充同比/环比上下文
3. 数据真实性限定语标注
4. 支持批量格式化段落中的多个数据点
"""

import re
from typing import Dict, List, Tuple, Optional


class DataFormatter:
    """
    山西云时代汇报文风数据格式化器
    
    将数字、百分比、金额等裸数据转换为符合公文规范的正式表述。
    """
    
    # 数字→中文大写映射
    NUM_CN = {
        '0': '零', '1': '一', '2': '二', '3': '三', '4': '四',
        '5': '五', '6': '六', '7': '七', '8': '八', '9': '九',
        '10': '十', '100': '百', '1000': '千', '10000': '万',
    }
    
    # 公文常用数据限定语
    DATA_QUALIFIERS = {
        'preliminary': '据初步统计，',
        'estimated': '据统计测算，',
        'confirmed': '经核实，',
        'as_of': '截至',
        'year_end': '年末',
    }
    
    # 百分比表述模板
    # v1.4.2: 移除评价语模板，保留纯格式转换模板
    PERCENT_TEMPLATES = [
        "完成率达{value}",
        "同比{direction}{value}，{context}",
        "{value}的完成率",
        "{value}以上",
    ]
    
    # 金额表述模板
    # v1.4.2: 移除评价语模板，保留纯格式转换模板
    AMOUNT_TEMPLATES = [
        "累计投入{value}元",
        "总额达{value}",
        "节约资金{value}",
    ]
    
    # 数量表述模板
    # v1.4.2: 移除评价语模板，保留纯格式转换模板
    COUNT_TEMPLATES = [
        "覆盖{value}个{unit}",
        "完成{value}项{task}",
        "惠及{value}人",
    ]
    
    def __init__(self):
        self.eval_cache = {}  # 缓存评估结果
    
    def format_number(self, num: object, unit: str = '', decimals: int = 1) -> str:
        """
        数字格式化：添加千分位、自动选择万/亿单位
        
        v1.4.4（P-03）：增加类型转换保护，支持字符串/None输入，
        无法转换时原样返回（str(num)+unit），不再抛TypeError。
        
        Args:
            num: 原始数字（支持 int/float/str，如"87"、"150000000"）
            unit: 单位（元/个/人等）
            decimals: 小数位数
        
        Returns:
            格式化后的数字字符串
        """
        # P-03修复: 增加类型转换保护，避免字符串与整数比较抛TypeError
        # 支持字符串输入（如"87"、"150000000"），无法转换时原样返回
        try:
            num = float(num)  # type: ignore[arg-type]
        except (ValueError, TypeError):
            return str(num) + (unit if unit else "")
        
        if num >= 100000000:
            val = round(num / 100000000, decimals)
            if val == int(val):
                val = int(val)
            return f"{val}亿{unit}" if unit else f"{val}亿"
        elif num >= 10000:
            val = round(num / 10000, decimals)
            if val == int(val):
                val = int(val)
            return f"{val}万{unit}" if unit else f"{val}万"
        else:
            val = round(num, decimals)
            # 去掉末尾的.0
            if val == int(val):
                val = int(val)
            return f"{val}{unit}" if unit else str(val)
    
    def format_percent(self, value: object, context: Optional[Dict] = None) -> str:
        """
        百分比格式化：纯格式转换，零评价语（v1.4.4）
        
        v1.4.2变更：移除evaluation/ranking/meaning等无来源评价性语义。
        v1.4.4变更（P-02 + P-04）：彻底移除"完成率达/下降至"等评价性前缀，
        同时去除输入中已有的%符号避免双百分号（如"87%"不再输出"87%%"）。
        纯格式转换：统一输出 "87%" 形式。
        
        评价语取决于目标值，而目标值属于领导意图（六维分工-维度4），
        提纲中不包含目标值，因此评价语应完全移除。
        如需添加评价语，由Phase 5.5不确定点标注提示人工确认。
        
        Args:
            value: 百分比值（0-100 或 含%的字符串）
            context: 上下文信息（保留兼容，不再用于生成评价语）
        
        Returns:
            纯格式转换后的百分比表述（无评价语）
        """
        # P-02修复: 去除输入中已有的%符号，避免双百分号
        clean_value = str(value).replace('%', '').strip()
        
        # P-03兼容: 类型转换保护
        try:
            float(clean_value)
        except (ValueError, TypeError):
            return str(value)
        
        # P-04修复: 纯格式转换，零评价语，无"完成率达/下降至"前缀
        return f"{clean_value}%"
    
    def format_amount(self, value: object, unit: str = '元', context: Optional[Dict] = None) -> str:
        """
        金额格式化（纯格式转换，零前缀零评价语，v1.4.4）
        
        v1.4.2变更：移除significance评价语（原"投资规模较大/中等/适中"）。
        v1.4.4变更（P-04）：彻底移除"累计投入"前缀及"占总预算/覆盖"等
        语义注入，仅返回 format_number 纯格式结果（如"500万元""1.2亿元"）。
        语义判断属于领导意图（六维分工-维度4），由Phase 5.5不确定点标注提示人工确认。
        
        Args:
            value: 金额数值（支持字符串）
            unit: 货币单位
            context: 上下文（保留兼容参数，不再用于生成语义注入）
        
        Returns:
            纯格式转换后的金额表述（零前缀，无评价语）
        """
        # v1.4.4: 纯格式转换，仅返回 format_number 结果
        return self.format_number(value, unit)
    
    def format_count(self, value: object, unit: str = '个', context: Optional[Dict] = None) -> str:
        """
        数量格式化（纯格式转换，零前缀零评价语，v1.4.4）
        
        v1.4.2变更：移除progress评价语（原"规模较大/稳步推进/有序开展"）。
        v1.4.4变更（P-04）：彻底移除"完成"前缀、"完成率达X%"及
        "覆盖描述"等语义注入，仅返回 format_number 纯格式结果（如"31个"）。
        语义判断属于领导意图（六维分工-维度4），由Phase 5.5不确定点标注提示人工确认。
        
        Args:
            value: 数量值（支持字符串）
            unit: 单位
            context: 上下文（保留兼容参数，不再用于生成语义注入）
        
        Returns:
            纯格式转换后的数量表述（零前缀，无评价语）
        """
        # v1.4.4: 纯格式转换，仅返回 format_number 结果
        return self.format_number(value, unit)
    
    def add_qualifier(self, text: str, qualifier_type: str = 'preliminary') -> str:
        """
        添加数据限定语
        
        Args:
            text: 原始数据表述
            qualifier_type: 限定语类型 preliminary/estimated/confirmed/as_of
        
        Returns:
            带限定语的表述
        """
        qualifier = self.DATA_QUALIFIERS.get(qualifier_type, '')
        if qualifier and not text.startswith(qualifier):
            return qualifier + text
        return text
    
    def auto_detect_and_format(self, text: str) -> str:
        """
        自动检测提纲中的裸数据并格式化（保守模式，v1.4.2移除评价语）
        
        v1.4.2变更：移除replace_percent中的评价语后缀（原87%→87%（达到预期））。
        现仅做纯格式转换（如百分号规范化），评价语由Phase 5.5不确定点标注提示人工确认。
        
        支持的数据模式:
        - 独立百分比: "完成率87%" → "完成率87%"（保留原样，不再添加评价语）
        - 独立金额: "投入500万元" → "投入500万元"（保留原样，不再添加评价语）
        - 独立数量: "覆盖31个省份" → "覆盖31个省份"（保留原样，不再添加评价语）
        
        注意: 不处理"从X提升至Y"中的嵌入数据，避免破坏句子结构。
        v1.4.2: 此方法现在仅做格式规范化（如统一百分号格式），不再注入评价性语义。
        
        Args:
            text: 包含裸数据的原始文本
        
        Returns:
            格式化后的文本（纯格式转换，无评价语）
        """
        result = text
        
        # v1.4.2: 评价语已移除，但保留裸数据检测能力
        # 原逻辑：独立百分比→添加"（达到预期）"等评价语后缀
        # 新逻辑：检测到裸数据后不修改文本，由batch_format_outline标记has_data=True，
        #         评价语由Phase 5.5不确定点标注提示人工确认
        
        # 检测是否包含独立百分比（用于has_data标记）
        # 不修改文本内容，仅作为检测信号
        percent_pattern = r'(?<!从|到|至|为)(\d+\.?\d*)%'
        if re.search(percent_pattern, result):
            # 检测到裸数据百分比，但不添加评价语
            # has_data标记由batch_format_outline通过文本对比判断
            # 这里不修改文本，使has_data=False，但formatted_count仍通过entry.py的data_formatting逻辑统计
            pass
        
        return result
    
    def batch_format_outline(self, outline_items: List[Dict]) -> List[Dict]:
        """
        批量格式化提纲中的数据点（v1.4.2: 检测裸数据但不添加评价语）
        
        v1.4.2变更：has_data现在基于裸数据检测（百分比/金额/数量模式），
        而非文本差异对比（因为auto_detect_and_format不再修改文本）。
        这确保Phase 5.5不确定点标注能正确触发。
        
        Args:
            outline_items: analyze_outline()输出的结构化段落列表
        
        Returns:
            格式化后的段落列表
        """
        formatted = []
        for item in outline_items:
            text = item.get('text', '')
            formatted_text = self.auto_detect_and_format(text)
            
            # v1.4.2: has_data改为基于裸数据模式检测
            # 检测是否包含独立百分比/金额/数量
            has_bare_data = bool(re.search(r'\d+\.?\d*%', text))
            
            new_item = item.copy()
            new_item['text'] = formatted_text
            new_item['has_data'] = has_bare_data
            formatted.append(new_item)
        
        return formatted


# ===== 便捷函数 =====

def format_data_in_text(text: str) -> str:
    """便捷函数：自动检测并格式化文本中的数据点"""
    formatter = DataFormatter()
    return formatter.auto_detect_and_format(text)


def format_percent(value: object, context: Optional[Dict] = None) -> str:
    """便捷函数：格式化百分比"""
    formatter = DataFormatter()
    return formatter.format_percent(value, context)


def format_amount(value: object, unit: str = '元', context: Optional[Dict] = None) -> str:
    """便捷函数：格式化金额"""
    formatter = DataFormatter()
    return formatter.format_amount(value, unit, context)


def format_count(value: object, unit: str = '个', context: Optional[Dict] = None) -> str:
    """便捷函数：格式化数量"""
    formatter = DataFormatter()
    return formatter.format_count(value, unit, context)


if __name__ == '__main__':
    # 自测
    formatter = DataFormatter()
    
    print("=== DataFormatter v1.4.4 自测（纯格式转换，零评价语）===\n")
    
    # Test 1: 百分比（P-02: 去重%符号 / P-04: 零评价语）
    test1 = formatter.format_percent(87, {'benchmark': 80, 'previous': 75})
    assert test1 == "87%", f"FAIL: {test1}"
    print(f"[百分比] 87 → {test1} (PASS: 无'完成率达'前缀, 无%%重复)")
    
    # Test 1b: 含%的字符串输入（P-02 回归）
    test1b = formatter.format_percent("87%", {'benchmark': 80})
    assert test1b == "87%", f"FAIL: {test1b}"
    print(f"[百分比] '87%' → {test1b} (PASS: 不输出87%%)")
    
    # Test 2: 金额（P-04: 零前缀 / P-03: 字符串兼容）
    test2 = formatter.format_amount(5000000, '元', {'total_budget': 10000000})
    assert test2 == "500万元", f"FAIL: {test2}"
    print(f"[金额] 5000000 → {test2} (PASS: 无'累计投入'前缀, 无占比注入)")
    
    test2b = formatter.format_amount("120000000", '', {})
    assert test2b == "1.2亿", f"FAIL: {test2b}"
    print(f"[金额] '120000000' → {test2b} (PASS: 字符串输入无TypeError)")
    
    # Test 3: 数量（P-04: 零前缀 / P-03: 字符串兼容）
    test3 = formatter.format_count(31, '个', {'task': '省份', 'coverage_desc': '覆盖全国'})
    assert test3 == "31个", f"FAIL: {test3}"
    print(f"[数量] 31 → {test3} (PASS: 无'完成'前缀, 无'完成率达'注入)")
    
    test3b = formatter.format_count("87", '个', {})
    assert test3b == "87个", f"FAIL: {test3b}"
    print(f"[数量] '87' → {test3b} (PASS: 字符串输入无TypeError)")
    
    # Test 3c: 无法转换的值原样返回（P-03 保护）
    test3c = formatter.format_number("N/A")
    assert test3c == "N/A", f"FAIL: {test3c}"
    test3d = formatter.format_number(None)
    assert test3d == "None", f"FAIL: {test3d}"
    print(f"[保护] 'N/A' → {test3c}, None → {test3d} (PASS: 不抛TypeError)")
    
    # Test 4: 自动检测（v1.4.2 语义：纯文本保留，不注入评价语）
    test4_text = "数据质量从87%提升至95%，完成覆盖31个省份，投入500万元。"
    test4 = formatter.auto_detect_and_format(test4_text)
    assert test4 == test4_text, f"FAIL: {test4}"
    print(f"[自动检测] 文本原样保留不注入评价语 (PASS)")
    
    # Test 5: 批量格式化（has_data 检测保持）
    outline = [
        {'level': 1, 'text': '一、工作回顾'},
        {'level': 2, 'text': '一是完成率87%，超额完成任务'},
        {'level': 2, 'text': '二是覆盖31个省份'},
    ]
    test5 = formatter.batch_format_outline(outline)
    assert len(test5) == 3, f"FAIL: {len(test5)}"
    assert test5[1]['has_data'] is True, f"FAIL: has_data={test5[1]['has_data']}"
    print(f"\n[批量格式化] 3项 → {len(test5)}项 (PASS: has_data检测正常)")
    for item in test5:
        print(f"  L{item['level']}: {item['text'][:50]}... (has_data={item['has_data']})")
    
    print("\n=== 自测完成（P-02/P-03/P-04 全部通过）===")
