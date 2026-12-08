"""Customer-owned views and bookings backed by the shared CRM agenda."""
import json
from datetime import UTC, datetime, timedelta
from io import BytesIO
from uuid import NAMESPACE_URL, uuid4, uuid5

from PIL import Image, ImageOps
from sqlalchemy import delete, insert, inspect, select, update

from backend.app.integrations.sales_copilot_repository import UNASSIGNED_ADVISOR, AppointmentConflictError
from backend.app.models.sales_copilot import CustomerProfileSnapshot
from backend.app.realtime.chat import presence
from backend.app.services.advisor_availability import free_slots
from backend.app.services.public_lead_routing import WEIGHTS, LeadAssignment
from backend.app.services.sales_agenda_service import TZ, SalesAgendaService, aware, decoded

SLOT = timedelta(minutes=30)
HOLD_TTL = timedelta(minutes=3)
HORIZON = 30
BOOKING_TYPES = {"test_drive": "test_drive", "consultation": "customer_consultation"}
APPOINTMENT_FIELDS = ("id", "title", "starts_at", "ends_at", "location", "status")
MAX_AVATAR_BYTES = 1024 * 1024


def request_cost(kind):
    return WEIGHTS["test_drive_request" if kind == "test_drive" else "waiting_reply"]


def normalize_avatar(data):
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as original:
            if original.width * original.height > 4_000_000:
                raise ValueError("Ảnh cần có kích thước dưới 4 megapixel.")
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((256, 256))
            encoded = BytesIO()
            image.save(encoded, format="JPEG", quality=85)
            return encoded.getvalue()
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Chọn ảnh JPEG, PNG hoặc WebP hợp lệ.") from exc


def public_appointment(task, now, *, drive_sources=()):
    direct = (task.get("dedupe_key") or "").startswith("portal-booking:")
    start = task.get("starts_at")
    is_drive = task["task_type"] == "test_drive" or any(source in drive_sources for source in task["source_message_ids"])
    return {key: task.get(key) for key in APPOINTMENT_FIELDS} | {
        "kind": "test_drive" if is_drive else "consultation",
        "can_manage": bool(direct and task["status"] == "pending" and start
                           and datetime.fromisoformat(start) > now),
    }


