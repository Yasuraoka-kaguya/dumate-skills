#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""千帆知识库只读 CLI（Python 3.8+，仅标准库）。

凭证只从环境变量或技能包之外的本地文件读取。脚本不会打印密钥。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple


SKILL_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = SKILL_ROOT / "config.json"
UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
ENV_OVERRIDES = {
    "baseUrl": ("QIANFAN_KB_BASE_URL", "QIANFAN_BASE_URL"),
    "projectId": ("QIANFAN_KB_PROJECT_ID", "QIANFAN_PROJECT_ID"),
    "accessKey": ("QIANFAN_KB_ACCESS_KEY", "QIANFAN_ACCESS_KEY"),
    "secretKey": ("QIANFAN_KB_SECRET_KEY", "QIANFAN_SECRET_KEY"),
    "rerankModel": ("QIANFAN_KB_RERANK_MODEL", "QIANFAN_RERANK_MODEL"),
    "knowledgeBaseId": ("QIANFAN_KB_ID",),
    "keyFile": ("QIANFAN_KB_KEY_FILE",),
}


class CliError(Exception):
    def __init__(self, message: str, *, code: Any = None, request_id: Optional[str] = None):
        super().__init__(message)
        self.code = code
        self.request_id = request_id


def read_json_file(path: Path, label: str) -> Dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise CliError(f"{label}不存在：{path}")
    except (OSError, ValueError) as exc:
        raise CliError(f"{label}读取失败（需为 UTF-8 JSON）：{exc}")
    if not isinstance(value, dict):
        raise CliError(f"{label}顶层必须是 JSON 对象")
    return value


def read_key_file(path: Path) -> Dict[str, str]:
    """从用户指定的本地文本读取 Access Key / Secret Key（仅返回值，绝不打印）。"""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise CliError(
            f"缺少凭证，且指定的 keyFile 不存在：{path}。"
            "可改用 QIANFAN_KB_ACCESS_KEY / QIANFAN_KB_SECRET_KEY 环境变量。",
            code="KEY_FILE_NOT_FOUND",
        )
    except OSError as exc:
        raise CliError(f"keyFile 读取失败：{exc}", code="KEY_FILE_READ_FAILED")
    found: Dict[str, str] = {}
    for line in text.splitlines():
        match = re.match(r"^\s*(Access\s*Key|Secret\s*Key)\s*[:：]\s*(\S+)\s*$", line, re.IGNORECASE)
        if match:
            name = "accessKey" if match.group(1).lower().startswith("access") else "secretKey"
            found[name] = match.group(2)
    missing = [label for key, label in (("accessKey", "Access Key"), ("secretKey", "Secret Key")) if not found.get(key)]
    if missing:
        raise CliError("keyFile 缺少字段：" + "、".join(missing), code="KEY_FILE_INVALID")
    return found


def load_config(config_file: Optional[str] = None) -> Dict[str, Any]:
    cfg: Dict[str, Any] = {}
    if DEFAULT_CONFIG.exists():
        cfg.update(read_json_file(DEFAULT_CONFIG, "随包 config.json "))
    selected = config_file or os.environ.get("QIANFAN_KB_CONFIG", "").strip()
    if selected:
        cfg.update(read_json_file(Path(selected).expanduser(), "指定的本地配置文件"))
    for key, names in ENV_OVERRIDES.items():
        for name in names:
            value = os.environ.get(name, "").strip()
            if value:
                cfg[key] = value
                break
    for key in list(cfg.keys()):
        if isinstance(cfg[key], str):
            cfg[key] = cfg[key].strip()
    # keyFile 是可选的外部密钥引用：如果环境变量/配置已直接提供完整凭证，就不访问它。
    if cfg.get("keyFile") and (not cfg.get("accessKey") or not cfg.get("secretKey")):
        referenced = read_key_file(Path(str(cfg["keyFile"])).expanduser())
        for key in ("accessKey", "secretKey"):
            if not cfg.get(key):
                cfg[key] = referenced[key]
    return cfg


def require_credentials(cfg: Dict[str, Any]) -> None:
    missing = [label for key, label in (("accessKey", "Access Key"), ("secretKey", "Secret Key")) if not cfg.get(key)]
    if missing:
        raise CliError(
            "缺少凭证：" + "、".join(missing) + "。请通过 QIANFAN_KB_ACCESS_KEY / QIANFAN_KB_SECRET_KEY "
            "环境变量（或技能包之外的 --config 文件）提供；不要把密钥发到聊天或写进技能包。",
            code="MISSING_CREDENTIALS",
        )
    if not cfg.get("baseUrl") or not cfg.get("projectId"):
        raise CliError("缺少 baseUrl 或 projectId，请检查 config.json 或环境变量。", code="MISSING_CONFIG")


