# DeepLingo — Product Requirements Document (PRD)

| | |
|---|---|
| **Trạng thái** | Bản nháp v0.2 để chủ dự án duyệt. Chưa phải tài liệu đã được phê duyệt. |
| **Chủ sở hữu sản phẩm** | Chủ dự án (owner) |
| **Cập nhật** | 2026-10-29 |
| **Đối chiếu với code** | nhánh `main` tại `ceb5646`, sau L1–L4 |
| **Người đọc** | Chủ dự án, người thiết kế, lập trình viên, các agent |

Tài liệu này trả lời ba câu hỏi: **DeepLingo là gì và để làm gì**, **đã làm được đến đâu**, và **cần làm tiếp như thế nào**.
Nó không thay thế hai tài liệu khác: [STATUS.md](STATUS.md) ghi tình trạng kỹ thuật và bằng chứng kiểm thử;
[AGENTS.md](../../AGENTS.md) ghi quy tắc làm việc của agent (an toàn, phê duyệt, cách báo cáo, lệnh kiểm tra).

**Cách đọc nhãn.** Mỗi nội dung quan trọng mang một nhãn:

| Nhãn | Nghĩa | Agent được làm gì |
|---|---|---|
| **Đã chốt** | Chủ dự án đã quyết định | Làm theo, trong phạm vi việc được giao |
| **Hiện có** | Hành vi đang có trong code, không có nghĩa là thiết kế cuối cùng | Dùng để hiểu hệ thống; không suy ra rằng nó đã được duyệt lại |
| **Đề xuất** | Hướng để chủ dự án xem xét | Không tự triển khai |
| **Cần chốt** | Chưa có quyết định | Hỏi chủ dự án trước khi làm phần phụ thuộc vào nó |

Việc tạo tài liệu này không tự phê duyệt bất kỳ quy tắc học tập, ngưỡng hay thiết kế mới nào. Dòng nào chủ dự án chưa sửa
hoặc xác nhận thì không được coi là đã đồng ý.

---

## 1. Tóm tắt

DeepLingo giúp người học ngoại ngữ **dùng được** những gì họ học, bắt đầu từ nội dung thật mà họ thích (trước hết là video YouTube).
Người học xem video, tìm hiểu từ trong ngữ cảnh, chọn từ muốn học, rồi **nói** với một người đồng hành AI (companion) để dùng chính những từ đó.
Hệ thống ghi nhận bằng chứng người học thực sự dùng từ (có hỗ trợ hay độc lập) và cho họ thấy tiến bộ.

- **Hiện có:** vòng học khép kín *video → từ → nói → bằng chứng → tiến bộ* đã chạy trên môi trường development, trên web, cho tiếng Anh và tiếng Trung (L1–L4).
- **Chưa kiểm chứng:** chưa có người học thật dùng; giọng nói mới thử bằng giọng tổng hợp; chưa đo hiệu quả học tập.
- **Đề xuất tiếp theo:** kiểm chứng với người học thật (pilot), rồi mở rộng (ôn từ video, IELTS/HSK, ngữ pháp, app).
- **Cần bạn quyết:** phạm vi và ngân sách pilot, các câu hỏi ở mục 14.

## 2. Vấn đề và cơ hội

**Vấn đề.** Người học đã có nền tảng cơ bản thường *hiểu* khá hơn *nói*. Các ứng dụng từ vựng rời rạc dạy từ ngoài ngữ cảnh; xem video thì
học thụ động. Khoảng cách từ "biết nghĩa một từ" đến "tự dùng từ đó khi nói" ít được hỗ trợ và hầu như không được đo.

**Cơ hội.** Nội dung thật (video) cung cấp ngữ cảnh miễn phí; mô hình giọng nói thời gian thực cho phép luyện nói tự nhiên;
bằng chứng dùng từ có thể được rút ra và kiểm tra thay vì chỉ đếm số từ đã lưu hay số câu đúng.

**Cách tiếp cận (Đã chốt):** học từ nội dung thật → chọn từ → *dùng khi nói* → ghi nhận bằng chứng → ôn và quay lại.

## 3. Mục tiêu và ngoài phạm vi

### 3.1. Mục tiêu sản phẩm (Đã chốt)
1. Gắn kiến thức với ngữ cảnh thật thay vì các mục rời rạc.
2. Rút ngắn khoảng cách từ hiểu một từ đến tự dùng nó khi nói.
3. Companion gợi mở và hỗ trợ vừa đủ để người học có cơ hội nói.
4. Người học thấy mình đang luyện gì và bằng chứng nào dẫn đến thay đổi tiến bộ.
5. Mọi kết quả đều giải thích được, kiểm tra được và có thể phát triển từng phần.

### 3.2. Ngoài phạm vi hiện tại
- Điểm hoặc nhãn trình độ chính thức (CEFR, IELTS, HSK) cho người học: **hoãn** đến khi có nghiên cứu hiệu chuẩn (Đã chốt).
- Luyện đề IELTS/HSK hoàn chỉnh: hướng dài hạn, chưa có đặc tả nội dung hay chấm điểm.
- Hệ đánh giá ngữ pháp riêng: chưa có.
- Các nguồn nội dung ngoài YouTube: chưa có đặc tả.
- Ngôn ngữ ngoài tiếng Anh và tiếng Trung.

## 4. Người dùng mục tiêu

**Đã chốt:** người học đã có kiến thức cơ bản, muốn hiểu và dùng ngoại ngữ tốt hơn; hai ngôn ngữ đầu tiên là tiếng Anh (`en`) và tiếng Trung (`zh`);
ngôn ngữ giải thích là tiếng Việt hoặc ngôn ngữ khác trong hồ sơ.

| Nhóm giả định (Đề xuất, cần xác nhận bằng nghiên cứu người dùng) | Nhu cầu chính |
|---|---|
| Người đi làm/sinh viên Việt Nam học tiếng Anh ở mức trung cấp thấp | Nói tự tin hơn; học từ nội dung họ đã xem |
| Người học tiếng Trung ở mức HSK 2–3 | Dùng từ vựng đã học trong hội thoại; nội dung có transcript đáng tin |

Chủ dự án là người học đầu tiên (từng ghi nhận trình độ tiếng Anh B1, tiếng Trung HSK 2–3; **cần xác nhận còn đúng**).
**Cần chốt:** tiêu chí cụ thể của "đã có kiến thức cơ bản", nhóm người dùng đầu tiên, và điều kiện đưa một tính năng web sang app.

## 5. Chỉ số thành công (Đề xuất, chưa phải KPI đã duyệt)

Chưa đặt mục tiêu phần trăm. Mọi ngưỡng cần dữ liệu thật và sự duyệt của chủ dự án.

| Câu hỏi | Chỉ số có thể dùng | Giới hạn diễn giải |
|---|---|---|
| Người học có dùng từ đã chọn khi nói không? | Số từ có sự kiện dùng đúng (có hỗ trợ / độc lập) trên số từ đã chọn | Không đếm chỉ vì từ xuất hiện trong lời nói |
| Có giảm phụ thuộc hỗ trợ không? | Tỷ lệ dùng độc lập so với có hỗ trợ theo thời gian | Cần tách chủ đề và độ khó |
| Có nhớ lâu không? | Dùng lại đúng cách nhiều ngày | Một lần đúng không chứng minh nhớ bền |
| Vòng học có dễ dùng không? | Tỷ lệ hoàn thành từng bước (lưu từ → chọn → nói → xem kết quả), lỗi, độ trễ | Hoàn thành giao diện không đồng nghĩa học hiệu quả |
| Phân tích có đáng tin không? | Đối chiếu mẫu với người chấm | Chưa có nghiên cứu hiệu chuẩn |
| Chi phí có bền không? | Chi phí AI trung bình mỗi phiên nói | Chưa có ngân sách chính thức |

## 6. Nguyên tắc sản phẩm

