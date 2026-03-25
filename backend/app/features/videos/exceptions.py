class VideoNotFoundException(Exception):
    """Ném ra khi không tìm thấy video hoặc link lỗi"""
    pass

class VideoDownloadError(Exception):
    """Ném ra khi yt-dlp gặp lỗi mạng hoặc lỗi tải"""
    pass