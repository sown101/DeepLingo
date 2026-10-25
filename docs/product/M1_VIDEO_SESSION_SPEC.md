# M1 — Đặc tả phiên học video

**Trạng thái:** phạm vi được chủ dự án chốt ngày 2026-10-19 (quyết định Q1–Q4 bên dưới); chưa bắt đầu triển khai.
Đây là *task specification* của mốc M1 trong [kế hoạch tổng thể](../archive/legacy-plans/product/DEEPLINGO_MASTER_PLAN.md). Với M1, file này
thắng [kế hoạch video](../archive/legacy-plans/product/VIDEO_LEARNING_PLAN.md) khi hai file khác nhau. Tiến độ ghi ở [STATUS](STATUS.md), không ghi ở đây.

## 1. Kết quả cần đạt

Người học mở một video, chọn một **vùng học** (vài câu liền nhau theo ranh giới segment, thường 30–120 giây). Trong
cùng màn hình, họ được companion giúp, luyện Dictation hoặc Shadowing, có thể làm vài câu hỏi hiểu vùng, rồi kết
thúc với một tóm tắt ngắn. Lần sau họ tiếp tục đúng vị trí cũ. Bên ngoài video có **Ôn nhanh**: một lô MCQ nghĩa
từ, chạy theo lịch FSRS, người học không phải chọn từng từ.

**Ngoài M1:** IELTS/HSK, bài viết, Flutter, curriculum, nhắc chủ động, realtime, Evidence từ hội thoại/Shadowing,
sửa công thức mastery.

## 2. Quyết định đã chốt

| # | Quyết định |
|---|---|
| Q1 Thu hẹp | Trên web: video Practice Cloze/Dictation và thẻ kế hoạch học **không nhận phiên mới**; màn hình tiến bộ theo mastery **chỉ ẩn**. Curriculum ADR-019, G5/G6/G7 (ADR-022/023) **hoãn triển khai**; ADR vẫn còn hiệu lực. Phiên đang dở vẫn hoàn tất theo chính sách cũ. Không xóa dữ liệu. |
| Q2 Web trước | Flutter ngừng phát triển tính năng mới tới hết M2. Backend chỉ **thêm** API. Mọi endpoint và hành vi Flutter đang dùng vẫn hoạt động, kể cả việc tạo phiên mà web đã ẩn. |
| Q3 FSRS, không mastery | Luồng M1 chỉ ghi ReviewState qua MCQ đã chấm (mục 4.4). Luồng M1 không ghi và không đọc ConceptMastery hay LearnerSkillState. Phạm vi là **luồng mới**: phiên cũ có thể vẫn cập nhật mastery. |
| Q4 Quy trình | Duyệt theo mốc. Mỗi lát (mục 6) không cần một vòng duyệt riêng, trừ khi đổi invariant, ADR, chính sách đánh giá hoặc môi trường live. Migration mới vẫn cần được nêu rõ trong lát của nó. Tiến độ ghi ở một nơi là STATUS. |

## 3. Phiên mẫu

Mở video từ Thư viện (có nút "Tiếp tục 08:40") → chọn vùng trên transcript → xem → hỏi companion về câu khó
(tra nghĩa ngay trong chat) → companion gợi ý "Nghe chép câu này?" → mở Dictation trong panel → đóng, player
quay về đúng chỗ → Shadowing câu đó → companion hỏi về trải nghiệm tương tự → người học trả lời → kết thúc:
"Bạn luyện 08:40–09:05, nghe chép 2 câu (1 lần mở transcript), nói theo 1 câu; lần sau: vùng 09:05–10:10". Bước
nào cũng có thể bỏ qua.

## 4. Năm phần

### 4.1 Workspace và vùng học (content + learning, web)
- Một màn hình: player, transcript, panel có 4 tab (Companion · Dictation · Shadowing · Câu hỏi). Đổi tab không reset player.
- Vùng học = khoảng `[segment_start, segment_end]` của một phiên bản transcript; backend kiểm tra quyền qua Library → video → transcript.
- Chuẩn bị nội dung **theo vùng khi được chọn**, thay cho "20 segment đầu" (A21). Tái sử dụng pipeline preparation với tham số khoảng segment. Kết quả được dùng chung giữa người học. Có ba khóa idempotent khác nhau:
  - **Vùng nguồn:** (video, phiên bản transcript, khoảng segment).
  - **Nội dung chuẩn bị:** khóa vùng nguồn + ngôn ngữ hỗ trợ + phiên bản preparation.
  - **Câu hỏi hiểu vùng:** khóa nội dung chuẩn bị + phiên bản generation và validation.

  Nếu cần đổi intent, lease hoặc retry thì tách thành việc reliability riêng.
