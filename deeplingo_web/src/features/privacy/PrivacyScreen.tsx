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
      <p className="muted small">Bản nháp cập nhật ngày 29/10/2026, áp dụng cho bản thử nghiệm.</p>

      <h2>1. Chúng tôi thu thập gì</h2>
      <ul>
        <li><strong>Tài khoản:</strong> email và mật khẩu (Supabase quản lý; DeepLingo không đọc được mật khẩu), tên hiển thị, múi giờ.</li>
        <li><strong>Ngôn ngữ học:</strong> ngôn ngữ bạn học, ngôn ngữ giải thích, mục tiêu.</li>
        <li><strong>Thư viện:</strong> các video YouTube bạn thêm để học.</li>
        <li><strong>Kết quả học:</strong> câu trả lời trong bài tập, điểm và nhận xét, mức độ nắm từng từ, kỹ năng, lịch ôn tập.</li>
        <li><strong>Từ đã lưu và nhóm từ</strong> do bạn tạo.</li>
        <li><strong>Nhật ký luyện của từng video:</strong> câu đã nghe chép (số từ đúng và vài từ bị thiếu, không lưu nguyên câu bạn gõ), câu đã nói theo (không lưu điểm hay ghi âm), từ bạn đã tra, câu hỏi hiểu đoạn video bạn đã trả lời (đúng hay sai), đoạn bạn chọn học, số lượt nói với bạn đồng hành (không lưu lời nói) và bản tóm tắt cuối mỗi buổi. Bạn đồng hành dùng để nối tiếp buổi học.</li>
        <li><strong>Điều agent biết về bạn</strong> (chỉ khi bạn đồng ý xử lý giọng nói): các tín hiệu có cấu trúc, mỗi tín hiệu chỉ là một nhãn trong danh sách cố định: nhóm chủ đề bạn quan tâm, mục tiêu học bạn đã nói, loại lỗi ngữ pháp hay gặp, tốc độ nói và độ dài lượt nói. Không lưu tên người, địa điểm, nơi làm việc, quan hệ, sức khỏe, câu bạn đã nói hay trích dẫn.</li>
        <li><strong>Đồng ý xử lý giọng nói:</strong> thời điểm bạn đồng ý hoặc rút lại.</li>
        <li><strong>Các buổi nói:</strong> thời điểm, ngôn ngữ, loại và số giây, để tính chuỗi ngày luyện. Không có nội dung.</li>
      </ul>

      <h2>2. Chúng tôi không lưu gì</h2>
      <ul>
        <li><strong>Không lưu ghi âm giọng nói.</strong> Âm thanh khi luyện nói chỉ được giữ trong bộ nhớ lúc xử lý (với agent: từng lượt nói, tối đa 30 giây) rồi bỏ đi. Khi trò chuyện với agent, âm thanh từng lượt nói được gửi cho Microsoft Azure Speech để chấm phát âm; việc này nằm trong sự đồng ý xử lý giọng nói của bạn.</li>
        <li><strong>Không lưu nội dung cuộc trò chuyện</strong> với agent. Lời bạn nói chỉ được giữ tạm tối đa 15 phút để kiểm tra từ bạn đã dùng, rồi xóa; chỉ các tín hiệu ở mục 1 được giữ.</li>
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
        <li>Tín hiệu cá nhân hóa: giữ đến khi bạn xoá chúng hoặc xoá tài khoản. Bộ nhớ ghi chú dạng chữ của bạn đồng hành trước đây đã ngừng dùng; các ghi chú cũ sẽ bị xoá khi bảng cũ được gỡ.</li>
        <li>Nhật ký luyện: tự xoá sau <strong>90 ngày</strong>, hoặc khi bạn xoá video khỏi thư viện.</li>
        <li>Từ bạn đã tra (để đưa vào Ôn nhanh mà không cần lưu): tự xoá sau <strong>90 ngày</strong> kể từ lần tra gần nhất. Từ bạn bấm "Bỏ mục này" được giữ tới khi bạn thêm lại trong Từ của tôi.</li>
        <li>Dữ liệu khác: giữ đến khi bạn yêu cầu xoá tài khoản.</li>
      </ul>

      <h2>5. Quyền của bạn</h2>
      <ul>
        <li><strong>Xem và tải dữ liệu:</strong> nút "Tải dữ liệu của tôi" ở trang chủ (file JSON).</li>
        <li><strong>Đồng ý xử lý giọng nói:</strong> đồng ý một lần, bật hoặc tắt bất cứ lúc nào tại <Link to="/account">trang Profile</Link>. Khi tắt, agent không xử lý giọng nói của bạn, không phân tích và không chấm phát âm.</li>
        <li><strong>Điều agent biết về bạn:</strong> xem và xoá từng tín hiệu hoặc xoá hết tại trang Profile.</li>
        <li><strong>Xoá tài khoản:</strong> thẻ "Delete my account" ở trang Profile (gõ DELETE để xác nhận) xoá tài khoản và mọi dữ liệu riêng của bạn ngay. Video, transcript và từ điển dùng chung không bị xoá.</li>
        <li><strong>Sửa dữ liệu hoặc rút lại các sự đồng ý khác:</strong> gửi yêu cầu tới <code>[email liên hệ]</code> từ email bạn dùng để đăng nhập.</li>
      </ul>

      <h2>6. Nguồn từ điển</h2>
      <p>Nghĩa của từ lấy từ Wiktionary (CC BY-SA 4.0) và CC-CEDICT (CC BY-SA 4.0); danh sách từ dùng CEFR-J, Octanove và NGSL.</p>

      <h2>7. Thay đổi</h2>
      <p>Khi chính sách thay đổi, chúng tôi cập nhật ngày ở đầu trang và thông báo trong ứng dụng nếu thay đổi ảnh hưởng đến dữ liệu của bạn.</p>
    </div>
  );
}
