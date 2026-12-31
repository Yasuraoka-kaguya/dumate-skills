#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重算并写入 _meta.json 的 contentSha256（v1.5.4 新增）。

算法（与 _meta.json 的 hashScope 描述一致）：
  按相对 POSIX 路径排序，每个文件依次喂入「路径 + NUL + 文件字节 + NUL」，最后取 SHA-256。
  排除：_meta.json 本身、.git/、__pycache__/、*.pyc、本地凭证 config.json。

用法：
  python scripts/stamp_meta.py --check    # 只校验，不写文件
  python scripts/stamp_meta.py --write --version 1.5.4
"""
import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
META = ROOT / '_meta.json'

EXCLUDE_DIRS = {
    '.git', '__pycache__',
    # 运行产物，跑一次脚本就会变，不能进摘要
    'history', 'feedback', '.speech_checkpoints', 'outputs', 'test_outputs',
}
EXCLUDE_NAMES = {'_meta.json', 'config.json'}   # config.json 是本地凭证，因人而异
EXCLUDE_SUFFIXES = {'.pyc'}

HASH_SCOPE = (
    'SHA-256 over sorted package files, excluding _meta.json, .git/, __pycache__/, '
    '*.pyc, run artifacts (history/, feedback/, .speech_checkpoints/, outputs/, '
    'test_outputs/) and the local config.json; each relative POSIX path and file '
    'bytes are NUL-delimited (path NUL bytes NUL).'
)


def iter_files():
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for name in filenames:
            if name in EXCLUDE_NAMES:
                continue
            if Path(name).suffix in EXCLUDE_SUFFIXES:
                continue
            path = Path(dirpath) / name
            rel = path.relative_to(ROOT).as_posix()
            yield rel, path


def compute():
    entries = sorted(iter_files(), key=lambda item: item[0])
    digest = hashlib.sha256()
    for rel, path in entries:
        digest.update(rel.encode('utf-8'))
        digest.update(b'\x00')
        digest.update(path.read_bytes())
        digest.update(b'\x00')
    return digest.hexdigest(), len(entries)


def main():
    parser = argparse.ArgumentParser(description='重算 _meta.json 内容摘要')
    parser.add_argument('--check', action='store_true', help='只校验，不写文件')
    parser.add_argument('--write', action='store_true', help='写入新摘要')
    parser.add_argument('--version', default='', help='同时更新版本号，如 1.5.4')
    args = parser.parse_args()

    computed, count = compute()
    meta = {}
    if META.exists():
        meta = json.loads(META.read_text(encoding='utf-8'))
    declared = meta.get('contentSha256', '')

    print(f'文件数: {count}')
    print(f'计算值: {computed}')
    print(f'声明值: {declared or "(空)"}')
    print(f'是否一致: {computed == declared}')

    if not (args.write or args.check):
        print('\n只报告，未写入。加 --write 才会更新 _meta.json。')
        return 0 if computed == declared else 1

    if args.check:
        return 0 if computed == declared else 1

    meta['version'] = args.version or meta.get('version', '')
    meta['contentSha256'] = computed
    meta['hashScope'] = HASH_SCOPE
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'\n已写入 {META}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
