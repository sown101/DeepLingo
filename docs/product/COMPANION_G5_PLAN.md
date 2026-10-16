# Kế hoạch G5: chuẩn bị nền và nhắc học

Trạng thái: **bản nháp để chủ dự án quyết định (2026-10-17). Đã chốt: D2 = email trước (chủ dự án,
2026-10-17); các mục khác còn mở.** Chưa có mã, schema hay cấu hình nào
thay đổi. G5 là giai đoạn tiếp theo của [kế hoạch người đồng hành](COMPANION_AGENT_PLAN.md) và
[ADR-021](../architecture/adr/021-bounded-companion-agent.md) mục 6, nơi đã ghi rằng việc chủ động
theo lịch "cần tác vụ độ tin cậy riêng". Tài liệu này nêu những gì cần chốt trước khi viết mã.

## 1. G5 là gì

Hai việc khác nhau, nên tách ra:

| Phần | Làm gì | Giá trị | Chi phí và rủi ro |
|---|---|---|---|
| **G5a Chuẩn bị nền** | Soạn sẵn "Kế hoạch hôm nay" trước khi học viên mở app | Lần mở đầu ngày nhanh hơn khoảng 2 giây (số đo G1) | Tốn token cho cả những người không mở app; kế hoạch soạn sớm có thể cũ (mục ôn đến hạn thay đổi trong ngày) |
| **G5b Nhắc học** | Gửi một lời nhắc ngắn ra ngoài app vào giờ học viên chọn | Giữ nhịp học, đúng thước đo "tỷ lệ nhớ sau 7 và 30 ngày" của [tầm nhìn sản phẩm](PRODUCT_VISION.md) | Cần kênh gửi, đồng ý của học viên, múi giờ, và một luồng gửi không trùng, không gửi nhầm |

Khuyến nghị: **chỉ làm G5b**. G5a tiết kiệm 2 giây một ngày nhưng tốn tiền cho người không dùng; để
lại cho tới khi có số đo cho thấy độ trễ lần mở đầu là vấn đề.

## 2. Hiện trạng liên quan (đã kiểm tra trong mã, 2026-10-17)

- **Không có kênh gửi nào:** không FCM/APNs trong app Flutter, không web push hay service worker trên
  web, không nhà cung cấp email trong cấu hình backend.
- **Múi giờ:** bảng `profiles` có cột `timezone` nhưng luôn là `UTC`; chưa client nào ghi nó. Lịch
  học và kế hoạch hiện dùng ngày địa phương do client gửi theo từng request.
- **Hàng đợi nền:** Celery Beat chỉ có một lịch (đối soát công việc nội dung mỗi 60 giây). Worker là
  Linux prefork, một hàng đợi, concurrency 2, mỗi tác vụ nội dung có thể chạy tới 30 phút
  ([ADR-013](../architecture/adr/013-linux-prefork-worker-execution-topology.md)). Nếu nhắc học đi chung
  hàng đợi này, một lời nhắc có thể bị trễ tới 30 phút sau hai video dài.
- **Mẫu độ tin cậy có sẵn:** intent bền trong PostgreSQL, claim có lease và fencing, retry có ngân sách
  ([ASYNC_RELIABILITY](../architecture/ASYNC_RELIABILITY.md), ADR-010..012), mới áp dụng cho nội dung
  và mới được kiểm chứng trên môi trường phát triển.
- **Nợ liên quan:** O07 (cổng 443 chỉ mở cho IP của chủ dự án, chưa sẵn sàng cho người ngoài), O08
  (chưa có metrics/readiness), địa chỉ liên hệ trong [thông báo quyền riêng tư](PRIVACY_NOTICE.md) vẫn
  là chỗ trống.

## 3. Quyết định chủ dự án cần chốt

Mỗi mục có khuyến nghị; mục nào chưa chốt thì chưa viết mã phần đó.

