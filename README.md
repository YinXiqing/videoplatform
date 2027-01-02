# 视频分享平台 (Video Platform)

基于 Next.js + FastAPI 的现代化视频分享平台：SEO 友好的 SSR 浏览体验、HLS 单码率流媒体、内容审核管线与完整的互动功能（分类/评论/举报/订阅动态/收藏/历史/播放进度）。

## 架构

```
                     ┌──────────────────────────────────────────────┐
 浏览器 ── nginx ───▶│ /           → Next.js (SSR 页面, 端口 3000)     │
        (入口网关)   │ /api/       → FastAPI (JSON API, 端口 5000)     │
                     │ /uploads/   → 静态文件直出（封面/原片）          │
                     └──────────────────────────────────────────────┘
                                           │
              ┌────────────────────────────┼────────────────────────────┐
              ▼                            ▼                            ▼
         PostgreSQL 16                  Redis 7                     ARQ Worker
         （元数据/关系）              （任务队列/缓存）            （转码/下载后台任务）
```

- 上传的视频由 worker 转码为 HLS（单码率、保持原始分辨率与码率），浏览器经 hls.js 播放
- 播放量去重、上传防重复等轻量状态用进程内 TTL 缓存，任务队列走 Redis（离线自动回退进程内）

## 技术栈

### 前端（frontend-next/）
- Next.js 16 + React 19（App Router，SSR + CSR）
- TypeScript、Tailwind CSS 4
- Axios、TanStack Query、hls.js

### 后端（backend/）
- Python 3.12、FastAPI + Uvicorn
- SQLAlchemy 2.0（async）+ asyncpg、Alembic 迁移
- PostgreSQL 16（元数据）、Redis 7 + ARQ（任务队列）
- bcrypt（密码）、PyJWT（JWT）、slowapi（限流）、structlog（结构化日志）
- aiofiles / aiohttp、yt-dlp（视频信息提取）、resend（邮件）
- ffmpeg / ffprobe（探测、转码、封面、感知哈希帧提取）

## 功能特性

**浏览与播放**
- 视频列表/搜索/分类频道页，SSR + SEO（sitemap、robots、OG、VideoObject JSON-LD）
- HLS 单码率流媒体播放；倍速（0.5x–2x）与键盘快捷键（空格/←→/↑↓/M/F/0-9/<>）
- 播放进度记忆：服务端（登录用户）与 localStorage 合并，断点续看；历史页进度条
- 播放量去重计数（1 小时内同用户/IP 不重复）

**上传与内容**
- 视频上传（mp4/avi/mkv/mov/wmv/flv，最大 500MB）：魔术字节 + ffprobe 双重校验
- 自动时长探测与封面截取；h264+aac 源直通切片，其他编码重编码 h264
- **感知哈希去重**：上传时提取 5 帧 64 位 dHash 多帧投票比对，重复内容直接拦截

**互动**
- 分类（频道页 + 管理端维护）、评论（回复/软删除）
- 收藏、关注、订阅动态流（侧栏新内容红点）
- 举报闭环：提交举报 → 管理员处理（下架/标记/驳回）→ 用户可查处理状态；下架内容指纹进黑名单，禁止再上传

**审核与管理后台（/admin）**
- 视频审核（通过/拒绝/批量操作）、用户管理、分类管理、举报处理、统计
- 视频抓取（单条/批量/列表发现，91pn/hsex 站点适配 + yt-dlp 通用提取，下载转 HLS 发布）
- 抓取预览代理 /api/admin/proxy：逐跳公网校验 + DNS pin（防 SSRF/DNS 重绑定）

## 快速开始（本地开发）

### 前置条件

- PostgreSQL 16（`sudo service postgresql start`）
- Redis（`sudo service redis-server start`）
- ffmpeg/ffprobe（`sudo apt install ffmpeg`）
- Python 3.12 + [uv](https://docs.astral.sh/uv/)
- Node.js + pnpm

### 数据库初始化

```bash
sudo -u postgres psql -c "CREATE USER videoplatform WITH PASSWORD 'videoplatform';"
sudo -u postgres psql -c "CREATE DATABASE videoplatform OWNER videoplatform;"
```

配置 `backend/.env`（参考 `backend/.env.example`），然后：

```bash
cd backend
uv sync                # 安装依赖
uv run alembic upgrade head   # 应用数据库迁移
```

### 一键启动

```bash
./dev.sh               # API(5000) + ARQ Worker + Web(3000)，Ctrl+C 停止全部
```

日志写入 `logs/`。**Redis 在线时任务只进队列，worker 必须常驻（dev.sh 已包含），否则上传后不转码。**

### 手动启动（分开调试时）

```bash
cd backend && uv run python run.py                       # API :5000
cd backend && uv run arq app.worker.WorkerSettings       # 任务 worker
cd frontend-next && pnpm dev                             # Web :3000
```

### 管理员

注册账号后在数据库提权：

```sql
UPDATE users SET role = 'admin' WHERE username = '你的用户名';
```

## 测试

```bash
cd backend && uv run pytest          # 41 项测试（认证/视频/社交/去重/进度/feed）
cd frontend-next && npx tsc --noEmit # 类型检查
cd frontend-next && npx next build   # 生产构建
```

## Docker 部署

`docker-compose.yml` 编排完整栈：postgres / redis / api / worker / web / nginx（详见 [部署说明.md](部署说明.md)）。**注：本机开发未实际跑过 compose，首次部署需验证。**

## 目录结构

```
videoplatform/
├── dev.sh                  # 本地一键启动（api+worker+web）
├── docker-compose.yml      # 容器化编排
├── deploy/nginx.conf       # 入口网关配置
├── backend/
│   ├── app/
│   │   ├── models.py       # 数据模型
│   │   ├── fingerprints.py # 感知哈希去重
│   │   ├── task_queue.py   # ARQ 入队（Redis 不可用回退）
│   │   ├── worker.py       # ARQ worker 配置
│   │   └── routes/
│   │       ├── auth.py  user.py  follow.py  health.py
│   │       ├── video/      # 浏览/上传/播放/分类/评论/举报/社交
│   │       └── admin/      # 用户/视频/分类/举报/抓取/统计
│   ├── alembic/            # 数据库迁移
│   ├── tests/              # pytest 测试
│   ├── uploads/            # 上传文件（原片/封面/HLS）
│   └── run.py
└── frontend-next/
    ├── app/                # 页面（首页/视频/分类/搜索/上传/我的/管理）
    ├── components/         # 播放器/视频卡片/评论区/侧栏等
    ├── hooks/              # 播放/控制/社交逻辑
    └── types/              # TypeScript 类型
```

## 安全措施

- JWT 认证（Header + httpOnly Cookie 双通道）；bcrypt 密码哈希
- SQLAlchemy 参数化查询（防注入）；上传魔术字节 + 扩展名双重校验
- 外链代理白名单：域名清单（DB 驱动）+ DNS 解析逐 IP 校验防 SSRF
- 敏感请求头入库前剥离（仅保留 Referer/User-Agent/Origin）
- 全局限流（slowapi）+ 上传/注册等敏感端点单独限流
- 审核管线：管理员审核 + 举报下架 + 感知哈希黑名单（下架内容禁止再上传）

## 许可证

MIT License
