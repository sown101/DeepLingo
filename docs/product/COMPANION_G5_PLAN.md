# Kế hoạch G5: nhắc học qua thông báo của app và web

Trạng thái: **bản nháp để chủ dự án quyết định (2026-10-17).** Đã chốt (chủ dự án, 2026-10-17):
trước mắt **chỉ gửi qua thông báo của app và của trình duyệt (web)**, không gửi email; D1 và D3–D9
theo khuyến nghị ở mục 3. **Tạm hoãn theo quyết định của chủ dự án (2026-10-17)**; khi làm lại, bắt đầu từ
mục 8 (chuẩn bị Firebase) rồi G5.0 (ADR-022). Chưa có mã, schema hay cấu hình nào thay đổi. G5 là giai đoạn tiếp theo của
[kế hoạch người đồng hành](COMPANION_AGENT_PLAN.md) và [ADR-021](../architecture/adr/021-bounded-companion-agent.md)
mục 6, nơi đã ghi rằng việc chủ động theo lịch "cần tác vụ độ tin cậy riêng".

## 1. G5 là gì

Các phần G1–G4 chỉ chạy khi học viên đang mở app. G5 là **lời nhắc ngắn khi học viên không mở app**,
ví dụ lúc 19:00 nếu hôm đó chưa học: "Hôm nay bạn có 5 phút không? Có 3 mục đang chờ ôn." Bấm vào
thông báo thì mở thẳng "Kế hoạch hôm nay".

Hai kênh:

| Kênh | Chạy ở đâu | Điều kiện |
|---|---|---|
| **Thông báo của app** (push trên điện thoại) | App Flutter trên Android và iPhone | App phải được cài thật (APK/Play nội bộ cho Android; TestFlight cho iPhone). iPhone cần tài khoản Apple Developer để có khóa APNs |
| **Thông báo của web** (Web Push) | Trình duyệt Chrome, Edge, Firefox trên máy tính và Android | Web chạy HTTPS (Firebase Hosting đã có). Trên iPhone/iPad chỉ nhận được khi web đã được "Thêm vào Màn hình chính" (iOS 16.4 trở lên) |

Cả hai đi qua **Firebase Cloud Messaging (FCM)**, dùng chung project Firebase đang host web
(`project-c9cce631-2bba-4b32-a76`), nên không cần nhà cung cấp hay tên miền mới. Học viên phải bấm
"Cho phép thông báo" trên thiết bị (hệ điều hành hỏi), và có thể tắt bất cứ lúc nào.

Không làm trong G5: email, SMS; "chuẩn bị nền" (soạn sẵn kế hoạch trước khi mở app) vì chỉ tiết kiệm
khoảng 2 giây một ngày mà tốn token cho cả người không dùng.

## 2. Hiện trạng liên quan (đã kiểm tra trong mã, 2026-10-17)

- **Chưa có gì về thông báo:** app Flutter chưa có gói Firebase nào; web chưa có service worker; backend
  chưa có thông tin đăng nhập FCM.
- **Firebase:** project trên chỉ đang dùng cho Hosting của web; Cloud Messaging chưa bật.
- **Múi giờ:** bảng `profiles` có cột `timezone` nhưng luôn là `UTC`; chưa client nào ghi nó.
- **Hàng đợi nền:** Celery Beat chỉ có một lịch; worker một hàng đợi, concurrency 2, tác vụ nội dung
  có thể chạy tới 30 phút ([ADR-013](../architecture/adr/013-linux-prefork-worker-execution-topology.md)).
  Nhắc học đi chung hàng đợi này có thể bị trễ tới 30 phút.
- **Mẫu độ tin cậy có sẵn:** intent bền, claim có lease và fencing, retry có ngân sách
  ([ASYNC_RELIABILITY](../architecture/ASYNC_RELIABILITY.md)), mới áp dụng cho nội dung.
- **Nợ liên quan:** O07 (cổng 443 chỉ mở cho IP của chủ dự án), O08 (chưa có metrics), địa chỉ liên hệ
  trong [thông báo quyền riêng tư](PRIVACY_NOTICE.md) vẫn trống.

