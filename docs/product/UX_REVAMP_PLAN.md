# Kế hoạch sửa sang UI/UX — DeepLingo (web + mobile)

Trạng thái: **đề xuất**, chưa triển khai. Lập ngày 2026-10-05 từ việc đọc toàn bộ
mã giao diện React (`deeplingo_web/src`) và Flutter (`deeplingo_app/lib`). App đã được
chạy trên điện thoại và trình duyệt trong phiên này, nhưng chưa chụp đối chiếu từng màn
và chưa có kiểm thử với người dùng thật; giai đoạn 0 bên dưới bao gồm việc đó.

Mọi thay đổi giao diện vẫn phải giữ các luật hiện có: server quyết định điểm,
mastery, lịch ôn, hoàn thành; client không tự tính năng lực; giữ accessibility
(focus, reduced motion, nhãn) và các cổng test của từng client.

## 1. Mục tiêu

**North star:** *"Xem video thật → hiểu → luyện → nói được"* trong một vòng lặp mỗi
ngày, với mỗi màn hình trả lời được câu hỏi **"Bây giờ tôi nên làm gì?"**

Mục tiêu đo được:

- Người dùng mới hoàn thành lần luyện đầu tiên trong ngày đầu (activation) ≥ 60%.
- Tăng số phiên luyện/tuần và giữ chân D7.
- Giảm "ngõ cụt": màn hình lỗi/chờ không có hành động tiếp theo → 0.

## 2. Hiện trạng — các vấn đề chính

| # | Vấn đề | Ở đâu | Mức độ |
|---|---|---|---|
| U1 | Giao diện **chỉ có tiếng Anh**, trong khi người học chính là người Việt (ngôn ngữ giải thích thường là `vi`). Nội dung AI đã là tiếng Việt → trải nghiệm lẫn hai thứ tiếng. | cả hai client | Cao |
| U2 | **Hai bản sắc thị giác khác nhau**: Flutter có design system xanh evergreen + cam terracotta, font đa ngôn ngữ; web dùng xanh dương/tím mặc định, font hệ thống, không dark mode. | web `styles.css` vs Flutter `design_system/` | Cao |
| U3 | **Trang chủ không dẫn dắt**: 3–4 thẻ chung chung ("Review is available now"), không có "việc tiếp theo nên làm", không tóm tắt tiến bộ, không thấy video gần đây. | Home cả hai | Cao |
| U4 | **Ngõ cụt & placeholder**: tab *Profile* trên mobile là trang "Profile · later"; route `/video/:id` "Video · later"; video lỗi chuẩn bị vĩnh viễn bảo "thử lại từ Library" nhưng không có nút thử lại. | Flutter shell/router; trang chi tiết video | Cao |
| U5 | **Trạng thái kỹ thuật lộ ra người dùng**: "Preparing learning material" không có tiến độ/ước lượng thời gian; "Practice availability unknown"; nhiều thông điệp lỗi giống nhau. | Library, Video detail | Trung bình |
| U6 | **Điều hướng không thống nhất**: web có Home/Library/Speaking/Progress ở thanh trên; mobile có Home/Review/Library/Progress/Profile ở thanh dưới. Speaking (mới) và Review nằm ở chỗ khác nhau. | AppShell cả hai | Trung bình |
| U7 | **Trang chi tiết video là danh sách nút rời** (Watch / Practice / Shadowing) thay vì một "hub" cho video: chưa thấy trước video có những từ gì, đã học bao nhiêu. | Video detail | Trung bình |
| U8 | **Progress chỉ có thanh kỹ năng**: không có danh sách từ đã học, lịch sử, chuỗi ngày, hay mục tiêu. | Progress | Trung bình |
| U9 | **Onboarding mỏng**: chỉ chọn ngôn ngữ; không hỏi trình độ/mục tiêu/thời gian mỗi ngày, không gợi ý video đầu tiên, không giới thiệu micro trước khi xin quyền. | Onboarding | Trung bình |
| U10 | **Phản hồi cảm xúc yếu**: đúng/sai chỉ đổi màu chữ; không có khoảnh khắc ăn mừng khi xong phiên, không âm thanh/rung nhẹ. | Practice/Review | Thấp–TB |
| U11 | Màn Watch thiếu công cụ học nghe phổ biến: chỉnh tốc độ, lặp câu, A–B repeat, lưu từ. | Watch | Thấp–TB |

Điểm tốt nên giữ: kiến trúc client sạch, hỗ trợ bàn phím/focus/reduced-motion trên
web, typography Flutter hỗ trợ dấu tiếng Việt và CJK, xử lý lỗi/thử lại trung thực,
transcript có từ học được gạch chân và mở thẻ khái niệm.

