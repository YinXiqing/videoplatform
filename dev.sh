#!/usr/bin/env bash
# 一键启动本地开发栈：Postgres/Redis 检查 → API(5000) + ARQ Worker + Web(3000)
# 用法: ./dev.sh         Ctrl+C 停止全部
set -euo pipefail
cd "$(dirname "$0")"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
ok()   { echo -e "${GREEN}✅ $1${NC}"; }
warn() { echo -e "${YELLOW}⚠️  $1${NC}"; }
fail() { echo -e "${RED}❌ $1${NC}"; }

# --- 依赖检查 ---
pg_isready >/dev/null 2>&1 && ok "Postgres 已就绪" || fail "Postgres 未运行（本机启动: sudo service postgresql start）"
if redis-cli ping >/dev/null 2>&1; then
    ok "Redis 已就绪"
else
    warn "Redis 未运行——重任务将回退进程内执行（不推荐，建议: sudo service redis-server start）"
fi

# --- 端口占用检查（避免无声绑定失败）---
for port in 3000 5000; do
    if ss -tln 2>/dev/null | grep -q ":$port "; then
        fail "端口 $port 已被占用。先停止旧进程: pkill -f 'run.py' ; pkill -f 'next dev' ; pkill -f 'arq app.worker'"
        exit 1
    fi
done

mkdir -p logs
PIDS=()
cleanup() {
    echo ""
    warn "正在停止所有服务..."
    for pid in "${PIDS[@]:-}"; do kill "$pid" 2>/dev/null || true; done
    exit 0
}
trap cleanup INT TERM

# --- 启动 ---
echo "🚀 启动 API (5000) / Worker / Web (3000)，日志写入 logs/"
(cd backend && uv run python run.py) >logs/api.log 2>&1 &
PIDS+=($!)
(cd backend && uv run arq app.worker.WorkerSettings) >logs/worker.log 2>&1 &
PIDS+=($!)
(cd frontend-next && npm run dev) >logs/web.log 2>&1 &
PIDS+=($!)

# --- 健康检查 ---
for i in {1..20}; do
    curl -fsS -m 2 http://localhost:5000/health >/dev/null 2>&1 && { ok "API 就绪 http://localhost:5000"; break; }
    sleep 1
done
for i in {1..40}; do
    curl -fsS -m 2 http://localhost:3000/ >/dev/null 2>&1 && { ok "Web 就绪 http://localhost:3000"; break; }
    sleep 2
done
grep -q "Starting worker" logs/worker.log 2>/dev/null && ok "Worker 就绪（转码/下载任务）" || warn "Worker 未就绪，查看 logs/worker.log"

echo ""
echo -e "${GREEN}开发环境已启动，Ctrl+C 停止全部服务。${NC} 日志: logs/{api,worker,web}.log"
wait