## 3. Quyết định chủ dự án cần chốt

| # | Câu hỏi | Khuyến nghị |
|---|---|---|
| D1 | Phạm vi và cách đo thành công | Trước mắt chỉ chủ dự án và nhóm thử; đo tỷ lệ mở app trong 24 giờ sau nhắc và tỷ lệ tắt nhắc |
| D2 | Kênh | **Đã chốt: thông báo của app và của web**, qua FCM |
| D3 | Nền tảng làm trước | **Web và Android trước** (không cần tài khoản trả phí); iPhone khi có tài khoản Apple Developer và bản TestFlight |
| D4 | Mặc định bật hay tắt | **Tắt**; học viên tự bật trong cài đặt (giống bộ nhớ ở ADR-018). Chỉ xin quyền thông báo của hệ điều hành khi học viên bấm bật, không hỏi ngay lúc mở app |
| D5 | Giờ gửi và tần suất | Học viên chọn giờ (mặc định 19:00 giờ địa phương); tối đa 1 lần/ngày cho mọi thiết bị của họ; không gửi nếu hôm đó đã học; tự dừng sau 7 ngày liên tiếp không mở app |
| D6 | Nội dung | Mặc định chung chung, không có tên video hay từ cụ thể (hiện trên màn hình khóa); chi tiết chỉ khi học viên bật. Viết bằng mẫu cố định tiếng Việt, **không dùng LLM** |
| D7 | Múi giờ | Client gửi múi giờ của thiết bị như một **yêu cầu**; server kiểm tra theo danh sách IANA rồi lưu vào `profiles.timezone`; học viên xem và sửa được |
| D8 | Quyền riêng tư | Cập nhật thông báo quyền riêng tư: lưu mã thiết bị (FCM token) để gửi nhắc, xóa khi tắt nhắc hoặc đăng xuất; điền địa chỉ liên hệ |
| D9 | Ngân sách | FCM miễn phí; đặt trần gửi mỗi ngày toàn hệ thống và một công tắc tắt khẩn cấp |

## 4. Thiết kế tóm tắt

- **Đăng ký thiết bị.** Khi học viên bật nhắc, app/web xin quyền, lấy FCM token và gửi lên server.
  Bảng mới của module learner (ví dụ `v3.learner_push_devices`): người học, nền tảng (android, ios, web),
  token, thời điểm thấy gần nhất. Học viên chỉ đọc thiết bị của mình; mọi ghi qua server. Token bị FCM
  báo không còn hợp lệ thì xóa. Đăng xuất hay tắt nhắc thì xóa token của thiết bị đó.
- **Cài đặt nhắc.** Bật/tắt, giờ, mức chi tiết, múi giờ; lưu cùng học viên.
- **Chọn người cần nhắc và gửi.** Xem mục 5.
- **Bấm vào thông báo** mở `/home` (web) hoặc màn hình Home (app); không mang dữ liệu nhạy cảm trong
  thông báo.
- **Khóa FCM chỉ ở server.** Backend gọi FCM HTTP v1 bằng service account của VM (như cách dùng Vertex
  trong [chính sách AI provider](../architecture/AI_PROVIDER_POLICY.md)), không phát hành khóa JSON. Khóa
  công khai cho Web Push (VAPID) là khóa công khai, được phép nằm trong web.

## 5. Tác vụ độ tin cậy cần có (R-G5)

Theo quy tắc gốc, thay đổi intent, lease, ngân sách retry hay topology worker phải là một tác vụ được
duyệt riêng. Phạm vi tối thiểu:

1. **Intent bền cho mỗi lời nhắc.** Bảng mới (ví dụ `v3.learner_nudge_intents`) với khóa duy nhất
   (học viên, ngày địa phương), trạng thái `pending → claimed → sent | skipped | failed | unknown`.
   Beat chạy trùng hay worker nhận trùng cũng không tạo hai lời nhắc trong ngày.
2. **Chọn người cần nhắc.** Beat chạy khoảng mỗi 15 phút; một RPC chỉ dành cho service role tạo intent
   cho học viên đã bật nhắc, đến giờ theo múi giờ của họ, chưa học hôm đó, chưa bị tạm dừng. Mỗi lượt có
   giới hạn số intent.
