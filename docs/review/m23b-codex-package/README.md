# Gói rà soát Codex — M2.3b (ghi chi phí tại transport, không chặn)

Phạm vi: hai commit `94910ad` (sửa bốn điểm P1–P4 của rà soát `8ffb108`) và `b516365` (ghi kết quả chạy local).
Không push. Không áp migration ở đâu. Chưa bật `AI_COST_LEDGER_MODE=record` ở bất kỳ môi trường nào.

## Nội dung gói

| File | Nội dung |
|---|---|
| `01-fix-94910ad.diff` | Toàn bộ thay đổi từ `8ffb108` đến `94910ad` (code, test, migration nháp, tài liệu). |
| `02-local-run-b516365.diff` | Chỉ cập nhật runbook và STATUS sau lần chạy local. |
| `ai_cost_ledger_m2_3b.sql` | Migration nháp `20261021140000_ai_cost_ledger_m2_3b` (chưa áp, sau M2.3a). |
| `local-run-14of14.json` | Kết quả lần chạy harness local: 14/14 PASS, cleanup sạch. Run `20261021T105910Z-24d590`. |

## Đã làm, theo từng điểm

- **P1 — proxy.** `RecordingHttpxClient` ghi đè `_transport_for_url`: chỉ bọc transport mà httpx đã chọn cho URL của host AI, không gắn transport mới. Test so với một `DefaultHttpxClient` không ghi (HTTPS_PROXY, ALL_PROXY, NO_PROXY).
- **P2 — thời gian ghi sổ.** Mỗi lời gọi sổ chạy trên luồng riêng, giới hạn `LEDGER_CALL_SECONDS = 2.0`; mọi lời gọi sổ của một HTTP attempt chia chung `LEDGER_ATTEMPT_SECONDS = 4.0`. Hết giờ là kết quả chưa rõ. Timeout DB chung không đổi. Test: lời gọi không bao giờ trả lời không giữ request; ngân sách dùng chung giữa reserve và settle; hết ngân sách thì không gọi sổ nữa.
- **P3 — reservation chưa đối soát.** Không có tiến trình runtime nào đổi trạng thái. Báo cáo đọc `v3.ai_cost_call_charges` (migration nháp): reservation quá hạn chưa settle được tính đủ, `charge_basis = overdue_reserved`; view không đổi dòng nào. Kiểm chứng local: dòng thô vẫn `reserved`, charge qua view = reservation.
- **P4 — liên kết vùng/video.** Cột `work_key` trên `v3.ai_cost_calls`, RPC `reserve_ai_budget` nhận `p_work_key` (mặc định null). Không có scope, không có trần. Replay với work key khác bị DL102.

## Kiểm chứng

- Test offline: `tests/platform` 276 pass; full backend 2424 pass, 10 skipped; import-linter 19/19 kept.
- PostgreSQL 16.15 local, cả hai migration, 14 ca: 14/14 PASS, cleanup residue 0. Gồm ca mới `work_key_and_read_rule`. Chạy trên cluster dùng một lần, đã gỡ.
- Chưa chạy: dev, Supabase thật, provider AI thật, và chưa có test tải thật cho giới hạn thời gian sổ.

## Câu hỏi để rà soát

1. Giới hạn 2 s / 4 s có đủ cho Supabase thật? Hay có độ trễ RPC bình thường lớn hơn trong mạng đầy đủ?
2. Lời gọi sổ bị bỏ sau hết giờ vẫn có thể hoàn tất sau đó. Thứ tự reserve/settle lệch có sinh dòng không đúng (ví dụ settle đến trước reserve)? Hiện settle không có dòng sẽ báo 22023 và không ghi; reserve đến sau tạo dòng `reserved` và hết hạn được tính đủ. Có chấp nhận được không?
3. View đọc `clock_timestamp()`: báo cáo đọc tại thời điểm khác nhau có thể cho số khác nhau trong ranh giới expires_at. Có cần cố định mốc đọc không?
4. `work_key` không có ràng buộc khóa ngoại tới `region_preparation` hay `video`. Có muốn ràng buộc không, hay để nguyên vì sổ là bản ghi đo?
5. Chưa có sweep runtime nào gọi `expire_ai_budget` cho các dòng không scope. Đúng là chủ đích theo P3, hay cần một tiến trình đối soát có lịch?

## Ngoài phạm vi (giữ nguyên)

Không chặn, không trần, không phiên học (M2.3s), không companion, không tra từ, không deploy, không bật, không gọi AI thật, không ghi dev.
