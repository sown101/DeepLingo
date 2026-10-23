# Bàn giao ứng viên phát hành web M1 và bộ kiểm chứng độ trễ / toàn luồng

> **Thời điểm lập:** 2026-10-23  
> **Trạng thái ứng viên:** `BLOCKED` (Chưa triển khai môi trường live; chờ phê duyệt hạ tầng web production và backend enforce M2.3c)  
> **Thành phần sở hữu:** `deeplingo_web`, script E2E/report, công cụ audit release và tài liệu bàn giao này.  
> **Cam kết:** Giữ nguyên các thay đổi dirty của Codex; không sửa `STATUS.md`, backend production, prompt/evals, migration hay các file do Claude phụ trách.

---

## 1. Tổng quan & Trạng thái ứng viên

Bản ứng viên phát hành web M1 tập trung hoàn thiện:
1. **Luồng sản phẩm toàn diện trên trình duyệt:** Chạy lại và mở rộng chính bộ helper/script live (`m1_runtime_helpers.mjs`, `e2e_product_v1.mjs`, `e2e_review_leg.mjs`) phủ kín chuỗi thao tác: Home $\rightarrow$ Thư viện $\rightarrow$ Chọn vùng $\rightarrow$ Chờ chuẩn bị $\rightarrow$ Dictation / Companion $\rightarrow$ Tóm tắt phiên $\rightarrow$ Ôn nhanh $\rightarrow$ Hoàn tất.
2. **Kiểm chứng các nhánh thất bại và bất biến kiến trúc:** Chuẩn bị pending/failed, không có câu ôn, lỗi mạng/từ chối server, reload khôi phục vị trí, đổi vùng không rò rỉ dữ liệu cũ, lỗi ghi chưa rõ có retry cùng receipt, và cô lập hoàn toàn khỏi màn hình Review cũ đã nghỉ hưu.
3. **Bộ công cụ đo lường độ trễ Click-to-DOM:** Đo chính xác từ lúc người học tương tác đến khi câu hỏi và radio xuất hiện trên DOM; tổng hợp độc lập không trộn candidate, ngôn ngữ, origin hay điều kiện (cold/warm); từ chối kết luận khi chưa đủ $\ge 20$ mẫu.
4. **Công cụ đóng gói & Kiểm tra phát hành:** Thêm `--strict-release` cho `audit-build.mjs`, kiểm kê cấu hình build Vite, sinh manifest tự động ghi nhận source fingerprint, toolchain và checksums, thiết lập runbook triển khai/quay lui tách biệt hoàn toàn giữa frontend static và database.

> [!IMPORTANT]
> **Tuyên bố điều kiện phát hành:** Mọi kiểm thử trong tài liệu này được chạy ở chế độ **deterministic / offline local**. Chúng chứng minh tính đúng đắn về mặt logic và hợp đồng web, **không được dùng để tuyên bố đã nghiệm thu môi trường thật (live-qualified)**. Bản ứng viên được đánh dấu rõ ràng là `BLOCKED` trong manifest cho tới khi có hạ tầng web chính thức và backend M2.3c được duyệt.

---

## 2. Phần 1 — Hoàn thiện luồng sản phẩm bằng kiểm chứng trình duyệt

### 2.1. Tái sử dụng chính xác helper live
Không tạo thêm mock runner giả lập riêng. Toàn bộ kịch bản kiểm chứng sử dụng trực tiếp các hàm nghiệp vụ trong [`deeplingo_web/scripts/m1_runtime_helpers.mjs`](../../deeplingo_web/scripts/m1_runtime_helpers.mjs):
- `signIn(page, base, learner)`: Đăng nhập bằng tài khoản disposable, xử lý onboarding nếu có, kiểm tra và ngăn chặn liên kết tới Review cũ.
- `workspace(page, videoUrl, { tool })`: Hỗ trợ lựa chọn công cụ luyện tập giữa `dictation` (mặc định) hoặc `companion` qua biến môi trường `E2E_PRACTICE_TOOL`. Chọn đoạn transcript theo `E2E_SEGMENT_INDEX`, lưu từ vựng xuất hiện trong ngữ cảnh, thực hiện lượt luyện tập, và xác nhận kết thúc qua `/session-summary`.
- `quickReview(page)`: Thực hiện toàn bộ lượt Ôn nhanh, thu thập thời gian câu đầu tiên và từng bước chuyển câu, xác nhận hoàn tất tường minh từ máy chủ.

