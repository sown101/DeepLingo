import { Link } from "react-router-dom";

// Mirrors docs/product/PRIVACY_NOTICE.md (draft). Update both together.
const PROVIDERS: [string, string, string][] = [
  ["Supabase", "Đăng nhập, lưu trữ dữ liệu", "Toàn bộ dữ liệu ở mục 1"],
  ["Google Cloud", "Máy chủ ứng dụng", "Dữ liệu đi qua máy chủ khi bạn dùng app"],
  ["Google Gemini (AI)", "Chép lời video, giải thích nghĩa, chấm câu trả lời, bạn đồng hành",
    "Nội dung video, câu trả lời và lời nói của bạn trong lúc xử lý"],
  ["Microsoft Azure Speech", "Đọc câu trả lời của bạn đồng hành, chấm phát âm",
    "Câu cần đọc; âm thanh khi chấm phát âm"],
  ["Firebase Hosting", "Phục vụ trang web", "Không lưu dữ liệu học của bạn"],
];

export function PrivacyScreen() {
  return (
    <div className="page privacy-screen">
      <h1>Quyền riêng tư</h1>
      <p className="muted small">Bản nháp ngày 12/10/2026, áp dụng cho bản thử nghiệm.</p>

      <h2>1. Chúng tôi thu thập gì</h2>
      <ul>
        <li><strong>Tài khoản:</strong> email và mật khẩu (Supabase quản lý; DeepLingo không đọc được mật khẩu), tên hiển thị, múi giờ.</li>
        <li><strong>Ngôn ngữ học:</strong> ngôn ngữ bạn học, ngôn ngữ giải thích, mục tiêu.</li>
        <li><strong>Thư viện:</strong> các video YouTube bạn thêm để học.</li>
        <li><strong>Kết quả học:</strong> câu trả lời trong bài tập, điểm và nhận xét, mức độ nắm từng từ, kỹ năng, lịch ôn tập.</li>
        <li><strong>Từ đã lưu và nhóm từ</strong> do bạn tạo.</li>
        <li><strong>Nhật ký luyện của từng video:</strong> câu đã nghe chép (số từ đúng và vài từ bị thiếu, không lưu nguyên câu bạn gõ), câu đã nói theo (không lưu điểm hay ghi âm), từ bạn đã tra, câu hỏi hiểu đoạn video bạn đã trả lời (đúng hay sai), đoạn bạn chọn học, số lượt nói với bạn đồng hành (không lưu lời nói) và bản tóm tắt cuối mỗi buổi. Bạn đồng hành dùng để nối tiếp buổi học.</li>
        <li><strong>Trí nhớ của bạn đồng hành</strong> (chỉ khi bạn cho phép): ghi chú ngắn về chủ đề bạn thích, lỗi hay gặp, từ đã dùng khi nói, cách bạn muốn được giúp, tóm tắt buổi trò chuyện.</li>
      </ul>

      <h2>2. Chúng tôi không lưu gì</h2>
      <ul>
        <li><strong>Không lưu ghi âm giọng nói.</strong> Âm thanh khi luyện nói chỉ được xử lý trong bộ nhớ rồi bỏ đi.</li>
        <li><strong>Không lưu toàn bộ cuộc trò chuyện</strong> với bạn đồng hành, chỉ các ghi chú ngắn ở trên khi bạn cho phép.</li>
        <li>Không bán dữ liệu, không dùng cho quảng cáo.</li>
      </ul>

      <h2>3. Dữ liệu được gửi đến đâu</h2>
      <div className="table-scroll">
        <table>
          <thead><tr><th>Nhà cung cấp</th><th>Mục đích</th><th>Dữ liệu</th></tr></thead>
          <tbody>
            {PROVIDERS.map(([name, purpose, data]) => (
              <tr key={name}><td>{name}</td><td>{purpose}</td><td>{data}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>4. Lưu trong bao lâu</h2>
      <ul>
        <li>Ghi chú trí nhớ của bạn đồng hành: tự xoá sau <strong>180 ngày</strong>, tối đa 200 ghi chú mỗi ngôn ngữ.</li>
        <li>Nhật ký luyện: tự xoá sau <strong>90 ngày</strong>, hoặc khi bạn xoá video khỏi thư viện.</li>
        <li>Từ bạn đã tra (để đưa vào Ôn nhanh mà không cần lưu): tự xoá sau <strong>90 ngày</strong> kể từ lần tra gần nhất. Từ bạn bấm "Bỏ mục này" được giữ tới khi bạn thêm lại trong Từ của tôi.</li>
        <li>Dữ liệu khác: giữ đến khi bạn yêu cầu xoá tài khoản.</li>
      </ul>

      <h2>5. Quyền của bạn</h2>
      <ul>
        <li><strong>Xem và tải dữ liệu:</strong> nút "Tải dữ liệu của tôi" ở trang chủ (file JSON).</li>
        <li><strong>Trí nhớ của bạn đồng hành:</strong> xem, xoá hoặc tắt tại <Link to="/companion/memory">trang trí nhớ</Link>; tắt là xoá toàn bộ ghi chú.</li>
        <li><strong>Rút lại sự đồng ý, sửa hoặc xoá dữ liệu, xoá tài khoản:</strong> gửi yêu cầu tới <code>[email liên hệ]</code> từ email bạn dùng để đăng nhập.</li>
      </ul>

      <h2>6. Nguồn từ điển</h2>
      <p>Nghĩa của từ lấy từ Wiktionary (CC BY-SA 4.0) và CC-CEDICT (CC BY-SA 4.0); danh sách từ dùng CEFR-J, Octanove và NGSL.</p>

      <h2>7. Thay đổi</h2>
      <p>Khi chính sách thay đổi, chúng tôi cập nhật ngày ở đầu trang và thông báo trong ứng dụng nếu thay đổi ảnh hưởng đến dữ liệu của bạn.</p>
    </div>
  );
}
