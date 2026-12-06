from __future__ import annotations
import os
from pydantic_settings import BaseSettings
class Settings(BaseSettings):
    PROJECT_NAME: str = "TrustGrid"
settings = Settings()
