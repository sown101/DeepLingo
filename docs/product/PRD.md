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

**Trạng thái** (cột cuối): *Dev* = đã chạy trên môi trường development; *Hiện có* = còn trong code, chưa được duyệt lại; *Đề xuất* = chưa làm.
Ghi chú chung: "Dev" nghĩa là đã thử bằng tài khoản dùng một lần, chưa có người học thật (xem mục 10).

### 8.1. Nội dung video
| ID | Yêu cầu | Tiêu chí chấp nhận (tóm tắt) | Trạng thái |
|---|---|---|---|
| FR-1.1 | Người học thêm video YouTube vào thư viện riêng; server lấy transcript và chuẩn bị dữ liệu học ở nền | Thêm lại/retry không tạo dữ liệu riêng trùng; lỗi hiển thị và thử lại được; không thấy thư viện người khác | Dev |
| FR-1.2 | Xem video cùng transcript; tiếp tục đúng vị trí đã xem | Tải lại vẫn giữ vị trí | Dev |
| FR-1.3 | Tra nghĩa từ/cụm từ trong đúng câu; một mặt chữ nhiều nghĩa được gắn đúng nghĩa; xử lý đúng Unicode (tiếng Trung) | Nguồn không hợp lệ thì báo lỗi, không gắn nhầm | Dev |
| FR-1.4 | Ước tính độ phủ từ vựng của video theo trình độ tự khai; gợi ý video phù hợp | Có nhãn *phù hợp* (≥95%), *thử thách* (90–<95%), *khó* (<90%), luôn ghi là ước tính; thiếu dữ liệu thì nói chưa có ước tính, không trả 0% | Dev (tiếng Anh). **Tiếng Trung chưa đáng tin** (ví dụ video HSK 1–2 được 88% cho người học HSK2) |
| FR-1.5 | Hồ sơ từ vựng video làm mới khi transcript đổi | Thay/sửa transcript thì không còn phục vụ cache cũ | Dev |

### 8.2. Từ và kế hoạch học
| ID | Yêu cầu | Tiêu chí chấp nhận (tóm tắt) | Trạng thái |
|---|---|---|---|
| FR-2.1 | Lưu từ vào kế hoạch từ video, tra cứu hoặc nhập; trạng thái `backlog` (chờ), `active` (đang học), `suspended` (tạm dừng) | Lưu lặp không tạo trùng; không làm lùi bằng chứng đã có | Dev |
| FR-2.2 | Giới hạn từ mới/ngày: mặc định 10, người học đổi trong khoảng 1–50; từ vượt trình độ chỉ cảnh báo, người học xác nhận để tiếp tục | Giới hạn áp cho kích hoạt tự động; kích hoạt thủ công có thể vượt (**Cần chốt**, Q3) | Dev |
| FR-2.3 | Danh sách từ có tên và nhập hàng loạt (một từ mỗi dòng, có thể kèm ghi chú nghĩa) | Dòng mơ hồ hoặc chưa phân giải được giữ ở trạng thái cần xử lý; dữ liệu hai người độc lập | Dev |
| FR-2.4 | Liên kết từ đã lưu với video của người học | Xóa liên kết không xóa nội dung dùng chung | Dev |

### 8.3. Luyện nói với companion
| ID | Yêu cầu | Tiêu chí chấp nhận (tóm tắt) | Trạng thái |
|---|---|---|---|
| FR-3.1 | Chọn tối đa 12 từ (đang chờ hoặc đang học, cùng ngôn ngữ) cho một buổi nói; đồng ý riêng cho từng phiên; chọn lại từ thì phải đồng ý lại | Server tự xác minh quyền sở hữu, ngôn ngữ và trạng thái; chọn từ không làm kích hoạt từ | Dev |
| FR-3.2 | Hội thoại giọng nói thời gian thực với companion (Gemini Live): gợi mở, gợi ý, sửa lỗi nhẹ; companion không tuyên bố điểm hay trình độ | Hủy hoặc rời màn hình thì micro và kết nối dừng, kể cả khi quyền micro trả về muộn | Dev, **Realtime mặc định tắt**, chỉ thử bằng giọng tổng hợp |
| FR-3.3 | Sau phiên, rút sự kiện dùng từ có căn cứ và cập nhật bậc từ | Chỉ ghi khi dùng đúng nghĩa và đối chiếu được với lượt nói thật; phân biệt dùng có hỗ trợ và độc lập; job trùng không ghi trùng | Dev (đã thử một ca đúng tiếng Anh; chưa thử ca đúng tiếng Trung) |
| FR-3.4 | Xem kết quả từng phiên và lịch sử nói (có phân trang, lọc theo ngôn ngữ/video) | Không trả audio, transcript, trích dẫn hay lỗi thô của nhà cung cấp; kết quả rỗng nghĩa là "chưa xác nhận được lần dùng đáng tin", không phải "nói sai" | Dev |

