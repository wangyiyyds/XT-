from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.config import settings
from app.database import SessionLocal
from app.models import KnowledgeBase, KnowledgeChunk, KnowledgeDocument, LexiangSource
from app.services.errors import LexiangAPIError
from app.services.lexiang_sync import (
    bind_space,
    html_to_text,
    sync_binding,
)
from tests.conftest import register_user


def iso(day: int) -> datetime:
    return datetime(2026, 11, day, 8, 0, 0, tzinfo=timezone.utc)


class FakeLexiangClient:
    def __init__(self):
        # entry_id 加用例后缀，避免测试库跨用例串数据
        self.suffix = "base"
        self.spaces = [{"id": "space-1", "attributes": {"name": "产品知识库"}}]
        self.nodes = [
            {
                "base": "page-1",
                "name": "产品手册",
                "path": "文档/产品手册",
                "entry_type": "page",
                "updated_at": iso(1),
                "raw": {},
            },
            {
                "base": "page-2",
                "name": "更新公告",
                "path": "文档/更新公告",
                "entry_type": "page",
                "updated_at": iso(2),
                "raw": {},
            },
            {
                "base": "file-1",
                "name": "常见问题.txt",
                "path": "文件/常见问题.txt",
                "entry_type": "file",
                "updated_at": iso(3),
                "raw": {},
            },
            {
                "base": "doc-1",
                "name": "白皮书.docx",
                "path": "文件/白皮书.docx",
                "entry_type": "file",
                "updated_at": iso(3),
                "raw": {},
            },
            {
                "base": "video-1",
                "name": "宣传片",
                "path": "视频/宣传片",
                "entry_type": "video",
                "updated_at": iso(4),
                "raw": {},
            },
        ]
        self.page_contents = {
            "page-1": (
                "<html><script>alert(1)</script><style>.a{}</style>"
                "<h1>产品手册</h1><p>星河引擎支持团队知识协作。</p>"
                '<p><a href="/kb_files/9">演示附件.pptx</a></p></html>'
            ),
            "page-2": "<div>本版新增了混合检索能力。</div>",
        }
        self.file_details = {
            "file-1": {"parse_status": "finished", "download": "http://files/faq.txt"},
        }
        self.file_bodies = {"http://files/faq.txt": "问：如何开通？\n答：联系管理员。"}
        self.page_errors: dict[str, str] = {}
        self.walk_error: str | None = None

    def eid(self, base: str) -> str:
        return f"{base}-{self.suffix}"

    def base_of(self, entry_id: str) -> str:
        return entry_id.rsplit("-", 1)[0]

    async def get_access_token(self, *, force_refresh: bool = False):
        return "fake-token"

    async def list_spaces(self):
        return list(self.spaces)

    async def get_space(self, space_id):
        if not any(str(s.get("id")) == space_id for s in self.spaces):
            raise LexiangAPIError("乐享知识库不存在", status_code=404)
        return {"data": {"id": space_id, "attributes": {"name": "产品知识库"}}}

    async def walk_space(self, space_id):
        if self.walk_error:
            raise LexiangAPIError(self.walk_error)
        return [dict(node, entry_id=self.eid(node["base"])) for node in self.nodes]

    async def get_page_content(self, entry_id):
        base = self.base_of(entry_id)
        if base in self.page_errors:
            raise LexiangAPIError(self.page_errors[base])
        return {"data": {"attributes": {"html_content": self.page_contents.get(base, "")}}}

    async def get_entry(self, entry_id):
        detail = self.file_details.get(self.base_of(entry_id), {})
        return {
            "data": {
                "attributes": {"parse_status": detail.get("parse_status", "finished")},
                "links": {"download": detail.get("download")},
            }
        }

    async def download(self, url):
        return self.file_bodies.get(url, "").encode("utf-8")


@pytest.fixture
def fake_client(monkeypatch):
    client = FakeLexiangClient()
    monkeypatch.setattr(settings, "lexiang_app_key", "k")
    monkeypatch.setattr(settings, "lexiang_app_secret", "s")
    monkeypatch.setattr(settings, "milvus_uri", "")  # 关闭向量，专注同步落库
    monkeypatch.setattr("app.services.lexiang_sync.get_lexiang_client", lambda: client)
    return client


async def make_admin(client, monkeypatch, phone: str) -> int:
    monkeypatch.setattr(settings, "admin_phones", phone)
    user = await register_user(client, phone, nickname="乐享管理员")
    return user["user"]["id"]


async def bind_via_api(client, monkeypatch, fake_client, phone: str):
    # 测试库跨用例保留，space_id 唯一约束要求每个用例用独立 space 与 entry_id
    suffix = phone[-3:]
    space_id = f"space-{suffix}"
    fake_client.suffix = suffix
    fake_client.spaces = [{"id": space_id, "attributes": {"name": "产品知识库"}}]
    agent_id = await make_admin(client, monkeypatch, phone)
    async with SessionLocal() as db:
        # 用私有库承接同步，避免全局知识库泄漏到共享测试库的其他用例
        base = KnowledgeBase(
            agent_id=agent_id, name=f"乐享同步库{suffix}", scope="private"
        )
        db.add(base)
        await db.commit()
        binding = await bind_space(
            db,
            space_id=space_id,
            name="乐享同步库",
            knowledge_base_id=base.id,
            created_by_agent_id=agent_id,
        )
    return agent_id, binding


