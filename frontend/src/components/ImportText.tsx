import { useEffect, useRef, useState } from "react";
import { api, ApiError, IS_DEMO } from "../api";
import { saveNow, useSaved } from "../resume";
import { Choice } from "./Focus";
import type { ExtractJob, ExtractOptions, MapFocus } from "../types";

const MAX_CHARS = 100_000; // backend MINDMAP_TEXT_MAX
const PHOTO_SIDE = 2000; // 서버가 읽는 크기. 폰에서 미리 줄여 올리면 빠르고, 아이폰 heic도 jpg가 된다
const TEXT_FILE = /\.(txt|md|markdown)$/i;
const PHOTO = /\.(jpe?g|png|webp|bmp|heic|heif)$/i;
const AUDIO = /\.(m4a|mp3|wav|aac|ogg|oga|opus|webm|flac|amr|3gp|mp4)$/i;
const ACCEPT = {
  // 폰의 파일 고르기는 확장자보다 형식 이름을 보고 고를 수 있는 파일을 정해서 둘 다 적는다
  text:
    ".txt,.md,.markdown,text/plain,text/markdown,.pdf,application/pdf," +
    ".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document,.hwpx,application/hwp+zip,application/vnd.hancom.hwpx",
  photo: "image/*",
  audio: "audio/*,.m4a,.mp3,.wav,.aac,.ogg,.opus,.webm,.flac,.amr,.3gp",
};

/** 확인을 기다리는 글. 다시 열어도 남도록 이 기기에만 둔다. */
interface Draft {
  text: string;
  name?: string;
  unsure: string[];
  notes: string[];
  hasAudio: boolean;
}

/** 텍스트 파일 읽기: UTF-8이 아니면 옛 윈도우 한글(CP949)로 다시 읽는다 */
async function readText(file: File): Promise<string> {
  const buf = await file.arrayBuffer();
  const head = new Uint8Array(buf.slice(0, 2));
  if (head[0] === 0xff && head[1] === 0xfe) return new TextDecoder("utf-16le").decode(buf);
  if (head[0] === 0xfe && head[1] === 0xff) return new TextDecoder("utf-16be").decode(buf);
  try {
    return new TextDecoder("utf-8", { fatal: true }).decode(buf);
  } catch {
    return new TextDecoder("euc-kr").decode(buf);
  }
}

async function shrinkPhoto(file: File): Promise<{ body: Blob; name: string }> {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, PHOTO_SIDE / Math.max(bmp.width, bmp.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(bmp.width * scale);
    canvas.height = Math.round(bmp.height * scale);
    canvas.getContext("2d")!.drawImage(bmp, 0, 0, canvas.width, canvas.height);
    bmp.close();
    const body = await new Promise<Blob | null>((ok) => canvas.toBlob(ok, "image/jpeg", 0.92));
    if (body) return { body, name: file.name.replace(/\.[^.]+$/, "") + ".jpg" };
  } catch {
    /* 이 브라우저가 못 여는 사진은 그대로 보내고, 서버가 이유를 알려 준다 */
  }
  return { body: file, name: file.name };
}

const doing = (name: string) => (AUDIO.test(name) ? "녹음을 글로 옮기는 중" : PHOTO.test(name) ? "손글씨를 읽는 중" : "문서를 읽는 중");
const sleep = (ms: number) => new Promise((ok) => setTimeout(ok, ms));

/**
 * 메모 글·녹음·AI 대화 문서·손글씨 사진을 글로 바꾸고, 확인하고 고친 글을 onText로 넘긴다.
 * onText가 true를 돌려주면 끝난 것으로 보고 확인하던 글을 지운다.
 */