class CustomerPortal:
    def __init__(self, repo, *, customer_is_active=None):
        self.repo = repo
        self.agenda = SalesAgendaService(repo)
        self.customer_is_active = customer_is_active

    def booking_showrooms(self, user_id, eligible, kind, *, active=None, task_id=None):
        r = self.repo
        assignment = LeadAssignment(r)
        room, member = r.showrooms.c, r.advisor_showrooms.c
        with r.engine.connect() as conn:
            customer = r.customer_for_auth_user(user_id, connection=conn)
            owner = customer and customer["advisor_id"]
            if task_id:
                self._owned_booking(conn, customer, task_id, datetime.now(UTC))
                eligible = [advisor for advisor in eligible if advisor == owner]
            members = eligible if task_id or active is None else active
            cost = WEIGHTS["test_drive_request"] if owner == UNASSIGNED_ADVISOR else request_cost(kind)
            rooms = conn.execute(select(room.id, room.name, room.address, room.city, room.phone)
                .join(r.advisor_showrooms).where(room.status == "active", member.active.is_(True),
                                                member.advisor_id.in_(members))
                .distinct().order_by(room.name, room.id)).mappings().all()
            workload = assignment.overview(conn, eligible)
            customer_id = customer and customer["id"]
            if task_id:
                return [dict(row) for row in rooms if assignment.candidates(conn, eligible, row["id"],
                    scheduled=True, cost=0, overview=workload, customer_id=customer_id)]
            # Keep full showrooms selectable so the customer can still join that showroom's waiting queue.
            return [dict(row) | {"accepting": bool(assignment.candidates(conn, eligible, row["id"], scheduled=True,
                cost=cost, overview=workload, customer_id=customer_id))} for row in rooms]

    def advisor_choices(self, user_id, showroom, advisors, eligible, kind):
        r = self.repo
        assignment = LeadAssignment(r)
        now = datetime.now(UTC)
        member = r.advisor_showrooms.c
        with r.engine.connect() as conn:
            showroom_name = self._showroom_name(conn, showroom)
            if not showroom_name:
                raise LookupError(showroom)
            customer = r.customer_for_auth_user(user_id, connection=conn)
            owner = customer and customer["advisor_id"]
            ids = set(conn.scalars(select(member.advisor_id).where(member.showroom_id == showroom, member.active.is_(True))))
            active = {advisor.user_id: advisor for advisor in advisors if advisor.user_id in ids}
            cost = WEIGHTS["test_drive_request"] if owner == UNASSIGNED_ADVISOR else request_cost(kind)
            workloads = assignment.overview(conn, list(active))
            selectable = assignment.candidates(conn, list(ids.intersection(eligible)), showroom, now=now,
                cost=cost, customer_id=customer and customer["id"], scheduled=True, overview=workloads)
            ready = assignment.candidates(conn, list(selectable), showroom, now=now, cost=cost,
                customer_id=customer and customer["id"], overview=selectable)
            online = set(conn.scalars(select(presence.c.advisor_id).where(presence.c.advisor_id.in_(active), presence.c.expires > now))) \
                if active and inspect(conn).has_table(presence.name) else set()
            return {
                "current_advisor_id": owner if owner and owner != UNASSIGNED_ADVISOR else None,
                "current_advisor_name": next((a.display_name for a in advisors if a.user_id == owner), None),
                "current_showroom_id": customer and customer["showroom_id"],
                "advisors": [{"id": advisor_id, "name": advisor.display_name, "showroom": showroom_name,
                              "active_customers": workloads[advisor_id]["active_customers"],
                              "online": advisor_id in online, "selectable": advisor_id in selectable,
                              "available_now": advisor_id in ready,
                              "reason": (("Chưa hoàn tất thiết lập tài khoản" if advisor.must_change_password
                                          else "Chưa đạt chuẩn tư vấn") if advisor_id not in eligible else
                                         "Đang ngừng nhận khách hoặc đã đủ tải" if advisor_id not in selectable else
                                         "Chưa trong ca tiếp nhận hoặc đang nghỉ" if advisor_id not in ready else None)}
                             for advisor_id, advisor in active.items()],
            }

    def _preferences(self, conn, user_id):
        table = self.repo.portal_preferences
        return conn.execute(select(table).where(table.c.auth_user_id == user_id)).mappings().first()

    def avatar(self, user_id):
        table = self.repo.portal_avatars
        with self.repo.engine.connect() as conn:
            return conn.scalar(select(table.c.image).where(table.c.auth_user_id == user_id))

    def save_avatar(self, user_id, data=None):
        image = normalize_avatar(data) if data is not None else None
        r = self.repo
        table = r.portal_avatars
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            conn.execute(delete(table).where(table.c.auth_user_id == user_id))
            if image is not None:
                conn.execute(insert(table).values(auth_user_id=user_id, image=image, updated_at=datetime.now(UTC)))

    def save_preferences(self, user_id, values=None, *, favorite=None, saved=False):
        r = self.repo
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            profile = self._preferences(conn, user_id)
            changes = dict(values or {})
            if favorite is not None:
                favorites = decoded(profile["favorites_json"] if profile else None, [])
                favorites = list(dict.fromkeys([*favorites, favorite])) if saved else [item for item in favorites if item != favorite]
                changes["favorites_json"] = json.dumps(favorites)
            table = r.portal_preferences
            if profile:
                conn.execute(update(table).where(table.c.auth_user_id == user_id).values(**changes))
            else:
                conn.execute(insert(table).values(auth_user_id=user_id, **changes))
            if values:
                c = r.customers.c
                contact = {key: values[key] for key in ("phone", "email") if key in values}
                if contact:
                    conn.execute(update(r.customers).where(c.auth_user_id == user_id).values(**contact))

    def overview(self, user_id):
        r = self.repo
        now = datetime.now(UTC)
        with r.engine.connect() as conn:
            prefs = self._preferences(conn, user_id) or {}
            customer = r.customer_for_auth_user(user_id, connection=conn) or {}
            result = {
                "profile": {key: prefs.get(key, customer.get(key)) for key in ("email", "phone", "purchase_needs", "address")},
                "favorites": decoded(prefs.get("favorites_json"), []),
                "advisor_id": None, "showroom": None, "stage": None, "assignment_pending": False,
                "interested_models": [], "conversations": [], "appointments": [], "requests": [],
            }
            avatar = conn.scalar(select(r.portal_avatars.c.updated_at).where(r.portal_avatars.c.auth_user_id == user_id))
            result["profile"]["avatar_version"] = aware(avatar).isoformat() if avatar else None
            if not customer:
                return result
            customer_id = customer["id"]
            advisor = customer["advisor_id"]
            if advisor != UNASSIGNED_ADVISOR:
                result["advisor_id"] = advisor
                member, room = r.advisor_showrooms.c, r.showrooms.c
                if customer["showroom_id"]:
                    result["showroom"] = conn.scalar(select(room.name).where(room.id == customer["showroom_id"]))
                else:
                    result["showroom"] = conn.scalar(select(room.name).join(r.advisor_showrooms)
                        .where(member.advisor_id == advisor, member.active.is_(True), room.status == "active")
                        .order_by(member.is_primary.desc(), room.name).limit(1))
            v, m = r.conversations.c, r.messages.c
            latest = select(m.id).where(m.conversation_id == v.id, m.sender_role.in_(("sales", "customer"))) \
                .order_by(m.seq.desc()).limit(1).correlate(r.conversations).scalar_subquery()
            result["conversations"] = [dict(row) for row in conn.execute(
                select(v.id, m.content.label("preview"), m.sent_at)
                .outerjoin(r.messages, m.id == latest).where(v.customer_id == customer_id)
                .order_by(m.sent_at.desc(), v.created_at.desc()).limit(50)).mappings()]
            for conversation in result["conversations"]:
                if conversation["sent_at"]:
                    conversation["sent_at"] = aware(conversation["sent_at"]).isoformat()
            snapshot = conn.scalar(select(r.snapshots.c.snapshot_json).where(r.snapshots.c.customer_id == customer_id))
            result["interested_models"] = decoded(snapshot, {}).get("interested_models", [])
            rec = r.recommendations.c
            stage = conn.scalar(select(rec.payload_json).join(r.conversations, v.id == rec.conversation_id)
                .where(v.customer_id == customer_id, rec.type == "lead_stage_override")
                .order_by(rec.created_at.desc(), rec.id.desc()).limit(1))
            result["stage"] = decoded(stage, {}).get("stage") or conn.scalar(select(r.lead_scores.c.stage).where(
                r.lead_scores.c.customer_id == customer_id)) or "new"
            tasks = r.list_tasks_for_customer(customer_id, connection=conn, include_booking_key=True)
            appointments = [t for t in tasks if t["item_type"] == "appointment" and t["status"] != "needs_review"]
            requests = r.recent_customer_events(conn, customer_id, limit=200,
                                                kinds=("test_drive_requested", "consultation_requested"))
            withdrawn = {event.get("request_id") for event in r.recent_customer_events(
                conn, customer_id, limit=200, kinds=("request_withdrawn",))}
            drive_sources = {entry.get("source_message_id") for entry in requests if entry["kind"] == "test_drive_requested"}
            result["appointments"] = [public_appointment(t, now, drive_sources=drive_sources) for t in appointments]
            followups = {source: t for t in tasks if t["item_type"] == "task"
                         for source in t["source_message_ids"]}
            by_source = {source: t for t in appointments for source in t["source_message_ids"]}
            queue = r.assignment_queue.c
            waiting = conn.execute(select(queue.showroom_id, queue.preferred_advisor_id)
                                   .where(queue.customer_id == customer_id)).first()
            result["assignment_pending"] = waiting is not None
            for entry in requests:
                source = entry.get("source_message_id")
                if source in by_source:
                    continue
                followup = followups.get(source, {})
                waiting_assignment = waiting and entry.get("assignment_status") == "waiting" and (
                    waiting.showroom_id, waiting.preferred_advisor_id
                ) == (entry.get("showroom_id"), entry.get("preferred_advisor_id"))
                result["requests"].append({
                    "id": entry["id"], "kind": "test_drive" if entry["kind"] == "test_drive_requested" else "consultation",
                    "model": entry.get("model"), "location": entry.get("location"),
                    "preferred_day": entry.get("preferred_date"),
                    "status": "withdrawn" if entry["id"] in withdrawn else {"completed": "processed", "cancelled": "cancelled"}.get(
                        followup.get("status"), "waiting_assignment" if waiting_assignment else "requested"),
                    "can_withdraw": entry["actor_id"] == user_id and followup.get("status") == "pending",
                    "created_at": aware(datetime.fromisoformat(entry["occurred_at"])).isoformat(),
                })
            return result

    def withdraw_request(self, user_id, request_id):
        r = self.repo
        with r.appointment_write(), r.engine.begin() as conn:
            r.lock_assignments(conn)
            customer = r.customer_for_auth_user(user_id, connection=conn, for_update=True)
            if not customer:
                raise LookupError(request_id)
            customer_id = customer["id"]
            requests = r.recent_customer_events(conn, customer_id, limit=200,
                                                kinds=("test_drive_requested", "consultation_requested"))
            entry = next((row for row in requests if row["id"] == request_id and row["actor_id"] == user_id), None)
            if not entry or not entry.get("source_message_id"):
                raise LookupError(request_id)
            tasks = r.list_tasks_for_customer(customer_id, connection=conn, include_booking_key=True)
            source = entry["source_message_id"]
            matches = [task for task in tasks if source in task["source_message_ids"]]
            if any(task["item_type"] == "appointment" for task in matches):
                raise ValueError("Yêu cầu đã có lịch hẹn. Hãy quản lý lịch hẹn đã xác nhận.")
            followup = next((task for task in matches if (task.get("dedupe_key") or "").startswith(
                ("public-test-drive:", "public-consultation:"))), None)
            if not followup:
                raise LookupError(request_id)
            table = r.tasks.c
            status = conn.execute(select(table.status, table.item_type).where(table.id == followup["id"])
                                  .with_for_update()).one()
            if status.item_type == "task" and status.status == "cancelled":
                return
            if status.item_type != "task" or status.status != "pending":
                raise ValueError("Yêu cầu đã được xử lý và không thể rút nữa.")
            self.agenda.edit(followup["owner_sales_id"], followup["id"], {"status": "cancelled"}, connection=conn)
            r.record_customer_event(conn, customer_id, "request_withdrawn", user_id, request_id=request_id,
                                    task_id=followup["id"])
            queue = r.assignment_queue
            preferences = (entry.get("showroom_id"), entry.get("preferred_advisor_id"))
            waiting = conn.execute(select(queue.c.showroom_id, queue.c.preferred_advisor_id)
                                   .where(queue.c.customer_id == customer_id)).first()
            if entry.get("assignment_status") == "waiting" and waiting == preferences:
                other_sources = {item.get("source_message_id") for item in requests
                                 if item["id"] != request_id and item.get("assignment_status") == "waiting"}
                still_waiting = any(task["item_type"] == "task" and task["status"] in {"pending", "in_progress"}
                                    and other_sources.intersection(task["source_message_ids"])
                                    for task in tasks if task["id"] != followup["id"])
                if not still_waiting:
                    conn.execute(delete(queue).where(queue.c.customer_id == customer_id))
                    r.emit(conn, "manager.changed", "manager", role="manager", state="assignment")
            if followup["owner_sales_id"] != UNASSIGNED_ADVISOR:
                r.create_notification(followup["owner_sales_id"], "appointment", "Khách hàng đã rút yêu cầu",
                                      followup["title"], {"conversation_id": followup["conversation_id"]}, connection=conn)
            r.emit_conversation(conn, "crm.changed", followup["conversation_id"], state="request_withdrawn")

    def _showroom_name(self, conn, showroom_id):
        room = self.repo.showrooms.c
        return conn.scalar(select(room.name).where(room.id == showroom_id, room.status == "active"))

    def _slots(self, conn, advisor, showroom, day, now, *, exclude_id=None, hold_user_id=None):
        if not 0 <= (day - now.astimezone(TZ).date()).days <= HORIZON:
            return []
        return free_slots(self.repo, conn, advisor, day, after=now, duration=SLOT, showroom_id=showroom,
                          require_shift=True, exclude_id=exclude_id, hold_user_id=hold_user_id)

    def _slot_conflict(self, conn, candidates, showroom, start, now, *, task_id=None, user_id=None, message=None):
        day = max(start, now).astimezone(TZ).date()
        alternatives = []
        for offset in range(8):
            slots = sorted({slot for advisor in candidates for slot in self._slots(
                conn, advisor, showroom, day + timedelta(days=offset), now,
                exclude_id=task_id, hold_user_id=user_id,
            )})
            alternatives.extend({"starts_at": slot.isoformat(), "ends_at": (slot + SLOT).isoformat()}
                                for slot in slots if slot != start)
            if len(alternatives) >= 3:
                break
        return AppointmentConflictError(message or "Khung giờ vừa được giữ hoặc đặt. Vui lòng chọn giờ khác.",
                                        alternatives=alternatives[:3])

    def _booking_candidates(self, conn, customer, showroom, eligible, *, preferred=None, task_id=None):
        owner = customer and customer["advisor_id"]
        if owner and owner != UNASSIGNED_ADVISOR:
            if (preferred and owner != preferred) or (not task_id and customer["showroom_id"] and customer["showroom_id"] != showroom):
                return {}
            eligible = [advisor for advisor in eligible if advisor == owner]
        elif preferred:
            eligible = [advisor for advisor in eligible if advisor == preferred]
        cost = WEIGHTS["test_drive_request"] if owner == UNASSIGNED_ADVISOR else WEIGHTS["scheduled_test_drive"]
        return LeadAssignment(self.repo).candidates(conn, eligible, showroom,
            cost=0 if task_id else cost, scheduled=True,
            customer_id=customer and customer["id"])

    def availability(self, user_id, showroom, day, eligible, *, preferred=None, task_id=None):
        r = self.repo
        now = datetime.now(UTC)
        with r.engine.connect() as conn:
            customer = r.customer_for_auth_user(user_id, connection=conn)
            if task_id:
                self._owned_booking(conn, customer, task_id, now)
            if not self._showroom_name(conn, showroom):
                return []
            candidates = self._booking_candidates(conn, customer, showroom, eligible, preferred=preferred, task_id=task_id)
            return sorted({slot for advisor in candidates
                           for slot in self._slots(conn, advisor, showroom, day, now, exclude_id=task_id, hold_user_id=user_id)})

    def reserve(self, user_id, *, eligible, refresh, start, showroom, preferred=None, task_id=None):
        r = self.repo
        holds = r.appointment_holds
        with r.appointment_write(), r.engine.begin() as conn:
            r.lock_assignments(conn)
            if self.customer_is_active is not None and not self.customer_is_active(conn, user_id):
                raise LookupError(user_id)
            now = datetime.now(UTC)
            customer = r.customer_for_auth_user(user_id, connection=conn)
            if task_id:
                self._owned_booking(conn, customer, task_id, now)
            if not self._showroom_name(conn, showroom):
                raise ValueError("Showroom đã ngừng tiếp nhận.")
            if refresh is not None:
                eligible = refresh(conn)[1]
            candidates = self._booking_candidates(conn, customer, showroom, eligible, preferred=preferred, task_id=task_id)
            if conn.dialect.name == "postgresql":
                r.lock_schedule(conn, *candidates)
            now = datetime.now(UTC)
            day = start.astimezone(TZ).date()
            available = {advisor: info for advisor, info in candidates.items() if start in self._slots(
                conn, advisor, showroom, day, now, exclude_id=task_id, hold_user_id=user_id,
            )}
            advisor, _ = LeadAssignment.least_loaded(available)
            if not advisor:
                raise self._slot_conflict(conn, candidates, showroom, start, now, task_id=task_id, user_id=user_id)
            conn.execute(delete(holds).where((holds.c.auth_user_id == user_id) | (holds.c.expires_at <= now)))
            hold_id = uuid4().hex
            expires = min(now + HOLD_TTL, start)
            conn.execute(insert(holds).values(id=hold_id, auth_user_id=user_id, advisor_id=advisor,
                showroom_id=showroom, booking_id=task_id, starts_at=start.astimezone(UTC),
                ends_at=(start + SLOT).astimezone(UTC), expires_at=expires.astimezone(UTC)))
            return {"id": hold_id, "expires_at": expires.isoformat()}

    def release_hold(self, user_id, hold_id):
        holds = self.repo.appointment_holds
        with self.repo.engine.begin() as conn:
            conn.execute(delete(holds).where(holds.c.auth_user_id == user_id, holds.c.id == hold_id))

    def _owned_booking(self, conn, customer, task_id, now, *, allow_cancelled=False):
        if not customer:
            raise LookupError(task_id)
        t = self.repo.tasks.c
        task = conn.execute(select(self.repo.tasks).where(
            t.id == task_id, t.customer_id == customer["id"], t.item_type == "appointment",
            t.dedupe_key.like("portal-booking:%"))).mappings().first()
        if not task or task["owner_sales_id"] != customer["advisor_id"]:
            raise LookupError(task_id)
        if allow_cancelled and task["status"] == "cancelled":
            return task
        if task["status"] != "pending" or not task["starts_at"] or aware(task["starts_at"]) <= now:
            raise ValueError("Chỉ có thể cập nhật lịch sắp tới đang chờ diễn ra.")
        return task

    def book(self, user_id, *, eligible, refresh, start=None, showroom=None, preferred=None,
             kind=None, model=None, request_id=None, task_id=None, hold_id=None, name=None, phone=None, notes=""):
        r = self.repo
        assignment = LeadAssignment(r)
        with r.appointment_write(), r.engine.begin() as conn:
            r.lock_assignments(conn)
            if self.customer_is_active is not None and not self.customer_is_active(conn, user_id):
                raise LookupError(user_id)
            customer = r.customer_for_auth_user(user_id, connection=conn)
            owner = customer and customer["advisor_id"]
            now = datetime.now(UTC)
            if task_id:
                if conn.dialect.name == "postgresql" and owner:
                    r.lock_schedule(conn, owner)
                    now = datetime.now(UTC)
                task = self._owned_booking(conn, customer, task_id, now, allow_cancelled=start is None)
                if start is None:
                    if task["status"] == "cancelled":
                        return self.agenda.get(owner, task_id, connection=conn)
                    result = self.agenda.edit(owner, task_id, {"status": "cancelled"}, connection=conn)
                    r.create_notification(owner, "appointment", "Khách hàng đã hủy lịch", result["title"],
                                          {"task_id": task_id, "conversation_id": result["conversation_id"]}, connection=conn)
                    return result
            else:
                dedupe_key = "portal-booking:" + uuid5(NAMESPACE_URL, f"{user_id}:{request_id}").hex
                existing = r.get_task_by_dedupe_key(dedupe_key, connection=conn)
                if existing:
                    saved = self.agenda.get(owner, existing["id"], connection=conn)
                    if saved["status"] not in ("pending", "in_progress"):
                        raise ValueError("Lịch hẹn của yêu cầu này đã kết thúc. Hãy tạo yêu cầu mới.")
                    if (datetime.fromisoformat(saved["starts_at"]) != start
                            or saved["task_type"] != BOOKING_TYPES[kind]):
                        raise ValueError("Yêu cầu đã thay đổi. Vui lòng gửi lại.")
                    return saved
            if refresh is not None:
                eligible = refresh(conn)[1]
            location = self._showroom_name(conn, showroom)
            if not location:
                raise ValueError("Showroom đã ngừng tiếp nhận. Vui lòng chọn showroom khác.")
            candidates = self._booking_candidates(conn, customer, showroom, eligible, preferred=preferred, task_id=task_id)
            if not candidates:
                raise ValueError("Chưa có tư vấn viên phù hợp tại showroom này. Hãy chọn lại hoặc gửi yêu cầu tư vấn.")
            if conn.dialect.name == "postgresql":
                r.lock_schedule(conn, *candidates)
                candidates = self._booking_candidates(conn, customer, showroom, list(candidates), preferred=preferred, task_id=task_id)
            now = datetime.now(UTC)
            day = start.astimezone(TZ).date()
            if hold_id:
                holds = r.appointment_holds
                held = conn.execute(select(holds).where(holds.c.id == hold_id, holds.c.auth_user_id == user_id,
                    holds.c.expires_at > now).with_for_update()).mappings().first()
                if (not held or held["showroom_id"] != showroom or held["booking_id"] != task_id
                        or aware(held["starts_at"]) != start or held["advisor_id"] not in candidates):
                    raise self._slot_conflict(conn, candidates, showroom, start, now, task_id=task_id, user_id=user_id,
                        message="Khung giờ giữ chỗ đã hết hạn hoặc đã thay đổi. Vui lòng chọn lại.")
                candidates = {held["advisor_id"]: candidates[held["advisor_id"]]}
            available = {advisor: info for advisor, info in candidates.items()
                         if start in self._slots(conn, advisor, showroom, day, now, exclude_id=task_id,
                                                hold_user_id=user_id if hold_id else None)}
            advisor, selected = assignment.least_loaded(available)
            if not advisor:
                raise self._slot_conflict(conn, candidates, showroom, start, now, task_id=task_id, user_id=user_id)
            if hold_id:
                consumed = conn.execute(delete(holds).where(holds.c.id == hold_id, holds.c.expires_at > datetime.now(UTC)))
                if not consumed.rowcount:
                    raise self._slot_conflict(conn, candidates, showroom, start, datetime.now(UTC), task_id=task_id,
                        user_id=user_id, message="Khung giờ giữ chỗ đã hết hạn. Vui lòng chọn lại.")
            changes = {"starts_at": start, "ends_at": start + SLOT, "location": location}
            if task_id:
                previous_location = self.agenda.get(advisor, task_id, connection=conn)["location"]
                result = self.agenda.edit(advisor, task_id, changes, connection=conn)
                if aware(task["starts_at"]) != start or previous_location != location:
                    r.record_customer_event(conn, customer["id"], "appointment_showroom", user_id, task_id=task_id, showroom_id=showroom)
                    r.create_notification(advisor, "appointment", "Khách hàng đã đổi lịch", result["title"],
                                          {"task_id": task_id, "conversation_id": result["conversation_id"]}, connection=conn)
                return result

            if not customer:
                customer_id = r.create_customer(name=name, phone=phone, advisor_id=advisor, location=location[:120],
                                                showroom_id=showroom, auth_user_id=user_id, connection=conn)
                assignment.record_portal_assignment(conn, customer_id, advisor, selected, showroom,
                                                   user_id=user_id, preferred=preferred)
                if model:
                    r.save_facts_and_snapshot(customer_id, [], CustomerProfileSnapshot(interested_models=[model]), connection=conn)
            else:
                customer_id = customer["id"]
                if owner == UNASSIGNED_ADVISOR:
                    r.transfer_customer(customer_id, owner, advisor, actor_id=user_id, connection=conn,
                                        showroom_id=showroom, source="customer_portal",
                                        assignment_type="manual" if preferred else "automatic",
                                        reason="customer_selected" if preferred else "weighted_least_load")
                    assignment.mark_assigned(conn, advisor)
                else:
                    assignment.link_current_showroom(conn, customer, showroom, user_id)
            title = ("Lái thử" if kind == "test_drive" else "Tư vấn") + (f" {model}" if model else "")
            result = self.agenda.create(advisor, changes | {
                "title": title, "item_type": "appointment", "customer_id": customer_id, "dedupe_key": dedupe_key,
                "description": f"Liên hệ: {phone}\n{notes}".strip(),
            }, connection=conn, task_type=BOOKING_TYPES[kind])
            r.record_customer_event(conn, customer_id, "appointment_showroom", user_id, task_id=result["id"], showroom_id=showroom)
            r.create_notification(advisor, "appointment", "Khách hàng đã đặt lịch",
                                  title, {"task_id": result["id"], "conversation_id": result["conversation_id"]}, connection=conn)
            return result