- Xem, Dictation và Shadowing chỉ cần transcript có timing.
- Tra nghĩa cần đoạn nguồn đáng tin và từ điển. Không phải chờ chuẩn bị xong cả vùng.
- Ôn nhanh không phụ thuộc vùng đang mở. Chỉ cần mỗi câu hỏi có đủ dữ liệu và đã được kiểm tra.
- Lưu vị trí xem theo từng Library item. Hiện chưa có dữ liệu này, nên cần một migration forward-only nhỏ.

### 4.2 Companion theo vùng (learning)
- Ngữ cảnh gồm transcript của vùng ± 1 segment, thay cho `_excerpt` đầu video, cộng tối đa 5 sự kiện luyện gần nhất do server quan sát (mục 4.5).
- Có hai công cụ, tối đa 1 lần gọi mỗi lượt. `lookup_word` đã có. `suggest_tool(kind, segment)` chỉ trả một thẻ; client mở công cụ sau khi người học bấm. Cả hai nằm trong giới hạn ADR-021: chỉ đọc hoặc đề xuất, không ghi learner state.
- Prompt mới có version và contract test. Lỗi hoặc vượt ngân sách thì trả một lượt thường. Lời người học nói không tự trở thành bài kiểm tra.

### 4.3 Ôn nhanh (review + learning, web)
- Mỗi lô 10 câu, tối đa 20, được dựng sẵn trước khi hiện câu đầu. Không gọi LLM trên đường tương tác. Lô lấy thẻ `concept_to_meaning` đến hạn trước, sau đó tới mục mới. Mục mới là từ đã lưu, từ đã tra trong workspace hoặc qua `lookup_word`, và phải có nghĩa từ điển.
- Câu hỏi: "chọn nghĩa" và "chọn nghĩa trong câu". Câu ngữ cảnh lấy từ occurrence thật hoặc ExampleSentence có nhãn nguồn. Đáp án đúng là nghĩa từ điển.
- Đáp án nhiễu lấy từ nghĩa từ điển của Concept khác, cùng ngôn ngữ đích và ngôn ngữ hỗ trợ. Ưu tiên cùng từ loại. **Loại các nghĩa khác của cùng headword.** Không đủ 3 phương án tốt thì bỏ câu đó, không ép đủ số lượng.
- Thao tác: chọn đáp án → thấy đúng/sai và nghĩa đúng → sang câu tiếp. Nút **Không nhớ** tính như trả lời sai. Nút **Bỏ mục này** chỉ loại mục khỏi Ôn nhanh; không đánh dấu known, không đổi mastery. Nút **Xem ngữ cảnh** mở câu nguồn.
- "Câu hỏi" trong workspace (hiểu vùng) là **luồng khác**: sinh bằng LLM một lần cho mỗi vùng, có validator và cache chung. Đây chỉ là luyện tập, không cập nhật FSRS hay mastery.

### 4.4 Chính sách áp dụng kết quả Ôn nhanh (assessment + review)
- Đường đi: MCQ → Attempt (UUID bền, ADR-009) → Assessment tất định → Evidence `recognition` → chính sách `quick_review_v1` → một commit atomic.
- Commit chỉ có `review_transition`. **Khóa `mastery` phải bị bỏ hẳn khỏi payload, không gửi `null`.** Lý do: JSON `null` không phải SQL `NULL` trong `v_mastery is not null` của RPC [031](../../backend/supabase/migrations/031_assessment_application_transaction.sql). `skill_states` để rỗng. Dùng lại RPC hiện có.
- Ôn nhanh dùng `goal.origin = 'quick_review'`. Muốn tạo thẻ mới thì cần migration forward-only mở rộng danh sách origin trong `apply_first_video_learning_assessment`, theo đúng mẫu migration ADR-020.
- **Quy tắc lượt ôn:** câu hỏi chỉ được cấp như một lượt ôn khi thẻ đang đến hạn, hoặc chưa tồn tại (thẻ mới). Lúc cấp, câu hỏi ghi lại `source_review_state_version`; trường này đã có trong materialization của review. Một Attempt chỉ cập nhật FSRS khi phiên bản ReviewState lúc áp dụng **bằng đúng** phiên bản đó. Với thẻ mới, điều kiện là thẻ vẫn chưa tồn tại. Nếu sau khi retry CAS và đọc lại mà phiên bản đã khác, Attempt chỉ được tính là luyện thêm. Tuyệt đối không áp dụng lên phiên bản mới. Hiện tại đường áp dụng dùng `state.version` vừa đọc lại ([evidence_application.py:438](../../backend/app/modules/assessment/application/evidence_application.py)), nên quy tắc này là thay đổi bắt buộc. Muốn ôn tiếp thì phải được cấp một câu hỏi mới.
- Còn một việc phải chốt ở bước thiết kế đầu của lát S5: dùng một session trộn thẻ đến hạn và thẻ mới, hay hai loại session. Ràng buộc hiện tại: RPC tạo thẻ mới yêu cầu `review_origin = false`.
- Các chỗ đang đọc mastery và cách xử lý:
  - `learner/domain/relevance.py`: bộ chọn của M1 không dùng.
  - `my_words` (`mastery_overall`): web ẩn.
  - `mastery_summary` (màn hình tiến bộ): web ẩn.
  - `planner` và `candidate_scoring`: chỉ còn phục vụ phiên cũ và Flutter.
  - `study_plan` và prompt companion: prompt M1 không đưa mastery vào.
  - Danh sách này được rà lại bằng grep ở lát S5.