export default function ImportText({ onText, meeting, locked = false }: { /** 먼저 확인할 것이 남아 넣을 수 없다 */ locked?: boolean; /** 회의: 중점 고르기와 글 확인 없이 바로 넘긴다. 글은 마인드맵 쪽과 따로 남긴다 */ meeting?: (text: string, spoken: boolean) => Promise<boolean>; onText?: (text: string, name: string | undefined, useAi: boolean, spoken: boolean, focuses: MapFocus[], focus: MapFocus | undefined) => Promise<boolean> }) {
  const draftKey = meeting ? "meeting-draft" : "import-draft";
  const makeLabel = meeting ? "회의 정리하기" : "마인드맵으로 만들기";
  const [draft, setDraft] = useSaved<Draft | null>(draftKey, null);
  const [useAi, setUseAi] = useSaved("import-ai", true);
  const [choosing, setChoosing] = useState<{ text: string; name?: string; focuses: MapFocus[] } | null>(null);
  const [options, setOptions] = useState<ExtractOptions | null>(null);
  const [pasting, setPasting] = useState(false);
  const [pasted, setPasted] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    alive.current = true;
    if (!IS_DEMO) api.extractOptions().then(setOptions, () => setOptions({ audio: false, handwriting: false }));
    return () => {
      alive.current = false;
    };
  }, []);

  async function send(text: string, name?: string, spoken = !!draft?.hasAudio) {
    setError("");
    if (!text.trim()) return setError("글이 비어 있어요.");
    if (text.length > MAX_CHARS) return setError(`글이 너무 길어요. ${MAX_CHARS / 10000}만 자까지 넣을 수 있어요. 나눠서 넣어 주세요.`);
    // 만드는 동안 이 화면이 내려가므로, 실패해도 글이 남게 먼저 적어 둔다
    saveNow(draftKey, { unsure: [], notes: [], ...draft, hasAudio: spoken, text, name });
    if (meeting) {
      if (await meeting(text, spoken)) saveNow(draftKey, null);
      return;
    }
    setStatus("글에서 중점을 찾는 중이에요. 길면 1분쯤 걸려요");
    try {
      const { focuses } = await api.mindmapFocuses(text, name, useAi, !!draft?.hasAudio);
      if (!alive.current) return;
      if (focuses.length) setChoosing({ text, name, focuses });
      else await make(text, name); // 짧은 글이라 고를 것이 없다
    } catch (e) {
      setDraft({ unsure: [], notes: [], hasAudio: false, ...draft, text, name });
      setError(e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.");
    } finally {
      setStatus(null);
    }
  }

  async function make(text: string, name?: string, focuses: MapFocus[] = [], focus?: MapFocus) {
    if (await onText?.(text, name, useAi, !!draft?.hasAudio, focuses, focus)) saveNow(draftKey, null);
  }

  async function extract(file: File, label: string): Promise<ExtractJob> {
    const photo = PHOTO.test(file.name) || file.type.startsWith("image/");
    const { body, name } = photo ? await shrinkPhoto(file) : { body: file as Blob, name: file.name };
    let job = await api.extract(body, name);
    let misses = 0;
    for (let n = 0; job.status === "waiting" || job.status === "running"; n++) {
      if (!alive.current) return job;
      const pct = job.progress > 0 ? ` ${Math.round(job.progress * 100)}%` : "";
      setStatus(job.status === "waiting" ? "앞 파일이 끝나길 기다리는 중" : label + pct);
      await sleep(n < 10 ? 700 : 2000);
      try {
        job = await api.extractStatus(job.id);
        misses = 0;
      } catch (e) {
        // 폰이 잠깐 끊긴 것은 넘기고, 서버가 모른다고 하면 멈춘다
        if (e instanceof ApiError || ++misses > 30) throw e;
      }
    }
    if (job.status === "failed") throw new ApiError(400, job.error ?? "파일을 읽지 못했어요.");
    api.extractForget(job.id).catch(() => {});
    return job;
  }

  async function pick(files: File[]) {
    setError("");
    if (files.length === 1 && TEXT_FILE.test(files[0].name)) {
      if (files[0].size > MAX_CHARS * 4) return setError("파일이 너무 커요. 10만 자까지 넣을 수 있어요. 나눠서 넣어 주세요.");
      return send(await readText(files[0]), files[0].name);
    }
    const next: Draft = draft ?? { text: "", unsure: [], notes: [], hasAudio: false };
    const texts = next.text.trim() ? [next.text.trim()] : [];
    const unsure = [...next.unsure];
    const notes = [...next.notes];
    let { name, hasAudio } = next;
    let failed = false;
    for (const [i, f] of files.entries()) {
      const label = doing(f.name) + (files.length > 1 ? ` (${i + 1}/${files.length})` : "");
      setStatus(label);
      try {
        if (TEXT_FILE.test(f.name)) texts.push((await readText(f)).trim());
        else {
          const job = await extract(f, label);
          if (!alive.current) return;
          texts.push(job.text ?? "");
          unsure.push(...job.unsure);
          if (job.note) notes.push(job.note);
          hasAudio ||= job.kind === "audio";
          // 문서 이름만 중심 주제 후보로 넘긴다. 녹음·사진 이름은 보통 자동으로 붙은 것이라 뜻이 없다
          if (job.kind === "document") name ??= f.name;
        }
      } catch (e) {
        const why = e instanceof ApiError ? e.message : "연결이 끊겼어요. 잠시 뒤 다시 해 주세요.";
        setError(files.length > 1 ? `${f.name}: ${why}` : why);
        failed = true;
        break; // 앞서 읽은 글은 남긴다
      }
    }
    setStatus(null);
    // 회의는 읽은 글을 다시 확인시키지 않고 바로 정리한다. 다 못 읽었거나 알릴 것이 있을 때만 멈춘다
    if (meeting && !failed && !notes.length && texts.some(Boolean)) return send(texts.filter(Boolean).join("\n\n"), name, hasAudio);
    if (texts.some(Boolean)) setDraft({ text: texts.filter(Boolean).join("\n\n"), name, unsure, notes, hasAudio });
  }

  const accept = [ACCEPT.text, options?.handwriting && ACCEPT.photo, options?.audio && ACCEPT.audio].filter(Boolean).join(",");
  const picker = (
    <input
      ref={fileRef}
      type="file"
      multiple
      hidden
      accept={accept}
      onChange={(e) => {
        const files = [...(e.target.files ?? [])];
        e.target.value = "";
        if (files.length) pick(files);
      }}
    />
  );
  const problem = error && (
    <p className="error" role="alert">
      {error}
    </p>
  );

  const aiChoice = !meeting && (
    <label className="check">
      <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} />
      <span>
        AI로 핵심 키워드만 뽑기
        <br />
        <span className="muted">
          {useAi
            ? "글에서 뽑은 문장 일부가 외부 AI(Google, OpenAI)로 가고, 서비스 개선에 쓰일 수 있어요. 공개 전 글이면 꺼 주세요."
            : "외부 AI로 보내지 않아요. 가지는 원문에서 줄인 문장으로 나와요."}
        </span>
      </span>
    </label>
  );

  if (IS_DEMO) return <p className="small muted">체험판에서는 파일로 만들기를 쓸 수 없어요. 직접 펼치기만 돼요.</p>;

  if (status)
    return (
      <p className="muted" role="status">
        {status}…
      </p>
    );

  if (choosing) {
    const { text, name, focuses } = choosing;
    return (
      <div className="import-focus">
        <strong>무엇을 중심으로 볼까요?</strong>
        <p className="small muted">글에서 찾은 중점이에요. 모두 큰 가지가 되고, 고른 쪽은 속까지 펼쳐서 보여 드려요.</p>
        {focuses.map((f) => (
          <Choice key={f.label} hint={f.about} onClick={() => make(text, name, focuses, f)}>
            {f.label}
          </Choice>
        ))}
        <button
          className="link small"
          onClick={() => {
            setDraft({ unsure: [], notes: [], hasAudio: false, ...draft, text, name });
            setChoosing(null);
          }}
        >
          글 다시 보기
        </button>
      </div>
    );
  }

  if (draft)
    return (
      <div className="import-review">
        <label htmlFor="import-text">
          <strong>이렇게 읽었어요</strong>
        </label>
        <p className="small muted">틀린 곳이나 뺄 내용이 있으면 고친 뒤 이어 가세요.{!meeting && " 빈 줄로 나누면 가지가 나뉘어요."}</p>
        <textarea id="import-text" rows={12} value={draft.text} onChange={(e) => setDraft({ ...draft, text: e.target.value })} />
        {draft.notes.map((n) => (
          <p key={n} className="small muted">
            {n}
          </p>
        ))}
        {draft.unsure.length > 0 && (
          <details>
            <summary className="small">잘 안 보인 줄 {draft.unsure.length}개</summary>
            <ul className="small muted">
              {draft.unsure.map((u, i) => (
                <li key={i}>{u}</li>
              ))}
            </ul>
          </details>
        )}
        {aiChoice}
        {problem}
        <button className="primary wide" disabled={locked || !draft.text.trim()} onClick={() => send(draft.text, draft.name)}>
          {makeLabel}
        </button>
        <div className="row">
          {picker}
          <button className="link small" onClick={() => fileRef.current?.click()}>
            파일 더하기
          </button>
          <button
            className="link small"
            onClick={() => {
              setDraft(null);
              setError("");
            }}
          >
            지우고 다시
          </button>
        </div>
        {draft.hasAudio && <p className="small muted">음성 인식: SenseVoice-Small (Alibaba FunASR)</p>}
      </div>
    );

  const kinds = (meeting
    ? [options?.audio && "녹음(90분까지)", "녹취록(txt, 워드, PDF)"]
    : ["메모 글(txt)", "문서(PDF, 워드, 한글 hwpx)", options?.audio && "녹음", options?.handwriting && "손글씨 사진"]).filter(Boolean).join(", ");
  return (
    <>
      <p className="small muted">
        {kinds}. {meeting ? "넣은 파일과 전체 글은 저장하지 않아요." : "넣으면 글로 바꿔 가지로 나눠 드려요. 원본 파일은 저장하지 않아요."}
        {options && !options.audio && " 녹음은 이 서버에서 아직 읽을 수 없어요."}
      </p>
      {aiChoice}
      {picker}
      <div className="row">
        <button className={meeting ? "primary wide" : "ghost"} disabled={locked} onClick={() => fileRef.current?.click()}>
          {!meeting ? "파일 고르기" : options?.audio ? "녹음이나 녹취록 고르기" : "녹취록 고르기"}
        </button>
        <button className="link small" disabled={locked} onClick={() => setPasting((p) => !p)}>
          {pasting ? "붙여넣기 닫기" : "글 붙여넣기"}
        </button>
      </div>
      {pasting && (
        <>
          <textarea rows={6} autoFocus value={pasted} aria-label="붙여 넣을 글" placeholder={meeting ? "이름: 말 모양이면 담당자를 더 잘 찾아요" : "메모나 대화를 복사해 여기에 붙여 넣으세요"} onChange={(e) => setPasted(e.target.value)} />
          <button className="primary wide" disabled={!pasted.trim()} onClick={() => send(pasted)}>
            {makeLabel}
          </button>
        </>
      )}
      {problem}
    </>
  );
}