1. **Dùng quan trọng hơn nhận biết.** Tiến bộ được tính từ bằng chứng người học *dùng* từ, không chỉ số từ đã lưu hay số phút xem.
2. **Bằng chứng giải thích được.** Mọi thay đổi bậc từ có sự kiện dẫn xuất kèm lý do; chỉ nhắc tên từ, dùng sai nghĩa hay lặp lại câu mẫu của companion không tính.
3. **Ước tính, không phải điểm.** Độ phủ từ vựng của video và bậc từ là ước tính; hệ thống không tuyên bố điểm IELTS/HSK/CEFR hay trình độ tổng thể.
4. **Máy chủ là nguồn sự thật.** Client chỉ gửi lựa chọn của người học; không bao giờ tự ghi điểm, bậc hay đáp án chuẩn.
5. **Riêng tư theo mặc định.** Không lưu audio; văn bản lời nói chỉ giữ tạm để phân tích; người học đồng ý riêng cho từng phiên nói.
6. **Người học kiểm soát.** Giới hạn từ mới mỗi ngày do người học đặt; từ vượt trình độ chỉ cảnh báo, không chặn.

## 7. Hành trình người học

```mermaid
flowchart LR
    A["Thêm/chọn video"] --> B["Xem và hiểu ngữ cảnh"]
    B --> C["Tra nghĩa, lưu từ muốn học"]
    C --> D["Chọn từ cho buổi nói"]
    D --> E["Đồng ý xử lý giọng nói"]
    E --> F["Nói với companion"]
    F --> G["Phân tích sau phiên"]
    G --> H["Xem kết quả và tiến bộ"]
    H --> I["Ôn hoặc luyện tiếp"]
    I --> B
```

**Ví dụ.** Người học xem video du lịch, gặp một cụm từ muốn dùng, mở nghĩa trong câu và lưu nó. Họ chọn cụm từ cho một cuộc trò chuyện về video.
Companion hỏi để họ kể trải nghiệm của mình và gợi ý cách mở câu khi cần. Sau buổi nói, hệ thống phân biệt dùng đúng *có hỗ trợ* với dùng đúng *độc lập*;
chỉ lặp lại câu mẫu thì không được ghi nhận. Người học xem kết quả và tiếp tục luyện.

Người học không bắt buộc đi hết các bước trong một lần; họ có thể quay lại video, quản lý từ riêng hoặc luyện nói với từ đã lưu.

## 8. Yêu cầu chức năng

Mỗi chức năng dưới đây có cùng một khung: **Mục đích** (user story) → **Luồng** → **Quy tắc** → **Trường hợp lỗi và biên** → **Ngoài phạm vi** → **Trạng thái** → **Cần chốt**, và một dòng **Bạn duyệt** để bạn đánh dấu.
Các con số nêu ở đây là giá trị mặc định đang có trong code (có thể đổi bằng cấu hình môi trường); khi code đổi thì con số trong code là đúng.
Trạng thái: *Dev* = đã chạy trên môi trường development với tài khoản dùng một lần, chưa có người học thật (xem mục 10); *Hiện có* = còn trong code, chưa được duyệt lại; *Đề xuất* = chưa làm; *Hoãn* = đã quyết định để sau.

**Tiến độ duyệt:** nhóm 8.1 (FR-1.1 đến FR-1.5) đã duyệt ngày 2026-10-29. Các nhóm còn lại chưa duyệt. Dòng "Bạn duyệt" có ☑ nghĩa chủ dự án đã giữ nguyên; ☐ nghĩa chưa duyệt.

### 8.0. Danh mục

| ID | Chức năng | Trạng thái |
|---|---|---|
| FR-1.1 | Thêm video vào thư viện | Dev |
| FR-1.2 | Xem video, vùng học và tiếp tục xem | Dev |
| FR-1.3 | Tra nghĩa từ/cụm từ trong transcript | Dev |
| FR-1.4 | Độ phủ từ vựng và gợi ý video | Dev (tiếng Anh); tiếng Trung chưa đáng tin |
| FR-1.5 | Làm mới hồ sơ từ vựng khi transcript đổi | Dev |
| FR-2.1 | Lưu từ và quản lý trạng thái từ | Dev |
| FR-2.2 | Từ mới mỗi ngày và cảnh báo vượt trình độ | Dev |
| FR-2.3 | Danh sách có tên và nhập hàng loạt | Dev |
| FR-2.4 | Học theo video (màn "Learn from this video") | Dev |
| FR-3.1 | Chọn từ và đồng ý cho buổi nói | Dev |
| FR-3.2 | Hội thoại giọng nói với companion | Dev, Realtime tắt |
| FR-3.3 | Rút sự kiện dùng từ sau buổi nói | Dev |
| FR-3.4 | Kết quả và lịch sử nói | Dev |
| FR-4.1 | Trang Learning progress | Dev |
| FR-4.2 | Trang Home: tiếp tục học, Quick review, chuỗi ngày luyện | Hiện có |
| FR-5.1 | Quick review | Hiện có |
| FR-5.2 | Nối ôn từ video với Quick review (L5) | Đề xuất |
| FR-6.1 | Tài khoản, đăng nhập và hồ sơ ngôn ngữ | Dev |
| FR-6.2 | Xuất dữ liệu riêng | Hiện có |
| FR-7.1 | Web | Dev |
| FR-7.2 | App Flutter | Hoãn |

---

### 8.1. Nội dung video

#### FR-1.1 Thêm video vào thư viện
**Mục đích.** Là người học, tôi muốn thêm một video YouTube tôi thích để học từ chính nội dung đó.

**Luồng.**
1. Người học dán đường dẫn video vào Library.
2. Server kiểm tra, trả về ngay (HTTP 202) một mục thư viện của riêng người học, rồi xử lý ở nền: lấy transcript, sau đó chuẩn bị dữ liệu học (từ/cụm từ gắn với từng câu).
3. Dữ liệu có hai trạng thái riêng: **xử lý video** (`pending` → `processing` → `ready` / `failed`) và **chuẩn bị học** (`not_started`, `processing`, `ready`, `no_content`, `failed`).
4. Khi lỗi và lỗi đó cho phép thử lại, người học bấm thử lại (có hai nút thử lại riêng cho video và cho phần chuẩn bị học).

**Quy tắc.**
- Đường dẫn tối đa 2048 ký tự. Chỉ nguồn được hệ thống hỗ trợ (hiện là YouTube).
- Video là nội dung dùng chung; mục thư viện là liên kết riêng của người học. Thêm video đã có thì dùng lại, không gọi AI lại chỉ vì nhiều người lưu cùng video.
- Hạn mức mặc định: **5 video mới trong 24 giờ cho mỗi người**. Chỉ video *chưa ai chuẩn bị xong* mới bị tính; video đã chuẩn bị thì không. Ngoài ra có giới hạn tần suất gửi yêu cầu nhập.
- Môi trường chạy trên cloud lấy transcript bằng Gemini (vì YouTube chặn IP máy chủ), chỉ cho các ngôn ngữ đã qua đánh giá (hiện `en`, `zh`) và video không quá độ dài tối đa (mặc định 20 phút; runbook ghi môi trường development giữ 15 phút).
- Dữ liệu chuẩn bị không đáng tin tuyệt đối: transcript, nghĩa, tách từ và cấp độ đều có thể sai.

**Lỗi và biên.** Mã lỗi: `invalid_video_url`, `video_unavailable`, `transcript_unavailable`, `unsupported_content`, `processing_failed` (kèm cờ có thử lại được hay không). Hết hạn mức → 429 kèm thời gian chờ. Hệ thống bận → 503 "Content is busy". Mục của người khác → 404, không lộ dữ liệu.

**Ngoài phạm vi.** Tải tệp lên, nguồn ngoài YouTube, sửa transcript thủ công.

**Trạng thái.** Dev. **Đã chốt (2026-10-29):** giữ hạn mức 5 video mới/24 giờ. **Cần chốt.** Chính sách nguồn nội dung và giấy phép (Q8).

**Bạn duyệt (2026-10-29):** ☑ Giữ

#### FR-1.2 Xem video, vùng học và tiếp tục xem
**Mục đích.** Là người học, tôi muốn xem video cùng transcript và lần sau tiếp tục đúng chỗ.

**Luồng.**
1. Từ Library hoặc Home ("Continue watching"), người học mở video: player YouTube nhúng và transcript theo từng câu.
2. Có thể chọn một **vùng học** (khoảng câu liên tiếp của transcript).
3. Vị trí xem được lưu tự động; lần sau hiện thông báo tiếp tục từ vị trí đã lưu.

