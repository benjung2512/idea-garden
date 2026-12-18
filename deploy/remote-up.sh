#!/usr/bin/env bash
# 서버에서 실행된다 (자동 배포가 호출). 표준 입력으로 받은 값 + 서버에서 한 번 만든 비밀값으로
# deploy/.env를 만들고 컨테이너를 다시 빌드해 띄운다.
set -euo pipefail
cd ~/idea-garden

SECRETS=~/.idea-garden-secrets.env
if [ ! -f "$SECRETS" ]; then
  umask 077
  printf 'POSTGRES_PASSWORD=%s\nSECRET_KEY=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" > "$SECRETS"
fi

umask 077
{ cat "$SECRETS"; cat; } > deploy/.env

sudo docker compose -f deploy/docker-compose.yml up -d --build --remove-orphans
sudo docker image prune -f >/dev/null
