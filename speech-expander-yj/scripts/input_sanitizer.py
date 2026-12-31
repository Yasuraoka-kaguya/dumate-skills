"""
input_sanitizer.py - 输入安全清洗（v1.4.4 P2-1 实现）

对应技能详细设计文档 §7.1 InputSanitizer。
功能: 输入文件大小限制校验 + outline 文本长度保护，防止 DoS 与异常输入。

限制规格（设计文档 MAX_FILE_SIZES）:
  - text:  50KB   (outline 文本 / 动态风格样本)
  - audio: 500MB  (语音转写输入)
  - image: 20MB   (图片 OCR 输入)

v1.4.4(P2-1): 首次实现之前 entry.py 仅有语音格式检查，无大小限制。
"""

import os

MAX_FILE_SIZES = {
    "text": 50 * 1024,             # 50KB
    "audio": 500 * 1024 * 1024,    # 500MB
    "image": 20 * 1024 * 1024,     # 20MB
}


def check_file_size(file_path, kind, strict=False):
    """
    校验文件大小是否超出限制。

    Args:
        file_path: 文件路径
        kind: 输入类型（text / audio / image）
        strict: True 时超限抛 ValueError；False 时返回 (ok, message)

    Returns:
        strict=False 时: (bool, str)  (是否通过, 说明信息)
        strict=True  时: 通过返回 (True, ''), 超限抛 ValueError

    Raises:
        ValueError: strict=True 且文件超限或不存在
    """
    limit = MAX_FILE_SIZES.get(kind)
    if limit is None:
        msg = f"未知输入类型: {kind}（可选 text/audio/image）"
        if strict:
            raise ValueError(msg)
        return False, msg

    if not file_path:
        return True, ""
    if not os.path.isfile(file_path):
        msg = f"文件不存在: {file_path}"
        if strict:
            raise ValueError(msg)
        return False, msg

    size = os.path.getsize(file_path)
    size_kb = size / 1024
    limit_kb = limit / 1024
    if size > limit:
        msg = (
            f"输入文件超出大小限制: {os.path.basename(file_path)} "
            f"({size_kb:.1f}KB > 允许上限 {limit_kb:.0f}KB, kind={kind})"
        )
        if strict:
            raise ValueError(msg)
        return False, msg
    return True, ""


def check_outline_size(outline, strict=False):
    """
    校验 outline 文本长度（按 UTF-8 字节计算，50KB 上限）。

    Args:
        outline: 提纲文本
        strict: True 时超限抛 ValueError；False 时返回 (ok, message)

    Returns:
        (bool, str)
    """
    if not outline:
        return True, ""
    text = outline if isinstance(outline, str) else str(outline)
    size = len(text.encode("utf-8"))
    limit = MAX_FILE_SIZES["text"]
    if size > limit:
        msg = (
            f"提纲文本超出大小限制: {size / 1024:.1f}KB > 50KB "
            f"(当前 {len(text)} 字符)"
        )
        if strict:
            raise ValueError(msg)
        return False, msg
    return True, ""


if __name__ == "__main__":
    # 自测断言（v1.4.4 P2-1）
    import tempfile

    # 1. outline 超限检测（用 55KB 文本）
    big_text = "测试" * (55 * 1024 // 2 + 100)
    ok, msg = check_outline_size(big_text)
    assert not ok and "超出大小限制" in msg, f"[FAIL] outline 超限检测: {msg}"
    print("[PASS] outline 超限检测")

    # 2. outline 正常通过
    ok, msg = check_outline_size("一、回顾成绩\n二、部署工作")
    assert ok, f"[FAIL] outline 正常通过: {msg}"
    print("[PASS] outline 正常通过")

    # 3. 空输入静默通过
    ok, msg = check_outline_size("")
    assert ok, f"[FAIL] 空输入: {msg}"
    print("[PASS] 空输入处理")

    # 4. 文件大小: 空路径静默通过
    ok, msg = check_file_size(None, "image")
    assert ok, f"[FAIL] 空路径: {msg}"
    print("[PASS] 空路径处理")

    # 5. 文件大小: 文本类型超限
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(big_text)
        tmp_path = tf.name
    ok, msg = check_file_size(tmp_path, "text")
    assert not ok and "超出大小限制" in msg, f"[FAIL] text 超限: {msg}"
    os.unlink(tmp_path)
    print("[PASS] text 文件超限检测")

    # 6. strict 模式抛 ValueError
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write(big_text)
        tmp_path = tf.name
    try:
        check_file_size(tmp_path, "text", strict=True)
        raise AssertionError("[FAIL] strict 模式未抛错")
    except ValueError:
        print("[PASS] strict 模式抛 ValueError")
    finally:
        os.unlink(tmp_path)

    # 7. 未知类型
    ok, msg = check_file_size("x", "unknown")
    assert not ok and "未知输入类型" in msg, f"[FAIL] 未知类型: {msg}"
    print("[PASS] 未知类型检测")

    # 8. 音频限制独立校验（500MB 不误伤 text 上限）
    assert MAX_FILE_SIZES["audio"] == 500 * 1024 * 1024, "[FAIL] audio 限制常量"
    assert MAX_FILE_SIZES["image"] == 20 * 1024 * 1024, "[FAIL] image 限制常量"
    print("[PASS] audio/image 限制常量")

    print("\n全部自测通过（8项）")