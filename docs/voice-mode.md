# Gọi thoại trong Phòng luyện tập

## Gọi thoại cục bộ

Chọn **Gọi thoại**, bấm **Bắt đầu cuộc gọi** và cho phép dùng mic. Khi bạn dừng nói, Whisper chuyển giọng nói thành văn bản, Qwen chạy trong Ollama tạo lời khách bằng kịch bản hiện tại và máy chủ phát giọng tiếng Việt. Bạn có thể ngắt phát bằng nút **Ngắt lời khách** rồi nói tiếp. Chế độ cục bộ xử lý từng lượt và tạm dừng thu mic trong lúc khách trả lời.

Model wav2vec2 dự đoán giọng Bắc, Trung, Nam trên đoạn nói đủ dài. Nhãn chỉ hiện sau khi có nhiều lượt nhất quán. Phiên mới bắt đầu với nhãn chưa xác định. Phân loại giọng tách biệt với nhận dạng lời nói, không sửa nội dung bản chép.

Để cài trên một máy mới, chạy từ thư mục backend:

```sh
python -m pip install -r requirements-voice-local.txt
HF_HUB_DISABLE_IMPLICIT_TOKEN=1 python scripts/download_local_voice_models.py --tts
mkdir -p data/voice-models/ollama
OLLAMA_NO_CLOUD=1 OLLAMA_MODELS="$PWD/data/voice-models/ollama" ollama serve
```

Giữ Ollama chạy, rồi chạy `ollama pull qwen2.5:7b` trong terminal khác. Backend mặc định dùng `PRACTICE_CALL_BACKEND=local` và cần truy cập Ollama trên `127.0.0.1:11434`. Tải cache VieNeu bằng cùng tài khoản và `HF_HOME` dùng để chạy backend. Sau khi tải xong có thể chạy backend với `HF_HUB_OFFLINE=1` nếu các phần khác của môi trường cũng đã có đủ model. Trình duyệt cần AudioWorklet và HTTPS hoặc localhost. Cuộc gọi cục bộ không cần API key. Chấm điểm sau cuộc gọi tiếp tục dùng cấu hình đánh giá của ứng dụng.

Backend nạp một bản VieNeu-TTS v3 Turbo ONNX fp32 khi khởi động. `LOCAL_VOICE_TTS_THREADS` chọn số luồng CPU. Giọng nam và mặc định dùng Minh Quân, giọng nữ dùng Đoan Trang. Ưu tiên giới tính khai báo trên persona, với kịch bản cũ dùng danh xưng Việt đã có. Khi VieNeu lỗi trước khi phát, backend thử giọng hệ thống. `espeak-ng` có biến thể nam/nữ tiếng Việt. Nếu macOS chỉ có giọng Linh thì đây là giọng dự phòng chung. Nếu mọi bộ phát đều lỗi, bản chép đã lưu vẫn đọc được. Đặt `LOCAL_VOICE_TTS=system` để chủ động chỉ dùng bộ phát hệ thống.

Cảm xúc đặt theo phiên và lưu trong checkpoint. Hai lượt có căn cứ mới chuyển sang nghi ngờ, ba lượt gây áp lực mới có thể chuyển sang khó chịu. Khám phá đúng nhu cầu hoặc giải quyết phản đối giúp khách quan tâm hơn. Với câu nói về chính sách, bộ phân tích có thể đối chiếu đoạn nguồn có hiệu lực trong kho kiến thức offline. Cảm xúc chỉ điều chỉnh cách nói, còn điều kiện chốt và rubric dùng quy tắc hiện có.

VieNeu hỗ trợ tiếng cười và tiếng thở dài thử nghiệm. Chỉ đưa cue vào đầu vào TTS khi chuyển sang trạng thái phù hợp, không lưu cue trong bản chép. SDK bỏ qua tham số `style` của dòng Turbo và không có tham số cường độ cảm xúc riêng. Audio được truyền trực tiếp theo luồng MP3 đã xác thực sau khi câu trả lời được lưu. Stream âm thanh bị hủy khi người dùng ngắt phát hoặc kết thúc cuộc gọi.

