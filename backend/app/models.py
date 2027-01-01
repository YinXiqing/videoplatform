from datetime import datetime, timezone
from sqlalchemy import Integer, String, Text, Boolean, BigInteger, DateTime, ForeignKey, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
import bcrypt as _bcrypt
from app.database import Base

class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    email: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    avatar: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    feed_seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # 订阅动态已读时间（红点判定）

    videos: Mapped[list["Video"]] = relationship("Video", back_populates="author_rel", lazy="select")

    def set_password(self, password: str):
        self.password_hash = _bcrypt.hashpw(password.encode(), _bcrypt.gensalt()).decode()

    def check_password(self, password: str) -> bool:
        try:
            return _bcrypt.checkpw(password.encode(), self.password_hash.encode())
        except Exception:
            return False

    def to_dict(self):
        return {
            "id": self.id, "username": self.username, "email": self.email,
            "role": self.role, "is_active": self.is_active,
            "avatar": self.avatar, "bio": self.bio,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    slug: Mapped[str] = mapped_column(String(50), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    videos: Mapped[list["Video"]] = relationship("Video", back_populates="category_rel")

    def to_dict(self):
        return {
            "id": self.id, "name": self.name, "slug": self.slug,
            "description": self.description,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[str | None] = mapped_column(String(500))
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    cover_image: Mapped[str | None] = mapped_column(String(255))
    file_size: Mapped[int | None] = mapped_column(BigInteger)
    duration: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    category_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("categories.id", ondelete="SET NULL"), nullable=True, index=True)
    source_url: Mapped[str | None] = mapped_column(Text)
    page_url: Mapped[str | None] = mapped_column(Text)
    http_headers: Mapped[str | None] = mapped_column(Text)  # JSON，存抓取时的请求头
    hls_ready: Mapped[bool] = mapped_column(Boolean, default=False)
    transcode_progress: Mapped[int] = mapped_column(Integer, default=0)  # 转码进度 0-100（成功=100）
    transcode_status: Mapped[str] = mapped_column(
        String(20), default="not_required", server_default="not_required"
    )
    transcode_error: Mapped[str | None] = mapped_column(Text)
    storage_reservation_token: Mapped[str | None] = mapped_column(String(32))
    width: Mapped[int] = mapped_column(Integer, default=0)  # 已按旋转元数据修正
    height: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None), onupdate=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    author_rel: Mapped["User"] = relationship("User", back_populates="videos")
    category_rel: Mapped["Category | None"] = relationship("Category", back_populates="videos")

    __table_args__ = (
        Index("ix_video_title_trgm", "title", postgresql_using="gin",
              postgresql_ops={"title": "gin_trgm_ops"}),
        Index("ix_video_tags_trgm", "tags", postgresql_using="gin",
              postgresql_ops={"tags": "gin_trgm_ops"}),
        Index("ix_video_status_created", "status", "created_at"),
        Index("ix_video_status_view_count", "status", "view_count"),
    )

    def to_dict(self):
        if self.hls_ready:
            play_url = f"/api/video/hls/{self.id}/index.m3u8"
        else:
            play_url = f"/api/video/file/{self.id}"

        return {
            "id": self.id, "title": self.title, "description": self.description,
            "tags": self.tags.split(",") if self.tags else [],
            "filename": self.filename, "cover_image": self.cover_image,
            "file_size": self.file_size, "duration": self.duration,
            "status": self.status, "view_count": self.view_count,
            "user_id": self.user_id,
            "author": self.author_rel.username if self.author_rel else None,
            "category_id": self.category_id,
            "category": self.category_rel.slug if self.category_rel else None,
            "category_name": self.category_rel.name if self.category_rel else None,
            "source_url": self.source_url,
            "video_url": play_url,
            "page_url": self.page_url,
            "hls_ready": self.hls_ready,
            "transcode_progress": self.transcode_progress,
            "transcode_status": "ready" if self.hls_ready else self.transcode_status,
            "transcode_error": None if self.hls_ready else self.transcode_error,
            "width": self.width, "height": self.height,
            "orientation": ("portrait" if self.height > self.width
                            else "landscape" if self.width > 0 else None),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }



class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class WatchHistory(Base):
    __tablename__ = "watch_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    video_id: Mapped[int] = mapped_column(Integer, ForeignKey("videos.id"), nullable=False, index=True)
    watched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)
    progress_seconds: Mapped[int] = mapped_column(Integer, default=0)  # 观看进度（秒），看完后归零

    video: Mapped["Video"] = relationship("Video", lazy="select")

    __table_args__ = (
        UniqueConstraint("user_id", "video_id", name="uq_user_video_watch"),
        Index("ix_watch_history_user_video_time", "user_id", "video_id", "watched_at"),
    )


