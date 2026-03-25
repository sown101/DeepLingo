import 'failures.dart';

class ErrorMapper {
  static String mapFailureToMessage(Failure failure) {
    switch (failure.runtimeType) {
      case ServerFailure:
        return 'Lỗi kết nối server. Vui lòng thử lại!';
      case CacheFailure:
        return 'Lỗi lưu trữ dữ liệu cục bộ';
      default:
        return 'Đã xảy ra lỗi không xác định';
    }
  }
}