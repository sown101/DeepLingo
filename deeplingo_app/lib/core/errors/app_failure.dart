sealed class AppFailure implements Exception {
  const AppFailure(this.message, {this.statusCode, this.detail});
  final String message;
  final int? statusCode;

  /// Diagnostic detail: never display directly to a learner.
  final Object? detail;
  @override
  String toString() => '$runtimeType: $message';
}

final class NetworkFailure extends AppFailure {
  const NetworkFailure() : super('Connection unavailable. Please retry.');
}

final class SubmissionConflictFailure extends AppFailure {
  const SubmissionConflictFailure()
    : super(
        'A different answer cannot replace this pending submission.',
        statusCode: 409,
      );
}

final class UnauthorizedFailure extends AppFailure {
  const UnauthorizedFailure({super.detail})
    : super('Please sign in again.', statusCode: 401);
}

final class ValidationFailure extends AppFailure {
  const ValidationFailure({super.statusCode, super.detail})
    : super('Please check your input.');
}

final class ServerFailure extends AppFailure {
  const ServerFailure({super.statusCode, super.detail})
    : super('Service temporarily unavailable. Please retry.');
}

final class NoReviewAvailable extends AppFailure {
  const NoReviewAvailable() : super('No review is available right now.');
}

final class ActivityUnavailable extends AppFailure {
  const ActivityUnavailable() : super('This activity is unavailable.');
}

final class UnknownFailure extends AppFailure {
  const UnknownFailure({super.detail})
    : super('Something went wrong. Please retry.');
}
