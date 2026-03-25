from pydantic_settings import BaseSettings
from typing import Optional

class Settings(BaseSettings):
    # Server
    PROJECT_NAME: str = "DeepLingo API"
    API_V1_STR: str = "/api/v1"
    ENVIRONMENT: str = "development"
    PORT: int = 8000
    
    # Supabase
    SUPABASE_URL: str = ""
    SUPABASE_KEY: str = ""
    
    # Neo4j
    NEO4J_URI: str = ""
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = ""

    # AI
    GEMINI_API_KEY: str = ""
    AI_BASE_URL: str = "https://multiappai-api.itmovnteam.com/v1"
    AI_MODEL_NAME: str = "gemini-2.5-flash"

    class Config:
        env_file = ".env"
        extra = "ignore"
        case_sensitive = True  # Thêm dòng này

settings = Settings()