**Quy tắc.**
- Server giới hạn vị trí trong độ dài video. Vị trí xem **không phải** bằng chứng học hay dấu hoàn thành.
- Vùng học là khoảng câu của transcript hiện tại của video thuộc thư viện người học.
- Giới hạn tần suất lưu: vị trí 720 lần/giờ, vùng học 120 lần/giờ cho mỗi người.
- Home có thẻ "Continue learning" dựa trên không gian làm việc được lưu gần nhất của video đã sẵn sàng.

**Lỗi và biên.** Quá tần suất lưu → 429. Video của người khác → 404.

**Ngoài phạm vi.** Đánh dấu "đã xem xong", chấm điểm việc xem.

**Trạng thái.** Dev (đã kiểm tra phát video thật và lưu vị trí khi thử L1). **Cần chốt.** Không.

**Bạn duyệt (2026-10-29):** ☑ Giữ

#### FR-1.3 Tra nghĩa từ/cụm từ trong transcript
**Mục đích.** Là người học, tôi muốn chạm vào một từ hoặc cụm từ trong câu và hiểu nghĩa của nó *trong câu đó*.

**Luồng.**
1. Người học chạm hoặc chọn một đoạn chữ trong transcript.
2. Server nhận vị trí chọn theo **số ký tự Unicode (code point)** trong câu, mở rộng vùng chọn ra đơn vị từ điển dài nhất chứa nó (từ hoặc cụm).
3. Giao diện hiện: từ gốc, cách đọc, từ loại, nghĩa trong ngôn ngữ hỗ trợ, ghi chú ngắn, cấp độ, nguồn từ điển kèm giấy phép, và nút lưu từ (FR-2.1).
4. Với từ đã được chuẩn bị sẵn trong nội dung, người học mở "Concept sheet" của đúng lần xuất hiện đó.

**Quy tắc.**
- **Nghĩa lấy từ từ điển.** Mô hình chỉ chọn một nghĩa (`sense_id`) trong số nghĩa được đưa ra rồi diễn đạt sang ngôn ngữ hỗ trợ. Nhãn nguồn nghĩa: `translated_from_sense` (từ điển + dịch), `ai_unverified` (không có mục từ điển, AI tự giải thích, chưa kiểm chứng), `dictionary_only` (mô hình không khả dụng, chỉ có chú giải từ điển), `unavailable`.
- Client không tự đặt nghĩa chuẩn; server tự lấy câu từ transcript tin cậy và vị trí chọn.
- Tra nghĩa **không ghi** trạng thái học. Một từ tra ra đúng một nghĩa còn được ghi nhận ở nền thành *ứng viên cho Quick review* (có hạn).
- Giới hạn: 120 lượt tra/giờ cho mỗi người. Có thêm tra từ điển thủ công theo từ khóa (tối đa 80 ký tự) và xem/tạo câu ví dụ cho từ đã lưu (20 lượt/giờ).

**Lỗi và biên.** Một mặt chữ nhiều nghĩa phải gắn đúng nghĩa; nguồn không hợp lệ hoặc đã đổi → báo lỗi chứ không gắn nhầm. Quá tần suất → 429. Dịch vụ lỗi → 503 "Lookup is temporarily unavailable".

**Ngoài phạm vi.** Dịch cả câu, giải thích ngữ pháp.

**Trạng thái.** Dev. **Đã chốt (2026-10-29):** nghĩa do AI tự giải thích (không có trong từ điển) được hiện kèm nhãn "chưa kiểm chứng". Giao diện hiện đã làm vậy ("AI explanation, not checked against a dictionary"), không cần việc mới.

**Bạn duyệt (2026-10-29):** ☑ Giữ

#### FR-1.4 Độ phủ từ vựng và gợi ý video
**Mục đích.** Là người học, tôi muốn biết một video *dễ hay khó* với tôi để chọn video vừa sức.

**Luồng.** Người học khai báo trình độ (FR-2.2) → trong Library/Video detail, mỗi video đã chuẩn bị có nhãn độ phủ; có thể sắp danh sách gợi ý theo độ phù hợp. Trang chi tiết độ phủ cho biết: "bạn có thể biết X trên Y từ trong video"; cần học thêm bao nhiêu từ thường gặp nhất để chạm ngưỡng 95%; tốc độ nói (từ/phút); phân bố từ theo cấp độ; danh sách các từ thường gặp nhất mà bạn có thể chưa biết.

**Quy tắc.**
- Độ phủ là **ước tính** tỷ lệ chữ trong lời nói mà người học có thể đã quen, tính từ hồ sơ từ vựng của video, trình độ tự khai và các từ đã biết/đã nhận ra. Đây không phải phần trăm hiểu nội dung và không phải điểm năng lực.
- Nhãn: **phù hợp** (`suitable`) từ 95% trở lên; **thử thách** (`challenging`) từ 90% đến dưới 95%; **khó** (`hard`) dưới 90%.
- Gợi ý xếp video phù hợp trước (gần ngưỡng 95% đứng trước), rồi thử thách, rồi khó; video chưa có ước tính đứng cuối.
- Video chưa có hồ sơ từ vựng thì server trả 404 và giao diện nói chưa có ước tính, không trả 0%. Tốc độ nói chỉ hiện khi có từ 30 giây lời nói trở lên.
- Từ có cấp độ chỉ **suy** từ các chữ cấu thành (tiếng Trung) được đánh dấu "≈" để phân biệt với nhãn lấy trực tiếp từ nguồn; giao diện nêu tỷ lệ từ bị suy.
- Có từ không có trong từ điển thì không nói được cần học bao nhiêu từ để đạt ngưỡng.

**Lỗi và biên.** Người học chưa khai báo trình độ → giao diện nhắc khai báo ở My words để ước tính tốt hơn.

**Ngoài phạm vi.** Dự đoán điểm hiểu, xếp hạng người học.

**Trạng thái.** Dev cho tiếng Anh. **Tiếng Trung chưa đáng tin:** một video HSK 1–2 được 88% cho người học HSK 2; việc tách từ và suy cấp độ tiếng Trung chưa được hiệu chuẩn.
**Đã chốt (2026-10-29):** giữ hiển thị nhãn độ phủ tiếng Trung nhưng gắn cảnh báo "ước tính tiếng Trung chưa được hiệu chuẩn". **Chưa làm:** màn độ phủ hiện chưa có cảnh báo riêng cho tiếng Trung, đây là việc mới cần giao.

**Bạn duyệt (2026-10-29):** ☑ Giữ

#### FR-1.5 Làm mới hồ sơ từ vựng khi transcript đổi
**Mục đích.** Là người học, tôi muốn độ phủ và danh sách từ luôn khớp với transcript hiện tại.

**Quy tắc.** Hồ sơ từ vựng mỗi video lưu một mã băm của văn bản và thời gian của toàn bộ transcript. Thay, thêm, bớt câu, đổi thời gian hoặc sửa ngôn ngữ của track thì hồ sơ cũ bị coi là lỗi thời và được dựng lại khi cần (trong hạn mức dựng lại hiện có). Transcript không đổi thì dùng lại kết quả từ điển. Không lưu transcript thô trong hồ sơ.

**Lỗi và biên.** Lỗi thời không bao giờ được phục vụ như dữ liệu mới. Chưa xử lý: tách từ chính xác về mặt ngữ nghĩa, hiệu chuẩn cấp độ tiếng Trung.

**Trạng thái.** Dev. **Cần chốt.** Không.

**Bạn duyệt (2026-10-29):** ☑ Giữ

---

### 8.2. Từ và kế hoạch học

#### FR-2.1 Lưu từ và quản lý trạng thái từ
**Mục đích.** Là người học, tôi muốn lưu những từ tôi muốn học vào một kế hoạch của riêng mình và tự điều khiển chúng.

**Luồng.** Lưu từ từ ba nguồn: (a) từ lần tra nghĩa trong transcript, (b) từ một lần xuất hiện đã chuẩn bị sẵn của video, (c) từ tìm trong từ điển. Từ đã lưu hiện ở My words, kèm nghĩa, cấp độ, bậc R0–R5, trạng thái và lịch ôn kế tiếp.

