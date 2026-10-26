# Kế hoạch G6: trò chuyện giọng nói thời gian thực

Trạng thái: **chủ dự án chấp nhận các khuyến nghị D1–D10 (2026-10-17)** với ngân sách tối đa 10 USD cho G6.1;
quyết định được ghi trong [ADR-022](../architecture/adr/022-realtime-voice-companion.md). Chưa có mã, schema hay cấu hình nào
thay đổi. G6 là [ADR-018](../architecture/adr/018-voice-companion-conversation.md) giai đoạn 3 (quyết
định 17–19) trong [kế hoạch người đồng hành](COMPANION_AGENT_PLAN.md). Giá trong tài liệu lấy từ các
nguồn bên thứ ba và trang mô hình của nhà cung cấp tháng 10/2026; phải kiểm tra lại trên trang giá
chính thức trước khi đặt ngân sách.

## 1. G6 là gì

| | Hiện tại (lượt một) | G6 (thời gian thực) |
|---|---|---|
| Cách nói | Bấm để nói, nói xong bấm gửi | Nói tự nhiên như gọi điện; có thể ngắt lời companion |
| Độ trễ | Khoảng 2 giây (chữ) đến 5 giây (giọng nói đầy đủ) mỗi lượt | Dưới 1 giây |
| Mô hình | Phiên âm, rồi một lần gọi mô hình chữ có kiểm tra chặt, rồi đọc bằng Azure | Một mô hình "âm thanh vào, âm thanh ra" (native audio), nghe và nói trực tiếp |
| Kiểm soát nội dung | **Kiểm tra trước khi học viên nghe**: độ dài theo trình độ, trích dẫn sửa lỗi phải đúng nguyên văn, chỉ dùng mục đã cấp | **Không kiểm tra được trước khi nghe**: chỉ kiểm tra bản ghi sau mỗi lượt và dừng phiên nếu vi phạm |
| Hợp với | Người mới (A1/HSK1): có thời gian nghĩ, có dòng tiếng Việt, thang gợi ý | Người khá hơn (A2 trở lên) muốn luyện phản xạ |

ADR-018 đã quyết: **thời gian thực mở cho người trên A1 trước, lượt một vẫn là mặc định cho người mới.**
Người học mục tiêu hiện nay là A1/HSK1, nên G6 chưa phục vụ nhóm chính; giá trị trước mắt là thử nghiệm
cho chủ dự án và chuẩn bị cho học viên trình độ cao hơn.

## 2. Hiện trạng liên quan (đã kiểm tra, 2026-10-17)

- **Phần dùng lại được:** dựng bối cảnh (chủ đề, mục học, ghi nhớ), công cụ `lookup_word` (G2), ghi nhớ
  cuối phiên (G3), gợi ý tiếp theo (G4), giới hạn theo người học, vé phiên có chữ ký.
- **Chưa có:** đường WebSocket nào trong backend; client chưa phát/thu âm thanh liên tục (web chỉ ghi
  một đoạn WAV; Flutter tương tự).
- **Nhà cung cấp:** backend gọi mô hình qua giao diện tương thích OpenAI. Gemini Live không đi qua giao
  diện đó (cần SDK/WebSocket riêng của Google), nên cần một ngoại lệ có ghi lại như ngoại lệ phiên âm
  YouTube ở [ADR-016](../architecture/adr/016-gemini-youtube-transcription-source.md) và
  [chính sách AI provider](../architecture/AI_PROVIDER_POLICY.md).
- **Máy chủ:** API chạy một tiến trình uvicorn trên một VM e2-medium sau Caddy (Caddy chuyển tiếp
  WebSocket được). Mỗi phiên thời gian thực giữ hai kết nối dài (học viên ↔ server ↔ nhà cung cấp).
  Bộ giới hạn lượt dùng nằm trong tiến trình; deploy lại sẽ cắt các phiên đang nói.

## 3. Chi phí ước tính

Giả định một phiên 10 phút: micro được gửi liên tục 10 phút, companion nói khoảng 4 phút. Số liệu là
**ước tính để so sánh**; phải đo thật (bộ eval G0 mở rộng cho thời gian thực) trước khi mở cho ai.