### 8.4. Tiến bộ và ôn tập
| ID | Yêu cầu | Tiêu chí chấp nhận (tóm tắt) | Trạng thái |
|---|---|---|---|
| FR-4.1 | Trang Learning progress: số từ theo bậc, từ chưa dùng độc lập, số thẻ đến hạn, lịch sử nói | Lỗi tải không hiện thành "0 từ"; bộ lọc video chỉ lọc lịch sử, không đổi tổng bậc | Dev |
| FR-5.1 | Quick review: bộ câu hỏi chọn nghĩa theo lịch ôn (FSRS), ưu tiên thẻ đến hạn rồi từ mới | Gửi lại câu trả lời không chấm hai lần; thiếu dữ liệu thì bỏ câu, không bịa | Hiện có |
| FR-5.2 | Nối ôn từ video với Quick review hiện có ("L5") | Phải kiểm kê phần Quick review theo ngữ cảnh video đã có trước, không dựng thêm một engine ôn thứ hai | Đề xuất (Cần chốt) |

### 8.5. Tài khoản, dữ liệu, ứng dụng
| ID | Yêu cầu | Trạng thái |
|---|---|---|
| FR-6.1 | Đăng nhập, onboarding, hồ sơ ngôn ngữ (ngôn ngữ học, ngôn ngữ giải thích, trình độ tự khai); đăng xuất rồi đăng nhập người khác không thấy dữ liệu hay phản hồi muộn của người trước | Dev |
| FR-6.2 | Xuất dữ liệu riêng của người học | Hiện có |
| FR-7.1 | Web (React) là client chính | Dev |
| FR-7.2 | App Flutter: còn gọi các route đã gỡ (review-queue, review-sessions, skills, mastery-summary, assess); chủ dự án quyết định để sau, rồi cập nhật từng tính năng đã hoàn thiện trên web | Hoãn (Đã chốt) |

### 8.6. Còn trong code, chưa được duyệt lại
Nghe chép và câu hỏi theo đoạn, known check (dấu "đã biết"), shadowing và JAM (`/speaking`), companion text và companion memory, luyện câu ví dụ.
Không coi chính sách cũ của các phần này là đã duyệt; làm việc với chúng thì hỏi chủ dự án trước.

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
| Độ phủ tiếng Trung chưa đáng tin | Gợi ý video sai | Ẩn hoặc gắn cảnh báo cho tiếng Trung đến khi hiệu chuẩn (Q1) |
| Chi phí giọng nói chưa có sổ bền | Chi phí vượt dự kiến khi mở rộng | Ngân sách và danh sách tài khoản trước khi bật Realtime |
| Phụ thuộc YouTube và nhà cung cấp AI (Gemini) | Chính sách hoặc giá đổi; YouTube chặn IP máy chủ | Giữ pipeline hiện có; theo dõi điều khoản |
| Giấy phép dữ liệu từ vựng và transcript chưa rà | Rủi ro pháp lý khi dùng rộng | Rà soát chuyên môn trước khi mở rộng (Q8) |
| App Flutter lệch với backend | Hai client không đồng bộ | Cập nhật theo từng tính năng đã hoàn thiện, không sửa lẻ |

## 14. Quyết định cần chủ dự án duyệt

| Mã | Câu hỏi | Ảnh hưởng |
|---|---|---|
| Q1 | Hiển thị nhãn trình độ (CEFR/HSK) thế nào khi chưa hiệu chuẩn: mức tự khai, nhãn cấp độ của từ và độ phủ tiếng Trung | Hồ sơ, My words, độ phủ |
| Q2 | Giữ hay đổi các ngưỡng R5 và hạ bậc; nguồn sự kiện `recall` | Mô hình đánh giá |
| Q3 | "Từ mới mỗi ngày" chỉ giới hạn kích hoạt tự động hay cả thủ công | Kế hoạch học, giao diện |
| Q4 | Companion memory lưu loại thông tin nào, đồng ý và lưu giữ ra sao | Quyền riêng tư |
| Q5 | Phạm vi ngữ pháp, IELTS/HSK và L5: ưu tiên và tiêu chí chấm | Vòng phát triển tiếp theo |
| Q6 | Khi nào và với phạm vi nào đưa web sang app; có giữ công nghệ giao diện hiện tại không | Kế hoạch Flutter |
| Q7 | Điều kiện mở pilot, ai chấm mẫu hiệu chuẩn, ngân sách dịch vụ | Bật Realtime, nghiên cứu chất lượng |
| Q8 | Chính sách nguồn nội dung, giấy phép dữ liệu, thông báo cho người học | Chuẩn bị dùng rộng |
| Q9 | Thêm test backend vào CI hay giữ quy trình chạy tay | Chất lượng kỹ thuật |
| Q10 | Giữ Celery/Redis (hiện giữ) và có gộp 6 module backend thành 3 không | Kiến trúc |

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
