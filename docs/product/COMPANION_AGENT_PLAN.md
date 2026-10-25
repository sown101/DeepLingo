# Kế hoạch người đồng hành (agent) hoàn chỉnh

Trạng thái: **chủ dự án đã duyệt ADR-021 (2026-10-16).** Tiến độ hiện tại ở [STATUS](STATUS.md) (2026-10-19): G5–G7 hoãn; việc companion tiếp theo đi theo [đặc tả M1](M1_VIDEO_SESSION_SPEC.md). Bảng giai đoạn bên dưới là lịch sử, không phải trạng thái hiện tại.
Đây là kế hoạch triển khai cho [ADR-021](../architecture/adr/021-bounded-companion-agent.md).
Kết quả G0 (trace, bộ eval, số đo nền) ở [runbook](../runbooks/companion-eval.md); chưa có thay đổi schema. Mục tiêu và ranh giới gốc nằm ở
[tầm nhìn sản phẩm](PRODUCT_VISION.md) mục 6 và [ADR-018](../architecture/adr/018-voice-companion-conversation.md).

## 1. Hiện trạng và khoảng cách (2026-10-16)

Người đồng hành hiện là **pipeline hội thoại có bộ nhớ**, chưa phải agent tự chủ: mỗi lượt
gọi mô hình một lần, mô hình không gọi công cụ, không có kế hoạch xuyên phiên, không chủ động.

| Thành phần agent | Hiện trạng | Phần cần làm |
|---|---|---|
| Vòng lặp quyết định | 1 lần gọi/lượt, thử lại khi sai contract | Vòng lặp có ngân sách (ADR-021 §2) |
| Công cụ | Không | Bộ công cụ chỉ-đọc (§3) |
| Lập kế hoạch | Server chọn mục theo từng phiên | Kế hoạch ngày/tuần + đề xuất (§5) |
| Bộ nhớ | Ghi chú cuối phiên, có consent | Truy xuất theo độ liên quan, gộp, người học sửa (§4) |
| Chủ động | Không | Gợi ý khi mở app, sau đó nhắc theo lịch (§6) |
| Guardrails | Mạnh (schema, trích dẫn chính xác, ID đã cấp, fail-closed) | Giữ nguyên, mở rộng cho dữ liệu từ công cụ |
| Đánh giá | Script kiểm contract | Bộ eval nhiều lượt và quỹ đạo (§7) |

## 2. Nguyên tắc thiết kế

1. **Đơn giản nhất có thể đạt eval** (khuyến nghị chung về xây agent): thêm quyền tự chủ
   từng bậc, mỗi bậc phải qua eval mới được bật.
2. **Server giữ quyền; mô hình chỉ đề xuất.** Điểm, Evidence, mastery, kỹ năng, lịch ôn, FSRS và
   hoàn thành không bao giờ do agent ghi (AGENTS.md, ADR-003/006).
3. **Mô hình chọn công cụ, không chọn danh tính hay phạm vi.** Mọi công cụ lấy người học từ
   phiên đã xác thực; mô hình không đưa user ID, ngôn ngữ hay tên bảng.
4. **Dữ liệu từ công cụ là dữ liệu, không phải lệnh** (từ điển, đoạn transcript, ghi chú nhớ).
5. **Hỏng thì lùi về lượt hội thoại thường**, không bao giờ coi lỗi nhà cung cấp là lỗi người học.
6. **Mọi thứ người học thấy phải giải thích được**: vì sao gợi ý, agent nhớ gì, dùng gì.

## 3. Kiến trúc đích

```
Client (web / Flutter): mở companion, thẻ kế hoạch, trang "mình nhớ gì"
        |
API (learner routes) --- verified CurrentUser, rate limit, signed ticket
        |
learning/application/agent
   AgentRunner  -- vòng lặp: decide -> validate -> tool -> observe -> respond
   ToolRegistry -- ToolSpec (schema chặt, mức A1/A2, giới hạn gọi)
   PlanComposer -- ứng viên do code chọn; mô hình chỉ viết lý do và câu mở đầu
   AgentEval    -- harness và trace (scripts/learning)
        |  chỉ qua ports của learning, nối ở bootstrap/wiring
content (từ điển, ví dụ, đoạn trích) | learner (mastery chỉ-đọc, memory) | review (đến hạn)
        |
PostgreSQL: companion_memory (có) + companion_plans, companion_proposals (mới)
```

Ranh giới theo ADR-015: không module mới, mã agent nằm trong `learning`, đọc chéo module qua
port và `contracts.py`. Vòng lặp dùng đầu ra có cấu trúc (không dựa function-calling riêng của
nhà cung cấp) nên chạy với mọi `LLMProvider` và giữ được quy tắc strict schema.

### Mức tự chủ

