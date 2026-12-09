from __future__ import annotations

import argparse
import sys

from app.config import settings


HELP = """Milvus 内容查看工具（读取 .env 的 MILVUS_URI/MILVUS_COLLECTION 配置）

用法（在 backend 目录下）：
  python -m app.cli.inspect_milvus list                  # 列出所有 collection 与行数
  python -m app.cli.inspect_milvus describe              # 查看配置的 collection 结构
  python -m app.cli.inspect_milvus stats                 # 各知识库(kb_id)的分块数量
  python -m app.cli.inspect_milvus rows --limit 5        # 抽样看几条记录（不显示向量）
  python -m app.cli.inspect_milvus rows --kb 3           # 只看某个知识库的记录
  python -m app.cli.inspect_milvus search "星河引擎"     # 用真实 embedding 做一次相似度检索
  python -m app.cli.inspect_milvus search "星河引擎" --kb 3 --top 5
"""


def _client():
    from pymilvus import MilvusClient

    if not settings.milvus_uri:
        print("MILVUS_URI 未配置（.env），请先填写，例如 http://localhost:19530")
        sys.exit(1)
    try:
        return MilvusClient(
            uri=settings.milvus_uri,
            token=settings.milvus_token or None,
            timeout=settings.milvus_timeout,
        )
    except Exception as exc:
        print(f"连接 Milvus 失败：{settings.milvus_uri}\n{exc}")
        print("请先启动容器：docker compose -f docker-compose.local.yml up -d milvus")
        sys.exit(1)


def _count(client, collection: str) -> str:
    try:
        rows = client.query(
            collection_name=collection, filter="chunk_id != ''", output_fields=["count(*)"]
        )
        return str(rows[0].get("count(*)")) if rows else "?"
    except Exception:
        try:
            return str(client.get_collection_stats(collection).get("row_count", "?"))
        except Exception as exc:
            return f"({exc.__class__.__name__})"


def cmd_list(client) -> None:
    names = client.list_collections()
    if not names:
        print("当前没有任何 collection —— 说明还没执行过乐享同步（或 MILVUS_URI 连错了实例）")
        return
    print(f"共 {len(names)} 个 collection：")
    for name in names:
        print(f"- {name}: {_count(client, name)} 行")


def cmd_describe(client) -> None:
    name = settings.milvus_collection
    if not client.has_collection(name):
        print(f"collection「{name}」不存在（还没同步过数据？）")
        return
    info = client.describe_collection(name)
    print(f"collection: {name}（{info.get('description', '')}）")
    for field in info.get("fields", []):
        print(
            f"- {field.get('name'):<16} {field.get('type')} "
            f"{field.get('params') or ''}"
        )


def cmd_stats(client, name: str) -> None:
    rows = client.query(
        collection_name=name,
        filter="chunk_id != ''",
        output_fields=["kb_id"],
        limit=16384,
    )
    counts: dict[int, int] = {}
    for row in rows:
        counts[row["kb_id"]] = counts.get(row["kb_id"], 0) + 1
    if not counts:
        print(f"collection「{name}」是空的")
        return
    print(f"collection「{name}」按知识库统计（kb_id=平台 knowledge_bases.id）：")
    for kb_id, count in sorted(counts.items()):
        print(f"- kb_id={kb_id}: {count} 个分块")


def cmd_rows(client, name: str, limit: int, kb_id: int | None) -> None:
    flt = f"kb_id == {kb_id}" if kb_id else "chunk_id != ''"
    rows = client.query(
        collection_name=name,
        filter=flt,
        output_fields=["chunk_id", "kb_id", "document_id", "chunk_index", "source", "title", "content"],
        limit=limit,
    )
    if not rows:
        print("没有记录")
        return
    for row in rows:
        content = (row.get("content") or "")[:60].replace("\n", " ")
        print(
            f"chunk={row.get('chunk_id')} kb={row.get('kb_id')} doc={row.get('document_id')}"
            f"#{row.get('chunk_index')} [{row.get('source')}] {row.get('title')}: {content}..."
        )


def cmd_search(client, name: str, query: str, kb_id: int | None, top: int) -> None:
    import asyncio

    from app.services.embeddings import embed_texts

    try:
        vectors = asyncio.run(embed_texts([query], text_type="query"))
    except Exception as exc:
        print(f"query embedding 失败（检查 LLM_API_KEY / EMBEDDING_* 配置）：{exc}")
        sys.exit(1)
    flt = f"kb_id == {kb_id}" if kb_id else "chunk_id != ''"
    results = client.search(
        collection_name=name,
        data=vectors,
        filter=flt,
        limit=top,
        output_fields=["chunk_id", "kb_id", "title", "content"],
        search_params={"metric_type": "COSINE", "params": {"ef": 64}},
    )
    hits = results[0] if results else []
    if not hits:
        print("无命中（collection 为空？先跑一次乐享同步）")
        return
    print(f"「{query}」Top {len(hits)} 命中（COSINE 相似度）：")
    for hit in hits:
        entity = hit.get("entity") or {}
        content = (entity.get("content") or "").replace("\n", " ")
        print(
            f"- score={hit.get('distance', 0):.4f} kb={entity.get('kb_id')} "
            f"{entity.get('title')}: {content[:80]}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=HELP, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("command", choices=["list", "describe", "stats", "rows", "search"])
    parser.add_argument("query", nargs="?", default="", help="search 的查询文本")
    parser.add_argument("--collection", default=None)
    parser.add_argument("--kb", type=int, default=None, help="按平台知识库 id 过滤")
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--top", type=int, default=5)
    args = parser.parse_args()

    client = _client()
    name = args.collection or settings.milvus_collection
    if args.command == "list":
        cmd_list(client)
    elif args.command == "describe":
        cmd_describe(client)
    elif args.command == "stats":
        cmd_stats(client, name)
    elif args.command == "rows":
        cmd_rows(client, name, args.limit, args.kb)
    elif args.command == "search":
        if not args.query:
            print("search 需要查询文本，例如: python -m app.cli.inspect_milvus search \"如何开通\"")
            return 1
        cmd_search(client, name, args.query, args.kb, args.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())
