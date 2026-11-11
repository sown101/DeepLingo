import 'package:deeplingo_app/features/library/domain/library_models.dart';
import 'package:deeplingo_app/features/library/presentation/widgets/library_video_card.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  testWidgets(
    'thumbnail opens the video and preparation retry stays independent',
    (tester) async {
      var opened = 0;
      var retried = 0;
      Future<void> show(LearningPreparationStatus status) => tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: LibraryVideoCard(
              video: LibraryVideoSummary(
                libraryItemId: 'sample',
                videoId: 'sample-video',
                title: 'Sample',
                source: 'youtube',
                processingStatus: VideoProcessingStatus.ready,
                languageCode: 'en',
                addedAt: DateTime(2026),
                durationMs: 61000,
                learningObjectCount: 2,
                learningStatus: status,
              ),
              coverage: const VideoCoverage(VideoCoverageLabel.suitable, .95),
              onOpen: () => opened++,
              onRetryPreparation: () => retried++,
            ),
          ),
        ),
      );
      await show(LearningPreparationStatus.ready);
      expect(find.text('English'), findsOneWidget);
      expect(find.text('1:01'), findsOneWidget);
      expect(find.text('2 learning items'), findsOneWidget);
      expect(find.text('Comfortable · about 95% known'), findsOneWidget);
      await tester.tap(find.byIcon(Icons.ondemand_video_rounded));
      expect(opened, 1);
      await show(LearningPreparationStatus.failed);
      await tester.tap(find.text('Retry preparation'));
      expect(retried, 1);
      expect(opened, 1);
    },
  );
}