| Lựa chọn | Đơn giá (nguồn) | Ước tính / phiên 10 phút | Ví dụ: 20 phút/ngày × 30 ngày |
|---|---|---|---|
| **Gemini Live, native audio** | Âm thanh vào $3 / 1 triệu token, ra $12 / 1 triệu token; 25 token mỗi giây âm thanh | Âm thanh vào ~$0,045 + ra ~$0,07; cộng phần bối cảnh tính lại mỗi lượt → **khoảng $0,12–0,30** | **~$7–18 / tháng / người** |
| OpenAI Realtime (bản lớn) | Âm thanh vào $32, ra $64 / 1 triệu token (trang mô hình của OpenAI) | Bên thứ ba ước $0,06–0,11 mỗi phút → **khoảng $0,6–1,1** | ~$36–66 / tháng / người |
| OpenAI Realtime (bản mini, chỉ có nguồn bên thứ ba) | Vào $10, ra $20 / 1 triệu token | **khoảng $0,2–0,5** | ~$12–30 / tháng / người |
| Hiện tại: lượt một | Mô hình chữ ~0,1 xu/lượt (đo ở G0) + phiên âm + Azure TTS (chưa đo bằng tiền) | ước **$0,02–0,05** cho khoảng 10 lượt | ~$1–3 / tháng / người |

Tức là thời gian thực đắt hơn lượt một khoảng **3–15 lần** với Gemini, và 10–50 lần với OpenAI bản lớn. Rủi ro chi
phí lớn nhất: gửi micro liên tục (kể cả lúc im lặng) và phần bối cảnh được tính lại mỗi lượt.

## 4. Quyết định chủ dự án cần chốt

| # | Câu hỏi | Khuyến nghị |
|---|---|---|
| D1 | Có làm G6 bây giờ không, cho ai | Làm **bản thử chỉ cho chủ dự án**, gắn nhãn "Luyện phản xạ (thử nghiệm)", mức A2; lượt một vẫn là mặc định. Mở cho người khác chỉ khi có học viên trên A1 |
| D2 | Nhà cung cấp | **Gemini Live native audio qua Vertex** (rẻ nhất trong các lựa chọn, dùng service account của VM như chính sách AI hiện có, không thêm nhà cung cấp mới). OpenAI để so sánh sau nếu chất lượng tiếng Trung/Anh cho người Việt không đạt |
| D3 | Kiến trúc kết nối | **Server chuyển tiếp** (ADR-018 quyết định 17): client ↔ backend qua WebSocket có xác thực, backend ↔ nhà cung cấp. Khóa không bao giờ tới client; server áp giới hạn, bối cảnh và kiểm tra. Kết nối trực tiếp từ client cần một quyết định riêng |
| D4 | Giới hạn | Mỗi phiên tối đa 10 phút; mỗi người 30 phút/ngày; tối đa 3 phiên đồng thời toàn hệ thống (một VM); trần chi tiêu tháng và công tắc tắt khẩn cấp |
| D5 | An toàn nội dung khi không kiểm tra được trước | Lời nhắc hệ thống hẹp (trình độ, chủ đề, không dữ liệu cá nhân, không nói về điểm số); gợi ý và sửa lỗi đi qua hàm do server định nghĩa và được kiểm tra như lượt một trước khi hiện chữ; bản ghi hai bên được kiểm tra sau mỗi lượt; vi phạm thì kết thúc phiên an toàn (ADR-018 quyết định 18) |
| D6 | Dòng tiếng Việt | Không đọc tiếng Việt trong phiên thời gian thực; hiện bản ghi của cả hai bên, và dòng tiếng Việt cho câu của companion khi học viên bấm xem (gọi mô hình chữ khi cần, không mỗi lượt) |
| D7 | Ghi nhớ, công cụ, gợi ý tiếp theo | Dùng lại: đọc ghi nhớ khi bắt đầu; `lookup_word` thành hàm của phiên; cuối phiên chạy ghi nhớ (G3) và gợi ý tiếp theo (G4) như lượt một |
| D8 | Client làm trước | **Web trước** (thu âm liên tục bằng AudioWorklet, phát luồng âm thanh), Flutter sau |
| D9 | Quyền riêng tư | Âm thanh được gửi tới nhà cung cấp trong suốt phiên; kiểm tra điều khoản lưu giữ của gói trả phí; cập nhật thông báo quyền riêng tư; màn hình đồng ý trước phiên thời gian thực đầu tiên |
| D10 | Có tính là bằng chứng học không | **Không** (giữ ADR-014: luyện tập không tính điểm) |

## 5. Thiết kế tóm tắt và các ADR cần có

- **ADR mới** cho thời gian thực: chọn nhà cung cấp và mô hình, ngoại lệ "adapter native" khỏi giao diện
  tương thích OpenAI (như ADR-016), giới hạn và ngân sách, cách xử lý khi nhà cung cấp lỗi (kết thúc phiên,
  không coi là lỗi học viên, không tự đổi nhà cung cấp).
- **Backend:** route WebSocket `GET /learner/me/companion/realtime` (đã có trong danh sách route dự kiến
  của ADR-018) với xác thực, kiểm tra quyền sở hữu như lượt một; module learning giữ adapter nhà cung
  cấp sau một port; vé phiên và giới hạn như hiện nay; trace không có nội dung (thêm số phút vào/ra).