**Quy tắc.**
- Từ mới vào kế hoạch ở trạng thái **chờ** (`backlog`). Các trạng thái: `backlog` (chờ), `active` (đang học, có thẻ ôn), `suspended` (tạm dừng). "Đã biết" **không** phải trạng thái người học tự đặt: nó đến từ luồng kiểm tra riêng của server (known check).
- Người học có thể chủ động chuyển một từ sang `active` ngay (ngoài giới hạn mỗi ngày), tạm dừng, hoặc đưa lại về chờ; có thể xóa từ khỏi kế hoạch. Từ đã biết thì không đổi trạng thái được (409).
- Mức ưu tiên khi hệ thống chọn từ để kích hoạt: người học lưu chủ động (100) > từ tra nghĩa (50) > nhập từ danh sách (40) > gợi ý từ nội dung (10).
- Từ vượt trình độ chỉ cảnh báo, người học xác nhận để lưu tiếp (FR-2.2).
- Lưu lặp không tạo trùng và không xóa hay làm lùi bằng chứng đã có.
- Khi lưu từ trong ngữ cảnh một video, từ được liên kết riêng với video đó (FR-2.4).

**Lỗi và biên.** Nguồn lưu không hợp lệ hoặc đã đổi → báo lỗi, không gắn nhầm. Xóa từ không xóa Concept hay video dùng chung.

**Ngoài phạm vi.** Tự gán "đã biết"; gộp các nghĩa khác nhau của cùng mặt chữ.

**Trạng thái.** Dev. **Cần chốt.** Q3 (kích hoạt thủ công có nằm ngoài giới hạn ngày không).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-2.2 Từ mới mỗi ngày và cảnh báo vượt trình độ
**Mục đích.** Là người học, tôi muốn đặt tốc độ học từ mới vừa sức và được cảnh báo (không bị chặn) khi chọn từ quá khó.

**Luồng.** Trong My words, ô "Today" cho thấy "đã bắt đầu X trên N từ mới hôm nay" và cho đổi **số từ mới mỗi ngày** cùng **trình độ tự khai**. Mỗi ngày, hệ thống chuyển từ chờ sang đang học tới hết hạn mức (luồng kích hoạt chạy trước khi dựng bộ Quick review).

**Quy tắc.**
- Mặc định **10 từ mới/ngày**, người học đổi trong khoảng **1–50**. Ngày tính theo múi giờ trong hồ sơ.
- Kích hoạt chọn từ có ưu tiên cao nhất rồi từ lưu sớm nhất. Lỗi ở bước kích hoạt không được chặn việc ôn các thẻ đã đến hạn.
- Giới hạn này **không** giới hạn tổng số từ lưu, số dòng nhập danh sách hay việc chọn từ chờ để luyện nói.
- Trình độ tự khai: tiếng Anh A1, A2, A2+, B1, B1+, B2, B2+; tiếng Trung HSK1–HSK6. Không quy đổi giữa hai thang. Trình độ tự khai hỗ trợ chọn nội dung, không phải kết quả thi hay xếp loại.
- **Cảnh báo vượt trình độ** chỉ khi cả hai nhãn đã biết và từ cao hơn trình độ tự khai hơn một bậc nguyên (ví dụ khai A2 mà từ ở B2; khai A2, từ B1 thì chưa cảnh báo). Từ chưa phân loại hoặc người học chưa khai báo thì không cảnh báo. Người học xác nhận để tiếp tục.

**Lỗi và biên.** Giá trị ngoài 1–50 bị từ chối. Múi giờ không hợp lệ thì dùng UTC.

**Trạng thái.** Dev. **Cần chốt.** Q3.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-2.3 Danh sách có tên và nhập hàng loạt
**Mục đích.** Là người học, tôi muốn nhập nhanh một danh sách từ (ví dụ từ khóa IELTS) và tổ chức chúng thành các danh sách riêng.

**Luồng.**
1. Tạo danh sách (tên, mô tả tùy chọn) cho ngôn ngữ đang học.
2. Dán văn bản, mỗi dòng một từ hoặc cụm, có thể kèm ghi chú nghĩa của chính mình.
3. Server phân giải từng dòng bằng từ điển và trả **báo cáo**: đã lưu, trùng, quá dài, vượt giới hạn, **mơ hồ** (nhiều nghĩa), **chưa phân giải được**, và số từ **vượt trình độ** đã khai báo (chỉ đếm, không chặn).
4. Dòng mơ hồ: người học chọn một trong các nghĩa server lưu sẵn (tối đa 15 ứng viên) hoặc bỏ dòng. Dòng chưa phân giải được giữ ở trạng thái chờ xử lý.
5. Từ đã phân giải vào kế hoạch ở trạng thái chờ với ưu tiên "nhập danh sách".

**Quy tắc.**
- Giới hạn: tên ≤60 ký tự, mô tả ≤300; một từ ≤120 ký tự, ghi chú nghĩa ≤300; **50 dòng đọc mỗi lần nhập** (client có thể chia lô, mỗi yêu cầu ≤8000 ký tự); **500 mục** (từ cộng dòng chờ) mỗi danh sách; **50 danh sách** mỗi người. Tên danh sách không trùng trong cùng người.
- Ghi chú của người học **không** thành nghĩa chuẩn; dòng không có mục từ điển không tự thành từ.
- Danh sách và nhập hàng loạt không tự kích hoạt từ, không tạo điểm.
- Xóa danh sách **không** xóa các từ đã lưu hay mục tiêu học.

**Lỗi và biên.** `language_not_learned`, `invalid_list_name`, `too_many_lists`, `list_name_taken`, `list_full`, `sense_not_offered`; danh sách của người khác → 404.

**Ngoài phạm vi.** Danh sách dùng chung giữa người học; nhập tệp CSV; danh sách "dự đoán đề IELTS" của bên thứ ba (là tài liệu không chính thức: đề xuất tự soạn bộ chủ đề và cho người học tự nhập riêng tư).

**Trạng thái.** Dev. **Cần chốt.** Nguồn chủ đề IELTS/HSK (Q5, Q8).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-2.4 Học theo video (màn "Learn from this video")
**Mục đích.** Là người học, tôi muốn một nơi gom bốn bước *xem → chọn từ → nói → xem tiến bộ* cho đúng video đang học.

**Luồng (một trang, bốn mục).**
1. **Watch and notice words:** nút mở trình xem video và transcript.
2. **Choose words from the video:** danh sách từ/cụm gợi ý lấy từ các lần xuất hiện đã chuẩn bị (nút "Show more words" thêm 12 mục mỗi lần bấm); mở nghĩa rồi lưu.
3. **Speak with your words:** liên kết sang chọn từ để nói (FR-3.1), chỉ bật khi đủ điều kiện.
4. **Your word progress:** các từ đã lưu từ video này, kèm trạng thái và bậc hiện tại; hiện kết quả phân tích của buổi nói vừa xong.

**Quy tắc.**
- Mục 2 chỉ hiện khi transcript đã chuẩn bị xong. Nút nói chỉ bật khi: có ít nhất một từ đã lưu của video này (chờ hoặc đang học), phần học của video ở trạng thái `ready`, và ngôn ngữ trong hồ sơ khớp ngôn ngữ video; nếu lệch thì dẫn tới màn chọn ngôn ngữ.
- Từ lưu ở đây được liên kết riêng với **video của người học** (một từ có thể gắn nhiều video). Lưu lặp không tạo liên kết trùng. Xóa từ hoặc xóa video thì xóa liên kết riêng, **không** xóa nội dung dùng chung.
- Xem và lưu từ **không** cộng điểm dùng từ. "Tiến bộ" ở đây là giai đoạn hiện tại của từ qua mọi luyện tập, không phải điểm hoàn thành video.
- Quay lại trang sau buổi nói thì tải lại bậc từ từ server.

**Lỗi và biên.** Video không mở được từ thư viện → màn "Video unavailable" kèm nút thử lại và liên kết về Library. Mỗi mục có trạng thái đang tải, lỗi kèm nút thử lại riêng (từ trong ngữ cảnh, từ đã lưu, hồ sơ, tiến bộ).

**Trạng thái.** Dev. **Cần chốt.** Không.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

---

### 8.3. Luyện nói với companion

#### FR-3.1 Chọn từ và đồng ý cho buổi nói
**Mục đích.** Là người học, tôi muốn chọn chính xác những từ tôi muốn dùng khi nói và biết dữ liệu nào được xử lý.

**Luồng.**
1. Vào từ trang Học theo video hoặc từ My words. Giao diện liệt kê các từ đủ điều kiện.
2. Người học chọn **1 đến 12 từ**.
3. Người học đánh dấu đồng ý xử lý micro và văn bản tạm của phiên này.
4. Bấm bắt đầu: kết nối phiên nói (FR-3.2). Có nút "Choose other words" để chọn lại.

