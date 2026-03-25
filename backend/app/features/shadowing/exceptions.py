# app/features/shadowing/exceptions.py

class ShadowingServiceError(Exception):
    """Azure Speech service error"""
    pass

class NoSpeechDetectedError(Exception):
    """Audio không có giọng nói"""
    pass