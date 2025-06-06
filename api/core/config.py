"""
Application configuration using Pydantic Settings.
Loads from environment variables and .env file.
"""

from typing import Optional

from pydantic import Field
from pydantic_settings import BaseSettings




class Settings(BaseSettings):
    """
    Application settings with validation.
    """

    # application
    APP_ENV: str = Field(default="development")
    APP_HOST: str = Field(default="0.0.0.0")
    APP_PORT: int = Field(default=8002)
    APP_PUBLIC_URL: str = Field(default="http://localhost:8002")
    APP_NAME: str = Field(default="Processor API")
    

    # database
    DATABASE_URL: str = Field(
        ..., 
        description="PostgreSQL connection URL"
    )

    DB_POOL_SIZE: int = Field(default=5)
    DB_MAX_OVERFLOW: int = Field(default=10)
    DB_POOL_TIMEOUT: int = Field(default=30)
    



    # security
    ADMIN_API_KEY: str = Field(
        ...,
        description="Admin API authentication key"
    )

    APP_API_KEY: Optional[str] = Field(
        default=None,
        description="API key for your app (dashboard) to call OAuth Vault"
    )
    

    # rate Limiting
    RATE_LIMIT_PER_MINUTE: int = Field(default=60)
    RATE_LIMIT_ADMIN_PER_MINUTE: int = Field(default=10)
    

    # prefect
    PREFECT_API_URL: str = Field(
        default="http://localhost:4200/api"
    )
    

    # logging
    LOG_LEVEL: str = Field(default="INFO")
    LOG_FORMAT: str = Field(default="json")  # json or console
    

    # internal
    INTERNAL_API_BASE: str = Field(
        default="http://localhost:8002"
    )
    
    


    @property

    def is_production(self) -> bool:
        """
        Check if running in production. 
        """
        return self.APP_ENV == "production"
    

    @property

    def is_development(self) -> bool:
        """
        Check if running in development.
        """
        return self.APP_ENV == "development"
    


    class Config:
        env_file = ".env"
        case_sensitive = True


# global settings instance
settings = Settings()