**Quy tắc.**
- Từ đủ điều kiện: đã lưu, **cùng ngôn ngữ** người học đang học, trạng thái **chờ hoặc đang học**. Từ tạm dừng, từ đã biết, từ ngôn ngữ khác bị loại. Từ ngữ cảnh video: chỉ từ liên kết với chính video đó.
- Từ chờ vẫn nói được. Chọn hay nói một từ **không** kích hoạt từ vào lịch ôn, không đánh dấu đã biết và không đổi lịch ôn.
- Chọn lại từ, đổi video hoặc rời màn hình thì **mất đồng ý cũ**; phiên mới cần đồng ý mới. Đồng ý cũ không tự suy ra cho ngữ cảnh khác. Đồng ý cho phân tích tạm không đồng nghĩa cho lưu bản ghi nghe lại hay thu thập mẫu hiệu chuẩn.
- Server tự kiểm tra lại mọi ID: quyền sở hữu, ngôn ngữ, trạng thái, video. Trình duyệt gửi ID không đủ để được quyền dùng.

**Lỗi và biên.** Tải từ lỗi → thông báo và nút thử lại. Ngôn ngữ hồ sơ khác video hoặc nội dung chưa sẵn sàng → giao diện giải thích điều kiện cần làm. Đường dẫn bắt đầu không hợp lệ → thông báo.

**Ngoài phạm vi.** Chọn nhiều hơn 12 từ; luyện nói theo chủ đề không có từ.

**Trạng thái.** Dev. **Cần chốt.** Không.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-3.2 Hội thoại giọng nói với companion
**Mục đích.** Là người học, tôi muốn nói chuyện thật với một người đồng hành AI, dùng những từ tôi vừa chọn, trong một chủ đề quanh video của tôi.

**Luồng.**
1. Trình duyệt mở kết nối WebSocket; **tin nhắn đầu tiên** gửi mã xác thực (không đặt mã trong URL vì URL vào log), tiếp theo là tin nhắn bắt đầu kèm ngữ cảnh (video hoặc chủ đề), các từ đã chọn và cờ đồng ý phân tích.
2. Server kiểm tra rồi mở phiên Gemini Live; trình duyệt gửi âm thanh micro và phát âm thanh trả lời; người học thấy phụ đề và các gợi ý/sửa lỗi đã kiểm tra.
3. Kết thúc bằng nút End, hết thời gian, hoặc khi hệ thống dừng vì vi phạm chính sách.

**Quy tắc.**
- Mặc định trong code: **Realtime tắt**; khi bật chỉ dành cho danh sách người dùng được phép; tối đa **600 giây** mỗi phiên, **1800 giây** mỗi ngày mỗi người, **3 phiên đồng thời**; ngôn ngữ `en` và `zh`.
- Companion mời dùng **một từ chọn một lần**, hỏi một câu nối tiếp, đưa gợi ý hoặc khung câu khi cần, và không tự nhận một ngôn ngữ giải thích hay trình độ giả định; ngôn ngữ hỗ trợ lấy từ hồ sơ.
- Gợi ý, sửa lỗi và câu mẫu phải được phân biệt với lời người học thực sự nói. Companion **không** tuyên bố điểm IELTS/HSK/CEFR hay mức thành thạo.
- Không lưu audio. Chế độ nói theo từ đã chọn không chạy bộ ghi nhớ companion hay bước hỏi tiếp về sau.
- Hủy khi đang xin quyền micro, đổi từ, đổi video hoặc rời màn hình: dừng micro và đóng kết nối; kết quả quyền micro đến muộn không được khởi động lại phiên.
- Chi phí và hạn mức là cấu hình môi trường và ngân sách do chủ dự án duyệt, không phải cam kết thương mại.

**Lỗi và biên.** Mỗi phiên kết thúc kèm một lý do: người học bấm End hoặc rời đi (`learner_ended`, `learner_left`), hết thời gian (`time_limit`), nhà cung cấp không khả dụng hoặc đóng kết nối (`provider_unavailable`, `provider_closed`), âm thanh không hợp lệ (`invalid_audio`), hoặc vi phạm chính sách (`policy`). Đã gặp một lỗi `wrong_language` giả với lượt chỉ có dấu câu hoặc số (đã sửa).

**Ngoài phạm vi.** Chấm phát âm; thi thử; lưu bản ghi để nghe lại.

**Trạng thái.** Dev; mới thử bằng giọng tổng hợp và hai phiên ngắn mỗi vòng; chưa thử bằng giọng người thật, chưa thử micro điện thoại. **Cần chốt.** Q7 (điều kiện mở pilot, ngân sách).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-3.3 Rút sự kiện dùng từ sau buổi nói
**Mục đích.** Là người học, tôi muốn việc tôi thực sự dùng đúng một từ khi nói được ghi nhận, và chỉ khi đúng.

**Luồng.**
1. Trong phiên, server ghi nhận từ nào đã được hỗ trợ (gợi ý, câu mẫu) trước từng lượt người học.
2. Khi kết thúc (và người học đã đồng ý), văn bản cần cho phân tích được giữ **tạm tối đa 15 phút** trong một kho Redis riêng, không lưu bền; hàng đợi chỉ nhận **ID phiên**.
3. Một tác vụ nền gọi mô hình kiểm tra cách dùng từ so với nghĩa đã chọn, gắn kết quả về lượt nói thật.
4. Server kiểm tra lại đầu ra và chỉ ghi **sự kiện dẫn xuất** khi đủ bằng chứng; sau đó cập nhật bậc từ và xóa văn bản tạm.

**Quy tắc.**
- Hai loại sự kiện dùng đúng: **có hỗ trợ** (`framed_use`) và **độc lập** (`spontaneous_use`), phân biệt theo hỗ trợ mà server đã ghi nhận.
- **Không** ghi sự kiện khi: chỉ nhắc tên từ, dùng sai nghĩa, chép lại câu mẫu của companion, lời bị cắt hoặc không rõ, hoặc không đối chiếu được với lượt nói. Không có sự kiện thì cũng **không** tự coi là "sai" để hạ bậc.
- Giới hạn: tối đa 12 từ, 40 lượt người học trong một phân tích; gói dữ liệu có trần dung lượng.
- Ghi nhận được lặp lại an toàn: tác vụ trùng không gọi mô hình hay ghi sự kiện trùng; lỗi bước cập nhật bậc thử lại tối đa hai lần từ các sự kiện đã lưu, không cần mở lại văn bản hay gọi mô hình.
- Từ chờ vẫn được lên bậc nhưng **không** bị kích hoạt vào lịch ôn.
- Không dùng nội dung phân tích để chấm phát âm hay cấp chứng nhận trình độ.
- Tính năng mặc định **tắt** và yêu cầu kho Redis riêng không lưu bền; ứng dụng từ chối chạy nếu Redis được cấu hình lưu bền hoặc sao chép.

**Lỗi và biên.** Hết hạn 15 phút → trạng thái `expired`, văn bản bị bỏ, không chờ vô hạn. Không gửi được vào hàng đợi → `unavailable` ở luồng kết quả đơn.

**Ngoài phạm vi.** Lưu nguyên câu nói hay trích dẫn trong lịch sử; ghi lời nói vào companion memory.

**Trạng thái.** Dev: một ca đúng tiếng Anh (R0 lên R3), một ca chép lại lời companion tiếng Trung không ra sự kiện, ba ca tiếng Anh trong vòng học thật. **Chưa thử:** ca đúng tiếng Trung; R4 trong phiên thật. **Cần chốt.** Q2 (ngưỡng bậc).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-3.4 Kết quả và lịch sử nói
**Mục đích.** Là người học, tôi muốn thấy buổi nói vừa rồi cho kết quả gì và xem lại lịch sử.

**Luồng.** Sau khi End, giao diện thăm dò kết quả cho tới khi xong; người học thấy các từ đã chọn và từ nào được ghi nhận dùng đúng (có hỗ trợ hay độc lập). Lịch sử nằm ở trang Learning progress (FR-4.1).

