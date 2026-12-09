"""Same-origin WebSocket plus authenticated REST recovery and chat."""
import asyncio
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import delete, func, insert, select, update
from starlette.concurrency import run_in_threadpool

from backend.app.realtime.chat import presence
from backend.app.services.advisor_qualification import QUALIFICATION_REQUIRED

router = APIRouter(prefix="/live", tags=["live"])


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["ping", "typing", "presence"]
    conversation_id: str | None = Field(default=None, max_length=120)
    active: bool | None = None
    activity: Literal["available", "busy", "roleplay", "conversation"] | None = None


class Receipt(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seq: int = Field(ge=1, le=2147483647)
    read: bool = False


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=4000, pattern=r"\S")
    request_id: UUID


def origin_allowed(socket, allowed):
    origin = socket.headers.get("origin")
    if not origin:
        return False
    if origin in allowed:
        return True
    try:
        parsed = urlsplit(origin)
        return parsed.scheme in {"http", "https"} and parsed.netloc == socket.headers.get("host")
    except ValueError:
        return False


async def get_user(request):
    return await request.app.state.current_user.authenticate(request)


async def authorized_chat(application, user, conversation_id):
    if user.role == "advisor":
        checker = getattr(application.state, "advisor_qualification_checker", None)
        if checker is not None and not await checker(user.user_id):
            raise HTTPException(403, QUALIFICATION_REQUIRED)
    try:
        return await run_in_threadpool(application.state.live_chat.require, user, conversation_id)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None


async def can_deliver(app, user, event):
    if event.entity_type == "conversation":
        try:
            await authorized_chat(app, user, event.entity_id)
        except HTTPException:
            return False
    return True


def store_presence(hub, peer, *, remove=False):
    now = datetime.now(UTC)
    with hub.store.engine.begin() as conn:
        if remove:
            conn.execute(delete(presence).where(presence.c.id == peer.presence_id))
            return
        values = {"activity": peer.activity, "expires": now + timedelta(seconds=55)}
        updated = conn.execute(update(presence).where(presence.c.id == peer.presence_id).values(**values))
        if not updated.rowcount:
            conn.execute(insert(presence).values(id=peer.presence_id, advisor_id=peer.user.user_id, **values))


@router.get("/presence")
async def advisor_presence(request: Request):
    user = await get_user(request)
    if user.role != "manager":
        raise HTTPException(403, "Chỉ quản lý mới có quyền này.")
    def snapshot():
        rank = {"available": 1, "conversation": 2, "roleplay": 3, "busy": 4}
        active = {}
        with request.app.state.live_hub.store.engine.connect() as conn:
            for row in conn.execute(select(presence.c.advisor_id, presence.c.activity)
                                    .where(presence.c.expires > datetime.now(UTC))):
                if rank[row.activity] > rank.get(active.get(row.advisor_id), 0):
                    active[row.advisor_id] = row.activity
        return active
    return await run_in_threadpool(snapshot)


@router.get("/manager-summary")
async def manager_summary(request: Request):
    user = await get_user(request)
    if user.role != "manager":
        raise HTTPException(403, "Chỉ quản lý mới có quyền này.")
    repo = request.app.state.sales_copilot_repository
    def counts():
        with repo.engine.connect() as conn:
            return {
                "leads": conn.scalar(select(func.count()).select_from(repo.customers)),
                "appointments": conn.scalar(select(func.count()).select_from(repo.tasks).where(
                    repo.tasks.c.item_type == "appointment", repo.tasks.c.status.in_(("pending", "in_progress"))
                )),
            }
    return await run_in_threadpool(counts)


class Announcement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    advisor_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=160, pattern=r"\S")
    body: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    request_id: UUID


