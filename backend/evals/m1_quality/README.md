# Bộ eval chất lượng M1 (offline)

Đầu vào và tiêu chuẩn chấm cho Companion theo vùng (40 tình huống: 30 EN, 10 ZH, 7 nhóm) và câu hỏi hiểu đoạn
(50 đoạn: 30 EN, 20 ZH; thường / dễ nhầm / thiếu dữ kiện). Chưa gọi model, API hay DB; không nối CI; không vào image Docker.

- `*.input.json`: phần được đưa cho model (cảnh, vùng, items, fixture từ điển cho `lookup_word`, lượt; đoạn nguồn).
- `*.expected.json`, `rubric/`: mục tiêu, kỳ vọng, tiêu chí đạt/rớt, mã lỗi. **Không đưa vào prompt.**
- `report/`: mẫu báo cáo trống và bảng chấm CSV điền sẵn id.
- `manifest.json`: commit nguồn `3f2e832`, phiên bản `companion-turn-v3`, `companion-agent-step-v3`,
  `region_questions_v1`, `region_questions_validator_v1`, dấu vân tay schema/giới hạn, blob hash các file đã đọc.

Mọi đoạn nguồn và câu `companion` trong history là văn bản tự soạn (nội dung gốc của dự án), không phải output của
model; fixture từ điển cũng tự soạn. Không có dữ liệu người học thật.

## Kiểm tra offline (từ gốc repo)

    python backend/evals/m1_quality/check_data.py
    python backend/evals/m1_quality/check_data.py --strict-contract
    python backend/evals/m1_quality/check_data.py --print-contract

## Ngưỡng
Đặc tả M1 §5: Companion ≥ 90% lượt đúng nguồn, 0 vi phạm cứng, p95 ≤ 4 s. Các ngưỡng khác ghi **Đề xuất** trong rubric.

## Rủi ro tương thích
- Nhánh refactor có thể đổi đường dẫn/tên file hợp đồng: chạy `--strict-contract`, xem lại rồi cập nhật `manifest.json`.
- `practice_lines` là chuỗi đã render theo `practice_line()`; đổi định dạng thì phải sửa dữ liệu.
- Fixture từ điển khác từ điển thật; tình huống lookup giả định `COMPANION_AGENT_TOOLS` bật.


## Runner offline (giả lập)

Runner offline (`runner.py`) chạy toàn bộ 40 tình huống Companion và 50 đoạn câu hỏi hiểu đoạn qua logic kiểm tra thật của `CompanionService` và `validate_region_questions` bằng provider và port giả. Runner luôn chạy kiểm tra hợp đồng nghiêm ngặt (`--strict-contract`) trước khi thực thi; nếu có lệch hợp đồng sẽ dừng ngay lập tức. Runner không kết nối mạng, không gọi model thật, không đọc `.env` hay kết nối DB.

```bash
# Chạy toàn bộ 40 tình huống Companion và 50 đoạn câu hỏi hiểu đoạn
python backend/evals/m1_quality/runner.py

# Chạy một tình huống hoặc một đoạn cụ thể theo ID
python backend/evals/m1_quality/runner.py --id cmp-en-01
python backend/evals/m1_quality/runner.py --id rq-en-01

# Lọc theo bộ (companion | region_questions) hoặc ngôn ngữ (en | zh)
python backend/evals/m1_quality/runner.py --track companion --language zh
python backend/evals/m1_quality/runner.py --track region_questions --language en

# Chọn chế độ giả lập lỗi (valid | valid_suggestion | schema_error | unoffered_ref | bad_tool | provider_error)
python backend/evals/m1_quality/runner.py --mock-mode unoffered_ref
```

### Báo cáo và kết quả
- Báo cáo chi tiết JSON và bảng điểm CSV được xuất vào `backend/.qualification_runs/` (thư mục được git bỏ qua).
- Báo cáo ghi nhận dấu vân tay thực thi (`execution_fingerprint`) gồm git commit, trạng thái uncommitted changes, run fingerprint và mã băm SHA-256 của từng file code/dữ liệu thực tế được nạp.
- Báo cáo phân biệt rõ: lượt/câu được phục vụ (`served`/`ready`), output bị server chặn/từ chối (`rejected`/`server_caught_codes`), và lỗi (`error`).
- Điểm chất lượng cần người duyệt đánh giá để trống (`pending_human_review`). Không tự cho đạt chỉ vì schema hợp lệ.
- Thời gian giả lập không phản ánh độ trễ model thật; token và chi phí chưa đo được để `null`.
- **Lưu ý:** 50 đoạn comprehension này là câu hỏi hiểu đoạn của vùng video (S6), không thay thế yêu cầu người duyệt chấm 50 câu Ôn nhanh của M1.