**Quy tắc.**
- Trạng thái xử lý: `queued`, `processing`, `projecting`, `completed`, `failed`, `expired`; `unavailable` chỉ ở luồng kết quả của một phiên.
- **Kết quả rỗng khi `completed` nghĩa là "chưa xác nhận được lần dùng từ đáng tin cậy", không phải "toàn bộ cuộc nói sai".**
- Lịch sử chỉ đọc, phân trang theo con trỏ (mặc định 20 mục, tối đa 50), sắp giảm dần theo thời điểm rồi theo ID, lọc theo ngôn ngữ và theo video của người học.
- Chỉ trả siêu dữ liệu, các từ đã chọn và sự kiện dẫn xuất; **không** trả audio, transcript, trích dẫn, chẩn đoán mô hình hay lỗi thô của nhà cung cấp. Phản hồi có `Cache-Control: no-store`.
- Xem trạng thái hết hạn không tự ghi lại kết quả học. Video không còn khả dụng không được tạo liên kết sang video người khác.

**Lỗi và biên.** Người khác truy cập → 404; chưa đăng nhập → 401; đầu vào sai → 422.

**Ngoài phạm vi.** Phát lại lời nói, tải về bản ghi.

**Trạng thái.** Dev. **Cần chốt.** Không.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

---

### 8.4. Tiến bộ và Home

#### FR-4.1 Trang Learning progress
**Mục đích.** Là người học, tôi muốn thấy rõ mình đang ở đâu với từng từ và nên luyện gì tiếp.

**Luồng.** Trang `/learning-progress` có ba khối:
1. **Your word stages:** số từ ở mỗi bậc R0–R5 của ngôn ngữ đang xem.
2. **What to practise next:** các từ đã lưu (chờ hoặc đang học) chưa tới bậc dùng độc lập (dưới R4), kèm liên kết để luyện; số thẻ đến hạn và liên kết tới Quick review.
3. **Speaking history:** lịch sử nói (FR-3.4) có bộ lọc ngôn ngữ/video và nút tải trang cũ.

**Quy tắc.**
- Bộ lọc video **chỉ lọc lịch sử**; khối bậc từ phía trên luôn là toàn ngôn ngữ.
- Bộ lọc nằm trên địa chỉ nên giữ khi tải lại; đổi ngôn ngữ bỏ bộ lọc video cũ.
- Khi còn kết quả đang xử lý, trang đọc lại bậc từ do server trả; lịch sử **không bao giờ tự tính hay tự ghi bậc**.
- Lỗi tải hiện thành lỗi có thể thử lại, **không** biến thành "0 từ đã học". Dữ liệu đã tải nhưng làm mới lỗi thì báo "có thể cũ".
- Kết quả hoàn tất rỗng không khẳng định cuộc nói sai.
- Đường cũ `/progress` chuyển về Home.

**Ngoài phạm vi.** Điểm tổng thể hay nhãn trình độ (mục 9).

**Trạng thái.** Dev. **Cần chốt.** Không.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-4.2 Trang Home: tiếp tục học, Quick review, chuỗi ngày luyện
**Mục đích.** Là người học, tôi muốn vào ứng dụng là biết ngay nên làm gì tiếp.

**Luồng.** Home gồm: thẻ **Continue learning** (không gian làm việc video gần nhất), thẻ **Quick review**, khối **Your streak** (số ngày liên tiếp và bản đồ nhiệt 5 tuần gần nhất), danh sách **Continue watching** các video đã sẵn sàng.

**Quy tắc.**
- Chuỗi ngày và bản đồ nhiệt **tính từ các câu trả lời đã nộp (Attempt) theo ngày địa phương**; chuỗi là số ngày hoạt động liên tiếp tính đến hôm nay, hoặc đến hôm qua nếu hôm nay chưa luyện.
- Hiện **buổi nói không được tính vào chuỗi** vì buổi nói không tạo Attempt. Đây là khác biệt cần bạn quyết định, nhất là khi nói là trọng tâm sản phẩm.
- Mỗi khối có trạng thái lỗi và thử lại riêng; một khối lỗi không làm hỏng cả trang.

**Ngoài phạm vi.** Huy hiệu, điểm kinh nghiệm hay xếp hạng. (Quy tắc thiết kế web cấm vòng tròn "mastery" hoặc huy hiệu giả chỉ để trang trí.)

**Trạng thái.** Hiện có, chưa được duyệt lại. **Cần chốt.** **Q11:** chuỗi ngày có nên tính cả buổi nói không, và có giữ khái niệm chuỗi không.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

---

### 8.5. Ôn tập

#### FR-5.1 Quick review
**Mục đích.** Là người học, tôi muốn ôn nhanh vài từ đến hạn mà không phải tự chọn từng từ.

**Luồng.**
1. Từ Home hoặc `/review/quick`, hệ thống dựng sẵn một **bộ câu hỏi** (mặc định 10, tối đa 20) trước khi hiện câu đầu; không gọi mô hình trên đường tương tác.
2. Người học lần lượt chọn nghĩa đúng của từ (có thể kèm câu ngữ cảnh) rồi sang câu tiếp.
3. Có thể **bỏ một mục** khỏi Quick review.

**Quy tắc.**
- Thứ tự: **thẻ đến hạn trước** (theo FSRS), rồi từ mới gồm từ **đang học** (đã qua giới hạn ngày) và từ người học vừa tra nghĩa trong transcript (có hạn). Chỉ từ đang học mới có thẻ ôn.
- Câu hỏi "chọn nghĩa" và "chọn nghĩa trong câu". Câu ngữ cảnh lấy từ lần xuất hiện thật trong thư viện, hoặc từ câu ví dụ có nhãn nguồn. Đáp án đúng là nghĩa từ điển.
- Đáp án nhiễu lấy từ nghĩa của từ khác cùng ngôn ngữ, ưu tiên cùng từ loại, **loại các nghĩa khác của chính từ đó**. Không đủ phương án tốt thì **bỏ câu hỏi**, không ép đủ số lượng, không bịa câu hỏi không chấm được.
- Mở lại bộ đang dở thì tiếp tục đúng bộ đó. Trả lời qua một bước duy nhất; mã nộp lặp lại không chấm hai lần (gửi lại an toàn khi mất mạng).
- Trả lời đúng ghi sự kiện `recognition` (lên R1) và cập nhật lịch ôn FSRS theo quy tắc server.
- "Bỏ mục này" chỉ loại từ khỏi Quick review (có thể xem và khôi phục danh sách bỏ); **không** đánh dấu đã biết, không đổi trạng thái học.

**Lỗi và biên.** Lỗi ở bước kích hoạt từ mới không được chặn việc ôn thẻ đã đến hạn. Thiếu dữ liệu cho một từ thì từ đó bị bỏ qua trong bộ.

**Ngoài phạm vi.** Câu hỏi tự luận do AI chấm (đã gỡ); điều chỉnh công thức FSRS.

**Trạng thái.** Hiện có. **Cần chốt.** Q5 (liên quan L5).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-5.2 Nối ôn từ video với Quick review (L5)
**Mục đích (đề xuất).** Là người học, tôi muốn các từ tôi lưu từ một video được ôn lại bằng chính ngữ cảnh video đó.

**Ghi chú.** Quick review đã dùng câu từ lần xuất hiện thật trong thư viện khi có. Trước khi làm L5 phải **kiểm kê** phần này, không dựng một engine ôn thứ hai.

**Trạng thái.** Đề xuất, **chưa chốt**, không phải lệnh triển khai. **Cần chốt.** Q5.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

---

### 8.6. Tài khoản, dữ liệu và ứng dụng

#### FR-6.1 Tài khoản, đăng nhập và hồ sơ ngôn ngữ
**Mục đích.** Là người học, tôi muốn đăng nhập an toàn và đặt ngôn ngữ học của mình.

**Luồng.** Đăng nhập (có quên và đặt lại mật khẩu) → nếu hồ sơ chưa hoàn tất thì sang **Choose your languages**: chọn ngôn ngữ học (en hoặc zh) và ngôn ngữ hỗ trợ → vào Home. Có màn **Profile** (Account). Trình độ tự khai và số từ mới mỗi ngày đặt ở My words (FR-2.2).

**Quy tắc.**
- Mọi dữ liệu riêng gắn với người dùng đã xác thực; danh tính luôn lấy từ mã xác thực.
- Đăng xuất rồi đăng nhập người khác **trong cùng trang** không được thấy dữ liệu, bộ nhớ đệm hay phản hồi đến muộn của người trước.
- Hồ sơ chưa hoàn tất thì luôn đi qua luồng onboarding.
- Ngôn ngữ giải thích khác ngôn ngữ đang học.