Nguồn kỹ thuật [model card Apache-2.0](https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo) và [SDK VieNeu](https://docs.vieneu.io/docs/sdk/overview/).

## Chạy Voice AI cục bộ trong Docker

Overlay Voice cài runtime CPU và bật dịch vụ Ollama nội bộ. Chuẩn bị checkpoint Whisper, accent classifier, cache VieNeu và blob Ollama trên máy triển khai trước khi khởi động. Giữ model đã dùng của dự án là `qwen2.5:7b`.

```bash
HF_HOME="$PWD/data/voice-models/vieneu-cache" HF_HUB_DISABLE_IMPLICIT_TOKEN=1 \
  python scripts/download_local_voice_models.py --tts
OLLAMA_NO_CLOUD=1 OLLAMA_MODELS="$PWD/data/voice-models/ollama" ollama serve
# Ở terminal khác với Ollama đang phục vụ cache trên máy:
ollama pull qwen2.5:7b
docker compose -f docker-compose.yml -f docker-compose.voice.yml up --build
```

Dừng Ollama host sau khi tải model nếu cần giải phóng bộ nhớ. Container Ollama dùng cache ở thư mục `ollama` và không mở cổng ra máy host. Overlay đọc các checkpoint còn lại từ mount chỉ đọc. Với cache VieNeu đã tải trước đó, chạy `HF_HOME="$PWD/data/voice-models/vieneu-cache" python scripts/download_local_voice_models.py --prepare-tts-cache` để chuẩn bị bản Docker mà không tải lại. Lệnh tạo `vieneu-docker-cache` riêng để ONNX Runtime đọc được weight đi kèm graph. Có thể đặt `LOCAL_VOICE_MODELS_HOST_DIR` tới thư mục checkpoint đã chuẩn bị. Dùng `docker-compose.prod.yml` làm tệp đầu tiên để áp overlay vào cấu hình production.

Ollama có health check riêng. Phòng luyện tập báo riêng khi Ollama chưa chạy, khi dịch vụ không đọc được danh sách model hoặc khi kho model thiếu model đang cấu hình. Với model đã tải trong repo, chạy `make voice-ollama` từ gốc AI-Sale và giữ terminal mở. Nếu Ollama đã chạy với kho model khác, dùng `ollama list` để kiểm tra model mà dịch vụ hiện tại thấy. Khi gọi thoại bị gián đoạn, chế độ chat vẫn dùng cấu hình model AI riêng của ứng dụng. `LOCAL_VOICE_DIALOGUE_TIMEOUT_SECONDS` mặc định 90 giây trong overlay CPU và 43 giây khi chạy backend trực tiếp. `LOCAL_VOICE_TTS=system` chọn giọng hệ thống để chẩn đoán TTS khi cache VieNeu không sẵn sàng. Sau khi mở ứng dụng trên HTTPS hoặc localhost, xác nhận mic thật, hai lượt nói có transcript, phát và ngắt lời, kết nối lại và giữ lịch sử phiên.

## Cấu hình OpenAI Realtime tùy chọn

Các mục dưới đây áp dụng khi đặt `PRACTICE_CALL_BACKEND=openai`.

Chọn kịch bản, chọn **Gọi thoại** rồi bấm **Bắt đầu cuộc gọi** và cho phép dùng mic. Sau khi kết nối, tư vấn viên mở lời. Có thể nói tự nhiên, ngắt lời khách bằng giọng nói hoặc nút **Ngắt lời khách**, tắt mic, tắt tiếng khách và chọn mic nếu trình duyệt cung cấp nhiều thiết bị. Tab **Ghi chép hội thoại** hiển thị lời khách và lời tư vấn viên. **Kết thúc cuộc gọi** lưu bản chép và giữ phòng mở. **Kết thúc & chấm điểm** hoàn tất bản chép rồi chạy bộ chấm điểm hiện có.

## Cấu hình backend

Đặt `OPENAI_API_KEY` của dự án OpenAI có quyền Realtime trong môi trường backend. Mic cần HTTPS hoặc localhost. Reverse proxy phục vụ `/api` phải chuyển tiếp SSE mà không đệm và giữ kết nối theo thời lượng cuộc gọi. Cấu hình chạy một worker của Dockerfile giữ SDP, SSE và các thao tác cuộc gọi ở cùng một tiến trình. Triển khai nhiều worker hoặc nhiều instance cần phân luồng theo cuộc gọi và cơ chế khóa phân tán trước khi mở rộng.

Khi chạy local, thêm khóa vào `.env` ở gốc `AI-Sale` và khởi động lại backend. Phòng luyện tập kiểm tra cấu hình trước khi xin quyền mic. Sau khi cập nhật khóa, chọn **Kiểm tra lại cấu hình** để thử tiếp.

```dotenv
OPENAI_API_KEY=
REALTIME_MODEL=gpt-realtime-2.1
REALTIME_FALLBACK_MODEL=gpt-realtime-2.1-mini
REALTIME_VOICE=marin
REALTIME_TRANSCRIPTION_MODEL=gpt-live-transcribe
REALTIME_VAD_THRESHOLD=0.55
REALTIME_VAD_SILENCE_MS=850
REALTIME_CALL_LIMIT_SECONDS=1200
```

`REALTIME_VOICE` cũng nhận `cedar`. Fallback chỉ chạy khi OpenAI báo model chính không khả dụng hoặc thiếu quyền riêng cho model đó. Backend ghi tên model đã mở, lưu tên này trong checkpoint và trả về cùng SDP. Các lỗi xác thực chung, giới hạn tài khoản và lỗi mạng được trả về để tư vấn viên xử lý. Một tư vấn viên có một cuộc gọi đang mở. Mở trang hoặc chọn chế độ chưa tạo cuộc gọi.

## Kết nối, bản chép lời và chấm điểm

- Browser gửi SDP đến `POST /api/v1/practice/{session_id}/realtime`. Backend kiểm tra phiên thuộc tài khoản tư vấn viên, dựng chỉ dẫn nhân vật từ kịch bản đã lưu rồi gửi SDP và cấu hình đến OpenAI `/v1/realtime/calls`. Media truyền giữa trình duyệt và OpenAI qua WebRTC. Backend giữ khóa OpenAI và đọc sự kiện qua WebSocket sideband.
- Browser nhận trạng thái và bản chép qua `GET /api/v1/practice/{session_id}/realtime/{call_id}/events`. Chỉ dùng dữ liệu lời thoại phát sinh từ sự kiện OpenAI. Cập nhật tạm và bản chép cuối dùng chung ID của lượt nói. Tin gốc được lưu theo checkpoint của phiên với người nói, ID, thời gian và trạng thái bị ngắt. Audio thô không được ghi vào database.
- VAD tách lượt, tạo phản hồi và hỗ trợ ngắt bằng giọng nói. Thao tác tay gọi `POST .../interrupt` để hủy phản hồi và dọn vùng phát âm. Bản chép của phản hồi đã nghe hết được chốt khi OpenAI báo đã phát hết. Khi bị ngắt, lịch sử giữ dấu **Bị ngắt** vì API chưa cung cấp văn bản khớp chính xác phần đã nghe.
- `POST .../stop` dừng phát, chờ bản chép lời tư vấn viên đã phát sinh và đóng cuộc gọi. Các đoạn đã lưu được giữ khi kết nối lại. Nếu một lượt tư vấn bị mất hoặc chưa chép hết, checkpoint đánh dấu phiên thiếu bản chép và chặn chấm điểm. Phiên kết nối lại dùng kịch bản gốc cùng các lượt đã lưu gần nhất.
- `POST /api/v1/practice/{session_id}/finish` kiểm tra checkpoint, phân tích các phát biểu của tư vấn viên qua bộ phân tích hiện có, rồi dùng AI Evaluator, rubric và luồng kết quả hiện có. Dấu ngắt được giữ trong lịch sử và bỏ khỏi đầu vào chấm điểm. Các trường mới nằm trong JSON của `practice_checkpoints`, không cần migration SQL. Backend ghi model và tổng token khi nhà cung cấp trả usage.

API Groq chuyển tệp âm thanh và Google WaveNet phát lại vẫn dành cho chức năng cũ và phát lại tin nhắn chữ. Báo cáo chi phí STT/TTS cũ chỉ tính các yêu cầu đó.

Tài liệu OpenAI: [WebRTC](https://developers.openai.com/api/docs/guides/realtime-webrtc), [điều khiển server](https://developers.openai.com/api/docs/guides/realtime-server-controls), [sự kiện hội thoại và ngắt lời](https://developers.openai.com/api/docs/guides/realtime-conversations).