def test_html_to_text_strips_scripts_and_placeholders():
    text = html_to_text(
        "<div><script>bad()</script><style>p{}</style><p>正文一段</p>"
        '<a href="/kb_files/7">手册.pptx</a>结尾</div>'
    )
    assert "bad()" not in text
    assert "正文一段" in text
    assert "[附件: 手册.pptx]" in text


async def test_bind_and_full_sync_creates_documents_and_chunks(client, monkeypatch, fake_client):
    agent_id, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000601")
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="full")
    stats = result["stats"]
    assert stats["ok"] == 1
    assert stats["entries_seen"] == 5
    assert stats["created"] == 3
    assert stats["skipped_unsupported"] == 2  # docx + video
    assert stats["failed"] == 0
    assert stats["chunks"] >= 3

    async with SessionLocal() as db:
        refreshed = await db.get(LexiangSource, binding.id)
        assert refreshed.sync_state == "completed"
        assert refreshed.watermark_at is not None
        assert refreshed.last_error is None
        base = await db.get(KnowledgeBase, binding.knowledge_base_id)
        assert base.scope == "private"
        page_doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("page-1"))
        )
        assert page_doc.status == "ready"
        assert page_doc.source_type == "lexiang_page"
        assert "星河引擎支持团队知识协作。" in page_doc.content
        assert "[附件: 演示附件.pptx]" in page_doc.content
        assert "alert" not in page_doc.content
        file_doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("file-1"))
        )
        assert file_doc.source_type == "lexiang_file"
        assert "如何开通" in file_doc.content
        chunk_count = await db.scalar(
            select(KnowledgeChunk.id).where(
                KnowledgeChunk.knowledge_document_id == page_doc.id
            ).limit(1)
        )
        assert chunk_count is not None


async def test_incremental_skips_unchanged(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000602")
    async with SessionLocal() as db:
        await sync_binding(db, binding.id, mode="full")
        result = await sync_binding(db, binding.id, mode="incremental")
    stats = result["stats"]
    assert stats["created"] == 0
    assert stats["updated"] == 0
    assert stats["skipped_unchanged"] == 3


async def test_incremental_syncs_changed_entry(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000603")
    async with SessionLocal() as db:
        await sync_binding(db, binding.id, mode="full")
    fake_client.page_contents["page-2"] = "<div>本版新增了混合检索能力。补充：还增加了乐享同步。</div>"
    for node in fake_client.nodes:
        if node["base"] == "page-2":
            node["updated_at"] = iso(20)
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="incremental")
        doc = await db.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.external_id == fake_client.eid("page-2")
            )
        )
    assert result["stats"]["updated"] == 1
    assert "还增加了乐享同步" in doc.content


async def test_processing_file_retried_despite_watermark(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000604")
    fake_client.file_details["file-1"] = {"parse_status": "processing", "download": None}
    async with SessionLocal() as db:
        await sync_binding(db, binding.id, mode="full")
        doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("file-1"))
        )
        assert doc.status == "processing"

    # 乐享端解析完成但 updated_at 不变：增量必须重试该文档
    fake_client.file_details["file-1"] = {"parse_status": "finished", "download": "http://files/faq.txt"}
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="incremental")
        doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("file-1"))
        )
    assert result["stats"]["skipped_unchanged"] == 2  # file-1 不在 skip 之列
    assert doc.status == "ready"
    assert "如何开通" in doc.content


async def test_missing_remote_entry_deletes_document(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000605")
    async with SessionLocal() as db:
        await sync_binding(db, binding.id, mode="full")
    fake_client.nodes = [node for node in fake_client.nodes if node["base"] != "page-2"]
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="incremental")
        gone = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("page-2"))
        )
    assert result["stats"]["deleted"] == 1
    assert gone is None


async def test_single_document_failure_does_not_abort_batch(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000606")
    fake_client.page_errors["page-1"] = "乐享接口调用失败（HTTP 500）"
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="full")
        failed_doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("page-1"))
        )
        ok_doc = await db.scalar(
            select(KnowledgeDocument).where(KnowledgeDocument.external_id == fake_client.eid("page-2"))
        )
    stats = result["stats"]
    assert stats["failed"] == 1
    assert stats["ok"] == 1
    assert failed_doc is not None and failed_doc.status == "failed"
    assert "HTTP 500" in (failed_doc.error_message or "")
    assert ok_doc is not None and ok_doc.status == "ready"


async def test_concurrent_sync_is_skipped(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000607")
    async with SessionLocal() as db:
        row = await db.get(LexiangSource, binding.id)
        row.sync_state = "running"
        await db.commit()
        result = await sync_binding(db, binding.id, mode="full")
    assert result.get("skipped") == "already_running"


async def test_missing_space_marks_binding(client, monkeypatch, fake_client):
    _, binding = await bind_via_api(client, monkeypatch, fake_client, "13800000608")
    fake_client.spaces = []
    async with SessionLocal() as db:
        result = await sync_binding(db, binding.id, mode="incremental")
        row = await db.get(LexiangSource, binding.id)
    assert result["stats"]["ok"] == 0
    assert row.status == "missing_space"
    assert row.sync_state == "failed"
    assert row.last_error


async def test_bind_space_rejects_duplicate(client, monkeypatch, fake_client):
    agent_id, _ = await bind_via_api(client, monkeypatch, fake_client, "13800000609")
    async with SessionLocal() as db:
        with pytest.raises(ValueError):
            await bind_space(
                db,
                space_id="space-1",
                name="重复绑定",
                knowledge_base_id=None,
                created_by_agent_id=agent_id,
            )