| # | Câu hỏi | Lựa chọn | Khuyến nghị |
|---|---|---|---|
| D1 | Có làm nhắc học trong năm nay không, và đo thành công bằng gì? | Có / chưa | Có, chỉ cho chủ dự án và nhóm thử trước; đo tỷ lệ quay lại trong 24 giờ sau nhắc và tỷ lệ tắt nhắc |
| D2 | **Kênh gửi** (**đã chốt: email trước**) | (a) Email; (b) Push trên app (FCM, iOS cần tài khoản Apple Developer và app phải được cài qua TestFlight/store); (c) Web push (cần service worker; trên iPhone chỉ chạy khi web được thêm vào màn hình chính) | Phụ thuộc app đã phân phối tới người dùng thử chưa. Nếu chưa: **email trước** (không phụ thuộc store, ít mã client nhất). Nếu app đã qua TestFlight/Play nội bộ: push trên app |
| D3 | Nhà cung cấp cho kênh đã chọn | Email: một dịch vụ gửi giao dịch có khóa idempotency và webhook bounce; Push: Firebase Cloud Messaging | Chọn nhà cung cấp có **khóa idempotency** (để không gửi trùng khi hết thời gian chờ) và có gói miễn phí đủ cho nhóm thử; cần tên miền gửi với SPF/DKIM nếu là email |
| D4 | Mặc định bật hay tắt | Opt-in / opt-out | **Opt-in** (học viên tự bật), như bộ nhớ ở ADR-018 |
| D5 | Giờ gửi và tần suất | Học viên chọn giờ; tối đa 1 lần mỗi ngày; giờ yên tĩnh | Học viên chọn một khung giờ (mặc định 19:00 giờ địa phương); tối đa 1 lần/ngày; không gửi nếu hôm đó đã học; tự dừng sau 7 ngày liên tiếp không mở app và hỏi lại khi học viên quay lại |
| D6 | Nội dung lời nhắc | Chung chung ("Hôm nay bạn có 5 phút không?") / có chi tiết (tên video, số từ đến hạn) | Mặc định chung chung, không có tên video hay từ cụ thể (hiện trên màn hình khóa); chi tiết chỉ khi học viên bật. Viết bằng mẫu cố định, **không dùng LLM** cho nội dung nhắc |
| D7 | Múi giờ | Client gửi múi giờ IANA khi đăng nhập; học viên sửa trong hồ sơ | Client gửi múi giờ thiết bị như một **yêu cầu** được server kiểm tra (danh sách IANA), lưu vào `profiles.timezone`; học viên xem và sửa được |
| D8 | Pháp lý và quyền riêng tư | — | Cập nhật thông báo quyền riêng tư (mục đích, kênh, cách tắt); email có liên kết hủy một chạm; điền địa chỉ liên hệ; rà soát với người hiểu luật Việt Nam về tin nhắn và email (không phải ý kiến pháp lý) trước khi mở cho người ngoài |
| D9 | Ngân sách | — | Đặt trần gửi mỗi ngày toàn hệ thống và một công tắc tắt khẩn cấp; chi phí token bằng 0 vì nội dung theo mẫu |
| D10 | Có làm G5a không | Có / để sau | Để sau (xem mục 1) |

## 4. Tác vụ độ tin cậy cần có (R-G5)

Theo quy tắc gốc, thay đổi intent, lease, ngân sách retry hay topology worker phải là một tác vụ độ tin
cậy được duyệt riêng. Với nhắc học, phạm vi tối thiểu:

1. **Intent bền cho mỗi lời nhắc.** Một bảng mới (ví dụ `v3.learner_nudge_intents`) với khóa duy nhất
   (học viên, ngày địa phương, kênh), trạng thái `pending → claimed → sent | skipped | failed |
   unknown`. Khóa duy nhất bảo đảm Beat chạy trùng hay worker nhận trùng cũng không tạo hai lời nhắc.
