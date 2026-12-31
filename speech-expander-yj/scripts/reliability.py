# -*- coding: utf-8 -*-
"""
可靠性模块（v1.4.4 P2-4 / P2-5新增，对应设计文档 6.2 缓存策略 + 原子功能需求 3.3）

能力:
1. 断点续写（checkpoint）: 扩写各阶段产生的结构化中间状态持久化到磁盘，
   生成失败/中断后可恢复，避免重头再来。对应需求"扩写失败时保留已生成部分，支持断点续写"。
2. 历史版本备份: 每篇生成产物自动存档到历史目录，支持版本回溯与对比，
   按 TTL（默认90天）自动清理过期版本。对应需求"每篇生成的讲话稿自动保存历史版本"。
"""

import io
import json
import re
import shutil
import sys
import time
import datetime
from pathlib import Path

# 历史版本 TTL（天），对应设计文档 6.2 L2 磁盘缓存"历史版本（TTL: 90天）"
HISTORY_TTL_DAYS = 90
CHECKPOINT_SUBDIR = '.speech_checkpoints'
HISTORY_SUBDIR = 'history'


def build_speech_key(speaker_name='', speech_type='', speech_date=''):
    """
    构造稳定的篇目标识（用于 checkpoint / 历史版本文件名）。
    同一篇稿子（同人同类型同日）多次生成落到同一 key，便于版本回溯。
    """
    key = f"{speaker_name or 'unknown'}_{speech_type or 'summary'}_{speech_date or 'draft'}"
    # 清理文件名非法字符
    key = re.sub(r'[\\/:*?"<>|\s]+', '_', key)
    return key[:120]


