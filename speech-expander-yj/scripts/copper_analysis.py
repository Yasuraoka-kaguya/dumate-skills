# -*- coding: utf-8 -*-
"""铜矿经营数据的原因分析。

只在提纲或正文出现铜矿、进销存、铜价时启用。
不编造缺失数字。价差只说明对收入的影响。
"""

import re


_HINTS = ("铜", "进销存", "铜价", "精矿", "阴极铜", "加工费")


def _find_amount(text, labels):
    """在文本里找「标签 + 数字 + 单位」。找不到返回 None。"""
    for label in labels:
        match = re.search(
            label + r"[^\d]{0,8}(\d+(?:\.\d+)?)\s*(万吨|吨|万元|元)",
            text,
        )
        if match:
            return {
                "label": label,
                "value": float(match.group(1)),
                "unit": match.group(2),
                "raw": match.group(0),
            }
    return None


def analyze_copper_business(text):
    """返回进销存价格和市场价分析。未涉及铜矿时 enabled 为 False。"""
    text = text or ""
    if not any(hint in text for hint in _HINTS):
        return {"enabled": False, "reason": "材料未涉及铜矿经营"}

    opening = _find_amount(text, ("期初库存", "期初"))
    output = _find_amount(text, ("产量", "精矿含铜产量"))
    sales = _find_amount(text, ("销量",))
    closing = _find_amount(text, ("期末库存", "期末"))
    sale_price = _find_amount(text, ("销售均价", "均价"))

    psi = {
        "opening": opening,
        "output": output,
        "sales": sales,
        "closing": closing,
        "sale_price": sale_price,
        "identity": None,
    }
    if opening and output and sales and closing:
        same_unit = len({opening["unit"], output["unit"], sales["unit"], closing["unit"]}) == 1
        if same_unit:
            expected = round(opening["value"] + output["value"] - sales["value"], 4)
            gap = round(closing["value"] - expected, 4)
            psi["identity"] = {
                "formula": "期初 + 产量 - 销量",
                "expected_closing": expected,
                "actual_closing": closing["value"],
                "unit": closing["unit"],
                "gap": gap,
                "balanced": gap == 0,
            }

    market = {
        "direction_only": any(word in text for word in ("上涨", "下跌", "比去年低", "比去年高")),
        "has_explicit_market_price": bool(re.search(r"(市场价|LME|沪铜|加工费)[^\d]{0,6}\d", text)),
    }

    rules = [
        "进销存勾稽得上时，库存变化用数量解释，不写成滞销。",
        "销售价差乘销量只说明对收入的影响；没有成本和利润额时，不说成利润少了多少。",
        "没有给出的市场价不补数字。市场涨跌不直接说成经营好坏。",
        "矿山看铜价对收入的影响；冶炼看加工费。业务类型不清楚时分开说。",
    ]
    return {
        "enabled": True,
        "psi_price": psi,
        "market_price": market,
        "rules": rules,
    }
