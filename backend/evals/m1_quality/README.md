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
- Chưa có runner: cần chạy qua `CompanionService` với port giả và `validate_region_questions`, được duyệt chi phí.
