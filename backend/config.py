import json
from pydantic_settings import BaseSettings
from pathlib import Path
import os

BASE_DIR = Path(__file__).parent

class Settings(BaseSettings):
    SECRET_KEY: str
    JWT_SECRET_KEY: str
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24

    DATABASE_URL: str = f"postgresql+asyncpg://videoplatform:videoplatform@localhost/videoplatform"
    REDIS_URL: str = "redis://localhost:6379/0"
    ENVIRONMENT: str = "development"

    UPLOAD_FOLDER: Path = BASE_DIR / "uploads"
    MAX_UPLOAD_SIZE: int = 500 * 1024 * 1024  # 500MB
    MAX_COVER_SIZE: int = 10 * 1024 * 1024
    MAX_UPLOAD_STORAGE_SIZE: int = 100 * 1024 * 1024 * 1024
    MAX_SCRAPE_DOWNLOAD_SIZE: int = 500 * 1024 * 1024
    SCRAPE_JOB_TIMEOUT_SECONDS: int = 7200
    SCRAPE_JOB_RECOVERY_GRACE_SECONDS: int = 300
    SCRAPER_EGRESS_PROXY: str = ""
    ALLOWED_VIDEO_EXTENSIONS: set = {"mp4", "avi", "mkv", "mov", "wmv", "flv"}
    ALLOWED_IMAGE_EXTENSIONS: set = {"jpg", "jpeg", "png", "gif", "webp"}

    CORS_ORIGINS: list[str] = ["http://localhost:3000"]

    COOKIE_SECURE: bool = False

    # 是否信任反向代理传来的 X-Forwarded-For（仅部署在 nginx 后时开启；
    # 直连时开启会被客户端伪造 XFF 绕过 IP 计数去重）
    TRUST_PROXY: bool = False

    RESEND_API_KEY: str = ""
    RESEND_FROM: str = "noreply@resend.dev"
    FRONTEND_URL: str = "http://localhost:3000"

    @property
    def YT_PROXY(self) -> str | None:
        return (
            self.SCRAPER_EGRESS_PROXY
            or os.environ.get("HTTPS_PROXY")
            or os.environ.get("HTTP_PROXY")
            or None
        )

    @property
    def YT_COOKIES_FILE(self) -> str | None:
        cf = os.environ.get("YTDLP_COOKIES_FILE") or ""
        return cf if cf and Path(cf).exists() else None

    class Config:
        env_file = ".env"
        extra = "ignore"

settings = Settings()
settings.UPLOAD_FOLDER.mkdir(exist_ok=True)