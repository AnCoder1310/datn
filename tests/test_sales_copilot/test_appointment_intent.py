from backend.app.services.appointment_intent import customer_appointment_proposal


def propose(quote, **fields):
    return customer_appointment_proposal({
        "event_type": "follow_up",
        "activity_kind": "callback",
        "actor": "customer",
        "operation": "create",
        "conditional": False,
        "starts_at": "2026-12-02T15:00:00+07:00",
        "ends_at": "2026-12-02T16:00:00+07:00",
        "location": "Showroom",
        "evidence": [{"message_id": "m", "quote": quote}],
        **fields,
    }, {"m": {"sender_role": "customer", "sent_at": "2026-12-01T08:00:00Z", "conversation_id": "c"}})


def test_callback_recommendation_carries_only_supported_time():
    result = propose("Chiều mai 3 giờ anh rảnh, bên em gọi tư vấn giúp anh nhé.")
    assert result["starts_at"] == "2026-12-02T15:00:00+07:00"
    assert result["ends_at"] is None
    assert result["location"] == ""
    assert result["customer_request"]["conversation_id"] == "c"


def test_generic_and_conditional_intents_are_not_appointments():
    assert propose("Khi nào rảnh tôi sẽ gọi lại nhé.") is None
    assert propose("Nếu sắp xếp được thì gọi giúp anh nhé.", conditional=True) is None
    assert propose("Khách hỏi số để gọi tư vấn.") is None
    assert propose("Anh muốn hủy lịch gọi tư vấn.", operation="cancel") is None
    assert propose("Mai 3 giờ gọi tư vấn giúp nhé.")["starts_at"] is None