### 2.2. Các nhánh nghiệp vụ và failure paths đã được phủ
Trong [`deeplingo_web/e2e/deterministic/app.spec.ts`](../../deeplingo_web/e2e/deterministic/app.spec.ts), các ca kiểm thử mới đã được bổ sung và chứng minh:
1. **Chuẩn bị vùng pending / failed (`workspace region preparation...`):**
   - Khi vùng đang chuẩn bị (`preparation.status = "pending"`), hiển thị `· Preparing words for this part…`. Trình phát video và công cụ Dictation vẫn hoạt động bình thường, không chặn người học xem video hoặc gõ chính tả.
   - Khi chuẩn bị gặp lỗi (`preparation.status = "failed"` và `retryable = true`), thanh vùng hiển thị ghi chú lỗi kèm nút `Retry`.
   - Bấm `Retry` gửi lại đúng `PUT .../workspace/region` để xin chuẩn bị lại cùng một vùng.
2. **Không có câu ôn (`Quick review empty state...`):**
   - Khi `/learner/me/quick-review` trả về `due_count: 0, new_count: 0`, thẻ Home hiển thị `"Nothing to review right now. Save words while you watch to practise them here."` và **ẩn hoàn toàn nút Start**.
   - Nếu người học truy cập trực tiếp URL `/review/quick`, phiên kết thúc ngay lập tức mà không có câu hỏi (`status: "completed"`), giao diện hiển thị màn hình hoàn tất sạch sẽ (`"Quick review done"`), có liên kết về Home / My words, không bị crash hay kẹt màn hình loading.
3. **Lỗi mạng & Thử lại chấm điểm giữ nguyên biên nhận (`assessment network error...`):**
   - Khi cuộc gọi chấm điểm `POST **/attempts/*/assess` gặp lỗi mạng (abort/500), `SessionErrorCard` kích hoạt hiển thị thông báo an toàn: `"Your answer was saved. Retry assessment."` cùng nút `Retry assessment`.
   - Nhấn `Retry assessment` thực hiện gọi lại chính xác attempt receipt cũ (`QR_ATTEMPT`), không sinh attempt mới, không tự tính điểm cục bộ. Khi backend trả kết quả thành công, phản hồi chấm điểm được hiển thị trọn vẹn.
4. **Đổi vùng học không rò rỉ dữ liệu cũ (`changing region updates workspace...`):**
   - Người học chọn đoạn 1, sau đó nhấn `Change part` chọn đoạn 2. `PUT .../workspace/region` cập nhật vùng mới.
   - Giao diện cập nhật đúng ranh giới thời gian và số câu của đoạn 2. Các từ vựng và hội thoại của đoạn 1 được dọn dẹp, không hiển thị chồng chéo.
5. **Reload / Khôi phục phiên làm việc (`reloading /watch restores saved region...`):**
   - Khi tải lại trang `/library/videos/:id/watch`, vị trí phát (`position_ms`) và vùng học (`region`) đã lưu trên máy chủ được khôi phục nguyên vẹn mà không bắt người học chọn lại từ đầu.
6. **Không báo hoàn tất khi backend từ chối (`server refusal on session summary...`):**
   - Khi `POST **/session-summary` bị máy chủ từ chối (500 hoặc `completed: false`), giao diện hiển thị thông báo lỗi `"We could not make your summary. Please try again."`. Thẻ tóm tắt hoàn tất và nút chuyển sang phần tiếp theo tuyệt đối không xuất hiện.
7. **Bảo toàn bất biến điều hướng:**
   - Trang Home không chứa bất kỳ liên kết nào tới đường dẫn Review cũ (`/review`).
   - Màn hình Progress theo mastery bị ẩn (redirect về Home theo M1 Q1).

---

## 3. Phần 2 — Phép đo độ trễ đầu cuối (Click-to-DOM)

