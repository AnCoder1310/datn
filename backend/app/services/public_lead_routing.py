"""Workload-based intake for public test drive requests."""

from __future__ import annotations

from collections import defaultdict
from contextlib import nullcontext
from datetime import UTC, datetime
from fractions import Fraction
from unicodedata import combining, normalize
from uuid import uuid4

from sqlalchemy import and_, case, func, or_, select

from backend.app.integrations.appointment_guards import ACTIVE_APPOINTMENTS
from backend.app.integrations.sales_copilot_repository import UNASSIGNED_ADVISOR, AssignmentQueueConflict
from backend.app.models.sales_copilot import DASHBOARD_DEMO_PREFIX
from backend.app.services.sales_agenda_service import ACTIVE, TZ, aware, decoded

DEFAULT_PUBLIC_LEAD_ADVISOR_ID = "advisor-demo"
DEFAULT_CAPACITY = 24
WEIGHTS = {
    "new": 3, "waiting_reply": 3, "consulting": 2, "test_drive_request": 4,
    "scheduled_test_drive": 2, "negotiating": 4, "waiting_customer": 1, "closed": 0,
}


def _fold(text):
    """Case- and accent-insensitive search key ("Nguyễn" matches "nguyen")."""
    return "".join(char for char in normalize("NFD", text.casefold().replace("đ", "d")) if not combining(char))


async def intake_candidates(request):
    """Read authenticated accounts and the existing qualification gate."""
    state = request.app.state
    auth = getattr(state, "auth_service", None)
    if auth is None:
        # Standalone demo fixtures can run without an authentication service.
        return (), (), ()
    advisors = await auth.active_advisors()
    active = [advisor.user_id for advisor in advisors]
    checker = getattr(state, "advisor_qualification_checker", None)
    eligible = [advisor.user_id for advisor in advisors if not getattr(advisor, "must_change_password", False)
                and (checker is None or await checker(advisor.user_id))]
    managers = await auth.active_manager_ids() if hasattr(auth, "active_manager_ids") else ()
    return active, eligible, managers


