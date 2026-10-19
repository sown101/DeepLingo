import 'package:flutter/material.dart';

import '../../../design_system/theme/app_theme_extension.dart';
import '../../../design_system/tokens/app_spacing.dart';
import '../../../design_system/tokens/app_typography.dart';

/// Mirrors docs/product/PRIVACY_NOTICE.md (draft). Update both together.
class PrivacyScreen extends StatelessWidget {
  const PrivacyScreen({super.key});

  static const _sections = <(String, List<String>)>[
    (
      '1. Chúng tôi thu thập gì',
      [
        'Tài khoản: email và mật khẩu (Supabase quản lý; DeepLingo không đọc được mật khẩu), tên hiển thị, múi giờ.',
        'Ngôn ngữ học: ngôn ngữ bạn học, ngôn ngữ giải thích, mục tiêu.',
        'Thư viện: các video YouTube bạn thêm để học.',
        'Kết quả học: câu trả lời trong bài tập, điểm và nhận xét, mức độ nắm từng từ, kỹ năng, lịch ôn tập.',
        'Từ đã lưu và nhóm từ do bạn tạo.',
        'Nhật ký luyện của từng video: câu đã nghe chép (số từ đúng và vài từ bị thiếu, không lưu nguyên câu bạn gõ), câu đã nói theo (không lưu điểm hay ghi âm), từ bạn đã tra, câu hỏi hiểu đoạn video bạn đã trả lời (đúng hay sai), đoạn bạn chọn học, số lượt nói với bạn đồng hành (không lưu lời nói) và bản tóm tắt cuối mỗi buổi. Bạn đồng hành dùng để nối tiếp buổi học.',
        'Trí nhớ của bạn đồng hành (chỉ khi bạn cho phép): ghi chú ngắn về chủ đề bạn thích, lỗi hay gặp, từ đã dùng khi nói, cách bạn muốn được giúp, tóm tắt buổi trò chuyện.',
      ],
    ),
    (
      '2. Chúng tôi không lưu gì',
      [
        'Không lưu ghi âm giọng nói. Âm thanh khi luyện nói chỉ được xử lý trong bộ nhớ rồi bỏ đi.',
        'Không lưu toàn bộ cuộc trò chuyện với bạn đồng hành, chỉ các ghi chú ngắn ở trên khi bạn cho phép.',
        'Không bán dữ liệu, không dùng cho quảng cáo.',
      ],
    ),
    (
      '3. Dữ liệu được gửi đến đâu',
      [
        'Supabase: đăng nhập, lưu trữ toàn bộ dữ liệu ở mục 1.',
        'Google Cloud: máy chủ ứng dụng.',
        'Google Gemini (AI): chép lời video, giải thích nghĩa, chấm câu trả lời, bạn đồng hành; nhận nội dung video, câu trả lời và lời nói của bạn trong lúc xử lý.',
        'Microsoft Azure Speech: đọc câu trả lời của bạn đồng hành, chấm phát âm.',
      ],
    ),
    (
      '4. Lưu trong bao lâu',
      [
        'Ghi chú trí nhớ của bạn đồng hành: tự xoá sau 180 ngày, tối đa 200 ghi chú mỗi ngôn ngữ.',
        'Nhật ký luyện: tự xoá sau 90 ngày, hoặc khi bạn xoá video khỏi thư viện.',
        'Từ bạn đã tra (để đưa vào Ôn nhanh mà không cần lưu): tự xoá sau 90 ngày kể từ lần tra gần nhất. Từ bạn bấm "Bỏ mục này" được giữ tới khi bạn thêm lại trong Từ của tôi.',
        'Dữ liệu khác: giữ đến khi bạn yêu cầu xoá tài khoản.',
      ],
    ),
    (
      '5. Quyền của bạn',
      [
        'Xem dữ liệu: "Sao chép dữ liệu của tôi" ở trang Hồ sơ (hoặc tải file JSON trên web).',
        'Trí nhớ của bạn đồng hành: xem, xoá hoặc tắt bất cứ lúc nào; tắt là xoá toàn bộ ghi chú.',
        'Rút lại sự đồng ý, sửa hoặc xoá dữ liệu, xoá tài khoản: gửi yêu cầu tới [email liên hệ] từ email bạn dùng để đăng nhập.',
      ],
    ),
    (
      '6. Nguồn từ điển',
      [
        'Nghĩa của từ lấy từ Wiktionary (CC BY-SA 4.0) và CC-CEDICT (CC BY-SA 4.0); danh sách từ dùng CEFR-J, Octanove và NGSL.',
      ],
    ),
  ];

  @override
  Widget build(BuildContext context) {
    final theme = context.appTheme;
    return Scaffold(
      backgroundColor: theme.bg,
      appBar: AppBar(title: const Text('Quyền riêng tư')),
      body: ListView(
        padding: const EdgeInsets.all(AppSpacing.lg),
        children: [
          Text(
            'Bản nháp ngày 12/10/2026, áp dụng cho bản thử nghiệm.',
            style: AppTypography.caption.copyWith(color: theme.textTertiary),
          ),
          for (final (title, items) in _sections) ...[
            const SizedBox(height: AppSpacing.lg),
            Text(
              title,
              style: AppTypography.titleSmall.copyWith(
                color: theme.textPrimary,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            for (final item in items)
              Padding(
                padding: const EdgeInsets.only(bottom: AppSpacing.xs),
                child: Text('• $item', style: AppTypography.bodyMedium),
              ),
          ],
        ],
      ),
    );
  }
}
