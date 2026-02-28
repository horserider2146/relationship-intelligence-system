from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')
    
    APP_ENV: str = "development"
    GEMINI_API_KEY: str = "placeholder"
    GROQ_API_KEY: str = "placeholder"
    GEMINI_MODEL: str = "gemini-1.5-flash"
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    DEFAULT_PROVIDER: str = "gemini"
    SECRET_KEY: str = "hackathon-secret-key-1234567890"
    
    # Agent settings
    PATTERN_WINDOW_DAYS: int = 30
    ANOMALY_ZSCORE_THRESHOLD: float = 2.0
    
    # RHSA weights
    HEALTH_SCORE_FREQUENCY_WEIGHT: float = 0.3
    HEALTH_SCORE_SENTIMENT_WEIGHT: float = 0.2
    HEALTH_SCORE_RECIPROCITY_WEIGHT: float = 0.2
    HEALTH_SCORE_RECENCY_WEIGHT: float = 0.3
    HEALTH_SCORE_ANOMALY_PENALTY_WEIGHT: float = 1.0

settings = Settings()
print(f"Loaded settings: {dir(settings)}")
