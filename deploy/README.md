# 서버 배포 (Oracle Cloud Always Free)

main에 머지되면 GitHub Actions(`.github/workflows/deploy.yml`)가 서버에 코드를 올리고
`deploy/docker-compose.yml`(앱 + PostgreSQL/pgvector + Caddy https)을 다시 띄운다.
주소는 `https://<공인IP의 점을 -로>.sslip.io` (예: `https://152-70-1-2.sslip.io`).

## 처음 한 번 (사람이 할 일)

1. **서버 만들기**: Oracle Cloud 콘솔 → Compute → Instances → Create instance
   - Image: Canonical Ubuntu 24.04
   - Shape: Ampere `VM.Standard.A1.Flex`, 2 OCPU / 12 GB (Always Free 범위: 합계 4 OCPU / 24 GB)
     - "Out of capacity"가 나오면 잠시 뒤 다시 시도하거나 `VM.Standard.E2.1.Micro`(1 GB, 느림)
   - Networking: "Assign a public IPv4 address" 켜기
   - Add SSH keys: "Generate a key pair for me" → **Save private key** (파일 보관)
2. **포트 열기**: 인스턴스 화면 → Subnet → Security List → Add Ingress Rules
   - Source CIDR `0.0.0.0/0`, TCP, Destination port `80,443`
3. **GitHub Secrets 넣기**: 저장소 → Settings → Secrets and variables → Actions → New repository secret
   - `SERVER_IP`: 인스턴스의 Public IP
   - `SSH_PRIVATE_KEY`: 1에서 받은 private key 파일 내용 전체
   - `GEMINI_API_KEY`: Gemini 키
   - 선택: `OPENAI_API_KEY`, `INVITE_CODES`(기본 `BETA2027`)
4. Actions 탭 → deploy → **Run workflow** (또는 main에 머지). 첫 배포는 15~25분.
   마지막 단계 로그에 `열기: https://...` 주소가 찍힌다.

## 서버에서 직접 볼 때

```bash
ssh -i <private key> ubuntu@<SERVER_IP>
cd ~/idea-garden
sudo docker compose -f deploy/docker-compose.yml logs -f app
```

- DB 비밀번호·SECRET_KEY는 서버의 `~/.idea-garden-secrets.env`에 처음 한 번 만들어 둔다. 지우면 로그인 토큰이 무효가 되고 DB 접속이 안 되니 지우지 않는다.
- DB 데이터는 Docker 볼륨 `deploy_pgdata`에 남는다 (컨테이너를 다시 만들어도 유지).

## Render 기록 옮기기 (한 번)

1. Render 대시보드 → `idea-garden-db` → Connections → **External Database URL** 복사
2. GitHub Secrets에 `RENDER_DATABASE_URL`로 저장 (채팅 등 다른 곳에 붙이지 않기)
3. Oracle에 앱이 떠 있는 상태에서 Actions → **migrate-render** → Run workflow
   - Render 쪽은 읽기만 한다. Oracle의 표를 비우고 Render 행을 id 그대로 넣는다.
   - 임베딩은 Render(Gemini)와 Oracle(e5)이 달라 옮기지 않고 서버에서 다시 계산한다.
   - Oracle에 이미 사용자가 있으면 멈춘다. 덮어쓰려면 `force`를 켠다.