class LeadAssignment:
    def __init__(self, repo):
        self.repo = repo
        repo.ensure_schema()

    def workloads(self, conn, advisor_ids, *, now=None):
        if not advisor_ids:
            return {}
        now = now or datetime.now(UTC)
        r = self.repo
        c, v, m, t, rec = (table.c for table in (r.customers, r.conversations, r.messages, r.tasks, r.recommendations))
        stage_override = (select(rec.payload_json).select_from(r.recommendations.join(r.conversations, v.id == rec.conversation_id))
                          .where(v.customer_id == c.id, rec.type == "lead_stage_override")
                          .order_by(rec.created_at.desc(), rec.id.desc()).limit(1).correlate(r.customers).scalar_subquery())
        last_sender = (select(m.sender_role).select_from(r.messages.join(r.conversations, v.id == m.conversation_id))
                       .where(v.customer_id == c.id, m.sender_role.in_(("customer", "sales")))
                       .order_by(m.sent_at.desc(), m.seq.desc(), m.id.desc()).limit(1).correlate(r.customers).scalar_subquery())
        needs_drive = and_(t.item_type == "task", t.dedupe_key.like("public-test-drive:%"))
        followup = (select(
            t.customer_id, t.owner_sales_id,
            func.max(case((needs_drive, 1), else_=0)).label("requested"),
            func.max(case((t.item_type == "appointment", 1), else_=0)).label("scheduled"),
            func.max(case((func.coalesce(t.ends_at, t.due_at) <= now, 1), else_=0)).label("overdue"),
        ).where(t.owner_sales_id.in_(advisor_ids), t.status.in_(ACTIVE), t.customer_id.is_not(None))
            .group_by(t.customer_id, t.owner_sales_id).subquery())
        rows = conn.execute(
            select(c.id, c.advisor_id, r.lead_scores.c.stage, stage_override.label("override"),
                   last_sender.label("last_sender"), followup.c.requested, followup.c.scheduled, followup.c.overdue)
            .select_from(r.customers.outerjoin(r.lead_scores, r.lead_scores.c.customer_id == c.id)
                         .outerjoin(followup, and_(followup.c.customer_id == c.id, followup.c.owner_sales_id == c.advisor_id)))
            .where(c.advisor_id.in_(advisor_ids), ~c.id.startswith(DASHBOARD_DEMO_PREFIX, autoescape=True))
        ).mappings()
        result = defaultdict(lambda: {"workload": 0, "active_customers": 0, "needs_attention": 0, "weights": {}})
        for row in rows:
            stage = decoded(row["override"], {}).get("stage") or row["stage"] or "new"
            if stage in ("won", "lost"):
                continue
            if row["requested"]:
                category = "test_drive_request"
            elif stage in ("negotiating", "deposit_process"):
                category = "negotiating"
            elif row["last_sender"] == "customer" or row["overdue"]:
                category = "waiting_reply"
            elif row["scheduled"]:
                category = "scheduled_test_drive"
            elif stage == "new" and not row["last_sender"]:
                category = "new"
            elif row["last_sender"] == "sales":
                category = "waiting_customer"
            else:
                category = "consulting"
            weight = WEIGHTS[category]
            stats = result[row["advisor_id"]]
            stats["workload"] += weight
            stats["active_customers"] += 1
            stats["needs_attention"] += int(bool(row["requested"] or row["overdue"] or row["last_sender"] == "customer" or category == "new"))
            stats["weights"][row["id"]] = weight
        return result

    def overview(self, conn, advisor_ids):
        if not advisor_ids:
            return {}
        c = self.repo.assignment_settings.c
        configs = {row["advisor_id"]: row for row in conn.execute(
            select(self.repo.assignment_settings).where(c.advisor_id.in_(advisor_ids)),
        ).mappings()}
        stats = self.workloads(conn, advisor_ids)
        result = {}
        for advisor_id in advisor_ids:
            config = configs.get(advisor_id, {})
            capacity = config.get("capacity") or DEFAULT_CAPACITY
            workload = stats[advisor_id]["workload"]
            result[advisor_id] = {
                **stats[advisor_id], "capacity": capacity, "accepting": config.get("accepting", True),
                "last_assigned_at": aware(config.get("last_assigned_at")),
                "load_ratio": workload / capacity,
            }
        return result

    def candidates(self, conn, eligible, showroom_id, *, now=None, cost=None, overview=None,
                   customer_id=None, scheduled=False):
        if not eligible:
            return {}
        r = self.repo
        now = now or datetime.now(UTC)
        cost = WEIGHTS["test_drive_request"] if cost is None else cost
        if showroom_id:
            member = r.advisor_showrooms.c
            eligible = list(conn.scalars(select(member.advisor_id).join(r.showrooms).where(
                member.showroom_id == showroom_id, member.active.is_(True), member.advisor_id.in_(eligible),
                r.showrooms.c.status == "active",
            )))
        shifts = defaultdict(list)
        away = set()
        if not scheduled:
            leave = r.advisor_leaves.c
            away = set(conn.scalars(select(leave.advisor_id).where(
                leave.advisor_id.in_(eligible), leave.starts_at <= now, leave.ends_at > now,
            )))
            schedule = r.advisor_schedules.c
            query = select(r.advisor_schedules).where(schedule.advisor_id.in_(eligible), schedule.active.is_(True))
            for row in conn.execute(query).mappings():
                shifts[row["advisor_id"]].append(row)
        local = now.astimezone(TZ)
        current_time = local.strftime("%H:%M")
        overview = self.overview(conn, eligible) if overview is None else overview
        return {
            advisor_id: overview[advisor_id] for advisor_id in eligible
            if (info := overview[advisor_id])["accepting"]
            and info["workload"] + max(0, cost - info["weights"].get(customer_id, 0)) <= info["capacity"]
            and advisor_id not in away
            and (not shifts[advisor_id] or any(
                shift["weekday"] == local.weekday() and (not showroom_id or shift["showroom_id"] == showroom_id)
                and shift["starts_at"] <= current_time < shift["ends_at"] for shift in shifts[advisor_id]
            ))
        }

    def choose(self, conn, eligible, showroom_id):
        return self.least_loaded(self.candidates(conn, eligible, showroom_id))

    @staticmethod
    def least_loaded(candidates):
        if not candidates:
            return None, {}
        advisor_id = min(candidates, key=lambda aid: (
            Fraction(candidates[aid]["workload"], candidates[aid]["capacity"]),
            candidates[aid]["last_assigned_at"] or datetime.min.replace(tzinfo=UTC),
            aid,
        ))
        return advisor_id, candidates[advisor_id]

    def portal_request_choice(self, conn, customer, eligible, showroom_id, preferred, cost):
        """Resolve a request without bypassing the existing handover path."""
        owner = customer and customer["advisor_id"]
        customer_id = customer and customer["id"]
        if owner == UNASSIGNED_ADVISOR:
            cost = max(cost, WEIGHTS["test_drive_request"])
        intake = self.candidates(conn, eligible, showroom_id, cost=cost, customer_id=customer_id, scheduled=True)
        if preferred and preferred not in intake:
            raise ValueError("Tư vấn viên đã chọn chưa đủ điều kiện tiếp nhận tại showroom này. Hãy chọn người khác hoặc để hệ thống đề xuất.")
        if owner and owner != UNASSIGNED_ADVISOR:
            if (preferred and preferred != owner) or (customer["showroom_id"] and customer["showroom_id"] != showroom_id):
                return owner, {}, "customer_handover"
            return owner, {}, None if owner in intake else "owner_unavailable"
        ready = self.candidates(conn, list(intake), showroom_id, cost=cost, overview=intake, customer_id=customer_id)
        advisor, selected = (preferred, ready.get(preferred, {})) if preferred else self.least_loaded(ready)
        if not selected:
            return UNASSIGNED_ADVISOR, {}, "showroom_unavailable"
        return advisor, selected, None

    def record_portal_assignment(self, conn, customer_id, advisor_id, selected, showroom_id, *, user_id, preferred):
        self.mark_assigned(conn, advisor_id)
        self.repo.record_customer_event(conn, customer_id, "assignment", user_id,
            from_advisor_id=None, to_advisor_id=advisor_id, assignment_type="manual" if preferred else "automatic",
            source="customer_portal", reason="customer_selected" if preferred else "weighted_least_load",
            showroom_id=showroom_id, workload=selected["workload"], capacity=selected["capacity"],
            load_ratio=selected["load_ratio"])

    def link_current_showroom(self, conn, customer, showroom_id, actor_id):
        if customer["showroom_id"] is not None or not showroom_id:
            return
        c = self.repo.customers
        conn.execute(c.update().where(c.c.id == customer["id"]).values(showroom_id=showroom_id))
        self.repo.record_customer_event(conn, customer["id"], "showroom_linked", actor_id, showroom_id=showroom_id)

    def mark_assigned(self, conn, advisor_id):
        table = self.repo.assignment_settings
        now = datetime.now(UTC)
        if not conn.execute(table.update().where(table.c.advisor_id == advisor_id).values(last_assigned_at=now)).rowcount:
            conn.execute(table.insert().values(advisor_id=advisor_id, last_assigned_at=now))

    def enqueue(self, conn, customer_id, showroom_id, reason, managers, *, preferred_advisor_id=None, update_choice=False):
        r = self.repo
        queue = r.assignment_queue
        match = queue.c.customer_id == customer_id
        existing = conn.execute(select(queue).where(match)).mappings().first()
        fields = {"showroom_id": showroom_id, "reason": reason, "preferred_advisor_id": preferred_advisor_id}
        if existing:
            if not update_choice or all(existing[key] == value for key, value in fields.items()):
                return False
            conn.execute(queue.update().where(match).values(**fields))
        else:
            conn.execute(queue.insert().values(customer_id=customer_id, created_at=datetime.now(UTC), **fields))
        if showroom_id:
            customers = r.customers
            conn.execute(customers.update().where(customers.c.id == customer_id,
                customers.c.advisor_id == UNASSIGNED_ADVISOR).values(showroom_id=showroom_id))
        r.record_customer_event(conn, customer_id, "assignment_queued", "system", **fields)
        for manager_id in managers:
            r.create_notification(manager_id, "lead_unassigned", "Khách hàng cần phân công",
                                  "Mở mục Showroom để xử lý hàng chờ.", {"customer_id": customer_id}, connection=conn)
        owner = conn.scalar(select(r.customers.c.auth_user_id).where(r.customers.c.id == customer_id))
        if owner:
            r.emit(conn, "crm.changed", "customer", customer_id, recipient=owner, state="assignment")
        r.emit(conn, "manager.changed", "manager", role="manager", state="lead")
        return True

    def assign_queued(self, customer_id, actor_id, eligible, advisor_id=None, *, refresh=None):
        r = self.repo
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if refresh is not None:
                eligible = refresh(conn)[1]
            queue = r.assignment_queue
            waiting = conn.execute(select(queue).where(queue.c.customer_id == customer_id)).mappings().first()
            customer = r.get_customer(customer_id, connection=conn)
            if not waiting or not customer:
                raise LookupError(customer_id)
            owner = customer["advisor_id"]
            showroom_id = waiting["showroom_id"]
            if showroom_id and conn.scalar(select(r.showrooms.c.status).where(r.showrooms.c.id == showroom_id)) != "active":
                raise ValueError("Showroom của yêu cầu đang tạm dừng tiếp nhận.")
            if owner != UNASSIGNED_ADVISOR and advisor_id is None:
                raise ValueError("Hãy chọn người nhận bàn giao cho khách đã có tư vấn viên.")
            eligible = [aid for aid in eligible if aid != owner or (showroom_id and showroom_id != customer["showroom_id"])]
            auto_retry = advisor_id is None
            if auto_retry:
                candidates = self.candidates(conn, eligible, showroom_id)
                preferred = waiting["preferred_advisor_id"]
                if preferred and preferred not in candidates:
                    raise ValueError("Tư vấn viên khách chọn chưa thể tiếp nhận. Hãy chọn người khác hoặc thử lại sau.")
                advisor_id = preferred or self.least_loaded(candidates)[0]
            elif advisor_id not in self.candidates(conn, eligible, showroom_id, customer_id=customer_id):
                raise ValueError("Tư vấn viên không đủ điều kiện hoặc đã hết tải tại showroom này.")
            if not advisor_id:
                raise ValueError("Chưa có tư vấn viên đủ điều kiện và còn tải.")
            result = r.transfer_customer(customer_id, owner, advisor_id, actor_id=actor_id, connection=conn,
                                         reason=waiting["reason"], showroom_id=showroom_id,
                                         assignment_type=("automatic" if auto_retry else "manual")
                                         if owner == UNASSIGNED_ADVISOR else "reassignment", source="assignment_queue")
            if advisor_id != owner:
                self.mark_assigned(conn, advisor_id)
            return result

    def showrooms(self):
        r = self.repo
        with r.engine.connect() as conn:
            memberships = self._memberships(conn)
            return [dict(row) | {"advisor_ids": memberships[row["id"]]} for row in conn.execute(
                select(r.showrooms).order_by(r.showrooms.c.name, r.showrooms.c.id),
            ).mappings()]

    def _active_showroom_customers(self, conn, showroom_id):
        c = self.repo.customers.c
        rows = list(conn.execute(select(c.id, c.name, c.advisor_id).where(c.showroom_id == showroom_id)
                                 .order_by(c.name, c.id)).mappings())
        owners = sorted({row["advisor_id"] for row in rows} - {UNASSIGNED_ADVISOR})
        active = self.workloads(conn, owners)
        return [dict(row) for row in rows if row["id"] in active.get(row["advisor_id"], {}).get("weights", {})]

    def _customer_directory(self, conn, names, *, page, page_size, search, showroom_id=None, advisor_id=None,
                            include_account_ids=False, demo_only=False):
        r = self.repo
        c, q, s = r.customers.c, r.assignment_queue.c, r.showrooms.c
        showroom = func.coalesce(c.showroom_id, q.showroom_id)
        demo = c.id.startswith(DASHBOARD_DEMO_PREFIX, autoescape=True)
        query = (select(c.id, c.name, c.phone, c.advisor_id, showroom.label("showroom_id"),
                        s.name.label("showroom_name"), q.customer_id.is_not(None).label("waiting"))
                 .select_from(r.customers.outerjoin(r.assignment_queue, q.customer_id == c.id)
                              .outerjoin(r.showrooms, s.id == showroom))
                 .where(demo if demo_only else ~demo))
        if include_account_ids:
            query = query.add_columns(c.auth_user_id)
        if showroom_id:
            query = query.where(showroom == showroom_id)
        if advisor_id:
            query = query.where(c.advisor_id == advisor_id)
        term = _fold(search.strip())

        def matches(row):
            return any(term in _fold(value or "") for value in
                       (row.name, row.phone, row.showroom_name, names.get(row.advisor_id)))

        query = query.order_by(c.name, c.id) if showroom_id else query.order_by(c.created_at.desc(), c.id.desc())
        if term:
            all_rows = conn.execute(query).mappings().all()
            filtered = [row for row in all_rows if matches(row)]
            total, count = len(all_rows), len(filtered)
        else:
            total = count = conn.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
        page = max(1, min(page, (count + page_size - 1) // page_size))
        offset = (page - 1) * page_size
        rows = filtered[offset:offset + page_size] if term else conn.execute(query.offset(offset).limit(page_size)).mappings()
        return {
            "items": [dict(row) | {"advisor_name": names.get(row["advisor_id"])} for row in rows],
            "total_items": count, "total_unfiltered": total, "page": page,
        }

    def manager_customers(self, advisors, **query):
        names = {advisor.user_id: advisor.display_name for advisor in advisors}
        with self.repo.engine.connect() as conn:
            return self._customer_directory(conn, names, include_account_ids=True, **query)

    def transfer_options(self, customer_id, advisors, eligible):
        r = self.repo
        with r.engine.connect() as conn:
            customer = r.get_customer(customer_id, connection=conn)
            if customer is None:
                raise LookupError(customer_id)
            owner = customer["advisor_id"]
            queue = r.assignment_queue.c
            if owner == UNASSIGNED_ADVISOR or conn.scalar(select(queue.customer_id).where(queue.customer_id == customer_id)):
                raise AssignmentQueueConflict("Hãy phân công khách đang chờ ở mục Showroom.")
            options = self.candidates(conn, [aid for aid in eligible if aid != owner], customer["showroom_id"])
            return [{"id": advisor.user_id, "name": advisor.display_name} for advisor in advisors if advisor.user_id in options]

    def create_managed_customer(self, data, actor_id, eligible, *, refresh=None, showroom_scope=None):
        r = self.repo
        advisor_id, showroom_id = data["advisor_id"], data["showroom_id"]
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if showroom_scope is not None and not showroom_scope(conn, showroom_id):
                raise LookupError(showroom_id)
            if refresh is not None:
                _, eligible, _ = refresh(conn)
            room = conn.execute(select(r.showrooms.c.name).where(
                r.showrooms.c.id == showroom_id, r.showrooms.c.status == "active",
            )).scalar_one_or_none()
            if not room:
                raise ValueError("Chọn showroom đang hoạt động.")
            candidates = self.candidates(conn, [advisor_id] if advisor_id in eligible else [], showroom_id,
                                         scheduled=True, cost=WEIGHTS["new"])
            if advisor_id not in candidates:
                raise ValueError("Tư vấn viên chưa thể tiếp nhận khách tại showroom này.")
            self._require_unique_customer_phone(conn, showroom_id, data.get("phone"))
            customer_id = r.create_customer(**data, location=room[:120], connection=conn)
            conversation_id = r.get_or_create_conversation(customer_id, connection=conn)
            self.mark_assigned(conn, advisor_id)
            r.record_customer_event(conn, customer_id, "assignment", actor_id,
                from_advisor_id=None, to_advisor_id=advisor_id, assignment_type="manual",
                source="manager", reason="manager_selected", showroom_id=showroom_id)
            return {"id": customer_id, "advisor_id": advisor_id, "showroom_id": showroom_id,
                    "conversation_id": conversation_id}

    def update_customer_contact(self, customer_id, fields, *, showroom_scope=None, record=None):
        r = self.repo
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            customer = r.get_customer(customer_id, connection=conn)
            if customer is None:
                raise LookupError(customer_id)
            queue = r.assignment_queue.c
            showroom_id = customer["showroom_id"] or conn.scalar(
                select(queue.showroom_id).where(queue.customer_id == customer_id),
            )
            if showroom_scope is not None and not showroom_scope(conn, showroom_id):
                raise LookupError(customer_id)
            if "phone" in fields:
                self._require_unique_customer_phone(conn, showroom_id, fields["phone"],
                                                    customer_id=customer_id, stored=customer["phone"])
            conn.execute(r.customers.update().where(r.customers.c.id == customer_id)
                         .values(**fields, updated_at=datetime.now(UTC)))
            if user_id := customer["auth_user_id"]:
                if "phone" in fields:
                    prefs = r.portal_preferences
                    conn.execute(prefs.update().where(prefs.c.auth_user_id == user_id).values(phone=fields["phone"]))
                r.emit(conn, "crm.changed", "customer", customer_id, recipient=user_id, state="contact")
            r.emit(conn, "crm.changed", "customer", customer_id, recipient=customer["advisor_id"], state="contact")
            r.emit(conn, "manager.changed", "manager", role="manager", state="lead")
            if record is not None:
                record(conn)

    def _require_unique_customer_phone(self, conn, showroom_id, phone, *, customer_id=None, stored=None):
        def normalized(value):
            digits = "".join(character for character in (value or "") if character in "0123456789")
            return "0" + digits[2:] if digits.startswith("84") else digits

        key = normalized(phone)
        if not showroom_id or not key or key == normalized(stored):
            return
        repo = self.repo
        customers, queue = repo.customers.c, repo.assignment_queue.c
        query = select(customers.phone).select_from(repo.customers.outerjoin(
            repo.assignment_queue, queue.customer_id == customers.id,
        )).where(func.coalesce(customers.showroom_id, queue.showroom_id) == showroom_id, customers.phone.is_not(None))
        if customer_id is not None:
            query = query.where(customers.id != customer_id)
        if any(normalized(value) == key for value in conn.scalars(query)):
            raise AssignmentQueueConflict("Số điện thoại đã có trong danh sách khách hàng của showroom.")

    def require_advisor_handover(self, conn, advisor_id):
        repo = self.repo
        if conn.dialect.name == "postgresql":
            repo.lock_schedule(conn, advisor_id)
        tasks = repo.tasks.c
        holds = repo.appointment_holds.c
        now = datetime.now(UTC)
        future = select(tasks.id).where(
            tasks.owner_sales_id == advisor_id, tasks.item_type == "appointment",
            tasks.status.in_(ACTIVE_APPOINTMENTS), tasks.ends_at > now,
            ~tasks.id.startswith(DASHBOARD_DEMO_PREFIX, autoescape=True),
        )
        reserved = select(holds.id).where(holds.advisor_id == advisor_id, holds.expires_at > now)
        if conn.scalar(future.limit(1)) or conn.scalar(reserved.limit(1)):
            raise AssignmentQueueConflict("Hãy xử lý lịch hẹn và giữ chỗ còn hiệu lực trước khi vô hiệu hóa.")
        if self.workloads(conn, [advisor_id]).get(advisor_id, {}).get("weights"):
            raise AssignmentQueueConflict("Hãy bàn giao khách hàng đang phục vụ trước khi vô hiệu hóa.")

    def advisor_showrooms(self, advisor_id):
        r = self.repo
        s, member = r.showrooms.c, r.advisor_showrooms.c
        with r.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(s.id, s.name, s.status).join(r.advisor_showrooms)
                .where(member.advisor_id == advisor_id, member.active.is_(True))
                .order_by(member.is_primary.desc(), s.name, s.id)).mappings()]

    def showroom_detail(self, showroom_id, advisors, eligible, *, page=1, page_size=25, search=""):
        r = self.repo
        names = {advisor.user_id: advisor.display_name for advisor in advisors}
        with r.engine.connect() as conn:
            room = conn.execute(select(r.showrooms).where(r.showrooms.c.id == showroom_id)).mappings().first()
            if not room:
                raise LookupError(showroom_id)
            members = self._memberships(conn)[showroom_id]
            customers = self._active_showroom_customers(conn, showroom_id)
            counts = defaultdict(int)
            for customer in customers:
                counts[customer["advisor_id"]] += 1
            weights = self.overview(conn, members)
            qualified_members = [aid for aid in eligible if aid in members] if room["status"] == "active" else []
            coverage = self.candidates(conn, qualified_members, showroom_id, overview=weights)
            assignable = self.candidates(conn, qualified_members, showroom_id, overview=weights,
                                         scheduled=True, cost=WEIGHTS["new"])
            staff = [{"id": aid, "name": names.get(aid), "active": aid in names, "qualified": aid in eligible,
                      "available": aid in coverage, "can_assign": aid in assignable, "showroom_customers": counts[aid],
                      "active_customers": weights[aid]["active_customers"],
                      "workload": weights[aid]["workload"], "capacity": weights[aid]["capacity"]} for aid in members]
            directory = self._customer_directory(conn, names, page=page, page_size=page_size,
                                                 search=search, showroom_id=showroom_id)
            return {"showroom": dict(room) | {"advisor_ids": members}, "staff": staff,
                    "customer_total": directory["total_unfiltered"],
                    "customer_filtered_total": directory["total_items"], "customer_page": directory["page"],
                    "customers": directory["items"]}

    def delete_showroom(self, showroom_id, *, record=None):
        r = self.repo
        room, member, schedule, queue, customer, event = (
            table.c for table in (r.showrooms, r.advisor_showrooms, r.advisor_schedules, r.assignment_queue,
                                  r.customers, r.customer_events))
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            saved = conn.execute(select(r.showrooms).where(room.id == showroom_id)).mappings().first()
            if not saved:
                raise LookupError(showroom_id)
            if saved.status != "inactive":
                raise AssignmentQueueConflict("Hãy tạm dừng showroom trước khi xóa.")
            if conn.scalar(select(member.advisor_id).where(member.showroom_id == showroom_id, member.active.is_(True)).limit(1)):
                raise AssignmentQueueConflict("Hãy gỡ tư vấn viên khỏi showroom trước khi xóa.")
            holds = r.appointment_holds
            conn.execute(holds.delete().where(holds.c.showroom_id == showroom_id, holds.c.expires_at <= datetime.now(UTC)))
            manager_scope = r.manager_showrooms.c
            refs = (select(schedule.id).where(schedule.showroom_id == showroom_id),
                    select(manager_scope.manager_id).where(manager_scope.showroom_id == showroom_id),
                    select(queue.customer_id).where(queue.showroom_id == showroom_id),
                    select(customer.id).where(customer.showroom_id == showroom_id),
                    select(holds.c.id).where(holds.c.showroom_id == showroom_id))
            if any(conn.scalar(query.limit(1)) for query in refs):
                raise AssignmentQueueConflict("Showroom còn lịch làm việc hoặc hồ sơ liên quan. Hãy giữ showroom ở trạng thái tạm dừng.")
            records = conn.scalars(select(event.payload_json).where(event.payload_json.contains(showroom_id, autoescape=True))).all()
            history = (decoded(record, {}) for record in records)
            if any(showroom_id in (record.get("showroom_id"), record.get("from_showroom_id")) for record in history):
                raise AssignmentQueueConflict("Showroom đã có lịch sử tư vấn hoặc phân công. Hãy giữ ở trạng thái tạm dừng.")
            activity = r.intelligence_tables["activity_details"].c
            if conn.scalar(select(activity.task_id).where(activity.location == saved.name).limit(1)):
                raise AssignmentQueueConflict("Showroom có lịch sử công việc hoặc lịch hẹn. Hãy giữ ở trạng thái tạm dừng.")
            conn.execute(r.advisor_showrooms.delete().where(member.showroom_id == showroom_id))
            conn.execute(r.showrooms.delete().where(room.id == showroom_id))
            if record is not None:
                record(conn, showroom_id, {"name": saved.name, "status": saved.status}, None)
            r.emit(conn, "manager.changed", "manager", role="manager", state="lead")

    def review_showroom(self, showroom_id, eligible, managers, *, refresh=None):
        r = self.repo
        s = r.showrooms.c
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if refresh is not None:
                _, eligible, managers = refresh(conn)
            status = conn.scalar(select(s.status).where(s.id == showroom_id))
            if status is None:
                raise LookupError(showroom_id)
            valid = set(self._memberships(conn)[showroom_id]).intersection(eligible) if status == "active" else set()
            return {"queued": sum(self.enqueue(conn, row["id"], showroom_id, "owner_unavailable", managers)
                                  for row in self._active_showroom_customers(conn, showroom_id) if row["advisor_id"] not in valid)}

    def move_waiting(self, customer_id, showroom_id, managers, *, refresh=None):
        r = self.repo
        s, q = r.showrooms.c, r.assignment_queue.c
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if refresh is not None:
                managers = refresh(conn)[2]
            waiting = conn.execute(select(q.showroom_id, q.reason).where(q.customer_id == customer_id)).first()
            if waiting is None:
                raise LookupError(customer_id)
            if conn.scalar(select(s.status).where(s.id == showroom_id)) != "active":
                raise ValueError("Chọn một showroom đang hoạt động để tiếp tục phân công.")
            if waiting.showroom_id != showroom_id:
                self.enqueue(conn, customer_id, showroom_id, waiting.reason, managers, update_choice=True)

    def showrooms_active(self, showroom_ids, *, connection=None):
        s = self.repo.showrooms.c
        with nullcontext(connection) if connection is not None else self.repo.engine.connect() as conn:
            found = set(conn.scalars(select(s.id).where(s.id.in_(showroom_ids), s.status == "active")))
        return found == set(showroom_ids)

    def join_showrooms(self, advisor_id, showroom_ids, *, connection=None):
        """Add a (new) advisor to showrooms; the first listed becomes primary when none is set."""
        r = self.repo
        links = r.advisor_showrooms
        with nullcontext(connection) if connection is not None else r.engine.begin() as conn:
            r.lock_assignments(conn)
            if not self.showrooms_active(showroom_ids, connection=conn):
                raise ValueError("Chỉ gán được vào showroom đang hoạt động.")
            has_primary = conn.scalar(select(links.c.advisor_id).where(
                links.c.advisor_id == advisor_id, links.c.active.is_(True), links.c.is_primary.is_(True)).limit(1))
            for index, showroom_id in enumerate(showroom_ids):
                primary = not has_primary and index == 0
                match = (links.c.showroom_id == showroom_id) & (links.c.advisor_id == advisor_id)
                if not conn.execute(links.update().where(match).values(active=True, is_primary=primary)).rowcount:
                    conn.execute(links.insert().values(showroom_id=showroom_id, advisor_id=advisor_id, is_primary=primary))
            r._link_unroomed_customers(conn, [advisor_id])
            r.emit(conn, "crm.changed", "advisor", advisor_id, recipient=advisor_id, state="showrooms")
            r.emit(conn, "manager.changed", "manager", role="manager", state="lead")

    def _memberships(self, conn):
        member = self.repo.advisor_showrooms.c
        result = defaultdict(list)
        for showroom_id, advisor_id in conn.execute(select(member.showroom_id, member.advisor_id)
                .where(member.active.is_(True)).order_by(member.showroom_id, member.advisor_id)):
            result[showroom_id].append(advisor_id)
        return result

    def save_showroom(self, showroom_id, payload, active, *, refresh=None, managers=(), record=None):
        r = self.repo
        table = r.showrooms
        links = r.advisor_showrooms
        advisors = set(payload["advisor_ids"])
        fields = {key: value for key, value in payload.items() if key != "advisor_ids"}
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if refresh is not None:
                active, _, managers = refresh(conn)
            current = set(self._memberships(conn)[showroom_id])
            if advisors - current - set(active):
                raise ValueError("Chỉ thêm được tư vấn viên đang hoạt động.")
            old = conn.execute(select(table).where(table.c.id == showroom_id)).mappings().first() if showroom_id else None
            if showroom_id and not old:
                raise LookupError(showroom_id)
            changed_identity = not old or any(old[key].casefold() != fields[key].casefold() for key in ("name", "address"))
            if changed_identity:
                other_rooms = select(table.c.name, table.c.address)
                if showroom_id:
                    other_rooms = other_rooms.where(table.c.id != showroom_id)
                identity = (_fold(fields["name"]), _fold(fields["address"]))
                if any((_fold(name), _fold(address)) == identity for name, address in conn.execute(other_rooms)):
                    raise AssignmentQueueConflict("Đã có showroom cùng tên và địa chỉ.")
            if old and old["status"] == "active" and fields["status"] == "inactive":
                self._require_showroom_commitments_resolved(conn, showroom_id, old["name"], current)
            if showroom_id is None:
                showroom_id = uuid4().hex
                conn.execute(table.insert().values(id=showroom_id, created_at=datetime.now(UTC), **fields))
            else:
                conn.execute(table.update().where(table.c.id == showroom_id).values(**fields))
            if current - advisors:
                conn.execute(links.update().where(links.c.showroom_id == showroom_id,
                             links.c.advisor_id.in_(current - advisors)).values(active=False))
            for advisor_id in sorted(advisors - current):
                match = (links.c.showroom_id == showroom_id) & (links.c.advisor_id == advisor_id)
                has_other_room = conn.scalar(select(links.c.showroom_id).where(
                    links.c.advisor_id == advisor_id, links.c.active.is_(True),
                ).limit(1))
                primary = fields.get("status", "active") == "active" and not has_other_room
                if not conn.execute(links.update().where(match).values(active=True, is_primary=primary)).rowcount:
                    conn.execute(links.insert().values(showroom_id=showroom_id, advisor_id=advisor_id, is_primary=primary))
            r._link_unroomed_customers(conn, advisors)
            affected = current if fields.get("status") == "inactive" else current - advisors
            if affected:
                for customer in self._active_showroom_customers(conn, showroom_id):
                    if customer["advisor_id"] in affected:
                        self.enqueue(conn, customer["id"], showroom_id, "owner_unavailable", managers)
            for advisor_id in current | advisors:
                r.emit(conn, "crm.changed", "advisor", advisor_id, recipient=advisor_id, state="showrooms")
            r.emit(conn, "manager.changed", "manager", role="manager", state="lead")
            result = {"id": showroom_id, **fields, "advisor_ids": sorted(advisors)}
            before = {key: old[key] for key in fields} | {"id": showroom_id, "advisor_ids": sorted(current)} if old else None
            if record is not None and before != result:
                record(conn, showroom_id, before, result)
            return result

    def _require_showroom_commitments_resolved(self, conn, showroom_id, name, members):
        r = self.repo
        if conn.dialect.name == "postgresql" and members:
            r.lock_schedule(conn, *members)
        now = datetime.now(UTC)
        holds = r.appointment_holds.c
        tasks, customer, activity, events = (table.c for table in (
            r.tasks, r.customers, r.intelligence_tables["activity_details"], r.customer_events,
        ))
        reserved = select(holds.id).where(holds.showroom_id == showroom_id, holds.expires_at > now)
        if conn.scalar(reserved.limit(1)):
            raise AssignmentQueueConflict("Hãy xử lý giữ chỗ còn hiệu lực trước khi tạm dừng showroom.")
        future = select(tasks.id, tasks.customer_id, activity.location, customer.showroom_id).select_from(
            r.tasks.outerjoin(r.customers, tasks.customer_id == customer.id)
            .outerjoin(r.intelligence_tables["activity_details"], tasks.id == activity.task_id),
        ).where(tasks.item_type == "appointment", tasks.status.in_(ACTIVE_APPOINTMENTS), tasks.ends_at > now)
        upcoming = list(conn.execute(future))
        customer_ids = {row.customer_id for row in upcoming if row.customer_id}
        recorded_rooms = {}
        if customer_ids:
            for payload in conn.scalars(select(events.payload_json).where(
                events.customer_id.in_(customer_ids), events.kind == "appointment_showroom",
            ).order_by(events.created_at.desc(), events.id.desc())):
                record = decoded(payload, {})
                recorded_rooms.setdefault(record.get("task_id"), record.get("showroom_id"))
        for row in upcoming:
            saved_room = recorded_rooms.get(row.id)
            if saved_room == showroom_id or (saved_room is None and (row.location == name or (
                not row.location and row.showroom_id == showroom_id
            ))):
                raise AssignmentQueueConflict("Hãy xử lý lịch hẹn còn hiệu lực trước khi tạm dừng showroom.")

    def save_intake(self, advisor_id, settings, active, *, refresh=None):
        r = self.repo
        table = r.assignment_settings
        with r.engine.begin() as conn:
            r.lock_assignments(conn)
            if refresh is not None:
                active = refresh(conn)[0]
            if advisor_id not in active:
                raise LookupError(advisor_id)
            if not conn.execute(table.update().where(table.c.advisor_id == advisor_id).values(**settings)).rowcount:
                conn.execute(table.insert().values(advisor_id=advisor_id, **settings))
            r.emit(conn, "manager.changed", "manager", role="manager", state="lead")
        return settings

    def manager_overview(self, advisors, eligible, *, refresh=None, page=1, page_size=50, search="", showroom_id=None, ascending=True):
        r = self.repo
        c, q, s = r.customers.c, r.assignment_queue.c, r.showrooms.c
        with r.engine.connect() as conn:
            active_ids = [advisor.user_id for advisor in advisors]
            if refresh is not None:
                active_ids, eligible, _ = refresh(conn, lock=False)
            weights = self.overview(conn, active_ids)
            ready = self.candidates(conn, eligible, None, overview=weights)
            memberships = defaultdict(list)
            for name, advisor_id in conn.execute(select(s.name, r.advisor_showrooms.c.advisor_id)
                    .join(r.advisor_showrooms).where(r.advisor_showrooms.c.active.is_(True), s.status == "active")
                    .order_by(s.name)):
                memberships[advisor_id].append(name)
            query = select(q.customer_id, q.showroom_id, q.reason, q.created_at, q.preferred_advisor_id, c.name, c.phone,
                           c.showroom_id.label("current_showroom_id"),
                           c.advisor_id, s.name.label("showroom_name")).select_from(r.assignment_queue)
            query = query.join(r.customers, c.id == q.customer_id).outerjoin(r.showrooms, s.id == q.showroom_id)
            if showroom_id:
                query = query.where(q.showroom_id == showroom_id)
            if search.strip():
                term = search.strip()
                query = query.where(or_(c.name.icontains(term, autoescape=True), s.name.icontains(term, autoescape=True),
                                        c.phone.contains(term.replace(" ", ""), autoescape=True)))
            queue_total = conn.scalar(select(func.count()).select_from(query.subquery()))
            page = max(1, min(page, (queue_total + page_size - 1) // page_size))
            order = (q.created_at.asc(), q.customer_id.asc()) if ascending else (q.created_at.desc(), q.customer_id.desc())
            queue = list(conn.execute(query.order_by(*order).offset((page - 1) * page_size).limit(page_size)).mappings())
            queue_items = []
            by_showroom = {}
            active_showrooms = set(conn.scalars(select(s.id).where(s.status == "active")))
            for row in queue:
                showroom_id = row["showroom_id"]
                if showroom_id not in by_showroom:
                    showroom_active = not showroom_id or showroom_id in active_showrooms
                    by_showroom[showroom_id] = self.candidates(conn, eligible, showroom_id, overview=weights) if showroom_active else {}
                owner = row["advisor_id"]
                queue_items.append(dict(row) | {
                    "advisor_id": None if owner == UNASSIGNED_ADVISOR else owner,
                    "eligible_advisor_ids": sorted(set(by_showroom[showroom_id]) - {owner}) + (
                        [owner] if showroom_id in active_showrooms and showroom_id != row["current_showroom_id"] and owner in
                        self.candidates(conn, [aid for aid in eligible if aid == owner], showroom_id,
                                        overview=weights, customer_id=row["customer_id"]) else []),
                })
        return {"advisors": [
            {"id": advisor.user_id, "name": advisor.display_name, "qualified": advisor.user_id in eligible,
             "showrooms": memberships[advisor.user_id], "available": advisor.user_id in ready,
             **{key: value for key, value in weights[advisor.user_id].items() if key != "weights"}}
            for advisor in advisors if advisor.user_id in weights
        ], "queue": queue_items, "queue_total": queue_total, "queue_page": page, "default_capacity": DEFAULT_CAPACITY}

    def history(self, customer_id):
        r = self.repo
        with r.engine.connect() as conn:
            if not r.get_customer(customer_id, connection=conn):
                raise LookupError(customer_id)
            events = r.customer_events.c
            rows = conn.execute(select(r.customer_events).where(
                events.customer_id == customer_id, events.kind.in_(("assignment", "assignment_queued")),
            ).order_by(events.created_at.desc(), events.id.desc()).limit(50)).mappings()
            return [{"id": row["id"], "actor_id": row["actor_id"], "occurred_at": aware(row["created_at"]),
                     **decoded(row["payload_json"], {})} for row in rows]