3. **Gửi là hiệu ứng bên ngoài không lặp lại được.** FCM không có khóa idempotency. Claim có lease và
   fencing như ADR-011; nếu hết thời gian chờ mà không biết đã gửi chưa thì ghi `unknown` và **không
   gửi lại** (thà thiếu một lời nhắc còn hơn hai). Chỉ thử lại khi lỗi chắc chắn tạm thời và chưa gửi;
   ngân sách 2 lần. Một intent gửi tới mọi thiết bị của học viên; mỗi thiết bị ghi kết quả riêng.
4. **Kiểm tra lại ngay trước khi gửi:** vẫn bật nhắc, vẫn chưa học hôm đó, chưa quá trần ngày; không thì
   `skipped`.
5. **Topology.** Hàng đợi riêng `nudges` với worker riêng, để tác vụ nội dung 30 phút không chặn lời
   nhắc. Đây là thay đổi so với ADR-013 nên cần sửa ADR đó.
6. **Quan sát.** Đếm sent/skipped/failed/unknown và token bị xóa theo ngày, không ghi token hay nội dung
   vào log; công tắc tắt khẩn cấp qua cấu hình.
7. **Bằng chứng trước khi bật.** Trên môi trường phát triển với broker và tiến trình thật: Beat chạy
   trùng, worker bị kill lúc đang gửi, FCM hết thời gian chờ, token hết hạn, học viên tắt nhắc giữa
   chừng, đổi múi giờ qua nửa đêm. Gửi thật chỉ tới thiết bị của chủ dự án.

## 6. Thứ tự làm

| Bước | Nội dung | Điều kiện |
|---|---|---|
| G5.0 | Chốt D1, D3–D9; viết ADR-022 (nhắc học qua push) và sửa ADR-013 cho hàng đợi mới | Duyệt ADR |
| G5.1 | Múi giờ, cài đặt nhắc, đăng ký thiết bị trên web và Android (xin quyền, lưu token); **chưa gửi gì** | Migration được duyệt; FCM bật trong project |
| G5.2 | Tác vụ độ tin cậy R-G5 với bộ gửi "chạy thử" chỉ ghi log | Bằng chứng mục 5.7 |
| G5.3 | Gửi thật qua FCM, chỉ tới thiết bị của chủ dự án | Service account của VM có quyền gửi FCM |
| G5.4 | iPhone (APNs) khi có tài khoản Apple Developer và TestFlight | D3 |
| G5.5 | Mở cho nhóm thử, đo theo D1; dừng nếu tỷ lệ tắt nhắc cao | O07 đã xử lý; thông báo quyền riêng tư đã cập nhật |

## 7. Những gì G5 không làm

- Không dùng LLM viết lời nhắc; không đưa nội dung cuộc trò chuyện vào thông báo.
- Không tạo trạng thái học tập: lời nhắc không ghi điểm, không đổi lịch ôn, không tính chuỗi ngày.
- Không "phạt" khi bỏ ngày ([ADR-021](../architecture/adr/021-bounded-companion-agent.md) mục 8).
- Không xin quyền thông báo khi học viên chưa bật nhắc; không gửi cho người chưa bật.

## 8. Chủ dự án cần chuẩn bị

1. Bật **Cloud Messaging** trong Firebase Console cho project `project-c9cce631-2bba-4b32-a76`.
2. Thêm app **Android** vào project Firebase (package name của app Flutter) để lấy `google-services.json`;
   app web đã có trong project Hosting.
3. Tạo cặp khóa **Web Push (VAPID)** trong Firebase Console (Cloud Messaging → Web configuration).
4. Cho service account của VM quyền gửi FCM (vai trò "Firebase Cloud Messaging API Admin" hoặc tương
   đương) trong Google Cloud IAM.
5. Cho iPhone sau này: tài khoản Apple Developer và khóa APNs tải lên Firebase.
6. Cách cài app Android cho người thử (APK trực tiếp hay Play Console nội bộ).