## 3. Kiến trúc điều hướng mới (chung cho web và mobile)

Bốn khu vực, cùng tên và thứ tự trên cả hai client:

| Tab | Nội dung | Thay cho |
|---|---|---|
| **Hôm nay** | Kế hoạch trong ngày, việc tiếp theo, chuỗi ngày, video tiếp tục xem | Home |
| **Thư viện** | Video của tôi + thêm video; mỗi video là một hub | Library |
| **Luyện tập** | Ôn tập đến hạn, Shadowing nhanh, JAM 1 phút | Review + Speaking |
| **Tôi** | Tiến bộ, từ đã học, cài đặt ngôn ngữ/giao diện, đăng xuất | Progress + Profile |

Màn tập trung (Watch, Practice, Shadowing, JAM) mở toàn màn hình, không có thanh tab,
có nút đóng rõ ràng và cảnh báo khi thoát giữa chừng.

## 4. Design system thống nhất

- **Một bộ token, hai bản cài đặt.** Lấy palette Flutter (evergreen `#1B4D3E` /
  terracotta `#C96E3B`, nền `#F7FAF8`, dark mode sẵn có) làm chuẩn; chuyển sang biến CSS
  `--color-*`, `--space-*`, `--radius-*` cho web; thêm dark mode web qua
  `prefers-color-scheme` và nút chuyển.
- **Font:** *Be Vietnam Pro* (Latin + tiếng Việt) và Noto Sans CJK cho nội dung
  Nhật/Trung/Hàn; tăng line-height để dấu tiếng Việt không bị cắt.
- **Thành phần dùng chung (đặt tên giống nhau ở hai client):** Button
  (primary/secondary/ghost/danger), Card, StatusChip, ProgressRing, ScoreBar, WordChip,
  EmptyState, ErrorState, Sheet/Dialog, Toast, Skeleton.
- **Ngữ nghĩa màu cố định:** xanh lá = đúng/đã dùng, hổ phách = gần đúng, đỏ = cần sửa,
  terracotta = từ học được/gợi ý. Hiện web dùng tím cho từ học được → đổi theo chuẩn.
- **Chuyển động:** 150–250 ms, tắt hết khi người dùng chọn giảm chuyển động.

## 5. Đề xuất theo màn hình

**Hôm nay (Home)**
- Đầu trang là một **Next action card** duy nhất, do server quyết định thứ tự ưu tiên:
  ôn đến hạn → luyện video vừa sẵn sàng → tiếp tục video đang xem → JAM.
- Dải "Mục tiêu hôm nay" (ví dụ 10 phút / 20 thẻ), chuỗi ngày, 3 video gần đây.
- Chỉ hiển thị số liệu do server trả; không tự suy ra năng lực từ lượt xem.

**Thư viện**
- Thẻ video có ảnh, thời lượng, **StatusChip** thân thiện ("Đang chuẩn bị · ~2 phút",
  "Sẵn sàng · 24 từ", "Không tạo được bài luyện") và **một hành động chính** phù hợp
  trạng thái.
- Video lỗi: giải thích ngắn, và nút "Thử lại" chỉ khi server báo `retryable`. Nếu không
  thử lại được thì gợi ý "Xoá khỏi thư viện / chọn video khác", không chỉ người dùng
  tới một nút không tồn tại.
- Thêm video: dán link → xem trước tiêu đề/ảnh → xác nhận.

**Hub video (thay trang chi tiết)**
- Header (ảnh, tiêu đề, ngôn ngữ, thời lượng) và 4 tab: **Xem**, **Luyện**, **Shadowing**,
  **Từ vựng** (danh sách từ học được trong video, kèm nghĩa và trạng thái từ server).
- Khi đang chuẩn bị: thanh tiến độ có các bước (transcript → trích xuất → sẵn sàng),
  vẫn cho xem video.

**Watch**
- Tốc độ 0.75×/1×/1.25×, lặp câu hiện tại, chạm-giữ câu để mở Shadowing câu đó, lưu từ.
- Trên mobile, transcript dạng "karaoke" với câu đang phát luôn nằm ở 1/3 trên.

**Practice / Review**
- Thanh tiến độ trên cùng, nút "Kiểm tra" cố định ở đáy (vùng ngón cái), phản hồi dạng
  sheet: đúng (xanh, rung nhẹ), gần đúng (hổ phách, chỉ ra phần sai), sai (đỏ, đáp án
  chuẩn do server trả).
- Màn kết thúc phiên: số câu đúng, từ mới, thời gian, chuỗi ngày, và gợi ý bước tiếp
  (Shadowing các câu vừa sai, hoặc JAM với các từ vừa học).