### 3.1. Phương pháp đo tương tác thực tế
Thời gian độ trễ được tính bằng `performance.now()` ngay trước khi kích hoạt sự kiện click của người học và dừng lại khi câu hỏi mới thực sự xuất hiện trên DOM:
- **Câu đầu tiên (`first_question_ms`):** Bắt đầu trước khi click nút `Start` tại thẻ Quick review trên Home $\rightarrow$ kết thúc khi `heading.activity-question` khớp nội dung câu hỏi và radio input đầu tiên có `aria-checked="false"`, `disabled=false`.
- **Chuyển câu (`next_question_ms`):** Bắt đầu trước khi click nút `Continue` sau feedback $\rightarrow$ kết thúc khi câu hỏi kế tiếp được render và radio options được reset trạng thái sẵn sàng.

### 3.2. Bộ tổng hợp nghiêm ngặt (`summarize_m1_latency.mjs`)
Bộ tổng hợp được cập nhật và machine-checked qua các quy tắc:
- **Tách biệt điều kiện:** Không cho phép trộn lẫn giữa các điều kiện chạy `cold` (trang tải mới, cold cache) và `warm` (đã nạp sẵn bundle/session). Thuộc tính `condition` được ghi nhận tường minh trong từng báo cáo.
- **Không trộn đối tượng đo:** Từ chối ngay lập tức nếu danh sách báo cáo có sự pha trộn giữa các `candidate`, `language`, `web_origin` hoặc `condition` khác nhau.
- **Chống đếm lặp:** Mỗi báo cáo phải có `run_id` (UUIDv4) duy nhất; nếu trùng lặp sẽ ném lỗi.
- **Không bỏ qua lỗi:** Chỉ các lượt chạy có `functional === "passed"` và `cleanup === "passed"` mới được đưa vào tính toán.
- **Ngưỡng mẫu tối thiểu (Sample Barrier):** Yêu cầu tối thiểu **20 mẫu độc lập** cho mỗi chỉ số. Nếu $n < 20$, kết quả $p95$ được gán `null`, mục tiêu đánh giá là `null` và tổng thể là `qualified: false`. Không bao giờ kết luận "đạt" khi thiếu dữ liệu.
- **Tiêu chuẩn đạt:**
  - Câu đầu tiên: $p95 \le 1000$ ms.
  - Chuyển câu: $p95 \le 300$ ms.

### 3.3. Báo cáo trực quan & JSON
Lệnh tổng hợp hỗ trợ cả định dạng bảng tóm tắt dễ đọc cho kỹ sư vận hành và JSON máy đọc:
```bash
node scripts/summarize_m1_latency.mjs report-1.json report-2.json ...
```
Định dạng xuất mẫu:
```text
=== M1 Latency Qualification Report ===
Candidate:   m1-candidate-web-20261023
Language:    en
Web Origin:  https://app.deeplingo.com
Condition:   cold
Total Runs:  20
----------------------------------------
First Question (Click-to-DOM, Target <= 1000ms):
  Samples:   20 (required: 20)
  p95:       885.4 ms
  Max:       940.1 ms
  Status:    PASS (p95: 885.4ms <= 1000ms)
Next Question Transitions (Click-to-DOM, Target <= 300ms):
  Samples:   60 (required: 20)
  p95:       240.2 ms
  Max:       275.0 ms
  Status:    PASS (p95: 240.2ms <= 300ms)
----------------------------------------
OVERALL QUALIFICATION: QUALIFIED (PASS)
========================================
```

---

## 4. Phần 3 — Bản ứng viên phát hành có thể kiểm tra

### 4.1. Kiểm kê cơ chế cấu hình web
Web DeepLingo là một Single Page Application (React 18 + Vite). Cơ chế cấu hình tuân theo các nguyên tắc:
1. **Biến môi trường inlined:** Vite inlined các biến `import.meta.env.VITE_*` vào thẳng bundle JavaScript tại thời điểm chạy lệnh `npm run build`.
2. **Tập biến được phép:**
   - `VITE_API_BASE_URL`: Bắt buộc là đường dẫn tương đối `/api/v1/v3` (khi triển khai cùng origin qua reverse proxy Caddy/Nginx) hoặc URL tuyệt đối `https://.../api/v1/v3`.
   - `VITE_SUPABASE_URL`: Bắt buộc là URL HTTPS (ví dụ `https://sqlcckgdfxyrepqawahn.supabase.co`).
   - `VITE_SUPABASE_PUBLISHABLE_KEY`: Khóa anon publishable public của Supabase.