@router.post("/announce", status_code=201)
async def announce(body: Announcement, request: Request):
    from uuid import NAMESPACE_URL, uuid5

    user = await get_user(request)
    if user.role != "manager":
        raise HTTPException(403, "Chỉ quản lý mới có quyền này.")
    if not await request.app.state.auth_service.active_advisor(body.advisor_id):
        raise HTTPException(404, "Không tìm thấy tư vấn viên.")
    repo = request.app.state.sales_copilot_repository
    key = uuid5(NAMESPACE_URL, f"ai-sale/announcement/{user.user_id}/{body.request_id}").hex
    try:
        return await run_in_threadpool(repo.announce, body.advisor_id, body.title.strip(), body.body.strip(), key)
    except ValueError:
        raise HTTPException(409, "Mã yêu cầu đã dùng cho một thông báo khác.") from None


@router.get("/events")
async def recover(request: Request, after: int = Query(ge=0, le=9007199254740991), limit: int = Query(200, ge=1, le=200)):
    user = await get_user(request)
    store = request.app.state.live_hub.store
    if await run_in_threadpool(store.pruned, after):
        return {"reset": True, "cursor": await run_in_threadpool(store.head), "events": [], "more": False,
                "recipient": user.user_id}
    # The high-water mark is taken before the read so commits between queries cannot be skipped.
    head = await run_in_threadpool(store.head)
    rows = await run_in_threadpool(store.read, after, user=user, limit=limit)
    visible = [event.model_copy(update={"recipient": user.user_id})
               for event, *_ in rows if await can_deliver(request.app, user, event)]
    more = len(rows) == limit
    cursor = rows[-1][0].cursor if more else max(head, rows[-1][0].cursor if rows else after)
    return {"reset": False, "cursor": cursor, "events": visible, "more": more, "recipient": user.user_id}


@router.get("/chat")
async def customer_chat_home(request: Request):
    user = await get_user(request)
    if user.role != "customer":
        raise HTTPException(403, "Chức năng này chỉ dành cho tài khoản khách hàng.")
    repo = request.app.state.sales_copilot_repository
    def find():
        with repo.engine.connect() as conn:
            return list(conn.execute(select(repo.conversations.c.id)
                .join(repo.customers, repo.customers.c.id == repo.conversations.c.customer_id)
                .where(repo.customers.c.auth_user_id == user.user_id)
                .order_by(repo.conversations.c.updated_at.desc()).limit(100)).scalars())
    ids = await run_in_threadpool(find)
    return {"conversation_ids": ids, "unread": await run_in_threadpool(request.app.state.live_chat.unread_counts, user, ids)}


@router.get("/chat/{conversation_id}")
async def chat_page(conversation_id: str, request: Request, before_seq: int | None = Query(None, ge=1)):
    user = await get_user(request)
    await authorized_chat(request.app, user, conversation_id)
    try:
        messages = await run_in_threadpool(request.app.state.live_chat.page, user, conversation_id, before_seq)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None
    return {"messages": messages, "next_before_seq": messages[0].seq if messages and messages[0].seq > 1 else None}


@router.post("/chat/{conversation_id}", status_code=201)
async def chat_send(conversation_id: str, body: Message, request: Request):
    user = await get_user(request)
    await authorized_chat(request.app, user, conversation_id)
    repo = request.app.state.sales_copilot_repository
    try:
        return await run_in_threadpool(repo.send_chat, conversation_id, user, body.content.strip(), body.request_id)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None
    except ValueError:
        raise HTTPException(409, "Mã yêu cầu đã dùng cho nội dung khác.") from None
    except OverflowError:
        raise HTTPException(429, "Bạn đang gửi tin quá nhanh.") from None


@router.get("/chat/{conversation_id}/receipt")
async def chat_state(conversation_id: str, request: Request):
    user = await get_user(request)
    await authorized_chat(request.app, user, conversation_id)
    try:
        return await run_in_threadpool(request.app.state.live_chat.receipt_state, user, conversation_id)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None


@router.post("/chat/{conversation_id}/receipt", status_code=204)
async def update_receipt(conversation_id: str, body: Receipt, request: Request):
    user = await get_user(request)
    await authorized_chat(request.app, user, conversation_id)
    try:
        await run_in_threadpool(request.app.state.live_chat.receive, user, conversation_id, body.seq, body.read)
    except LookupError:
        raise HTTPException(404, "Không tìm thấy cuộc hội thoại.") from None
    except ValueError:
        raise HTTPException(422, "Mốc tin nhắn chưa tồn tại.") from None


