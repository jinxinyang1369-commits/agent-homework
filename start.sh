#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -f .env ] && [ -f .env.example ]; then
    cp .env.example .env
    echo "已生成 .env，请补全 OPENAI_API_KEY 后重新启动"
    exit 0
fi

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --reload