3. **Cơ chế phòng thủ runtime (`isSafeProductionApiOrigin`):**
   Trong môi trường production (`import.meta.env.PROD = true`), ứng dụng tự động kiểm tra và từ chối khởi động nếu `apiBaseUrl` trỏ về `localhost`, `127.0.0.1`, `::1`, các dải IP riêng tư RFC 1918 (10.*, 172.16-31.*, 192.168.*) hoặc tên miền nội bộ (`.local`, `.test`).
4. **Phân biệt artifact dev và release:**
   - Bản build chạy với `.env.local` trỏ về `localhost:8000` chỉ phục vụ kiểm thử cục bộ.
   - Bản ứng viên phát hành bắt buộc phải build với biến môi trường production (`VITE_API_BASE_URL=/api/v1/v3`).

### 4.2. Công cụ kiểm tra preflight phát hành
- **`npm run audit:release` (`scripts/audit-build.mjs --strict-release`):**
  - Quét toàn bộ thư mục `dist/`.
  - Từ chối nếu có source map (`.map`).
  - Từ chối nếu phát hiện secrets (service-role key, AI API keys, database connection strings).
  - Từ chối nếu có bất kỳ biến `VITE_` lạ nào ngoài 3 biến tiêu chuẩn.
  - Ở chế độ `--strict-release`: phát hiện và chặn đứng mọi địa chỉ localhost vô tình bị inlined vào code ứng dụng.
- **`npm run check:bundle` (`scripts/measure-bundle.mjs --budget 115`):**
  - Kiểm soát ngân sách bundle ban đầu: Initial JS gzip hiện đạt **112.4 KiB**, nằm trong trần ngân sách **115.0 KiB**.

### 4.3. Manifest ứng viên phát hành
Công cụ [`deeplingo_web/scripts/generate-release-manifest.mjs`](../../deeplingo_web/scripts/generate-release-manifest.mjs) tự động thu thập và ghi nhận:
- Commit SHA hiện tại, trạng thái dirty của worktree.
- SHA-256 fingerprint của toàn bộ mã nguồn `src/`.
- Phiên bản công cụ (Node 22+, React 18.3.1, Vite 5.4.3, TypeScript 5.5.4, Playwright 1.63.0).
- Checksum SHA-256 của từng file artifact trong thư mục `dist/`.
- Hợp đồng an toàn: `secrets_inlined = false`.
- Giới hạn video: `content_max_video_seconds = 900`, trần cứng 60 phút.
- Ghi nhận trạng thái:
  ```json
  "release_status": {
    "status": "BLOCKED",
    "blockers": [
      "Production web hosting domain and DNS are not yet provisioned or authorized",
      "Development backend sqlcckgdfxyrepqawahn is qualified only for development; live enforce mode (M2.3c) is pending Claude qualification",
      "Live AI quota/budget is not yet authorized for production pilot"
    ]
  }
  ```

### 4.4. Runbook Triển khai và Quay lui (Deployment & Rollback)

#### A. Các bước trước khi triển khai (Pre-deployment Gate)
1. Xác nhận branch/commit đã qua review đầy đủ.
2. Kiểm tra endpoint `/ready` của backend đích trả về `200 OK` (PostgREST và Redis đều sẵn sàng).
3. Chạy toàn bộ kiểm tra chất lượng web:
   ```bash
   npm run typecheck
   npm run test
   npm run build
   npm run audit:release
   npm run check:bundle
   npm run test:e2e:deterministic
   npm run manifest:release
   ```

#### B. Quy trình triển khai (Deployment)
1. Đẩy các file tĩnh trong thư mục `dist/` lên hạ tầng lưu trữ tĩnh / CDN (S3, Cloudflare Pages, hoặc thư mục web của Nginx/Caddy).
2. Thiết lập header bảo mật: `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`.
3. Kiểm tra reverse proxy chuyển tiếp đúng `/api/v1/v3` về backend FastAPI mà không cắt xén header `Authorization`.

