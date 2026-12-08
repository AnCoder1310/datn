"""Ground appointment recommendations in explicit customer wording."""
import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Ho_Chi_Minh")
OPERATION_WORDS = {
    "update": r"đổi|dời|chuyển|lùi",
    "cancel": r"hủy|huỷ|không đến được|không qua được",
    "create": r"muốn|đặt|hẹn|nhờ|giúp|cho (?:anh|chị|tôi|mình|em)|nhé|được không|sẽ qua|qua lúc",
}
KINDS = {
    "callback": r"gọi(?:\s+lại|\s+tư vấn)?|liên hệ",
    "test_drive": r"lái thử|chạy thử",
    "meeting": r"gặp|tư vấn|showroom|xem xe",
}


def _explicit_time(value, quote, sent_at):
    if not value or not sent_at:
        return None
    try:
        proposed, sent = datetime.fromisoformat(value), datetime.fromisoformat(sent_at)
        if proposed.tzinfo is None:
            return None
        if sent.tzinfo is None:
            sent = sent.replace(tzinfo=UTC)  # Legacy SQLite timestamps store UTC.
        proposed, sent = proposed.astimezone(TZ), sent.astimezone(TZ)
    except (TypeError, ValueError):
        return None

    day = proposed.date()
    dated = any(
        int(d) == day.day and int(m) == day.month and (int(y) if y else sent.year) == day.year
        for d, m, y in re.findall(r"(?<!\d)(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?(?!\d)", quote)
    )
    dated = dated or ("ngày kia" in quote and day == sent.date() + timedelta(days=2))
    dated = dated or (bool(re.search(r"\bmai\b", quote)) and day == sent.date() + timedelta(days=1))
    dated = dated or ("hôm nay" in quote and day == sent.date())
    if not dated:
        return None

    for hour, minute, period in re.findall(r"(?<!\d)(\d{1,2})\s*(?:h|giờ|:)\s*(\d{2})?\s*(sáng|trưa|chiều|tối)?", quote):
        numeric_hour = int(hour)
        period = period or next(iter(re.findall(r"\b(sáng|trưa|chiều|tối)\b", quote)), "")
        if 1 <= numeric_hour <= 6 and not period and len(hour) == 1:
            continue
        hour = numeric_hour + 12 if numeric_hour < 12 and period in {"chiều", "tối"} else numeric_hour
        if hour == proposed.hour and int(minute or 0) == proposed.minute and proposed.second == 0:
            return proposed.isoformat()
    return None


def customer_appointment_proposal(event: dict, messages: dict) -> dict | None:
    kind, op = event["activity_kind"], event["operation"]
    if (event["conditional"] or kind not in KINDS or op not in OPERATION_WORDS
            or event["actor"] not in ("customer", "both")
            or event["event_type"] not in ("follow_up", "appointment")
            or (op != "create" and not event.get("target_task_id"))):
        return None
    for evidence in event["evidence"]:
        message = messages[evidence["message_id"]]
        if message["sender_role"] != "customer":
            continue
        quote = evidence["quote"].casefold()
        if (not re.search(KINDS[kind], quote) or not re.search(OPERATION_WORDS[op], quote)
                or re.search(r"khi nào rảnh|nếu |chưa muốn|chưa đặt|để (?:anh|chị|tôi|mình) xem|muốn biết|muốn hỏi", quote)
                or (op == "create" and re.search(r"không muốn|không đặt|không cần|hủy|huỷ|đổi lịch|dời lịch", quote))):
            continue
        start = _explicit_time(event["starts_at"], quote, message["sent_at"])
        end = _explicit_time(event["ends_at"], quote, message["sent_at"])
        if not start or not end or datetime.fromisoformat(end) <= datetime.fromisoformat(start):
            end = None
        location = event["location"].strip()
        vehicle = re.search(r"\b(?:VF\s*(?:3|5|6|7|8|9)|VF\s+Wild)\b", evidence["quote"], re.I)
        return {
            **event,
            "starts_at": start,
            "ends_at": end,
            "location": location if location.casefold() in quote else "",
            "vehicle": vehicle.group(0).upper() if vehicle else "",
            "customer_request": {**evidence, "conversation_id": message["conversation_id"]},
            "evidence": [evidence, *(item for item in event["evidence"] if item != evidence)],
        }
    return None
