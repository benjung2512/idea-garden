#!/usr/bin/env bash
# Oracle Ubuntu 서버 준비: Docker 설치 + 방화벽(80, 443) 열기 + 스왑.
# 자동 배포가 매번 부르며, 이미 된 단계는 건너뛴다.
set -euo pipefail

# 새 서버는 처음 몇 분 동안 자동 업데이트가 apt를 잡고 있다. 끝날 때까지 기다린다 (최대 15분).
wait_apt() {
  for _ in $(seq 1 90); do
    if ! sudo fuser /var/lib/dpkg/lock-frontend /var/lib/dpkg/lock /var/lib/apt/lists/lock >/dev/null 2>&1; then
      return 0
    fi
    echo "다른 설치가 끝나길 기다리는 중..."
    sleep 10
  done
  echo "apt가 15분 넘게 사용 중이에요" >&2
  return 1
}
command -v cloud-init >/dev/null && sudo cloud-init status --wait >/dev/null 2>&1 || true
wait_apt

# Oracle Ubuntu 이미지는 iptables로 80/443을 막아 둔다. Docker 규칙이 섞이지 않게 Docker 설치 전에 연다.
if ! dpkg -s iptables-persistent >/dev/null 2>&1; then
  export DEBIAN_FRONTEND=noninteractive
  sudo apt-get update -qq
  sudo -E apt-get install -y -qq iptables-persistent >/dev/null
fi
changed=0
for p in 80 443; do
  if ! sudo iptables -C INPUT -m state --state NEW -p tcp --dport $p -j ACCEPT 2>/dev/null; then
    sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport $p -j ACCEPT
    changed=1
  fi
done
[ "$changed" = 1 ] && sudo netfilter-persistent save

if ! command -v docker >/dev/null; then
  wait_apt
  curl -fsSL https://get.docker.com | sudo sh
fi

# 메모리가 작은 서버(1GB)에서도 빌드가 되도록 스왑 4GB
if ! swapon --show | grep -q /swapfile; then
  sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
echo "서버 준비 끝"
