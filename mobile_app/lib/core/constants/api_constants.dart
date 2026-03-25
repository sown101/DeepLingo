class ApiConstants {
  // Lưu ý quan trọng:
  // - Nếu chạy trên Máy ảo Android: dùng 10.0.2.2
  // - Nếu chạy trên Máy ảo iOS: dùng 127.0.0.1
  // - Nếu chạy trên Điện thoại thật: dùng IP LAN của máy tính (VD: 192.168.1.x)

  static const String baseUrl = 'http://192.168.1.114:8000/api/v1';

  // Endpoints
  static const String featuredChannels = '/channels/featured';
  static const String featuredVideos = '/videos/featured';
  static const String importVideo = '/videos/import';
  static const String searchVideos = '/videos/search';
  static const String shadowingScore = '/shadowing/score';
}