- **Hạ tầng:** bộ giới hạn số phiên đồng thời; deploy cắt phiên nên cần thông báo "phiên đã kết thúc,
  bắt đầu lại"; theo [chiến lược mở rộng](../architecture/SCALING_STRATEGY.md), mỗi phiên giữ một kết nối
  backend, cần đo trước khi tăng số phiên.
- **Đánh giá:** mở rộng bộ eval G0 cho thời gian thực: đo độ trễ tới âm thanh đầu tiên, số phút tính
  tiền, tỷ lệ vi phạm bản ghi, chất lượng phát âm và độ đúng trình độ; chạy trên môi trường phát triển
  với giọng tổng hợp như qualification của ADR-018.

## 6. Thứ tự làm

| Bước | Nội dung | Điều kiện |
|---|---|---|
| G6.0 | Chốt D1–D10; viết ADR thời gian thực; kiểm tra giá chính thức | Duyệt ADR |
| G6.1 (**XONG 2026-10-17**, kết quả trong [ADR-022](../architecture/adr/022-realtime-voice-companion.md)) | Thử kỹ thuật ngoài app: script nối Gemini Live, đo độ trễ, số token/phút thật và chất lượng tiếng Anh/Trung với giọng tổng hợp | Ngân sách thử nhỏ (vài USD); đã dùng khoảng 0,05 USD |
| G6.2 (**XONG phần backend 2026-10-17**, cờ đang tắt; hàm gợi ý/sửa lỗi chuyển sang G6.3, xem [ADR-022](../architecture/adr/022-realtime-voice-companion.md)) | Backend chuyển tiếp WebSocket với giới hạn, bối cảnh, hàm gợi ý/sửa lỗi có kiểm tra, kiểm tra bản ghi | Bằng chứng G6.1 đạt |
| G6.3 (**XONG trong mã 2026-10-17**, chưa bật trên VM; xem [ADR-022](../architecture/adr/022-realtime-voice-companion.md)) | Web: màn hình "Luyện phản xạ", chỉ cho chủ dự án; hàm gợi ý/sửa lỗi/tra từ có kiểm tra; hai chỉnh sửa (theo hướng người học, bỏ markdown) | Eval đạt; trần chi tiêu đặt xong |
| G6.4 (**XONG trong mã 2026-10-17**, làm trước khi thử G6.3 theo yêu cầu chủ dự án; chưa thử trên máy thật, xem [ADR-022](../architecture/adr/022-realtime-voice-companion.md)) | Flutter | G6.3 dùng ổn |
| G6.5 | Mở cho học viên trên A1 | Có học viên A2+; thông báo quyền riêng tư cập nhật; O07 xử lý |

## 7. Rủi ro chính

| Rủi ro | Giảm thiểu |
|---|---|
| Nội dung sai trình độ hoặc không phù hợp được nói ra trước khi kiểm tra | Lời nhắc hẹp, kiểm tra bản ghi sau mỗi lượt, dừng phiên khi vi phạm, chỉ cho A2+ |
| Chi phí vượt dự tính | Giới hạn phút, trần tháng, công tắc tắt; đo ở G6.1 trước khi làm tiếp |
| Một VM không chịu nhiều phiên dài | Trần phiên đồng thời; đo trước khi tăng |
| Lệ thuộc một nhà cung cấp | Adapter sau port; ADR ghi cách thay thế |
| Nhầm lẫn với lượt một cho người mới | Lượt một vẫn mặc định; chế độ mới có nhãn thử nghiệm |

## 8. Câu hỏi để trả lời ngay

1. Bạn muốn thử thời gian thực cho chính mình trước (D1), hay để tới khi có học viên A2+?
2. Mức chi tiêu tối đa mỗi tháng cho G6 trong giai đoạn thử là bao nhiêu?
3. Dùng Gemini Live qua Vertex (D2) có ổn không, hay muốn so sánh với OpenAI ngay từ G6.1?

## Nguồn giá (bên thứ ba, cần đối chiếu trang chính thức)

- Gemini Live: <https://tokenkarma.app/blog/gemini-live-api-pricing-voice-agents-2026/>,
  <https://blog.laozhang.ai/en/posts/gemini-3-1-flash-live-api>,
  <https://www.forasoft.com/learn/ai-for-video-engineering/articles-ai/real-cost-of-ai-in-video-products-gemini-openai-pricing>
- OpenAI Realtime: <https://developers.openai.com/api/docs/models/gpt-realtime>,
  <https://www.forasoft.com/blog/article/openai-realtime-api-pricing>,
  <https://www.layer3labs.io/guides/openai-realtime-api-pricing>