#### C. Bảng kiểm sau triển khai (Post-deployment Smoke)
1. Truy cập root `/`: Tải đúng `index.html`, mã phản hồi `200 OK`.
2. Kiểm tra route bảo vệ: Truy cập `/home` khi chưa đăng nhập $\rightarrow$ chuyển hướng chính xác về `/signin`.
3. Chạy 1 lượt E2E smoke với tài khoản disposable qua script `e2e_product_v1.mjs`.

#### D. Điều kiện dừng và Quy trình quay lui (Rollback)
- **Điều kiện kích hoạt rollback:**
  - Endpoint `/ready` trả về 503 kéo dài.
  - Lượt E2E smoke thất bại ở bất kỳ công đoạn nào.
  - Phục hồi session bị lỗi hoặc phát hiện lỗi phân quyền auth.
- **Nguyên tắc phân lập quay lui:**
  > [!CAUTION]
  > **Tách rời Frontend và Database:** Web client là gói giao diện tĩnh tiêu thụ các API có tính tương thích tiến (forward-compatible). Khi gặp sự cố web, **chỉ thực hiện trỏ máy chủ web / CDN về bản build trước đó**. Tuyệt đối **không thực hiện down-migration hoặc can thiệp dữ liệu PostgreSQL** để phục vụ việc rollback frontend.

---

## 5. Phần 4 — Gói chạy thật chờ tích hợp (Staging/Dev Package)

### 5.1. Trình tự thực thi
Khi hạ tầng và tài khoản kiểm thử đã được cấp phép, kỹ sư vận hành thực hiện theo đúng trình tự:
```bash
# 1. Kiểm tra preflight môi trường
python scripts/e2e_learner.py check

# 2. Khởi tạo tài khoản kiểm thử dùng một lần
python scripts/e2e_learner.py setup

# 3. Chạy kiểm chứng E2E và thu thập độ trễ (lặp lại >= 20 lượt cho mỗi điều kiện)
export E2E_WEB_ORIGIN="https://<web-target-origin>"
export E2E_RELEASE_ID="m1-candidate-web-20261023"
export E2E_REPORT="artifacts/m1-runs/report-01.json"
export E2E_VIDEO_URL="https://youtu.be/B-yFC4n6nfA"
export E2E_SEGMENT_INDEX="0"
export E2E_LANGUAGE="en"
export E2E_CONDITION="cold"

node scripts/e2e_product_v1.mjs <state_path>

# 4. Tổng hợp độ trễ sau khi thu thập đủ 20 lượt
node scripts/summarize_m1_latency.mjs artifacts/m1-runs/report-*.json
```

### 5.2. Tác động dữ liệu và giới hạn an toàn AI
- **Nhập video:** Video kiểm thử đã được chuẩn bị sẵn trên môi trường development (`B-yFC4n6nfA`). Lượt nhập video vào Library chỉ tạo liên kết `v3.learner_videos`, không sinh tác vụ AI.
- **Chuẩn bị vùng:** Vùng segment 0 của video đã có dữ liệu trong `v3.video_region_preparations`. `PUT .../workspace/region` tái sử dụng dữ liệu đã có, **không gọi AI**.
- **Trần bảo vệ:** Trong trường hợp tiến trình vô tình kích hoạt chuẩn bị mới, cổng giữ chỗ cục bộ `BoundedEgressGate` chặn cứng tối đa **7 requests** (trần giữ chỗ an toàn \$1.25 local, chi phí thực tế dự kiến \$0.0015–\$0.015). Nếu chạm trần, harness lập tức dừng khẩn cấp.
- **Luyện tập & Ôn nhanh:** Chỉ ghi nhận sự kiện luyện tập và trạng thái ôn tập vào bảng của người học, hoàn toàn không gọi AI.

### 5.3. Dọn dẹp dữ liệu (Cleanup)
- Script `e2e_learner.py cleanup <state_path>` tự động dọn sạch 100% dữ liệu phát sinh gắn với `user_id` của tài khoản thử nghiệm:
  - `v3.learner_practice_events`
  - `v3.learner_session_summaries`
  - `v3.learner_region_preparation_requests`
  - `v3.learner_video_workspaces`
  - `v3.learner_videos`
  - `v3.quick_review_sessions`
  - Xóa tài khoản trong Supabase Auth.