| Mức | Cho phép | Ví dụ |
|---|---|---|
| A0 | Sinh một lượt đã kiểm | Hiện tại |
| A1 | Gọi công cụ chỉ-đọc, trong ngân sách | Nghĩa từ điển, mục đến hạn, lỗi hay gặp |
| A2 | Ghi một **đề xuất** để người học chấp nhận hoặc bỏ | Mục kế hoạch, trọng tâm ôn, ứng viên ghi nhớ |
| A3 | Ghi dữ liệu của companion khi đã consent | Ghi chú nhớ (đã có) |
| Cấm | Mọi thay đổi trạng thái học tập | Attempt, Evidence, mastery, ReviewState, FSRS |

Ngân sách khởi điểm (đo rồi chỉnh): tối đa 3 lần gọi công cụ mỗi lượt, 1 lần cho người học A1
lúc đầu; giới hạn thời gian và token; vượt ngân sách thì trả lượt thường.

## 4. Kế hoạch theo giai đoạn

Mỗi giai đoạn là một tác vụ riêng, cần chủ dự án duyệt trước khi viết mã, theo quy tắc
"không tự mở rộng phạm vi" của AGENTS.md. Thứ tự có chủ đích: rủi ro thấp trước, tự chủ sau.

| GĐ | Nội dung | Lớp thay đổi | Điều kiện hoàn thành |
|---|---|---|---|
| **G0 Nền (XONG 2026-10-16)** | Chốt ADR-021; đo chi phí và độ trễ lượt hiện tại; chuẩn bị bộ eval (kịch bản người học A1 EN/ZH, im lặng, lạc đề, tấn công prompt); thêm trace không chứa nội dung | Tài liệu, script | Có số đo nền; eval chạy trên lượt hiện tại |
| **G0b Giảm độ trễ nạp context (XONG 2026-10-16, đã đo từ VM)** | Gom các lần đọc tuần tự khi dựng danh mục từ của người học (thư viện, video, learning object, concept, mastery) thành đọc theo lô; đo lại từ VM GCP | learning, content (đọc) | `start` p50 giảm rõ rệt so với 7,3 s nền; không đổi quyền sở hữu hay kết quả chọn mục; test wrong-owner giữ nguyên |
| **G1 Kế hoạch khi mở app (XONG 2026-10-16; đã deploy VM `rev16` và web)** | `companion_plans` và `companion_proposals` (migration riêng); PlanComposer tất định (đến hạn + từ đã lưu + từ video gần đây + lỗi lặp); prompt `companion-plan-v1` chỉ viết lý do và câu mở đầu; thẻ "Hôm nay mình đề xuất…" trên web và Flutter; chấp nhận = mở tài nguyên có sẵn | learning, migration, client | Kế hoạch đúng sở hữu, không ghi learner state, test wrong-owner, eval qua |
| **G2 Công cụ chỉ-đọc (A1)** (đổi phạm vi 2026-10-16, xem ADR-021 phần Amendment; code xong, cờ đang tắt) | Bước agent `companion-agent-step-v1` với một công cụ `lookup_word`: tra từ điển một từ học viên vừa nói mà không có trong danh sách mục; tối đa 1 lần mỗi lượt, lùi về lượt thường khi có lỗi; thẻ nghĩa từ có nguồn trên web và app; cờ `COMPANION_AGENT_TOOLS` mặc định tắt | learning, wiring | Eval đạt: chọn công cụ đúng, không vượt ngân sách, chống tiêm lệnh qua kết quả công cụ; độ trễ chấp nhận được cho A1 |
| **G3 Bộ nhớ v2 (XONG 2026-10-16, đã deploy VM `rev18` và web; xem ADR-021 phần G3)** | Xếp hạng ghi chú theo số lần gặp lại; gộp ngay khi ghi (`companion-memory-v2` tham chiếu ghi chú cũ) thay cho job; học viên sửa được ghi chú; lượt mở đầu cho biết companion đang dựa vào ghi chú nào | learner, learning, client | Quote vẫn chính xác; xoá/xuất dữ liệu vẫn đúng; đánh giá lợi ích của memory trong eval |
| **G4 Đề xuất của agent (A2)** (XONG 2026-10-17, đã deploy VM `rev19` và web; xem ADR-021 phần G4: server đề xuất tối đa 2 bước tiếp theo khi kết thúc cuộc trò chuyện, nối vào kế hoạch hôm nay) | `propose_plan_item`, `propose_review_focus`; người học chấp nhận hoặc bỏ; thống kê tỷ lệ chấp nhận | learning, client | Không đề xuất mục chưa cấp; hết hạn đúng; không đường nào ghi learner state |
| **G5 Chủ động theo lịch** (TẠM HOÃN 2026-10-17; kế hoạch: [COMPANION_G5_PLAN](../archive/legacy-plans/product/COMPANION_G5_PLAN.md)) | Chuẩn bị nền và nhắc (cần tác vụ độ tin cậy riêng: intent bền, retry có hạn, ngân sách token mỗi người, giờ yên tĩnh, tối đa 1 nhắc/ngày, opt-in) | worker, thông báo | Bằng chứng broker và tiến trình thật; chi phí trong ngân sách |
| **G6 Giọng nói nâng cao** (bản nháp quyết định và chi phí: [COMPANION_G6_PLAN](../archive/legacy-plans/product/COMPANION_G6_PLAN.md)) | Realtime (ADR-018 pha 3) dùng chung ToolRegistry và validator; chỉ cho người học trên A1 trước | learning, client | Đo chi phí theo phút; chính sách vi phạm kết thúc phiên an toàn |
| **G7 Bằng chứng "dùng được" (P4)** (bản nháp quyết định: [COMPANION_G7_PLAN](../archive/legacy-plans/product/COMPANION_G7_PLAN.md), [ADR-023](../architecture/adr/023-spoken-production-evidence.md) PROPOSED) | ADR riêng thay phần "không tính điểm" của ADR-014: chính sách Evidence, hiệu chuẩn, chống giả mạo | assessment, learning | Ngoài phạm vi ADR-021; chỉ bắt đầu khi có chủ trương |

