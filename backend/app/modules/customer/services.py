"""Customer intake use cases (public test drive, portal booking assignment)."""

from __future__ import annotations

import json
from hashlib import sha256

from fastapi import HTTPException
from sqlalchemy import select

from backend.app.integrations.sales_copilot_repository import UNASSIGNED_ADVISOR
from backend.app.models.sales_copilot import CustomerProfileSnapshot, SenderRole
from backend.app.modules.customer.schemas import PublicEnquiryRequest
from backend.app.services.customer_portal import request_cost
from backend.app.services.public_lead_routing import DEFAULT_PUBLIC_LEAD_ADVISOR_ID, LeadAssignment
from backend.app.services.sales_agenda_service import SalesAgendaService


def _record_test_drive(repo, payload: PublicEnquiryRequest, *, advisor_id: str = DEFAULT_PUBLIC_LEAD_ADVISOR_ID,
                       auth_user_id: str | None = None, routing=None, refresh_routing=None, kind="test_drive",
                       portal_selection=False, preferred_advisor_id=None, customer_is_active=None, request_id=None):
    agenda = SalesAgendaService(repo)
    is_drive = kind == "test_drive"
    prefix = "public-test-drive" if is_drive else "public-consultation"
    request_label = "lái thử" if is_drive else "tư vấn"
    with repo.engine.begin() as connection:
        repo.lock_assignments(connection)
        if auth_user_id and customer_is_active is not None and not customer_is_active(connection, auth_user_id):
            raise HTTPException(401, "Tài khoản khách hàng đã ngừng hoạt động.")
        location = payload.location or "Showroom VinFast"
        showroom_active = True
        if payload.showroom_id:
            showroom = connection.execute(select(repo.showrooms.c.name, repo.showrooms.c.status).where(
                repo.showrooms.c.id == payload.showroom_id,
            )).first()
            showroom_active = showroom is not None and showroom.status == "active"
            if showroom:
                location = showroom.name[:120]
        requested_location = payload.showroom_id or location
        identity = [auth_user_id, payload.phone, payload.model, payload.preferred_date or "", requested_location]
        if portal_selection and preferred_advisor_id:
            identity.append(preferred_advisor_id)
        signature = json.dumps(identity, ensure_ascii=False)
        dedupe_key = f"{prefix}:{sha256(signature.encode()).hexdigest()}"
        previous = repo.get_task_by_dedupe_key(dedupe_key, connection=connection)
        if previous is None and is_drive and not preferred_advisor_id:
            legacy_key = f"public-test-drive:{payload.phone}:{payload.model}:{payload.preferred_date or ''}:{location}"
            old_key = f"{legacy_key}:{payload.showroom_id}" if payload.showroom_id else legacy_key
            if auth_user_id:
                old_key = f"{auth_user_id}:{old_key}"
            old_digest = sha256(old_key.encode()).hexdigest()
            previous = repo.get_task_by_dedupe_key(f"public-test-drive:{old_digest}", connection=connection)
            if previous is None and not payload.showroom_id and len(legacy_key) <= 120:
                previous = repo.get_task_by_dedupe_key(legacy_key, connection=connection)
        if previous and previous["status"] == "cancelled" and portal_selection and request_id:
            dedupe_key = f"{prefix}:{sha256(f'{signature}:{request_id}'.encode()).hexdigest()}"
            previous = repo.get_task_by_dedupe_key(dedupe_key, connection=connection)
        if previous:
            allowed = True
            if auth_user_id:
                try:
                    repo.customer_owned_conversation(previous["conversation_id"], auth_user_id, connection=connection)
                except LookupError:
                    allowed = False
            if allowed:
                result = {
                    "success": True,
                    "customer_id": previous["customer_id"],
                    "conversation_id": previous["conversation_id"],
                    "message": f"Yêu cầu {request_label} đã được ghi nhận trước đó.",
                }
                if portal_selection:
                    queue = repo.assignment_queue.c
                    waiting = connection.scalar(select(queue.customer_id).where(queue.customer_id == previous["customer_id"],
                                                                              queue.showroom_id == payload.showroom_id))
                    if waiting or previous["owner_sales_id"] == UNASSIGNED_ADVISOR:
                        result.update(assignment_status="waiting", message="Yêu cầu đã được ghi nhận và đang chờ phân công tại showroom đã chọn.")
                    else:
                        result.update(assignment_status="assigned", advisor_id=previous["owner_sales_id"])
                return result
        if not showroom_active:
            raise HTTPException(422, "Showroom đã ngừng tiếp nhận yêu cầu. Vui lòng chọn lại.")
        customer = repo.customer_for_auth_user(auth_user_id, connection=connection, for_update=True) if auth_user_id else None
        if refresh_routing is not None:
            routing = refresh_routing(connection)
        assignment = LeadAssignment(repo)
        reason = None
        if portal_selection or (customer and routing is not None and payload.showroom_id):
            advisor_id, selected, reason = assignment.portal_request_choice(
                connection, customer, routing[1], payload.showroom_id, preferred_advisor_id, request_cost(kind),
            )
            if not customer:
                customer_id = repo.create_customer(name=payload.name, advisor_id=advisor_id, phone=payload.phone,
                    location=location, showroom_id=payload.showroom_id,
                    auth_user_id=auth_user_id, connection=connection)
                if selected:
                    assignment.record_portal_assignment(connection, customer_id, advisor_id, selected, payload.showroom_id,
                                                        user_id=auth_user_id, preferred=preferred_advisor_id)
            else:
                customer_id = customer["id"]
                if selected and customer["advisor_id"] == UNASSIGNED_ADVISOR:
                    repo.transfer_customer(customer_id, UNASSIGNED_ADVISOR, advisor_id, actor_id=auth_user_id,
                        connection=connection, showroom_id=payload.showroom_id, source="customer_portal",
                        assignment_type="manual" if preferred_advisor_id else "automatic",
                        reason="customer_selected" if preferred_advisor_id else "weighted_least_load")
                    assignment.mark_assigned(connection, advisor_id)
                elif not reason:
                    assignment.link_current_showroom(connection, customer, payload.showroom_id, auth_user_id)
        elif customer:
            customer_id, advisor_id = customer["id"], customer["advisor_id"]
            if routing is not None and advisor_id != UNASSIGNED_ADVISOR and advisor_id not in routing[0]:
                reason = "owner_unavailable"
        else:
            selected = {}
            if routing is not None:
                advisor_id, selected = assignment.choose(connection, routing[1], payload.showroom_id)
                if not advisor_id:
                    advisor_id = UNASSIGNED_ADVISOR
                    reason = "showroom_unavailable" if payload.showroom_id else "no_capacity"
            customer_id = repo.create_customer(
                name=payload.name, advisor_id=advisor_id, phone=payload.phone,
                location=location, showroom_id=payload.showroom_id,
                auth_user_id=auth_user_id, connection=connection,
            )
            if selected:
                assignment.mark_assigned(connection, advisor_id)
                repo.record_customer_event(connection, customer_id, "assignment", "system",
                    from_advisor_id=None, to_advisor_id=advisor_id, assignment_type="automatic",
                    source=prefix.replace("-", "_"), reason="weighted_least_load", showroom_id=payload.showroom_id,
                    workload=selected["workload"], capacity=selected["capacity"], load_ratio=selected["load_ratio"])
        if reason:
            assignment.enqueue(connection, customer_id, payload.showroom_id, reason, routing[2],
                               preferred_advisor_id=preferred_advisor_id, update_choice=portal_selection)
        conversation_id = repo.get_or_create_conversation(customer_id, connection=connection)
        if not customer and payload.model:
            snapshot = CustomerProfileSnapshot(interested_models=[payload.model])
            repo.save_facts_and_snapshot(customer_id, [], snapshot, connection=connection)
        vehicle = f" xe {payload.model}" if payload.model else ""
        place = f" tại {location}" if payload.showroom_id or is_drive else ""
        content = f"Xin chào VinFast, tôi là {payload.name}. Tôi muốn đăng ký {request_label}{vehicle}{place}."
        if payload.preferred_date:
            content += f" Thời gian mong muốn: {payload.preferred_date}."
        if payload.notes:
            content += f" Nhu cầu thêm: {payload.notes}"
        source = repo.add_message(conversation_id, SenderRole.CUSTOMER, content, connection=connection)
        agenda.create(advisor_id, {
            "title": (f"Tư vấn & xếp lịch lái thử {payload.model} cho {payload.name}" if is_drive
                      else f"Xếp lịch tư vấn{vehicle} cho {payload.name}"),
            "item_type": "task",
            "priority": "high",
            "source_message_ids": [source.id],
            "due_window": payload.preferred_date,
            "location": location,
            "description": f"Khách yêu cầu {request_label} trực tuyến. Liên hệ {payload.phone}.",
            "dedupe_key": dedupe_key,
        }, conversation_id=conversation_id, connection=connection)
        repo.record_customer_event(connection, customer_id, f"{kind}_requested", auth_user_id or "public",
                                   source_message_id=source.id, model=payload.model, showroom_id=payload.showroom_id,
                                   location=location, preferred_date=payload.preferred_date,
                                   preferred_advisor_id=preferred_advisor_id,
                                   assignment_status="waiting" if reason else "assigned")
        if advisor_id != UNASSIGNED_ADVISOR and not reason:
            repo.create_notification(
                advisor_id,
                prefix.replace("-", "_"),
                f"Có khách đăng ký {request_label}",
                f"{payload.name} muốn {request_label}{vehicle}{place}.",
                {"customer_id": customer_id, "conversation_id": conversation_id, "preferred_date": payload.preferred_date},
                connection=connection,
            )

    result = {
        "success": True,
        "customer_id": customer_id,
        "conversation_id": conversation_id,
        "message": f"VinFast đã nhận yêu cầu {request_label}. Tư vấn viên sẽ liên hệ để xác nhận lịch.",
    }
    if portal_selection:
        if reason:
            message = ("Đã ghi nhận yêu cầu bàn giao. Tư vấn viên hiện tại vẫn phụ trách cho đến khi quản lý xác nhận."
                       if reason == "customer_handover" else
                       "Đã ghi nhận yêu cầu. Yêu cầu đang chờ phân công tại showroom đã chọn.")
            result.update(assignment_status="waiting", message=message)
        else:
            result.update(assignment_status="assigned", advisor_id=advisor_id)
    return result


async def _portal_assignment_result(request, result):
    advisor_id = result.pop("advisor_id", None)
    auth = getattr(request.app.state, "auth_service", None)
    advisor = await auth.active_advisor(advisor_id) if auth and advisor_id else None
    return {**result, "advisor_name": advisor.display_name if advisor else None}
