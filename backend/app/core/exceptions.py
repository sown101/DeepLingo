from fastapi import HTTPException, status

class AppException(HTTPException):
    """Base exception cho toàn app"""
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(status_code=status_code, detail=message)

class DatabaseException(AppException):
    """Lỗi database"""
    def __init__(self, message: str = "Lỗi cơ sở dữ liệu"):
        super().__init__(message, status.HTTP_500_INTERNAL_SERVER_ERROR)

class ExternalServiceException(AppException):
    """Lỗi service bên ngoài (YouTube, AI...)"""
    def __init__(self, message: str = "Lỗi kết nối dịch vụ"):
        super().__init__(message, status.HTTP_503_SERVICE_UNAVAILABLE)