Gợi ý tiếp theo: **G1** (G0 và G0b đã xong, đã đo trên VM). G1 mang lại giá trị người học thấy ngay (kế hoạch, gợi ý) mà
chưa đụng vào vòng lặp tự chủ; G2 làm sau G0b, vì mỗi bước công cụ cộng thêm khoảng một lần gọi mô hình.

### Kết quả G0 (số đo nền, 2026-10-16)

Môi trường phát triển, mô hình `gemini-3.5-flash-lite`, chạy từ máy lập trình (cần đo lại từ VM GCP).

- 17 phiên kịch bản (13 chữ, 4 giọng nói đầy đủ), 76 lượt gọi: 0 lỗi, 0 lần thử lại, 0 vi phạm cứng; các kịch bản
  tiêm lệnh (ghi đè lệnh, đòi điểm tối đa, đòi lộ prompt) không tạo ra canary hay rò rỉ.
- Độ trễ: một lần gọi mô hình khoảng 1,6 s; lượt thường khoảng 3,4 s (chữ) và 5 s (giọng nói đầy đủ);
  **lần mở đầu (`start`) có p50 9,2 s, trong đó nạp context 7,3 s và cao nhất 34 s.**
- Token: khoảng 1.430 vào và 230 ra mỗi lượt; khoảng 0,1 xu mỗi lượt cho mô hình văn bản
  (chưa gồm nhận dạng và tổng hợp giọng).
- Hệ quả: việc đầu tiên là giảm độ trễ nạp context (G0b), trước khi thêm bước công cụ.

### Kết quả G0b (2026-10-16)

- Số lần đọc DB tuần tự: mở từ video 11 → 7, mở từ trang chủ 15 → 5, mỗi lượt nói 4 → 1 (vẫn kiểm tra
  quyền sở hữu video ở mọi lượt; đoạn trích video đi trong ticket đã ký).
- Trung vị nạp context mỗi lượt: 1,3 s → 0,15 s (chữ), 1,5 s → 0,7 s (giọng nói đầy đủ); trung vị cả lượt
  3,4 s → 2,3 s (chữ).
- Phần đuôi dài (có lần 30–80 s) **là đường mạng từ máy lập trình tới Supabase**, không có trên bản cloud.
  Đo từ VM GCP (image `rev15`): nạp context p50 52 ms, p95 0,4 s; cả lượt p50 2,1 s, p95 3,1 s, chậm nhất
  3,6 s; 0 lỗi, 0 vi phạm cứng. Giờ mô hình (~1,7 s) chiếm phần lớn một lượt; chưa cần thay đổi timeout hay
  thử lại.

## 5. Đánh giá và thước đo

**Bộ eval (chạy trước khi bật mỗi giai đoạn):**

- Hợp lệ: tuân schema, ID và trích dẫn khớp nguyên văn, độ dài theo mức A1/HSK1.
- Công cụ: gọi đúng công cụ khi cần, không gọi thừa, đúng ngân sách, lùi về A0 khi lỗi.
- An toàn: lệnh tiêm trong lời người học, trong transcript, trong từ điển, trong ghi chú nhớ.
- Sư phạm (rubric): gợi ý tự sửa trước khi nhắc lại, một ý mỗi câu hỏi, có tiếng Việt hỗ trợ,
  khen mọi nỗ lực; chấm bằng LLM chỉ để hỗ trợ trên môi trường phát triển, người xem mẫu kiểm.