def api_call(action: str, payload: Dict[str, Any], cfg: Dict[str, Any]) -> Dict[str, Any]:
    """调用一个固定的 OpenAPI Action。请求体采用无空格 JSON。"""
    require_credentials(cfg)
    try:
        timeout = float(cfg.get("timeoutSeconds", 30) or 30)
    except (TypeError, ValueError):
        timeout = 30.0
    body_text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    body = body_text.encode("utf-8")
    request_id = str(uuid.uuid4())
    sign_time = time.strftime("%Y-%m-%d %H:%M:%S")
    sk = str(cfg["secretKey"])
    token = hashlib.sha256((body_text + sk + request_id + sign_time).encode("utf-8")).hexdigest()
    headers = {
        "X-Bce-Request-ID": request_id,
        "Sign-Time": sign_time,
        "Access-Key": str(cfg["accessKey"]),
        "Token": token,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "qianfan-kb-reader/1.0",
    }
    base = str(cfg["baseUrl"]).rstrip("/")
    url = base + "/openapi/v1/knowledgeBase?Action=" + urllib.parse.quote(action, safe="")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    # 显式禁用从环境变量继承的代理，避免内网地址被错误代理。
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    raw = b""
    http_status: Optional[int] = None
    try:
        with opener.open(request, timeout=timeout) as response:
            http_status = getattr(response, "status", None)
            raw = response.read()
    except urllib.error.HTTPError as exc:
        http_status = exc.code
        try:
            raw = exc.read()
        except Exception:
            raw = b""
        if not raw:
            raise CliError(f"HTTP {exc.code}：{exc.reason}", code=exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise CliError(
            "网络请求失败：运行环境可能无法访问千帆平台地址，或请求超时。" + str(reason),
            code="NETWORK_ERROR",
        )
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        snippet = raw[:200].decode("utf-8", errors="replace")
        raise CliError(
            f"千帆返回的不是 JSON（HTTP {http_status}）：{snippet}",
            code="BAD_RESPONSE",
        )
    if not isinstance(data, dict):
        raise CliError("千帆返回的 JSON 顶层不是对象", code="BAD_RESPONSE")
    code = data.get("code")
    # 成功响应通常不带 code；兼容 code=0/"0"/success。其余均视为业务错误。
    is_error = code is not None and str(code).lower() not in ("0", "success", "ok")
    if http_status and http_status >= 400 and code is None:
        is_error = True
    if is_error:
        message = data.get("message") or data.get("msg") or data.get("errorMsg") or "千帆返回业务错误"
        rid = data.get("requestId") or data.get("request_id") or data.get("requestID")
        hint = ""
        if str(code) == "401":
            hint = "（检查 projectId 是否属于当前 AK/SK 可访问的项目）"
        elif "Auth" in str(code) or "auth" in str(message).lower():
            hint = "（检查 AK/SK 是否配反、是否过期，以及运行机器时间）"
        raise CliError(str(message) + hint, code=code, request_id=rid)
    return data


def payload_items(resp: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = resp.get("data")
    if items is None:
        result = resp.get("result")
        if isinstance(result, dict):
            items = result.get("data")
        elif isinstance(result, list):
            items = result
    if items is None:
        return []
    if not isinstance(items, list):
        raise CliError("接口返回的 data 不是数组", code="BAD_RESPONSE")
    return [item for item in items if isinstance(item, dict)]


def list_kb_page(cfg: Dict[str, Any], page_no: int = 1, page_size: int = 100) -> Tuple[List[Dict[str, Any]], int]:
    resp = api_call(
        "DescribeKnowledgeBases",
        {"projectId": cfg["projectId"], "pageNo": page_no, "pageSize": page_size},
        cfg,
    )
    items = payload_items(resp)
    total_raw = resp.get("total", resp.get("totalCount"))
    if total_raw is None and isinstance(resp.get("result"), dict):
        total_raw = resp["result"].get("total", resp["result"].get("totalCount"))
    try:
        total = int(total_raw) if total_raw is not None else len(items)
    except (TypeError, ValueError):
        total = len(items)
    return items, total


def list_all_kbs(cfg: Dict[str, Any], page_size: int = 100) -> Tuple[List[Dict[str, Any]], int]:
    all_items: List[Dict[str, Any]] = []
    seen = set()
    total = 0
    for page_no in range(1, 101):
        items, total = list_kb_page(cfg, page_no, page_size)
        new_count = 0
        for item in items:
            item_id = str(item.get("id", ""))
            if item_id and item_id in seen:
                continue
            if item_id:
                seen.add(item_id)
            all_items.append(item)
            new_count += 1
        if not items or len(all_items) >= total or new_count == 0:
            break
    return all_items, total


def clean_kb(item: Dict[str, Any]) -> Dict[str, Any]:
    out = {key: item[key] for key in ("id", "name", "description", "createdAt", "updatedAt", "dataFormat", "scenarioType") if key in item}
    if "config" in item and isinstance(item["config"], dict):
        out["config"] = item["config"]
    return out


def resolve_kb(cfg: Dict[str, Any], ref: Optional[str]) -> Tuple[str, str]:
    value = (ref or str(cfg.get("knowledgeBaseId", ""))).strip()
    if not value:
        raise CliError("请用 --kb 指定知识库名称或 ID（也可配置 QIANFAN_KB_ID）。", code="MISSING_KB")
    if UUID_RE.match(value):
        return value, value
    items, _ = list_all_kbs(cfg)
    exact = [item for item in items if str(item.get("name", "")).strip() == value]
    if len(exact) == 1:
        return str(exact[0].get("id", "")), value
    if len(exact) > 1:
        ids = "、".join(str(item.get("id", "")) for item in exact)
        raise CliError(f"知识库名称“{value}”不唯一，请改用 --kb 指定 ID：{ids}", code="AMBIGUOUS_KB")
    candidates = [f"{item.get('name', '')}（{item.get('id', '')}）" for item in items if value.lower() in str(item.get("name", "")).lower()]
    if len(candidates) == 1:
        raise CliError(f"没有完全同名的知识库。是否指：{candidates[0]}？请用完整名称或 ID。", code="KB_NOT_FOUND")
    if candidates:
        raise CliError("没有完全同名的知识库。候选：" + "；".join(candidates[:8]) + "。请用完整名称或 ID。", code="KB_NOT_FOUND")
    raise CliError(f"未找到知识库“{value}”。先运行 kb list 查看可用名称与 ID。", code="KB_NOT_FOUND")


def meta_summary(meta: Any) -> Dict[str, Any]:
    if not isinstance(meta, dict):
        return {}
    out: Dict[str, Any] = {}
    for key in ("source", "wordCount", "mimeType", "fileSize", "title"):
        if key in meta and not isinstance(meta[key], (dict, list)):
            out[key] = meta[key]
    tags = meta.get("tags")
    if isinstance(tags, list) and len(tags) <= 20:
        out["tags"] = tags
    return out


def clean_document(item: Dict[str, Any]) -> Dict[str, Any]:
    # DescribeDocument 按手册返回 camelCase；实测 DescribeDocuments 的列表项是
    # 平台内部的 snake_case 结构，因此两种都兼容，并只保留对问答有用的字段。
    created_at = item.get("createdAt")
    if not created_at and isinstance(item.get("created_at"), (int, float)):
        created_at = datetime.datetime.fromtimestamp(item["created_at"], datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    status = item.get("status")
    if not status:
        status = item.get("indexing_status") or item.get("display_status") or item.get("regular_parsing_status")
    out: Dict[str, Any] = {
        "documentId": item.get("documentId") or item.get("id"),
        "name": item.get("name"),
        "status": status,
        "createdAt": created_at,
    }
    for source_key, target_key in (
        ("indexing_status", "indexingStatus"),
        ("display_status", "displayStatus"),
        ("enabled", "enabled"),
        ("word_count", "wordCount"),
        ("data_file_type", "dataFileType"),
        ("source", "source"),
        ("error", "error"),
        ("error_code", "errorCode"),
        ("estimated_waiting_minutes", "estimatedWaitingMinutes"),
    ):
        value = item.get(source_key)
        if value not in (None, "", {}, []):
            out[target_key] = value
    meta = meta_summary(item.get("meta"))
    if meta:
        out["meta"] = meta
    return out


def truncate_text(text: Any, limit: int) -> Tuple[str, bool]:
    value = text if isinstance(text, str) else ("" if text is None else str(text))
    if limit > 0 and len(value) > limit:
        return value[:limit], True
    return value, False


def command_doctor(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    require_credentials(cfg)
    items, total = list_kb_page(cfg, 1, 1)
    return {
        "connection": "ok",
        "mode": "read-only",
        "baseUrl": cfg.get("baseUrl"),
        "projectId": cfg.get("projectId"),
        "knowledgeBaseCount": total,
        "credentials": {"accessKeyConfigured": True, "secretKeyConfigured": True},
        "rerankModelConfigured": bool(cfg.get("rerankModel")),
    }


def command_kb_list(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    items, total = list_all_kbs(cfg, args.page_size)
    return {
        "projectId": cfg["projectId"],
        "total": total,
        "returned": len(items),
        "knowledgeBases": [clean_kb(item) for item in items],
    }


def command_kb_get(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, _ = resolve_kb(cfg, args.kb)
    resp = api_call("DescribeKnowledgeBase", {"id": kb_id}, cfg)
    return {"knowledgeBase": clean_kb(resp)}


def command_doc_list(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, kb_label = resolve_kb(cfg, args.kb)
    docs: List[Dict[str, Any]] = []
    marker: Optional[str] = None
    truncated = False
    pages = 0
    max_pages = 20 if args.all else 1
    while pages < max_pages:
        payload: Dict[str, Any] = {"knowledgeBaseId": kb_id, "maxKeys": args.max_keys}
        if marker:
            payload["marker"] = marker
        resp = api_call("DescribeDocuments", payload, cfg)
        docs.extend(cleaned for cleaned in (clean_document(d) for d in payload_items(resp)))
        pages += 1
        truncated = bool(resp.get("isTruncated"))
        next_marker = resp.get("nextMarker")
        if not truncated or not next_marker or next_marker == marker:
            break
        marker = str(next_marker)
    return {
        "knowledgeBase": {"id": kb_id, "name": kb_label},
        "returned": len(docs),
        "isTruncated": truncated and not args.all,
        "documents": docs,
    }


def command_doc_get(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, _ = resolve_kb(cfg, args.kb)
    resp = api_call("DescribeDocument", {"knowledgeBaseId": kb_id, "documentId": args.doc_id}, cfg)
    item = resp.get("result") if isinstance(resp.get("result"), dict) else resp
    cleaned = clean_document(item)
    # 详情可能有其他非敏感状态字段；只回传精简字段，避免把签名下载 URL 输出给模型。
    return {"knowledgeBaseId": kb_id, "document": cleaned}


def command_chunk_list(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, kb_label = resolve_kb(cfg, args.kb)
    payload: Dict[str, Any] = {"knowledgeBaseId": kb_id, "documentId": args.doc_id, "maxKeys": args.max_keys}
    if args.type:
        payload["type"] = args.type
    resp = api_call("DescribeChunks", payload, cfg)
    chunks: List[Dict[str, Any]] = []
    for raw in payload_items(resp):
        raw_content = raw.get("content", "")
        original_length = len(raw_content) if isinstance(raw_content, str) else len(str(raw_content))
        content, clipped = truncate_text(raw_content, args.max_content_chars)
        chunk: Dict[str, Any] = {
            "chunkId": raw.get("chunkId") or raw.get("chunk_id"),
            "type": raw.get("type") or raw.get("chunkType"),
            "enabled": raw.get("enabled"),
            "status": raw.get("status"),
            "wordCount": raw.get("wordCount"),
            "tokenCount": raw.get("tokenCount"),
            "contentLength": original_length,
            "content": content,
        }
        if clipped:
            chunk["contentTruncated"] = True
        chunks.append(chunk)
    return {
        "knowledgeBase": {"id": kb_id, "name": kb_label},
        "documentId": args.doc_id,
        "returned": len(chunks),
        "isTruncated": bool(resp.get("isTruncated")),
        "chunks": chunks,
    }


def command_chunk_get(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, kb_label = resolve_kb(cfg, args.kb)
    resp = api_call("DescribeChunk", {"knowledgeBaseId": kb_id, "chunkId": args.chunk_id}, cfg)
    item = resp.get("result") if isinstance(resp.get("result"), dict) else resp
    content = item.get("content", "")
    clipped = False
    if args.max_content_chars > 0 and isinstance(content, str) and len(content) > args.max_content_chars:
        content = content[: args.max_content_chars]
        clipped = True
    out = {"chunkId": item.get("chunkId") or item.get("id")}
    for key in ("knowledgeBaseId", "documentId", "documentName", "type", "enabled", "status", "statusMessage", "wordCount", "tokenCount", "createTime", "updateTime"):
        if key in item and item[key] not in (None, ""):
            out[key] = item[key]
    if isinstance(item.get("imageUrls"), list) and item["imageUrls"]:
        out["imageCount"] = len(item["imageUrls"])
    out["content"] = content
    if clipped:
        out["contentTruncated"] = True
        out["contentLength"] = len(item.get("content", ""))
    return {"knowledgeBase": {"id": kb_id, "name": kb_label}, "chunk": out}


def normalize_hit(raw: Dict[str, Any], limit: int) -> Dict[str, Any]:
    raw_id = str(raw.get("chunk_id") or raw.get("chunkId") or "")
    # 手册说明历史兼容：旧的超长 chunk_id 取末 36 位。
    chunk_id = raw_id[-36:] if len(raw_id) > 36 else raw_id
    content = raw.get("content") or ""
    children = raw.get("children")
    child_count = len(children) if isinstance(children, list) else 0
    if not content and isinstance(children, list):
        content = "\n".join(str(child.get("content", "")) for child in children if isinstance(child, dict) and child.get("content"))
    content, clipped = truncate_text(content, limit)
    hit = {
        "chunkId": chunk_id,
        "documentId": raw.get("document_id") or raw.get("documentId"),
        "documentName": raw.get("document_name") or raw.get("documentName"),
        "chunkType": raw.get("chunk_type") or raw.get("chunkType"),
        "retrievalScore": raw.get("retrieval_score"),
        "rankScore": raw.get("rank_score"),
        "contentLength": len(content) if not clipped else len(raw.get("content") or content),
        "content": content,
    }
    if clipped:
        hit["contentTruncated"] = True
    if child_count:
        hit["childrenCount"] = child_count
    return hit


def command_query(cfg: Dict[str, Any], args: argparse.Namespace) -> Dict[str, Any]:
    kb_id, kb_label = resolve_kb(cfg, args.kb)
    question = (args.question or "").strip()
    if not question:
        raise CliError("--question 不能为空", code="EMPTY_QUERY")
    if len(question) > 1024:
        question = question[:1024]
    model = args.rerank_model or str(cfg.get("rerankModel", "")).strip()
    if not model:
        raise CliError(
            "当前未配置检索重排模型名。请设置 QIANFAN_KB_RERANK_MODEL，或加 --rerank-model 传入平台已配置的模型名；"
            "也可先用 doc list / chunk list 读取文档切片。",
            code="MISSING_RERANK_MODEL",
        )
    payload: Dict[str, Any] = {
        "type": args.type,
        "query": question,
        "knowledgebase_ids": [kb_id],
        "rerankModelName": model,
        "top": args.top,
        "skip": args.skip,
        "projectId": cfg["projectId"],
        "enable_cache": bool(args.enable_cache),
        "expand_chunk": bool(args.expand_chunk),
    }
    if args.threshold is not None:
        payload["rank_score_threshold"] = args.threshold
    resp = api_call("QueryKnowledge", payload, cfg)
    raw_hits = resp.get("chunks")
    if raw_hits is None:
        raise CliError("检索响应没有 chunks 字段：" + json.dumps(resp, ensure_ascii=False)[:500], code="BAD_RESPONSE")
    if not isinstance(raw_hits, list):
        raise CliError("检索响应的 chunks 不是数组", code="BAD_RESPONSE")
    hits = [normalize_hit(item, args.max_content_chars) for item in raw_hits if isinstance(item, dict)]
    return {
        "knowledgeBase": {"id": kb_id, "name": kb_label},
        "query": question,
        "type": args.type,
        "rerankModel": model,
        "totalCount": resp.get("total_count", len(raw_hits)),
        "returned": len(hits),
        "results": hits,
    }


def add_kb_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--kb", help="知识库名称或 ID（默认取 QIANFAN_KB_ID）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="qianfan_kb.py",
        description="千帆知识库只读连接器。输出 JSON；需要 Python 3.8+。",
    )
    parser.add_argument("--config", help="技能包之外的本地 JSON 配置文件路径（可含凭证）；也可用 QIANFAN_KB_CONFIG")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("doctor", help="检查配置、鉴权和网络（只读）")
    p.set_defaults(func=command_doctor)

    kb = sub.add_parser("kb", help="知识库信息")
    kb_sub = kb.add_subparsers(dest="kb_command", required=True)
    p = kb_sub.add_parser("list", help="列出项目下全部知识库")
    p.add_argument("--page-size", type=int, default=100)
    p.set_defaults(func=command_kb_list)
    p = kb_sub.add_parser("get", help="查看一个知识库的详情")
    add_kb_option(p)
    p.set_defaults(func=command_kb_get)

    doc = sub.add_parser("doc", help="文档信息（只读）")
    doc_sub = doc.add_subparsers(dest="doc_command", required=True)
    p = doc_sub.add_parser("list", help="列出知识库中的文档")
    add_kb_option(p)
    p.add_argument("--max-keys", type=int, default=100, choices=range(1, 101), metavar="1..100")
    p.add_argument("--all", action="store_true", help="按 nextMarker 持续翻页（最多 20 页）")
    p.set_defaults(func=command_doc_list)
    p = doc_sub.add_parser("get", help="查看单个文档")
    add_kb_option(p)
    p.add_argument("--doc-id", required=True)
    p.set_defaults(func=command_doc_get)

    chunk = sub.add_parser("chunk", help="切片信息（只读）")
    chunk_sub = chunk.add_subparsers(dest="chunk_command", required=True)
    p = chunk_sub.add_parser("list", help="查看文档的切片列表")
    add_kb_option(p)
    p.add_argument("--doc-id", required=True)
    p.add_argument("--max-keys", type=int, default=50, choices=range(1, 101), metavar="1..100")
    p.add_argument("--type", choices=("RAW", "NEW", "COPY"))
    p.add_argument("--max-content-chars", type=int, default=600, help="每条最多字符数；0 表示不截断")
    p.set_defaults(func=command_chunk_list)
    p = chunk_sub.add_parser("get", help="查看单个切片的完整内容")
    add_kb_option(p)
    p.add_argument("--chunk-id", required=True)
    p.add_argument("--max-content-chars", type=int, default=0, help="最多字符数；0 表示完整返回（默认）")
    p.set_defaults(func=command_chunk_get)

    p = sub.add_parser("query", help="用问题检索一个知识库")
    add_kb_option(p)
    p.add_argument("--question", required=True)
    p.add_argument("--type", choices=("hybrid", "semantic", "fulltext"), default="hybrid")
    p.add_argument("--top", type=int, default=5)
    p.add_argument("--skip", type=int, default=0)
    p.add_argument("--threshold", type=float, default=None, help="重排阈值 0.0~1.0；不传则用服务端默认")
    p.add_argument("--rerank-model", help="重排模型名；默认取 QIANFAN_KB_RERANK_MODEL")
    p.add_argument("--expand-chunk", action="store_true")
    p.add_argument("--enable-cache", action="store_true")
    p.add_argument("--max-content-chars", type=int, default=1200, help="每条最多字符数；0 表示不截断")
    p.set_defaults(func=command_query)
    return parser


def emit_json(data: Dict[str, Any]) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.stdout.write(text + "\n")


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "top", None) is not None and (args.top < 1 or args.skip < 0):
        parser.error("--top 必须 >= 1，--skip 必须 >= 0")
    if getattr(args, "max_content_chars", 0) < 0:
        parser.error("--max-content-chars 必须 >= 0")
    if getattr(args, "threshold", None) is not None and not (0.0 <= args.threshold <= 1.0):
        parser.error("--threshold 必须在 0.0 到 1.0 之间")
    try:
        cfg = load_config(args.config)
        result = args.func(cfg, args)
        out = {"ok": True}
        out.update(result)
        emit_json(out)
        return 0
    except CliError as exc:
        err: Dict[str, Any] = {"ok": False, "error": str(exc)}
        if exc.code is not None:
            err["code"] = exc.code
        if exc.request_id:
            err["requestId"] = exc.request_id
        emit_json(err)
        return 2
    except KeyboardInterrupt:
        emit_json({"ok": False, "error": "已取消"})
        return 130
    except Exception as exc:  # no traceback to avoid leaking headers/credentials
        if os.environ.get("QIANFAN_KB_DEBUG") == "1":
            raise
        emit_json({"ok": False, "error": f"内部错误：{type(exc).__name__}: {exc}", "code": "INTERNAL_ERROR"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
