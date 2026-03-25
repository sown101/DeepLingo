import '../../domain/entities/channel.dart';

class ChannelModel extends Channel {
  const ChannelModel({
    required super.id,
    required super.channelId,
    required super.channelName,
    required super.channelUrl,
    super.description,
    super.thumbnailUrl,
    super.subscriberCount,
    super.isFeatured,
    super.category,
    super.lastSyncAt,
  });

  factory ChannelModel.fromJson(Map<String, dynamic> json) {
    return ChannelModel(
      id: json['id'] ?? '',
      channelId: json['channel_id'] ?? '',
      channelName: json['channel_name'] ?? '',
      channelUrl: json['channel_url'] ?? '',
      description: json['description'],
      thumbnailUrl: json['thumbnail_url'],
      subscriberCount: json['subscriber_count'] ?? 0,
      isFeatured: json['is_featured'] ?? false,
      category: json['category'],
      lastSyncAt: json['last_sync_at'] != null
          ? DateTime.parse(json['last_sync_at'])
          : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'channel_id': channelId,
      'channel_name': channelName,
      'channel_url': channelUrl,
      'description': description,
      'thumbnail_url': thumbnailUrl,
      'subscriber_count': subscriberCount,
      'is_featured': isFeatured,
      'category': category,
      'last_sync_at': lastSyncAt?.toIso8601String(),
    };
  }
}