**Luyện nói (Shadowing + JAM — đã có v1)**
- Shadowing: chế độ "liên tục" (tự chuyển câu khi ≥ 80 điểm), lọc câu theo độ dài,
  nghe lại bản ghi cạnh câu gốc, đánh dấu câu khó để luyện lại.
- JAM: xem [JAM concept](JAM_SPEAKING_CONCEPT.md) (4/3/2, chủ đề từ video, độ khó
  theo trình độ).
- Trước khi xin quyền micro lần đầu, hiện một màn giải thích ("micro chỉ bật khi bạn
  bấm Thu âm, audio không được lưu").

**Tôi (Progress + Profile)**
- Kỹ năng (giữ nguyên tắc "chỉ hiện khi có dữ liệu chấm"), **từ đã học** có tìm kiếm
  và lọc, lịch hoạt động, cài đặt ngôn ngữ học/giải thích, **ngôn ngữ giao diện**,
  thông báo, đăng xuất. Bỏ trang placeholder "Profile · later".

**Onboarding**
- 4 bước ngắn: ngôn ngữ học → ngôn ngữ giải thích (mặc định ngôn ngữ thiết bị) →
  trình độ tự đánh giá + mục tiêu phút/ngày → gợi ý 3 video mẫu để thêm ngay.
  Kết thúc bằng phiên luyện đầu tiên thay vì một trang chủ trống.

## 6. Bản địa hoá

- Hạ tầng i18n: Flutter `flutter_localizations` + ARB; web `react-intl` hoặc i18next,
  tách toàn bộ chuỗi giao diện. Ngôn ngữ mặc định theo thiết bị (vi/en); thông báo
  lỗi dựa trên mã lỗi server (đã có `code`), không dựa trên câu chữ server.
- Phân biệt rõ: **ngôn ngữ giao diện** ≠ **ngôn ngữ giải thích** (support language) ≠
  **ngôn ngữ đang học**.

## 7. Lộ trình đề xuất

| Giai đoạn | Phạm vi | Thời lượng ước tính | Kết quả |
|---|---|---|---|
| 0 — Nền móng | Kiểm thử 5 người dùng trên bản hiện tại; token chung + dark mode web; hạ tầng i18n; bỏ placeholder; sửa ngõ cụt video lỗi | 1–1,5 tuần | Danh sách vấn đề đã xác thực; giao diện thống nhất màu/font |
| 1 — Điều hướng & Hôm nay | 4 tab mới; Home với Next action, mục tiêu, video gần đây; Library StatusChip | 2 tuần | Người dùng luôn biết bước tiếp theo |
| 2 — Hub video & Watch | Hub 4 tab; tiến độ chuẩn bị theo bước; Watch: tốc độ, lặp câu, chạm-giữ → Shadowing | 2 tuần | Vòng xem → luyện → nói liền mạch |
| 3 — Luyện tập & cảm xúc | Practice/Review: thanh tiến độ, sheet phản hồi, màn kết thúc; Shadowing liên tục; JAM 4/3/2 | 2 tuần | Phiên luyện có nhịp và có "phần thưởng" |
| 4 — Tôi & Onboarding | Từ đã học, lịch hoạt động, cài đặt; onboarding 4 bước | 1,5–2 tuần | Activation và giữ chân tăng |
| 5 — Đo & tinh chỉnh | Instrumentation sự kiện, A/B cho Next action, kiểm thử lại | liên tục | Quyết định dựa trên dữ liệu |

## 8. Phụ thuộc backend (cần task riêng, có duyệt)

Một số đề xuất cần API/schema mới, không làm được chỉ ở client:

- Thứ tự "Next action" và mục tiêu ngày (server tính, client hiển thị).
- Danh sách từ đã học của người học (endpoint chỉ đọc, phân trang).
- Chuỗi ngày / lịch hoạt động (cần lưu sự kiện hoạt động).
- Tiến độ chuẩn bị video theo bước (đã có trạng thái stage trong work intents; cần
  projection an toàn cho client).
- Chính sách retry cho video lỗi do kết quả AI không dùng được (xem mục "câu hỏi mở" trong
  báo cáo phiên làm việc; hiện DB cấm retry lỗi `permanent`).

## 9. Quyết định cần chủ dự án chốt

1. Ngôn ngữ giao diện mặc định: tiếng Việt, tiếng Anh, hay theo thiết bị?
2. Giữ palette evergreen/terracotta của Flutter làm thương hiệu chung?
3. Đồng ý cấu trúc 4 tab (Hôm nay / Thư viện / Luyện tập / Tôi)?
4. Mức độ gamification: chuỗi ngày và huy hiệu nhẹ, hay tối giản?
5. Thứ tự ưu tiên giữa giai đoạn 1–4 (đề xuất: 0 → 1 → 2 → 3 → 4).