### 4.5 Nhật ký luyện (learning)
- Chỉ ghi những sự kiện được dùng ở lượt hoặc phiên sau: mở vùng, kết quả Dictation, Shadowing xong, trả lời câu hỏi hiểu vùng, tra từ.
- Mỗi sự kiện ghi rõ nguồn gốc: `observed` (server thấy hoặc tự tính lại) hay `inferred` (model tóm tắt). Agent chỉ được coi `inferred` là giả thuyết.
- Kết quả Dictation do server tính lại từ văn bản người học gõ so với transcript; điểm do client gửi bị bỏ qua. Chỉ lưu tóm tắt khác biệt, không lưu audio.
- Chống trùng bằng UUID từ client. Giữ 90 ngày. Nằm trong luồng xuất và xóa dữ liệu của người học. Không tạo Attempt, Evidence, mastery hay FSRS.
- Schema chốt ở lát S4. Không mặc định một bảng chứa mọi thứ.

## 5. Nghiệm thu

**Ôn nhanh và FSRS** (test tự động, có test chạy trên DB phát triển khi đụng RPC):

| Tình huống | Kết quả |
|---|---|
| Gửi lại cùng Attempt do mất mạng | `reused`, không có transition thứ hai |
| Hai tab trả lời cùng một thẻ đến hạn | Chỉ một transition. Attempt còn lại thành luyện thêm, vì phiên bản thẻ đã đổi |
| Tab cũ trả lời sau khi thẻ đã đổi phiên bản và lại đến hạn | Không cập nhật FSRS. Muốn ôn phải được cấp lượt mới |
| Sai → xem đáp án → phiên mới trước hạn → đúng | Chỉ luyện thêm |
| Sai → tới hạn học lại → trả lời | Một transition theo trạng thái học lại của FSRS |
| Mở lại câu cũ sau khi thẻ đã đổi phiên bản | Không tạo lượt ôn mới |
| Payload Ôn nhanh | Không có khóa `mastery`. Concept mastery và skill state không đổi |
| Thẻ mới với origin `quick_review` | Tạo đúng một ReviewState. Origin không được phép thì trả conflict |
| Lô 10 câu | Câu đầu hiện p95 ≤ 1 s sau khi bấm. Sang câu tiếp ≤ 300 ms. Không có lời gọi LLM |
| Người duyệt chấm 50 câu mẫu (EN và ZH) | ≤ 5% câu mơ hồ hoặc có đáp án nhiễu tồi |

**Workspace và companion:**
- Wrong-owner qua toàn chuỗi Library → video → vùng → session → activity bị từ chối.
- Chọn được vùng ở cuối video dài hơn 20 segment.
- Đóng công cụ thì player quay đúng vị trí. Tải lại trang thì tiếp tục được.
- Provider lỗi: vẫn xem được video và vẫn dùng được Dictation.
- Bộ eval companion 40 kịch bản (có cả tiêm lệnh và ID giả): ≥ 90% lượt đúng nguồn, 0 vi phạm cứng, lượt chat p95 ≤ 4 s (nền hiện tại 3,1 s).
- Luồng M1 không ghi mastery, skill hay Evidence ngoài Ôn nhanh (có test).

**Flutter:** test hợp đồng cho các endpoint Flutter đang dùng vẫn xanh. `flutter test` chạy trước mỗi deploy backend của M1.

**Pilot (kết thúc M1):**
- ≥ 6 người học, mỗi người ≥ 3 phiên trong 2 tuần.
- ≥ 70% phiên tự đi hết mà không cần hỗ trợ thao tác. "Đi hết" nghĩa là: chọn vùng → ít nhất 1 công cụ hoặc 3 lượt companion → tóm tắt.
- ≥ 3 video tiếng Trung chạy hết luồng.
- Chi phí đo theo vùng mới và theo phiên. Trần tạm là 0,03 USD cho mỗi phiên văn bản, chưa tính speech. Trần chuẩn bị một vùng được chốt một lần, sau khi đo 10 vùng đầu và trước khi mời người học.

## 6. Thứ tự thực hiện (mỗi lát một task, xuyên backend → web → test)

S1 workspace, vùng học, vị trí xem → S2 chuẩn bị theo vùng → S3 companion theo vùng + `suggest_tool` → S4 nhật ký
luyện + nối Dictation/Shadowing → S5 Ôn nhanh + chính sách `quick_review_v1` → S6 câu hỏi hiểu vùng → S7 pilot.
Hộp thời gian đề xuất cho M1 là 6 tuần. Quá hạn thì cắt bớt S6 trước, không kéo dài mốc.