class Favorite(Base):
    __tablename__ = "favorites"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    video_id: Mapped[int] = mapped_column(Integer, ForeignKey("videos.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    video: Mapped["Video"] = relationship("Video", lazy="select")

    __table_args__ = (UniqueConstraint("user_id", "video_id", name="uq_user_video_favorite"),)


class Follow(Base):
    __tablename__ = "follows"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    follower_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    followed_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (UniqueConstraint("follower_id", "followed_id", name="uq_follow"),)


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(Integer, ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    parent_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("comments.id", ondelete="CASCADE"), nullable=True, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))

    author_rel: Mapped["User"] = relationship("User")
    video_rel: Mapped["Video"] = relationship("Video")

    __table_args__ = (Index("ix_comment_video_created", "video_id", "created_at"),)

    def to_dict(self):
        return {
            "id": self.id, "video_id": self.video_id, "user_id": self.user_id,
            "parent_id": self.parent_id,
            "author": self.author_rel.username if self.author_rel else "已注销",
            "content": self.content,
            "is_deleted": self.is_deleted,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(Integer, ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    reporter_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    reason: Mapped[str] = mapped_column(String(50), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending/resolved/dismissed
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    resolver_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)

    video_rel: Mapped["Video"] = relationship("Video")
    reporter_rel: Mapped["User"] = relationship("User", foreign_keys=[reporter_id])

    def to_dict(self):
        return {
            "id": self.id, "video_id": self.video_id,
            "video_title": self.video_rel.title if self.video_rel else None,
            "video_status": self.video_rel.status if self.video_rel else None,
            "reporter": self.reporter_rel.username if self.reporter_rel else None,
            "reason": self.reason, "detail": self.detail,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "resolved_at": self.resolved_at.isoformat() if self.resolved_at else None,
        }


class VideoFingerprint(Base):
    __tablename__ = "video_fingerprints"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    video_id: Mapped[int] = mapped_column(Integer, ForeignKey("videos.id", ondelete="CASCADE"), nullable=False, index=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # 采样点：时长百分比（5/25/50/75/95）
    phash: Mapped[str] = mapped_column(String(16), nullable=False)  # 64 位 dHash 的 hex
    banned: Mapped[bool] = mapped_column(Boolean, default=False, index=True)

    __table_args__ = (UniqueConstraint("video_id", "position", name="uq_fp_video_position"),)


class ScrapedVideoInfo(Base):
    __tablename__ = "scraped_videos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(String(255))
    description: Mapped[str | None] = mapped_column(Text)
    cover_url: Mapped[str | None] = mapped_column(Text)
    video_url: Mapped[str | None] = mapped_column(Text)
    duration: Mapped[int] = mapped_column(Integer, default=0)
    tags: Mapped[str | None] = mapped_column(String(500))
    scraped_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    http_headers: Mapped[str | None] = mapped_column(Text)
    # 下载状态
    download_status: Mapped[str] = mapped_column(String(20), default="none")  # none/downloading/done/failed
    download_progress: Mapped[int] = mapped_column(Integer, default=0)
    download_queued_at: Mapped[datetime | None] = mapped_column(DateTime)
    local_filename: Mapped[str | None] = mapped_column(String(255))
    is_m3u8: Mapped[bool] = mapped_column(Boolean, default=False)
    video_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    resolution: Mapped[str | None] = mapped_column(String(20))  # 如 "1920x1080"
    pipeline_state: Mapped[str] = mapped_column(String(30), default="discovered", index=True)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    source_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("scrape_sources.id", ondelete="SET NULL"), nullable=True, index=True)
    canonical_url: Mapped[str | None] = mapped_column(Text, index=True)

    __table_args__ = (
        Index("ix_scraped_videos_download_queue", "download_status", "download_queued_at"),
    )


class ScrapeSource(Base):
    __tablename__ = "scrape_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    adapter: Mapped[str] = mapped_column(String(30), nullable=False, default="ytdlp")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    interval_minutes: Mapped[int] = mapped_column(Integer, default=60)
    cursor: Mapped[str | None] = mapped_column(Text)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class ScrapeArtifact(Base):
    __tablename__ = "scrape_artifacts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scraped_id: Mapped[int] = mapped_column(Integer, ForeignKey("scraped_videos.id", ondelete="CASCADE"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    uri: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    checksum: Mapped[str | None] = mapped_column(String(128))
    metadata_json: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))


class ScrapeAttempt(Base):
    __tablename__ = "scrape_attempts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scraped_id: Mapped[int] = mapped_column(Integer, ForeignKey("scraped_videos.id", ondelete="CASCADE"), nullable=False, index=True)
    phase: Mapped[str] = mapped_column(String(30), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc).replace(tzinfo=None))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    storage_reservation_token: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        Index("ix_scrape_attempts_status_heartbeat", "status", "heartbeat_at"),
    )