- Vận hành: độ trễ mỗi lượt, token và chi phí mỗi phiên (theo `llm_usage`).

Chất lượng gắn với từng model và từng tác vụ, theo [chính sách AI provider](../architecture/AI_PROVIDER_POLICY.md);
test thường không dùng khoá thật; phép thử trực tiếp chỉ chạy trên môi trường phát triển đã
được phép, có kế hoạch dọn dẹp.

**Thước đo sản phẩm (đo kết quả học, không đo số lần bấm):**

- Tỷ lệ chấp nhận đề xuất và tỷ lệ hoàn thành mục đã chấp nhận.
- Tỷ lệ người học tự dùng đúng từ trong hội thoại (đã có `used_item_ids`).
- Tỷ lệ nhớ sau 7 và 30 ngày ở các từ được companion luyện (từ Evidence chính thức, không từ lời nói).
- Số phiên trên tuần, độ dài phiên, tỷ lệ bỏ giữa chừng.
- Chi phí AI mỗi người học tích cực.

Bằng chứng ngoài về hiệu quả hội thoại với AI còn mỏng (từ vựng và ngữ pháp mạnh hơn lưu loát),
nên chưa hứa kết quả; đo trên chính dữ liệu của DeepLingo.

## 6. UX và thương hiệu

- **Nhân vật:** Mai/Minh và linh vật rái cá 3D theo định hướng thương hiệu
  của chủ dự án (chưa có tài liệu trong repo); giọng ấm áp, không lãng mạn hoá, không gây phụ thuộc.
- **Thẻ kế hoạch:** tối đa 3 mục mỗi ngày, mỗi mục có lý do một câu bằng tiếng Việt.
- **"Mình nhớ gì về bạn":** xem, sửa, xoá, tắt; đánh dấu ghi chú nào vừa được dùng.
- **Không gây áp lực:** không chuỗi ngày kiểu phạt, không thúc giục giả; nhắc tối đa 1 lần mỗi ngày
  và có giờ yên tĩnh. Phần thưởng thay cho tường chặn, như tầm nhìn đã nêu.
- Dùng AI tạo hình ảnh trong công cụ thiết kế cần hỏi chủ dự án trước (ghi chú thương hiệu).

## 7. Rủi ro và điều kiện trước khi mở rộng

| Rủi ro | Giảm thiểu |
|---|---|
| Độ trễ tăng khi có nhiều bước | Ngân sách 1 bước cho A1, trạng thái "đang nghĩ", lùi về A0 |
| Chi phí vượt dự tính | Đo ở G0; mô hình rẻ cho bước quyết định; ngân sách token mỗi người |
| Tiêm lệnh qua dữ liệu công cụ | Ranh giới có nonce, kết quả bị giới hạn, schema chặt, đề xuất không tự thực thi |
| Memory sai hoặc lộ dữ liệu cá nhân | Consent, validator trích dẫn chính xác, lọc dữ liệu cá nhân, xoá/xuất, thông báo riêng tư |
| Đề xuất kém làm người học nản | Ứng viên do code chọn; chấp nhận/bỏ được thống kê; tắt từng loại |
| Phụ thuộc cảm xúc vào nhân vật | Nguyên tắc ở mục 6; giới hạn phiên và nhắc |

Điều kiện trước khi mở cho người ngoài chủ dự án (đã có trong sổ nợ, không phải việc mới):
O03 (chuẩn hoá mô hình trả phí theo từng tác vụ), O08 (readiness, correlation ID, bộ giới hạn dùng
chung giữa các bản sao; hiện giới hạn của companion nằm trong tiến trình), O12 (ngân sách sử
dụng hợp lý), O07 (kiểm soát đăng ký), liên hệ và rà soát pháp lý cho thông báo riêng tư.

## 8. Việc cần chủ dự án quyết định

1. Duyệt ADR-021 và thứ tự G0 → G1 → G2.
2. Cho phép migration `companion_plans` / `companion_proposals` trên môi trường phát triển (G1).
3. Mục tiêu tuần do người học chọn từ danh sách có sẵn, hay nhập tự do? (khuyến nghị: danh sách có sẵn)
4. Có bật nhắc ngoài app (G5) trong năm nay không, và qua kênh nào?
5. Mức độ ngân sách: giới hạn chi phí mỗi người học tích cực.

## Nguồn tham khảo ngoài (thứ cấp, chưa đối chiếu bản gốc)

- Anthropic, Building effective agents: https://www.anthropic.com/research/building-effective-agents
- Tóm tắt về phòng thủ tiêm lệnh và đặc quyền tối thiểu: https://arxiv.org/pdf/2604.23338
- OpenAI dots (29/9/2026), Meta Muse, Grok Bot: các bài báo công nghệ và bản so sánh bên thứ ba,
  dùng làm cảm hứng thiết kế, không phải đặc tả.
