"""Show dated corpus excerpts when the model provider is temporarily unavailable."""

import re
import unicodedata

from backend.app.agents.copilot.nodes.guard import resolve_date
from backend.app.agents.copilot.state import FALLBACK_ANSWERS
from backend.app.agents.copilot.tools import BM25SearchEngine, build_evidence_context, tokenize_text
from backend.app.knowledge.index_readiness import check_copilot_index
from backend.app.models.copilot import CopilotQueryResponse

_TOPICS = (
    (r"\b(?:chinh sach sac|mien phi sac|uu dai sac)\b", "chính sách sạc", "policy", "charging"),
    (r"\b(?:uu dai|khuyen mai|giam gia)\b", "ưu đãi khuyến mãi", "promotion", None),
    (r"\b(?:bao hanh)\b", "bảo hành", "policy", None),
    (r"\b(?:gia|lan banh|bao nhieu tien)\b", "giá bán lẻ đề xuất", "price_list", None),
    (r"\b(?:quang duong|tam hoat dong|di duoc bao nhieu|chay duoc bao nhieu|km)\b", "quãng đường di chuyển km", "product_specs", None),
    (r"\b(?:thong so|kich thuoc|cong suat|dung luong|dong co|tinh nang|sac nhanh)\b", "thông số kỹ thuật", "product_specs", None),
    (r"\bchinh sach\b", "chính sách", "policy", None),
)

_BATTERY_WARRANTY = re.compile(r"\b(?:bao hanh (?:cua )?pin|pin cao ap.{0,30}bao hanh|tuoi tho pin|khi nao.{0,22}thay pin)\b")
_BATTERY_COST = re.compile(r"\b(?:chi phi|gia|bao gia).{0,18}thay pin\b")
_ROUTE_CHARGING = re.compile(
    r"\b(?:viec sac|sac.{0,28}(?:tren duong|doc duong|bat tien)"
    r"|(?:tim|tra cuu|ban do|vi tri|lo trinh).{0,30}(?:tram|diem) sac"
    r"|(?:tram|diem) sac.{0,30}(?:o dau|nao|tren tuyen|doc duong))\b"
)
_OWNERSHIP_COST = re.compile(r"\b(?:tong chi phi|tco|chi phi so huu|chi phi su dung)\b")


def _fold(text):
    decomposed = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(character for character in decomposed if not unicodedata.combining(character))


def lookup_source_excerpts(request, request_id, *, snapshot=None, readiness_loader=None):
    target_date, conflict = resolve_date(request.query, request.target_date)
    if conflict:
        question = "Bạn muốn tra cứu theo ngày nào để thống nhất giữa câu hỏi và ngày đã chọn?"
        return CopilotQueryResponse(status="needs_clarification", answer=question,
                                    clarification_question=question, request_id=request_id)

    snapshot = snapshot or (readiness_loader or check_copilot_index)()
    tokens = set(tokenize_text(request.query))
    models = [model for model in snapshot.catalog()["product_model"]
              if model != "ALL" and tokenize_text(model)[0] in tokens]
    folded = _fold(request.query)
    topic = next(((label, kind, policy) for pattern, label, kind, policy in _TOPICS
                  if re.search(pattern, folded)), None)
    label, document_type, policy_type = topic or ("", None, None)
    if request.domain != "all":
        document_type = "product_specs" if request.domain == "specs" else "policy"
        policy_type = "charging" if request.domain == "charging" else None
    battery_warranty = bool(_BATTERY_WARRANTY.search(folded)) and request.domain in {"all", "policy"}
    route_charging = bool(_ROUTE_CHARGING.search(folded)) and request.domain in {"all", "charging"}
    battery_cost = bool(_BATTERY_COST.search(folded))
    gaps = ["Dịch vụ AI đang gián đoạn, nên chưa tổng hợp câu trả lời hoặc xác minh điều kiện áp dụng riêng."]
    if battery_cost:
        gaps.append("Chưa xác minh được báo giá sửa hoặc thay pin ngoài bảo hành cho xe cụ thể.")
    if _OWNERSHIP_COST.search(folded):
        gaps.append("Chưa đủ dữ liệu để kết luận xe nào có tổng chi phí sử dụng thấp hơn.")
    if route_charging:
        gaps.append("Chưa xác minh được trạm, công suất hay tình trạng sạc trên tuyến cụ thể.")
    if request.domain == "competitor" or (not models and not (topic or route_charging) and request.domain == "all"):
        return _unavailable(request_id, missing=gaps[1:])

    searches = []
    if battery_warranty:
        searches.append(("bảo hành pin cao áp tuổi thọ sửa chữa thay thế", "policy", "battery", ("bao hanh", "pin cao ap")))
    if route_charging:
        searches.append(("V-Green bản đồ ứng dụng VinFast tìm vị trí trạm sạc", "policy", "charging", ("ban do", "tram sac")))
    if not searches and not battery_cost:
        searches.append((f"{request.query} {label}", document_type, policy_type, ()))
    engine = snapshot.sparse_search or BM25SearchEngine(snapshot=snapshot)
    excerpts = []
    covered = set()
    for query, kind, policy, anchors in searches:
        for model in (models or [None])[:3]:
            hits = engine.search(query, product_model=model, document_type=kind, policy_type=policy,
                                 target_date=target_date, top_k=12)
            for hit in hits:
                content = hit["content"].strip()
                if hit.get("requires_context") or hit["chunk_id"] in covered or not content:
                    continue
                if anchors and not all(anchor in _fold(content) for anchor in anchors):
                    continue
                if not model and policy == "battery" and hit["product_model"] != "ALL":
                    continue
                if model and hit["product_model"] == "ALL" and (kind == "price_list" or policy == "battery"):
                    if tokenize_text(model)[0] not in tokenize_text(content):
                        continue
                covered.add(hit["chunk_id"])
                excerpts.append(hit)
                break

    if not excerpts:
        return _unavailable(request_id, missing=gaps[1:])
    _, citations = build_evidence_context(excerpts)
    quotes = [f"[{citation.citation_id}]\n> " + hit["content"].strip().replace("\n", "\n> ")
              for hit, citation in zip(excerpts, citations, strict=True)]
    return CopilotQueryResponse(
        status="partial", reason_code="retrieval_degraded", request_id=request_id, citations=citations,
        answer="Dưới đây là nội dung liên quan trong kho tri thức để bạn đối chiếu.\n\n" + "\n\n".join(quotes),
        missing_information=gaps,
    )


def _unavailable(request_id, *, missing=None):
    return CopilotQueryResponse(status="abstained", reason_code="retrieval_degraded",
                                answer=FALLBACK_ANSWERS["retrieval_degraded"], request_id=request_id,
                                missing_information=missing or [])