2. **Chọn người cần nhắc.** Beat chạy khoảng mỗi 15 phút; một RPC chỉ dành cho service role tạo intent
   cho học viên đã bật nhắc, đến khung giờ theo múi giờ của họ, chưa học hôm đó, chưa bị tạm dừng.
   Mỗi lượt có giới hạn số intent (giống trần 50 của nội dung).
3. **Gửi là hiệu ứng bên ngoài không lặp lại được.** Claim có lease và fencing như ADR-011; gửi kèm
   **khóa idempotency = id của intent**. Nếu hết thời gian chờ mà không biết đã gửi hay chưa, ghi
   `unknown` và **không gửi lại** (thà thiếu một lời nhắc còn hơn gửi đôi). Chỉ thử lại khi lỗi chắc
   chắn là tạm thời và chưa gửi; ngân sách 2 lần.
4. **Kiểm tra lại ngay trước khi gửi.** Trong cùng lần claim: học viên vẫn bật nhắc, vẫn chưa học hôm
   đó, chưa quá trần ngày. Nếu không thì `skipped`.
5. **Topology.** Hàng đợi riêng `nudges` với một worker riêng (hoặc tiến trình con riêng), để tác vụ
   nội dung 30 phút không chặn lời nhắc. Đây là thay đổi so với ADR-013 nên cần sửa ADR đó.
6. **Quan sát.** Đếm sent/skipped/failed/unknown theo ngày, không ghi nội dung hay địa chỉ vào log;
   công tắc tắt khẩn cấp qua cấu hình.
7. **Bằng chứng trước khi bật.** Trên môi trường phát triển với broker và tiến trình thật: Beat chạy
   trùng, worker bị kill lúc đang gửi, nhà cung cấp hết thời gian chờ, học viên tắt nhắc giữa chừng,
   đổi múi giờ qua nửa đêm. Gửi thật chỉ tới địa chỉ của chủ dự án.

## 5. Phần việc và thứ tự

| Bước | Nội dung | Điều kiện |
|---|---|---|
| G5.0 | Chủ dự án chốt D1–D10; viết ADR-022 (nhắc học chủ động) và sửa ADR-013 cho hàng đợi mới | Duyệt ADR |
| G5.1 | Múi giờ (D7) và trang cài đặt nhắc trên web và app (bật/tắt, giờ, mức chi tiết); **chưa gửi gì** | Migration cho cài đặt nhắc, được duyệt |
| G5.2 | Tác vụ độ tin cậy R-G5 với bộ gửi "chạy thử" chỉ ghi log, không gửi ra ngoài | Bằng chứng mục 4.7 |
| G5.3 | Nối kênh thật đã chọn (D2, D3), chỉ cho tài khoản chủ dự án | Khóa nhà cung cấp chỉ ở server; kiểm tra bounce/hủy |
| G5.4 | Mở cho nhóm thử, đo theo D1; dừng nếu tỷ lệ tắt nhắc cao | O07 đã xử lý; thông báo quyền riêng tư đã cập nhật |

## 6. Những gì G5 không làm

- Không dùng LLM viết nội dung nhắc; không đưa nội dung cuộc trò chuyện vào lời nhắc.
- Không tạo trạng thái học tập: lời nhắc không ghi điểm, không đổi lịch ôn, không tính chuỗi ngày.
- Không có cơ chế "phạt" khi bỏ ngày (đúng tinh thần [ADR-021](../architecture/adr/021-bounded-companion-agent.md) mục 8).
- Không gửi cho người chưa bật nhắc, kể cả "lần đầu để giới thiệu".

## 7. Câu hỏi để trả lời ngay

1. App Flutter đã được cài cho người dùng thử qua TestFlight/Play nội bộ chưa? (quyết định D2)
2. Bạn có tên miền để gửi email (cho SPF/DKIM) không?
3. Khung giờ mặc định 19:00 có hợp với người học mục tiêu không?