**Ngoài phạm vi.** Đăng nhập xã hội. Xóa tài khoản tự phục vụ: tôi không thấy chức năng này trong code (**Cần chốt** cùng Q4).

**Trạng thái.** Dev. **Cần chốt.** Ngôn ngữ giao diện: nhãn hiện **chủ yếu bằng tiếng Anh, một số màn có tiếng Việt**; có thống nhất ngôn ngữ giao diện hay không (**Q12**).

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-6.2 Xuất dữ liệu riêng
**Mục đích.** Là người học, tôi muốn lấy ra dữ liệu của chính mình.

**Quy tắc.** Một yêu cầu xuất trả dữ liệu riêng của người đăng nhập: gồm liên kết từ-video, sự kiện dẫn xuất và phiên nói (không có văn bản thô, audio hay trích dẫn). Dữ liệu dùng chung (video, transcript, từ điển) không phải dữ liệu riêng nên không nằm trong đó.

**Trạng thái.** Hiện có. **Cần chốt.** Q4 (phạm vi và lưu giữ), chính sách xóa dữ liệu.

**Bạn duyệt:** ☐ Giữ ☐ Sửa: ____ ☐ Bỏ

#### FR-7.1 Web
**Mô tả.** Client chính: React + TypeScript. Các màn chính: `/onboarding`, `/home`, `/library`, `/library/videos/:id` (chi tiết), `.../watch`, `.../learn`, `/words`, `/words/lists`, `/companion/speak`, `/review/quick`, `/learning-progress`, `/account`, cùng các màn còn trong code ở mục 8.7.
**Trạng thái.** Dev. Mọi thay đổi bề mặt API phải đối chiếu danh sách cho phép trong `backend/tests/architecture`.

#### FR-7.2 App Flutter
**Mô tả.** App còn gọi các route đã gỡ (review-queue, review-sessions, skills, mastery-summary, assess) nên đã lệch hợp đồng.
**Quyết định (Đã chốt):** để sau; khi web hoàn thiện một tính năng thì cập nhật app theo từng tính năng, không sửa lẻ tẻ.
**Trạng thái.** Hoãn. **Cần chốt.** Q6.

---

### 8.7. Còn trong code, chưa được duyệt lại

Không coi chính sách cũ của các phần sau là đã duyệt; làm việc với chúng thì hỏi chủ dự án trước.

| Phần | Còn ở đâu | Ghi chú |
|---|---|---|
| Nghe chép, câu hỏi theo đoạn | route trong luồng video | Chưa nằm trong vòng học L1–L4 |
| Known check (dấu "đã biết") | `/library/videos/:id/known-check/...` | Nguồn duy nhất của trạng thái "đã biết" |
| Shadowing và JAM ("Speak for one minute") | `/library/videos/:id/shadowing`, `/speaking` | Luyện nói theo chủ đề, có từ chối bằng chứng cũ |
| Companion bằng văn bản, companion memory | `/companion`, `/companion/memory` | Memory cần chính sách đồng ý và lưu giữ riêng (Q4) |
| Luyện câu ví dụ | `/words/:conceptId/practice` | |
| Kế hoạch học hằng ngày (study plan) và việc cần làm tiếp | route API "Study Plan" và thư mục `plan` ở web | Chưa xác nhận giao diện web còn dùng |

---

## 9. Mô hình đánh giá tiến bộ

Không gộp các khái niệm sau thành một điểm:
1. **Kết quả một câu/bài** (đúng/sai).
2. **Bậc dùng một từ** R0–R5.
3. **Dấu "đã biết"** do luồng kiểm tra riêng của server.
4. **Lịch ôn** (FSRS).
5. **Trình độ tổng thể**: cần phương pháp và hiệu chuẩn riêng, chưa có.

Không suy ra mục 5 từ tổng số từ, trung bình bậc, điểm Quick review hay một buổi nói ngắn.

| Bậc | Ý nghĩa | Bằng chứng |
|---|---|---|
| R0 | Đã gặp, đang theo dõi | Chưa cần sự kiện |
| R1 | Nhận ra | `recognition` đúng |
| R2 | Nhớ lại | `recall` đúng (**hiện chưa có luồng nào tạo sự kiện này**) |
| R3 | Dùng được khi có hỗ trợ | `framed_use` đúng |
| R4 | Dùng độc lập | `spontaneous_use` đúng |
| R5 | Dùng bền | Dùng độc lập đúng ở hai ngày cách nhau ít nhất 3 ngày (hai ngữ cảnh khác nhau khi cả hai đã biết) |

Hiện có trong code: bậc có thể nhảy thẳng tới bậc của bằng chứng (R0 → R3); hai lần sai liên tiếp ở bậc đó hoặc thấp hơn thì hạ một bậc;
một lần dùng độc lập sai đưa R5 về R4. Các ngưỡng này là đề xuất chưa được hiệu chuẩn (chính code cũng ghi vậy); giữ hay đổi là quyết định của chủ dự án (Q2).
Một từ có thể đang ở `backlog` mà đã R3: hợp lệ.

**Thang trình độ (Đã chốt):** CEFR cho tiếng Anh, HSK cho tiếng Trung; code không quy đổi giữa hai thang. Mọi nhãn CEFR hiển thị cho người học hoãn đến khi nghiên cứu hiệu chuẩn đạt.
IELTS/HSK chỉ là chế độ luyện tập, không bao giờ hiện như điểm thi chính thức. **Cần chốt:** quyết định hoãn áp dụng tới đâu, vì code hiện cho người học tự khai mức và dùng nhãn cấp độ của từ (Q1).

## 10. Hiện trạng: đã làm đến đâu

| Mốc | Nội dung | Tình trạng |
|---|---|---|
| Nền | Kiến trúc module backend có kiểm tra tự động; dọn bỏ mastery sáu chiều, sổ chi phí AI, chấm tự luận bằng AI, bảng assessment | Hoàn tất |
| L1 | Từ mục tiêu, giới hạn mỗi ngày, danh sách, nhập hàng loạt, độ phủ video | Đã triển khai development; đã thử bằng tài khoản dùng một lần |
| L2 | Nói với companion và rút sự kiện sau phiên | Đã triển khai development; Realtime tắt; thử bằng giọng tổng hợp |
| L3 | Màn "học theo video" nối video, từ, nói và tiến bộ | Đã triển khai development |
| L4 | Trang Learning progress và lịch sử nói | Đã triển khai development |
| Pilot | Người học thật dùng thử | **Hoãn** theo quyết định chủ dự án |

**Chưa kiểm chứng:** chất lượng giọng người thật và micro trên điện thoại; dùng đúng tiếng Trung ở ca tích cực; bậc R4 trong phiên thật; hiệu quả học tập;
hiệu chuẩn mọi nhãn trình độ; tài khoản lớn và transcript dài; giấy phép dữ liệu từ vựng (CEFR-J, NGSL, HSK 3.0) và rà soát pháp lý việc chia sẻ transcript YouTube.
Bằng chứng kỹ thuật chi tiết, môi trường và con số kiểm thử nằm trong [STATUS.md](STATUS.md).

## 11. Yêu cầu phi chức năng

- **Riêng tư (Đã chốt):** không lưu audio; văn bản lời nói chỉ giữ tạm tối đa 15 phút trong kho Redis riêng không lưu bền, xóa sau khi xử lý; hàng đợi chỉ nhận ID phiên;
  lịch sử chỉ chứa dữ liệu dẫn xuất. Điều khoản lưu giữ của nhà cung cấp AI cần được rà riêng, không tự cam kết thay họ. Companion memory cần chính sách đồng ý và lưu giữ riêng (Q4).
  Thông báo quyền riêng tư: [PRIVACY_NOTICE.md](PRIVACY_NOTICE.md).
