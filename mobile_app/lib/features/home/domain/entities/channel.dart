import 'package:equatable/equatable.dart';

class Channel extends Equatable {
  final String id;
  final String channelId;
  final String channelName;
  final String channelUrl;
  final String? description;
  final String? thumbnailUrl;
  final int subscriberCount;
  final bool isFeatured;
  final String? category;
  final DateTime? lastSyncAt;

  const Channel({
    required this.id,
    required this.channelId,
    required this.channelName,
    required this.channelUrl,
    this.description,
    this.thumbnailUrl,
    this.subscriberCount = 0,
    this.isFeatured = false,
    this.category,
    this.lastSyncAt,
  });

  @override
  List<Object?> get props => [
    id,
    channelId,
    channelName,
    channelUrl,
    description,
    thumbnailUrl,
    subscriberCount,
    isFeatured,
    category,
    lastSyncAt,
  ];
}