import { useState } from "react";
import { api, auth, IS_DEMO } from "../api";

export default function Login({ onLogin }: { onLogin: (nickname: string) => void }) {
  const [invite, setInvite] = useState(IS_DEMO ? "DEMO" : "");
  const [nickname, setNickname] = useState("");
  const [university, setUniversity] = useState("");
  const [consentAi, setConsentAi] = useState(false);
  const [consentTraining, setConsentTraining] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const r = await api.login({
        invite_code: invite.trim(),
        nickname: nickname.trim(),
        university: university.trim() || undefined,
        consent_ai_transfer: consentAi,
        consent_training: consentTraining,
      });
      auth.set(r.token);
      onLogin(r.nickname);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  return (
    <form className="login" onSubmit={submit}>
      <h1>🌱 아이디어 정원</h1>
      <p className="lead">떠오른 불편함이 사라지지 않게, 정원의 신선이 질문해 드려요.</p>
      {IS_DEMO ? (
        <p className="demo-note">
          체험판이에요. 진짜 AI 대신 미리 써 둔 질문이 나오고, 정보 피드의 사례는 지어 쓴 예시예요. 기록은 이 브라우저에만 남아요.
        </p>
      ) : (
        <input placeholder="초대 코드" value={invite} onChange={(e) => setInvite(e.target.value)} required />
      )}
      <input placeholder="닉네임" value={nickname} onChange={(e) => setNickname(e.target.value)} required maxLength={40} />
      <input placeholder="학교·동아리 (선택)" value={university} onChange={(e) => setUniversity(e.target.value)} />
      <label className="check">
        <input type="checkbox" checked={consentAi} onChange={(e) => setConsentAi(e.target.checked)} />
        <span>
          (필수) 질문과 키워드를 만들기 위해 내가 쓴 문장이 외부 AI 제공사(Google, OpenAI)로 전송되는 것에 동의해요.
          이름·연락처는 보내지 않아요.
        </span>
      </label>
      <label className="check">
        <input type="checkbox" checked={consentTraining} onChange={(e) => setConsentTraining(e.target.checked)} />
        <span>(선택) 질문과 답 기록을 더 좋은 질문을 만드는 학습에 쓰는 것에 동의해요.</span>
      </label>
      {error && <p className="error">{error}</p>}
      <button className="primary" disabled={!consentAi}>
        정원에 들어가기
      </button>
    </form>
  );
}