def _safe_write_json(path, data):
    """原子写 JSON：先写临时文件再重命名，避免半截文件。"""
    tmp = path.with_suffix(path.suffix + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os_replace(tmp, path)
    return path


def os_replace(src, dst):
    """跨平台原子替换（Windows 上 os.replace 会失败时兜底）。"""
    try:
        os_replace_impl(src, dst)
    except OSError:
        shutil.move(str(src), str(dst))


def os_replace_impl(src, dst):
    try:
        import os
        os.replace(str(src), str(dst))
    except Exception:
        raise


def _resolve_output_dir(output_target=''):
    """
    产物目录解析：
    - 未指定输出目标 → 当前工作目录
    - 指定了输出文件路径 → 取其所在目录
    - 指定了目录 → 直接使用
    """
    if not output_target:
        return Path.cwd()
    p = Path(str(output_target))
    if str(p).endswith(('.json', '.docx', '.md', '.txt', '.zip')):
        return p.parent if str(p.parent) else Path.cwd()
    return p


# ================================================================
# 一、断点续写（checkpoint）
# ================================================================

def ckpt_dir(output_target=''):
    """checkpoint 目录：产物目录下隐藏子目录 .speech_checkpoints/"""
    d = _resolve_output_dir(output_target) / CHECKPOINT_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_checkpoint(speech_key, data, output_target=''):
    """
    保存阶段 checkpoint。
    data: 已完成阶段的结构化中间状态（outline/structured/plan/expansion_log/phases_completed 等）
    返回: checkpoint 文件绝对路径
    """
    if not speech_key:
        return None
    payload = dict(data or {})
    payload.setdefault('speech_key', speech_key)
    payload.setdefault('saved_at', datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    ts = datetime.datetime.now().strftime('%Y%m%dT%H%M%S_%f')[:-3]
    path = ckpt_dir(output_target) / f"{speech_key}_{ts}.json"
    _safe_write_json(path, payload)
    return str(path)


def load_latest_checkpoint(speech_key, output_target=''):
    """读取该篇目最新的 checkpoint，不存在返回 None。"""
    if not speech_key:
        return None
    d = _resolve_output_dir(output_target) / CHECKPOINT_SUBDIR
    if not d.exists():
        return None
    files = sorted(d.glob(f"{speech_key}_*.json"))
    if not files:
        return None
    try:
        with open(files[-1], 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def list_checkpoints(output_target=''):
    """列出全部 checkpoint 文件（调试用）。"""
    d = _resolve_output_dir(output_target) / CHECKPOINT_SUBDIR
    return sorted(str(p) for p in d.glob('*.json')) if d.exists() else []


# ================================================================
# 二、历史版本备份（TTL 自动清理）
# ================================================================

def history_dir(output_target=''):
    """历史版本目录：产物目录下 history/"""
    d = _resolve_output_dir(output_target) / HISTORY_SUBDIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def save_version_history(speech_key, result, output_target='', extra_files=None):
    """
    保存一篇产物的历史版本。

    Args:
        speech_key: 篇目标识
        result: 该次生成的结构化结果（dict，转 JSON 存档）
        output_target: 产物输出路径（用于定位 history 目录）
        extra_files: 可选的附加产物文件列表（如 docx），一并复制存档

    Returns:
        dict: {saved, path, version_tag, versions_count, ttl_days} 供写入 result 字段
    """
    ts = datetime.datetime.now().strftime('%Y%m%d_%H%M%S_%f')[:-3]
    tag = f"{speech_key}_{ts}"
    hdir = history_dir(output_target)
    path = hdir / f"{tag}.json"
    _safe_write_json(path, result)

    copied = []
    for f in (extra_files or []):
        if not f:
            continue
        src = Path(str(f))
        if src.exists():
            dst = hdir / f"{tag}{src.suffix}"
            shutil.copy2(str(src), str(dst))
            copied.append(str(dst))

    # TTL 清理
    cleaned = cleanup_expired_history(output_target, HISTORY_TTL_DAYS)
    versions = sorted(hdir.glob(f"{speech_key}_*.json"))

    return {
        'saved': True,
        'path': str(path),
        'version_tag': tag,
        'versions_count': len(versions),
        'ttl_days': HISTORY_TTL_DAYS,
        'cleaned_expired': cleaned,
        'extra_files_copied': copied,
    }


def list_version_history(speech_key=None, output_target=''):
    """
    列出历史版本（支持版本回溯与对比）。
    speech_key 为空时列出全部。
    返回按时间倒序的 [{tag, path, saved_at}] 列表。
    """
    hdir = _resolve_output_dir(output_target) / HISTORY_SUBDIR
    if not hdir.exists():
        return []
    pattern = f"{speech_key}_*.json" if speech_key else '*.json'
    files = sorted(hdir.glob(pattern), reverse=True)
    out = []
    for p in files:
        out.append({
            'tag': p.stem,
            'path': str(p),
            'saved_at': datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime('%Y-%m-%d %H:%M:%S'),
        })
    return out


def cleanup_expired_history(output_target='', ttl_days=HISTORY_TTL_DAYS):
    """清理超过 TTL 的历史版本文件，返回清理数量。"""
    hdir = _resolve_output_dir(output_target) / HISTORY_SUBDIR
    if not hdir.exists():
        return 0
    now = time.time()
    cutoff = now - ttl_days * 86400
    cleaned = 0
    for p in hdir.iterdir():
        try:
            if p.is_file() and p.stat().st_mtime < cutoff:
                p.unlink()
                cleaned += 1
        except OSError:
            continue
    return cleaned


# ================================================================
# 自测
# ================================================================

def _selftest():
    """自测：6 项"""
    import tempfile

    tmp = Path(tempfile.mkdtemp(prefix='reliability_test_'))
    passed = 0
    try:
        # 1. build_speech_key 稳定性
        k1 = build_speech_key('张伟', 'summary', '2026-08-13')
        k2 = build_speech_key('张伟', 'summary', '2026-08-13')
        assert k1 == k2 and 'summary' in k1, 'speech_key 不稳定'
        passed += 1

        # 2. save_checkpoint + load_latest_checkpoint 往返
        ck = save_checkpoint(k1, {'structured': [{'id': 1}], 'phases_completed': ['p1']}, str(tmp))
        assert ck and Path(ck).exists(), 'checkpoint 未落盘'
        loaded = load_latest_checkpoint(k1, str(tmp))
        assert loaded and loaded['structured'][0]['id'] == 1, 'checkpoint 读取失败'
        passed += 1

        # 3. 最新 checkpoint 优先（两次保存取新）
        save_checkpoint(k1, {'structured': [{'id': 2}]}, str(tmp))
        loaded2 = load_latest_checkpoint(k1, str(tmp))
        assert loaded2['structured'][0]['id'] == 2, '未取到最新 checkpoint'
        passed += 1

        # 4. save_version_history + list_version_history
        hist = save_version_history(k1, {'status': 'generated'}, str(tmp))
        assert hist['saved'] and Path(hist['path']).exists(), '历史版本未落盘'
        assert hist['versions_count'] >= 1, '版本计数错误'
        lst = list_version_history(k1, str(tmp))
        assert len(lst) >= 1 and lst[0]['tag'].startswith(k1), '历史列表错误'
        passed += 1

        # 5. 多版本递增
        save_version_history(k1, {'status': 'generated'}, str(tmp))
        lst2 = list_version_history(k1, str(tmp))
        assert len(lst2) == 2, f'期望2个版本，实际{len(lst2)}'
        passed += 1

        # 6. TTL 清理（t=0 全清）
        cleaned = cleanup_expired_history(str(tmp), ttl_days=0)
        assert cleaned >= 2, f'TTL清理数量异常: {cleaned}'
        cleared = list_version_history(k1, str(tmp))
        assert len(cleared) == 0, 'TTL清理后仍有残留'
        passed += 1

        print(f'[reliability自测] {passed}/6 PASS')
        return 0
    except Exception as e:
        print(f'[reliability自测] 失败: {e}')
        return 1
    finally:
        shutil.rmtree(str(tmp), ignore_errors=True)


if __name__ == '__main__':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    code = _selftest()
    sys.exit(code)