"""Observable anchors for the five skills used in advisor practice."""

from backend.app.models.evaluation import CriterionType

RUBRIC_CHECKS = {
    CriterionType.NEED_DISCOVERY: (
        ("discovery_opportunity", "Cơ hội tìm hiểu nhu cầu", "Có lượt để hỏi hoặc làm rõ hoàn cảnh và ưu tiên của khách."),
        ("decision_relevant_need", "Khai thác nhu cầu ảnh hưởng quyết định", "Hỏi đúng điều ảnh hưởng lựa chọn và xác nhận câu trả lời của khách."),
        ("adapted_to_priority", "Điều chỉnh theo ưu tiên", "Làm rõ ưu tiên hoặc đánh đổi, rồi dùng chi tiết đó để điều chỉnh tư vấn."),
    ),
    CriterionType.PRODUCT_KNOWLEDGE: (
        ("product_opportunity", "Cơ hội tư vấn sản phẩm", "Khách hỏi hoặc có nhu cầu phù hợp để tư vấn sản phẩm."),
        ("correct_product_answer", "Giải đáp đúng và liên quan", "Giải đáp đúng câu hỏi bằng thông tin phù hợp, có nguồn cho các thông số."),
        ("contextual_product_tradeoff", "Liên hệ lợi ích và giới hạn", "Giải thích lợi ích và giới hạn cụ thể theo cách khách sẽ sử dụng xe."),
    ),
    CriterionType.OBJECTION_HANDLING: (
        ("objection_opportunity", "Băn khoăn cần xử lý", "Khách bộc lộ do dự hoặc phản đối cụ thể và tư vấn viên có lượt phản hồi."),
        ("respond_to_concern", "Phản hồi đúng băn khoăn", "Ghi nhận và trả lời trực tiếp, không gạt đi hoặc gây áp lực."),
        ("resolve_and_check", "Xử lý nguyên nhân và kiểm tra lại", "Làm rõ nguyên nhân, giải đáp theo hoàn cảnh và kiểm tra khách còn vướng mắc hay không."),
    ),
    CriterionType.POLICY_ACCURACY: (
        ("policy_opportunity", "Cơ hội trao đổi chính sách", "Có trao đổi thực sự về giá, điều kiện hoặc chính sách áp dụng."),
        ("accurate_policy_terms", "Nêu đúng điều kiện và quyền lợi", "Khớp với nguồn đang hiệu lực, nói rõ điều chưa chắc và kiểm tra điều kiện trước khi báo ưu đãi."),
        ("proactive_eligibility", "Áp dụng đúng vào trường hợp khách", "Chủ động nêu mọi chính sách bắt buộc còn hiệu lực và áp điều kiện vào tình huống của khách."),
    ),
    CriterionType.CLOSING_NEXT_STEP: (
        ("closing_opportunity", "Thời điểm đề xuất bước tiếp", "Khách mở lời hoặc đã có cơ hội tự nhiên để đề xuất bước phù hợp."),
        ("appropriate_next_step", "Đề xuất bước tiếp phù hợp", "Đề xuất một bước có thể thực hiện, gắn với nhu cầu hoặc mức sẵn sàng của khách."),
        ("specific_customer_agreement", "Xác nhận cam kết cụ thể", "Khách xác nhận một bước cụ thể thuộc kết quả được kịch bản chấp nhận."),
    ),
}


def rubric_context():
    return {
        criterion.value: [{"check_id": key, "description": description} for key, _, description in checks]
        for criterion, checks in RUBRIC_CHECKS.items()
    }