- **Bảo mật:** danh tính lấy từ xác thực; ID client gửi chỉ là bộ chọn và luôn được kiểm tra lại quyền sở hữu; không có khóa dịch vụ hay khóa nhà cung cấp trong client.
- **Độ tin cậy:** tác vụ dài chạy nền, có trạng thái đọc được và giới hạn thời gian; retry không tạo ghi hoặc gọi mô hình trùng; không kẹt ở trạng thái đang tải mãi.
- **Chi phí:** gọi dịch vụ AI có phí (đặc biệt giọng nói) là hành động cần duyệt riêng về ngân sách và môi trường; hiện chưa có sổ chi phí bền và kiểm soát hạn mức của nhà cung cấp chỉ nằm trong tiến trình.
- **Quy mô:** chưa có SLO hay benchmark được duyệt cho nhiều video, nhiều người dùng hoặc hội thoại dài; không đưa kết quả vài tài khoản thử thành cam kết tải.
- **Chất lượng kỹ thuật:** kiểm tra kiến trúc và test phải xanh; quy tắc chi tiết ở [AGENTS.md](../../AGENTS.md). Hiện GitHub chỉ chạy kiểm tra web, chưa chạy test backend (**Cần chốt**).

## 12. Lộ trình đề xuất

Toàn bộ mục này là **Đề xuất** để chủ dự án duyệt; không agent nào được tự triển khai.

| Giai đoạn | Việc | Vì sao |
|---|---|---|
| **Làm chắc** | Thiết kế pilot với người học thật (phạm vi, ngân sách, danh sách tài khoản); thêm test backend vào CI; rà độ tin cậy độ phủ tiếng Trung | Chưa có bằng chứng người thật; lỗi backend hiện chỉ lộ khi chạy tay |
| **Tiếp theo** | Nối ôn từ video với Quick review (L5); thiết kế nghiên cứu hiệu chuẩn (ai chấm mẫu, dữ liệu cần thu); cập nhật Flutter theo từng tính năng web đã ổn | Đóng vòng *học → ôn*; mở đường cho nhãn trình độ |
| **Sau đó** | Chế độ luyện IELTS/HSK; bằng chứng dùng ngữ pháp; thêm nguồn nội dung ngoài YouTube | Mục tiêu dài hạn, cần đặc tả riêng |

Thứ tự trên là gợi ý, không phải cam kết thời gian.

## 13. Rủi ro và giả định

| Rủi ro / giả định | Tác động | Giảm thiểu đề xuất |
|---|---|---|
| Chưa có người học thật; giả định rằng vòng học này giúp dùng được từ | Có thể xây đúng kỹ thuật nhưng sai nhu cầu | Làm pilot nhỏ, đo các chỉ số ở mục 5 |
| Phân tích giọng nói dùng AI nên có thể sai | Bậc từ lệch, mất niềm tin | Chỉ ghi khi có bằng chứng đủ; đối chiếu mẫu với người chấm |
| Độ phủ tiếng Trung chưa đáng tin | Gợi ý video sai | Gắn cảnh báo cho tiếng Trung đến khi hiệu chuẩn (đã chốt, FR-1.4; chưa làm) |
| Chi phí giọng nói chưa có sổ bền | Chi phí vượt dự kiến khi mở rộng | Ngân sách và danh sách tài khoản trước khi bật Realtime |
| Phụ thuộc YouTube và nhà cung cấp AI (Gemini) | Chính sách hoặc giá đổi; YouTube chặn IP máy chủ | Giữ pipeline hiện có; theo dõi điều khoản |
| Giấy phép dữ liệu từ vựng và transcript chưa rà | Rủi ro pháp lý khi dùng rộng | Rà soát chuyên môn trước khi mở rộng (Q8) |
| App Flutter lệch với backend | Hai client không đồng bộ | Cập nhật theo từng tính năng đã hoàn thiện, không sửa lẻ |

## 14. Quyết định cần chủ dự án duyệt

| Mã | Câu hỏi | Ảnh hưởng |
|---|---|---|
| Q1 | Hiển thị nhãn trình độ (CEFR/HSK) thế nào khi chưa hiệu chuẩn: mức tự khai và nhãn cấp độ của từ (độ phủ tiếng Trung đã chốt: gắn cảnh báo, xem FR-1.4) | Hồ sơ, My words, độ phủ |
| Q2 | Giữ hay đổi các ngưỡng R5 và hạ bậc; nguồn sự kiện `recall` | Mô hình đánh giá |
| Q3 | "Từ mới mỗi ngày" chỉ giới hạn kích hoạt tự động hay cả thủ công | Kế hoạch học, giao diện |
| Q4 | Companion memory lưu loại thông tin nào, đồng ý và lưu giữ ra sao | Quyền riêng tư |
| Q5 | Phạm vi ngữ pháp, IELTS/HSK và L5: ưu tiên và tiêu chí chấm | Vòng phát triển tiếp theo |
| Q6 | Khi nào và với phạm vi nào đưa web sang app; có giữ công nghệ giao diện hiện tại không | Kế hoạch Flutter |
| Q7 | Điều kiện mở pilot, ai chấm mẫu hiệu chuẩn, ngân sách dịch vụ | Bật Realtime, nghiên cứu chất lượng |
| Q8 | Chính sách nguồn nội dung, giấy phép dữ liệu, thông báo cho người học | Chuẩn bị dùng rộng |
| Q9 | Thêm test backend vào CI hay giữ quy trình chạy tay | Chất lượng kỹ thuật |
| Q10 | Giữ Celery/Redis (hiện giữ) và có gộp 6 module backend thành 3 không | Kiến trúc |
| Q11 | Chuỗi ngày luyện ở Home có nên tính cả buổi nói không, và có giữ khái niệm chuỗi không (FR-4.2) | Home, động lực người học |
| Q12 | Thống nhất ngôn ngữ giao diện (hiện chủ yếu tiếng Anh, một số màn tiếng Việt) (FR-6.1) | Toàn bộ giao diện |

## 15. Phụ lục

### A. Kiến trúc tóm tắt (Hiện có, không khóa kiến trúc tương lai)
- `backend/`: FastAPI, modular monolith gồm các module `identity`, `content`, `learner`, `learning`, `assessment`, `review`; ranh giới được kiểm tra bằng `.importlinter` và test kiến trúc.
  Lõi dữ liệu là PostgreSQL/Supabase (schema `v3`, có RLS và RPC); tác vụ nền dùng Celery với Redis.
- `deeplingo_web/`: React + TypeScript + Vite, client chính.
- `deeplingo_app/`: Flutter, đang lệch hợp đồng API.
- Nhà cung cấp: Gemini Live cho hội thoại giọng nói, Gemini cho transcript và phân tích; môi trường development chạy trên một VM và Firebase Hosting.
- Hợp đồng và đường dẫn cụ thể đọc trong code và OpenAPI; mọi thay đổi bề mặt API phải đối chiếu danh sách cho phép trong `backend/tests/architecture`.

### B. Điểm vào code cho agent
| Chủ đề | Nơi xem |
|---|---|
| Từ mục tiêu và giới hạn mỗi ngày | [word_targets.py](../../backend/app/modules/learner/domain/word_targets.py) |
| Bậc R0–R5 | [ladder.py](../../backend/app/modules/learner/domain/ladder.py) |
| Cảnh báo vượt trình độ | [levels.py](../../backend/app/modules/learner/domain/levels.py) |
| Độ phủ video | [video_coverage.py](../../backend/app/modules/learner/domain/video_coverage.py) |
| Danh sách và nhập hàng loạt | [word_lists.py](../../backend/app/modules/learner/domain/word_lists.py) |
| Phiên nói (WebSocket) | [realtime.py](../../backend/app/modules/learning/api/realtime.py) |
| Rút sự kiện sau phiên | [session_events.py](../../backend/app/modules/learning/application/session_events.py) |
| Lịch sử nói | [speaking_history.py](../../backend/app/modules/learning/application/speaking_history.py) |
| Quick review | [quick_review.py](../../backend/app/modules/learning/application/quick_review.py) |
| Màn hình web | [App.tsx](../../deeplingo_web/src/App.tsx) |

### C. Giữ tài liệu này đúng
- Đổi hành vi sản phẩm thì sửa PRD trong **cùng PR** với code; đổi tiến độ hay bằng chứng thì sửa STATUS, không sửa ở đây.
- Con số cụ thể (giới hạn, ngưỡng) lấy từ code; PRD chỉ nêu những giá trị cần cho người đọc hiểu quy tắc.
- Mục "Đề xuất" và "Cần chốt" chỉ chuyển thành "Đã chốt" khi chủ dự án nêu rõ trong chat hoặc sửa trực tiếp; ghi ngày quyết định.