@router.get("/health")
async def live_health(request: Request):
    hub = request.app.state.live_hub
    if not hub.relay_healthy:
        raise HTTPException(503, "Kênh cập nhật trực tiếp tạm thời không khả dụng.")
    return {"status": "ok", "redis": "connected" if hub.broker_healthy else
            "degraded" if hub.redis_url else "disabled"}


@router.websocket("/ws")
async def connect(socket: WebSocket):
    state = socket.app.state
    if not origin_allowed(socket, state.live_origins):
        await socket.close(1008)
        return
    try:
        user = await get_user(socket)
    except HTTPException:
        await socket.close(1008)
        return
    hub = state.live_hub
    peer = hub.register(user)
    if peer is None:
        await socket.close(1013)
        return
    tasks = []
    try:
        await socket.accept()
        await socket.send_json({"type": "ready", "cursor": await run_in_threadpool(hub.store.head),
                                "recipient": user.user_id})
        tasks = [asyncio.create_task(coro) for coro in (
            receive_commands(socket, hub, peer), send_events(socket, peer), peer.overflow.wait()
        )]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
        await socket.close(1013)
    except (WebSocketDisconnect, HTTPException, TimeoutError, ValidationError, ValueError, RuntimeError, OSError):
        with suppress(RuntimeError, WebSocketDisconnect, OSError):
            await socket.close(1008)
    finally:
        for task in tasks:
            task.cancel()
        hub.remove(peer)
        with CancelScope(shield=True):
            await asyncio.gather(*tasks, return_exceptions=True)
            if peer.activity:
                await run_in_threadpool(store_presence, hub, peer, remove=True)
                await run_in_threadpool(hub.store.record, "presence.changed", "advisor", user.user_id, role="manager")


async def receive_commands(socket, hub, peer):
    last = monotonic()
    count = 0
    while True:
        raw = await asyncio.wait_for(socket.receive_text(), timeout=50)
        if len(raw) > 2048:
            raise ValueError("Live command too large")
        command = Command.model_validate_json(raw)
        now = monotonic()
        if now - last >= 10:
            last, count = now, 0
        count += 1
        if count > 30:
            raise ValueError("rate limit")
        user = await get_user(socket)
        if user.user_id != peer.user.user_id or user.role != peer.user.role:
            raise ValueError("identity changed")
        if command.type == "ping":
            if peer.activity:
                await run_in_threadpool(store_presence, hub, peer)
            # A single writer emits all frames.
            try:
                peer.queue.put_nowait(None)
            except asyncio.QueueFull:
                peer.overflow.set()
        elif command.type == "presence" and command.activity and user.role == "advisor":
            if command.activity != peer.activity:
                peer.activity = command.activity
                await run_in_threadpool(store_presence, hub, peer)
                await run_in_threadpool(hub.store.record, "presence.changed", "advisor", user.user_id, role="manager")
        elif command.type == "typing" and command.conversation_id and command.active is not None:
            try:
                advisor, customer, _ = await authorized_chat(socket.app, user, command.conversation_id)
            except HTTPException:
                continue
            recipient = advisor if user.role == "customer" else customer
            if recipient:
                await hub.transient("chat.typing", "conversation", command.conversation_id, recipient,
                                    "typing" if command.active else "idle")


async def send_events(socket, peer):
    last_auth = monotonic()
    while True:
        event = await peer.queue.get()
        if monotonic() - last_auth > 5:
            user = await get_user(socket)
            if user.user_id != peer.user.user_id or user.role != peer.user.role:
                raise ValueError("identity changed")
            last_auth = monotonic()
        if event is None:
            await asyncio.wait_for(socket.send_json({"type": "pong"}), timeout=5)
        elif await can_deliver(socket.app, peer.user, event):
            data = event.model_dump(mode="json")
            data["recipient"] = peer.user.user_id
            await asyncio.wait_for(socket.send_json({"type": "event", "event": data}), timeout=5)