- Toàn bộ nội dung dùng chung (`videos`, `transcripts`, `segments`, `concepts`, `learning_objects`, `video_region_preparations`, `video_region_questions`) được bảo toàn nguyên vẹn.

### 5.4. Các phần phụ thuộc vào Backend / Claude
1. **Kiểm chứng chế độ enforce M2.3c:** Chờ Claude hoàn thiện kiểm chứng local và áp dụng gói dev M2.3c trên Supabase.
2. **Cấp phát Hostname & Chứng chỉ HTTPS:** Cần tên miền chính thức và cấu hình TLS cho cả web frontend và backend API trước khi mở pilot.
3. **Chốt hạn ngạch AI nhà cung cấp:** Cần chủ dự án phê duyệt hạn ngạch gọi Gemini thật cho các video mới ngoài danh mục đã chuẩn bị sẵn.

---

## 6. Tổng hợp kết quả kiểm chứng đã chạy

| Hạng mục kiểm chứng | Công cụ / Lệnh | Kết quả thực tế |
| :--- | :--- | :--- |
| **Typecheck** | `npm run typecheck` | **PASS** (0 lỗi, strict TypeScript 5) |
| **Unit tests** | `npm run test` (Vitest) | **389/389 PASS** (48 test files, 32.95s) |
| **Browser Deterministic** | `npm run test:e2e:deterministic` (Playwright) | **44/44 PASS** (tăng từ 38 lên 44 tests, 26.5s) |
| **Node Helper Tests** | `node --test scripts/*.test.mjs` | **6/6 PASS** (tăng từ 5 lên 6 tests, 383ms) |
| **Audit Build Release** | `npm run audit:release` | **PASS** (0 secrets, 0 source maps, 0 unexpected vars, chặn localhost) |
| **Bundle Budget** | `npm run check:bundle` | **PASS** (Initial JS gzip: **112.4 KiB** / trần 115 KiB) |

---

## 7. Danh mục file sở hữu và bàn giao

Các file thuộc phạm vi sở hữu của gói công việc này:
1. [`deeplingo_web/scripts/m1_runtime_helpers.mjs`](../../deeplingo_web/scripts/m1_runtime_helpers.mjs): Hỗ trợ công cụ Dictation và Companion, bổ sung trường `condition` (`cold`/`warm`).
2. [`deeplingo_web/scripts/summarize_m1_latency.mjs`](../../deeplingo_web/scripts/summarize_m1_latency.mjs): Bổ sung kiểm soát không trộn condition, xuất báo cáo nhân bản trực quan và JSON.
3. [`deeplingo_web/scripts/summarize_m1_latency.test.mjs`](../../deeplingo_web/scripts/summarize_m1_latency.test.mjs): Kiểm thử đơn vị cho việc từ chối trộn condition, kiểm tra mẫu và xuất báo cáo.
4. [`deeplingo_web/scripts/audit-build.mjs`](../../deeplingo_web/scripts/audit-build.mjs): Thêm cờ `--strict-release` phát hiện và từ chối localhost trong bản release candidate.
5. [`deeplingo_web/scripts/generate-release-manifest.mjs`](../../deeplingo_web/scripts/generate-release-manifest.mjs): Công cụ sinh manifest release tự động.
6. [`deeplingo_web/release-candidate-manifest.json`](../../deeplingo_web/release-candidate-manifest.json): Manifest ứng viên phát hành ghi nhận trạng thái `BLOCKED`.
7. [`deeplingo_web/package.json`](../../deeplingo_web/package.json): Bổ sung script `audit:release` và `manifest:release`.
8. [`deeplingo_web/e2e/deterministic/app.spec.ts`](../../deeplingo_web/e2e/deterministic/app.spec.ts): Bổ sung 6 kịch bản kiểm thử trình duyệt deterministic cho các failure paths.
9. [`docs/review/m1-web-release-handoff.md`](m1-web-release-handoff.md): Tài liệu báo cáo bàn giao chi tiết này.
