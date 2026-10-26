# Chính sách quyền riêng tư DeepLingo (bản nháp)

Trạng thái: BẢN NHÁP, 2026-10-12, chưa được rà soát pháp lý. Áp dụng cho bản thử nghiệm
(development). Trước khi mở cho người dùng rộng rãi, cần người am hiểu pháp luật về bảo vệ
dữ liệu cá nhân (Nghị định 13/2023/NĐ-CP và luật hiện hành) xem lại. Chỗ `[email liên hệ]`
cần được chủ dự án điền.

Văn bản này là nguồn gốc của trang "Quyền riêng tư" trên web (`/privacy`) và trong ứng dụng.
Khi sửa ở đây, cập nhật cả hai nơi.

## 1. Chúng tôi thu thập gì

- **Tài khoản:** email và mật khẩu (do Supabase Auth quản lý; DeepLingo không đọc được mật
  khẩu), tên hiển thị, múi giờ.
- **Ngôn ngữ học:** ngôn ngữ bạn học, ngôn ngữ giải thích, mục tiêu.
- **Thư viện:** các video YouTube bạn thêm vào để học.
- **Kết quả học:** câu trả lời của bạn trong bài tập, điểm và nhận xét, mức độ nắm từng từ,
  kỹ năng, lịch ôn tập.
- **Từ đã lưu và nhóm từ** do bạn tạo.
- **Nhật ký luyện của từng video:** câu đã nghe chép (số từ đúng và vài từ bị thiếu, không lưu nguyên câu bạn gõ), câu đã nói theo (không lưu điểm hay ghi âm), từ bạn đã tra, câu hỏi hiểu đoạn video bạn đã trả lời (đúng hay sai), đoạn bạn chọn học, số lượt nói với bạn đồng hành (không lưu lời nói) và bản tóm tắt cuối mỗi buổi. Bạn đồng hành dùng để nối tiếp buổi học.
- **Trí nhớ của bạn đồng hành** (chỉ khi bạn cho phép): ghi chú ngắn về chủ đề bạn thích,
  lỗi hay gặp (kèm một câu bạn đã nói), từ đã dùng khi nói, cách bạn muốn được giúp, tóm tắt
  buổi trò chuyện.

## 2. Chúng tôi không lưu gì

- **Không lưu ghi âm giọng nói.** Âm thanh khi bạn luyện nói (shadowing, nói 1 phút, bạn
  đồng hành) chỉ được xử lý trong bộ nhớ rồi bỏ đi.
- **Không lưu toàn bộ cuộc trò chuyện** với bạn đồng hành; chỉ các ghi chú ngắn ở trên, và
  chỉ khi bạn cho phép.
- Không bán dữ liệu, không dùng cho quảng cáo.

## 3. Dữ liệu được gửi đến đâu

Để ứng dụng hoạt động, một phần dữ liệu được xử lý bởi các nhà cung cấp sau:

| Nhà cung cấp | Mục đích | Dữ liệu |
| --- | --- | --- |
| Supabase | Đăng nhập, lưu trữ dữ liệu | Toàn bộ dữ liệu ở mục 1 |
| Google Cloud | Máy chủ ứng dụng | Dữ liệu đi qua máy chủ khi bạn dùng app |
| Google Gemini (AI) | Chép lời video, giải thích nghĩa, chấm câu trả lời, bạn đồng hành | Nội dung video, câu trả lời và lời nói của bạn (dạng chữ hoặc âm thanh) trong lúc xử lý |
| Microsoft Azure Speech | Đọc câu trả lời của bạn đồng hành, chấm phát âm | Câu cần đọc; âm thanh khi chấm phát âm |
| Firebase Hosting | Phục vụ trang web | Không lưu dữ liệu học của bạn |

Việc các nhà cung cấp lưu giữ dữ liệu trong quá trình xử lý tuân theo điều khoản của họ.

## 4. Lưu trong bao lâu

- Ghi chú trí nhớ của bạn đồng hành: tự xoá sau **180 ngày**, tối đa 200 ghi chú mỗi ngôn ngữ.
- Nhật ký luyện: tự xoá sau **90 ngày**, hoặc khi bạn xoá video khỏi thư viện.
- Từ bạn đã tra (để đưa vào Ôn nhanh mà không cần lưu): tự xoá sau **90 ngày** kể từ lần tra gần nhất. Từ bạn bấm "Bỏ mục này" được giữ tới khi bạn thêm lại trong Từ của tôi.
- Dữ liệu khác: giữ đến khi bạn yêu cầu xoá tài khoản.

## 5. Quyền của bạn

- **Xem và tải dữ liệu:** dùng nút "Tải dữ liệu của tôi" trên web (file JSON), hoặc "Sao chép
  dữ liệu của tôi" trong ứng dụng.
- **Trí nhớ của bạn đồng hành:** xem, sửa lại cho đúng, xoá từng ghi chú, xoá hết hoặc tắt bất cứ
  lúc nào tại trang "What your companion remembers"; tắt là xoá toàn bộ ghi chú. Mỗi cuộc trò chuyện
  cho bạn biết bạn đồng hành đang dựa vào những ghi chú nào.
- **Rút lại sự đồng ý, sửa hoặc xoá dữ liệu, xoá tài khoản:** gửi yêu cầu tới
  `[email liên hệ]` từ email bạn dùng để đăng nhập. Chúng tôi phản hồi trong thời hạn pháp luật
  quy định.

## 6. Nguồn dữ liệu từ điển

Nghĩa của từ lấy từ Wiktionary (CC BY-SA 4.0) và CC-CEDICT (CC BY-SA 4.0); danh sách từ dùng
CEFR-J, Octanove và NGSL. Ghi nguồn hiển thị cạnh mỗi nghĩa.

## 7. Thay đổi

Khi chính sách thay đổi, chúng tôi cập nhật ngày ở đầu văn bản và thông báo trong ứng dụng
nếu thay đổi ảnh hưởng đến dữ liệu của bạn.
