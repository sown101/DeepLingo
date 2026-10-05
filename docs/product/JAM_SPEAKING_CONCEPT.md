# JAM — "Just A Minute" speaking practice

Trạng thái: **v1 đã triển khai** (backend, web, Flutter) theo
[ADR-014](../architecture/adr/014-speaking-practice.md). Các mục "Phát triển tiếp"
là đề xuất, chưa được duyệt triển khai.

## 1. Ý tưởng cốt lõi

Người học nói liên tục **60 giây** về một chủ đề. Trong lúc nói, các **từ vựng / ngữ
pháp đã học** trong thư viện video của chính họ hiện lên đúng lúc có thể dùng được
("Try using: *prefer* — dùng khi so sánh các mùa"). Kết thúc lượt, người học nhận
báo cáo về độ trôi chảy, lỗi ngữ pháp/từ vựng (trích nguyên văn lời họ nói), những
từ đã học có thể dùng mà bỏ lỡ, và điểm phát âm.

Vì sao hiệu quả:

- **Pushed output** (Swain): phải tự tạo câu → lộ ra lỗ hổng mà nghe/đọc không thấy.
- **Retrieval in production**: từ đã học chỉ thật sự "thuộc" khi dùng được trong lời nói.
  Gợi ý đúng ngữ cảnh biến vốn từ thụ động thành chủ động.
- **Fluency under time pressure**: giới hạn 60 giây giống luật chơi BBC "Just a
  Minute" (không ngập ngừng, không lặp, không lạc đề) — buộc nói tiếp thay vì dừng
  dịch trong đầu.

## 2. Luồng trải nghiệm (v1)

| Bước | Người học thấy | Hệ thống làm |
|---|---|---|
| Chọn chủ đề | 24 chủ đề theo nhóm (đời sống, du lịch, ý kiến…) hoặc "Surprise me" | Chủ đề lấy từ danh mục server theo ID — không nhận chữ tự do từ client |
| Chuẩn bị | Câu hỏi bằng ngôn ngữ đang học, 3 gợi ý ý tưởng, 6–8 thẻ từ đã học (kèm nghĩa), cụm từ mới hữu ích | LLM chọn từ **chỉ trong** danh sách từ đã học của người học (ưu tiên từ đã luyện), viết mẹo dùng + "triggers" |
| Đếm ngược 3-2-1 | | Xin quyền micro trước, không thu âm trong lúc đếm |
| Nói 60s | Đồng hồ, mức micro, lời nói hiện ra mỗi ~6s, thẻ gợi ý bật lên, từ đã dùng chuyển ✓ | Mỗi 6s gửi một đoạn → chép lời nguyên văn → so khớp trigger/từ đã dùng (thuật toán cố định) |
| Báo cáo | Thời gian nói, tốc độ (từ/phút), số từ đã học dùng được, từ đệm (um/uh), số lần ngừng dài, nhận xét, lỗi cần sửa, cơ hội bỏ lỡ, điểm phát âm | Chép lời toàn bài → số liệu tất định → LLM nhận xét (lỗi phải trích đúng nguyên văn) → Azure chấm phát âm 2 lượt (dùng transcript làm câu tham chiếu) |

Nguyên tắc không đổi: JAM là **luyện tập**, không đổi mastery/lịch ôn; không lưu audio.

## 3. Cơ chế gợi ý "đúng lúc"

1. Lúc bắt đầu, coach chọn từ đã học phù hợp chủ đề và sinh **triggers** — những từ
   người học hay nói *ngay trước* khi từ đó trở nên hữu ích (ví dụ *prefer* ← "better",
   "than summer").
2. Mỗi đoạn 6 giây được chép lời. Nếu đoạn chứa trigger mà từ gợi ý chưa được dùng →
   thẻ "Try using…" bật lên 7 giây (tối đa 2 thẻ cùng lúc, mỗi từ chỉ bật một lần).
3. Nếu người học nói đúng từ đó → thẻ chuyển ✓, không làm phiền nữa.

Độ trễ hiện tại ≈ 6s (độ dài đoạn) + 1–2s chép lời. Đủ cho gợi ý "câu tiếp theo",
chưa phải tức thời từng từ (xem mục 5).

## 4. Chỉ số thành công đề xuất

- Tỷ lệ lượt JAM hoàn thành (≥ 45s nói) / lượt bắt đầu.
- **Learned-item uptake**: số từ đã học được dùng / số từ gợi ý, theo tuần.
- Xu hướng từ đệm/phút và số lần ngừng dài giảm qua các lượt cùng chủ đề.
- Số người dùng JAM ≥ 3 lần/tuần; tương quan với giữ chân D7/D30.

## 5. Phát triển tiếp (đề xuất, cần duyệt từng mục)

**Ngắn hạn (không cần đổi schema)**

- **Chế độ 4/3/2** (Nation): nói cùng chủ đề 3 lần với 60 → 45 → 30 giây; mỗi lần
  phải giữ đủ ý → tăng tốc độ tự nhiên. Báo cáo so sánh 3 lượt.
- **Luật JAM vui**: "buzzer" khi ngừng > 3s, lặp cùng một từ > 3 lần, hoặc lạc đề
  (on_topic=false) → điểm thử thách, không phải điểm năng lực.
- **Chủ đề từ video vừa xem**: "Kể lại / nêu ý kiến về video *X*" — gợi ý ưu tiên từ
  của chính video đó (vòng lặp xem → học → nói).
- **Độ khó theo trình độ**: A2 30s + nhiều gợi ý; B1 60s; B2 90s ít gợi ý; C1 không
  gợi ý, thưởng khi tự dùng từ đã học.
- **Nối JAM ↔ Shadowing**: từ phát âm yếu trong báo cáo → mở Shadowing các câu trong
  thư viện chứa đúng từ đó.
- **Nghe lại có đánh dấu**: phát lại bản ghi kèm transcript, tô các đoạn lỗi.

**Trung hạn (cần schema + quyết định của owner)**

- **Lịch sử & tiến bộ**: lưu báo cáo (không lưu audio) để vẽ biểu đồ WPM, từ đệm,
  uptake theo thời gian. Cần migration + chính sách xóa dữ liệu.
- **Đưa vào mastery có kiểm soát**: việc dùng đúng từ đã học trong JAM có thể trở
  thành tín hiệu cho chiều `production`/`speaking` của ConceptMastery — **chỉ** sau một
  ADR mới về evidence policy, hiệu chuẩn và chống giả mạo (ADR-014 hiện cấm).
- **Thử thách theo tuần / chia sẻ thẻ kết quả**, chuỗi ngày nói (streak).

**Dài hạn**

- **Gợi ý tức thời**: streaming ASR qua WebSocket (độ trễ < 1s), hoặc ASR trên máy làm
  lớp hiển thị, server vẫn giữ quyền chấm cuối.
- **Hội thoại 2 chiều**: AI đặt câu hỏi phụ sau 60s ("Why do you prefer autumn?"),
  chuyển JAM thành mini-interview.

## 6. Rủi ro đã biết

- Chép lời với giọng địa phương/ồn nền có thể sai → gợi ý/nhận xét sai; mọi nhận xét
  phải trích nguyên văn transcript nên lỗi có thể nhìn thấy, không bịa.
- Chi phí: mỗi lượt ≈ 10 lần chép lời đoạn + 1 lần toàn bài + 2 lần LLM + 1 lần Azure.
  Đã có giới hạn tần suất theo người dùng (trong một process).
- Chủ đề cố định 24 mục; cần mở rộng/bản địa hoá khi có người dùng thật.
