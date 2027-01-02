"""키 없이 로컬에서 흐름을 돌려 볼 때 쓰는 가짜 제공사 (LLM_MODE=fake)."""
import json
import random
import re

from app.llm.base import Prompt, Provider, ProviderResult

_QUESTIONS = {
    "concrete": "그 불편함을 마지막으로 겪은 건 언제, 어디에서였나요?",
    "revert": "이 아이디어를 떠올리게 한 불편한 순간은 어떤 장면이었나요?",
    "5whys": "이 일이 특히 불편하게 느껴지는 건 왜일까요?",
    "link": "두 묶음을 겪는 사람이 같은 사람이라면 어떤 하루일까요?",
    "paradox": "그렇게 불편한데도 계속 그 방식을 쓰는 이유는 무엇일까요?",
}


class FakeProvider(Provider):
    name = "fake"

    @staticmethod
    def _way(text: str, kind: str) -> dict:
        """못 정한 것의 상황. 글에 든 낱말로 흉내만 낸다."""
        got = {"way": "", "why": "", "choices": [], "next": "", "second": ""}
        if kind != "open":
            return got
        m = re.search(r"(\S+) 아니면 (\S+)", text)
        if m:
            return {**got, "way": "choose", "why": "(가짜) 두 가지 답이 나왔어요", "choices": [f"알림은 {w.rstrip('?')}에 보낸다" for w in m.groups()],
                    "second": "ideas"}
        for word, way in (("답답", "problem"), ("얼마", "info"), ("허락", "talk"), ("순서", "think")):
            if word in text:
                return {**got, "way": way, "why": "(가짜) 상황 판단", "next": "(가짜) 비슷한 곳의 가격 알아보기" if way == "info" else ""}
        return {**got, "way": "ideas", "why": "(가짜) 답이 안 나왔어요", "next": "(가짜) 어떻게 하면 더 많이 알릴 수 있을까?"}

    async def complete(self, model: str, prompt: Prompt, json_schema: dict | None) -> ProviderResult:
        pid = prompt.prompt_id
        if pid == "solution_detect":
            is_solution = any(k in prompt.user for k in ("앱", "만들", "서비스", "기능", "하면 좋겠"))
            out = {"is_solution_form": is_solution, "reason": "가짜 판별"}
        elif pid == "evaluate":
            keys = ("frequency", "severity", "alternative", "vision_fit", "evidence")
            out = {"scores": {k: {"score": 3, "reason": "(가짜) 근거가 보통이에요"} for k in keys}}
        elif pid == "define_hmw":
            out = {
                "who": "(가짜) 아침 수업이 있는 통학생",
                "need": "기다리는 시간을 덜 불안하게 보내는 것",
                "insight": "늦을지 모른다는 불확실성이 추위보다 더 힘들기 때문이다",
                "hmw": "어떻게 하면 통학생이 기다리는 시간을 덜 불안하게 보낼 수 있을까?",
            }
        elif pid == "scamper":
            types = [t.strip() for t in prompt.user.rsplit("카드 후보 유형:", 1)[-1].split(",")]
            out = {"cards": [{"type": t, "question": f"(가짜 {t}) 이걸 바꿔 본다면 어떨까요? #{random.randint(1, 999)}"} for t in types]}
        elif pid == "widen":
            decks = re.split(r"^\s*\[(\w+)\] ", prompt.user.split("고를 수 있는 묶음:", 1)[-1], flags=re.MULTILINE)[1:]
            names = re.findall(r"^\s*- (.+?): .+$", decks[1], re.MULTILINE)
            out = {"deck": decks[0], "cards": [{"name": n, "ask": f"(가짜 {n}) 이 상황이라면 어떻게 풀 수 있을까요?"} for n in names]}
        elif pid == "map_focus":
            ids = re.findall(r"^\[(\d+)\] ", prompt.user, re.MULTILINE)
            out = {"focuses": [{"label": f"가짜 중점 {n}", "ids": part} for n, part in enumerate((ids[::2], ids[1::2]), start=1)]}
        elif pid == "map_keywords":
            found = re.findall(r"^\s*\[([\d-]+)\] (.+)$", prompt.user, re.MULTILINE)
            out = {"topic": "", "branches": [{"id": k, "claim": "", "keyword": t.split()[0][:20], "important": True} for k, t in found]}
        elif pid == "map_shorten":
            found = re.findall(r"^\s*\[([\d-]+)\] (.+)$", prompt.user, re.MULTILINE)
            out = {"branches": [{"id": k, "keyword": " ".join(t.split()[:2])[:20]} for k, t in found]}
        elif pid == "map_details":
            found = re.findall(r"^\[(\d+)\] (.+)$", prompt.user, re.MULTILINE)
            out = {"branches": [{"id": k, "core": f"{t.split(' / ')[-1][:60]}", "points": [x[:40] for x in t.split(" / ")[1:4]]} for k, t in found]}
        elif pid == "map_problems":
            names = [t.split(" / ")[0] for t in re.findall(r"^- (.+)$", prompt.user, re.MULTILINE)][:3]
            out = {"about": f"(가짜) {names[0][:60]} 이야기예요." if names else "", "problems": [{"hmw": f"어떻게 하면 (가짜) {n[:40]} 때문에 겪는 어려움을 줄일 수 있을까?", "who": ""} for n in names]}
        elif pid == "meeting_items":
            lines = re.findall(r"^\[(\d+)\] (.+)$", prompt.user, re.MULTILINE)
            marks = (("todo", ("할게", "올게", "볼게")), ("decided", ("그렇게 하자", "하기로")), ("open", ("어떻게 하지", "?")), ("assumption", ("거야", "겠지")))
            out = {"title": "(가짜) 회의", "items": []}
            for n, t in lines:
                kind = next((k for k, words in marks if any(w in t for w in words)), None)
                if kind:
                    out["items"].append({"kind": kind, "text": t[:80], "lines": [int(n)], "who": "", "due_on": "", **self._way(t, kind)})
        elif pid == "meeting_options":
            n = random.randint(1, 999)
            out = {"options": [{"kind": k, "text": f"(가짜 {n}) {t}", "why": "가짜 응답"} for k, t in (("decide", "동아리 단톡방부터 알린다"), ("decide", "포스터를 붙인다"), ("do", "다른 팀은 어떻게 했는지 물어본다"))]}
        elif pid == "quick_sort":
            lines = [x.strip() for x in prompt.user.split("막 적은 글:", 1)[-1].splitlines() if x.strip()]
            half = (len(lines) + 1) // 2
            out = {"groups": [{"title": "(가짜) 앞쪽 생각", "items": lines[:half]}, {"title": "(가짜) 뒤쪽 생각", "items": lines[half:]}]}
        elif pid == "meeting_route":
            found = re.findall(r"^\[(\d+)\] (.+)$", prompt.user, re.MULTILINE)
            out = {"items": [{"id": int(n), **self._way(t, "open")} for n, t in found]}
        elif pid == "cards":
            names = re.findall(r"^\s*- (.+?): .+$", prompt.user.split("카드 후보:", 1)[-1], re.MULTILINE)
            names = names[1:] + names[:1]  # 적힌 순서와 다르게 골라 준다
            names = names[: int(re.search(r"만들 장수: (\d+)", prompt.user)[1])]
            out = {"cards": [{"name": n, "ask": f"(가짜) {n}: 이 안건에서는 무엇인가요?", "example": f"(가짜) {n}의 예 하나"} for n in names]}
        elif pid == "unstick":
            topic = prompt.user.split('주제: "', 1)[-1].split('"', 1)[0].split()[0]
            out = {"question": f"(가짜) {topic}에서 가장 먼저 떠오르는 장면은 무엇인가요? #{random.randint(1, 999)}", "reason": "가짜 응답"}
        elif pid == "trial":
            risky = bool(re.search(r"정한 결론:.*(유료|앱을 만)", prompt.user))
            out = {"risky": risky, "why": "(가짜) 정말 쓸지 아직 모르는데, 아니면 만든 시간을 잃어요." if risky else "", "tries": ["(가짜) 신입생 3명에게 소개 한 장을 보여 주고 반응을 듣는다", "(가짜) 점심시간에 한 번만 열어 보고 몇 명 오는지 센다", "(가짜) 다른 학교는 어떻게 하는지 세 곳을 찾아본다"]}
        elif pid == "board_line":
            notes = re.findall(r"^\s*- (.+)$", prompt.user, re.MULTILINE)
            out = {"line": f"(가짜) {notes[-1][:60]}" if notes else "(가짜) 한 줄"}
        elif pid.startswith("quick_"):
            n = random.randint(1, 999)
            texts = {
                "quick_pain": ("신입생이 어떤 동아리가 있는지 몰라 3월을 그냥 보낸다", "관심은 있는데 혼자 찾아가기가 어색해 미룬다", "홍보를 맡은 사람이 매번 같은 글을 다시 쓴다"),
                "quick_problem": ("어떻게 하면 신입생이 동아리를 한눈에 둘러볼 수 있을까?", "어떻게 하면 혼자 온 신입생도 편하게 들를 수 있을까?", "어떻게 하면 홍보 글을 매번 새로 쓰지 않을 수 있을까?"),
            }[pid]
            out = {"options": [{"angle": a, "text": f"(가짜 {n}) {t}", "why": "가짜 응답"} for a, t in zip(("다른 사람", "다른 때", "뒤집어 보기"), texts)]}
        elif pid == "assumptions":
            out = {"assumptions": ["(가짜) 사람들이 이 문제를 자주 겪는다", "(가짜) 사람들이 기꺼이 써 본다", "(가짜) 적은 비용으로 만들 수 있다"]}
        elif pid == "one_line_card":
            out = {"sentence": "(가짜) 통학생의 불안한 기다림을 미리 알림으로 여유로운 아침으로", "reason": "가짜 응답"}
        elif pid == "story":
            out = {"text": "(가짜) 입문자는 와인을 고를 때 묻기가 부담스럽다. 그래서 음식만 고르면 근처에서 살 수 있는 와인을 알려 주는 방법을 시험했다."}
        elif pid == "discover":
            topic = prompt.user.split('주제: "', 1)[-1].split('"', 1)[0].split()[0]
            lens = prompt.user.split("갈래:", 1)[-1].split("—", 1)[0].strip()
            out = {"question": f"(가짜 {lens}) {topic}에서 아직 못 본 쪽은 어디일까요? #{random.randint(1, 999)}", "reason": "가짜 응답"}
        elif pid == "revert":
            out = {
                "question": _QUESTIONS["revert"],
                "reason": "해결책보다 불편함을 먼저 보기 위해",
                "suggestion": "(가짜) 무언가를 할 때 불편하다",
            }
        else:
            q = _QUESTIONS.get(pid, "조금 더 구체적으로 말해 줄래요?")
            if pid in ("5whys", "link", "paradox"):
                q = f"{q} ({random.randint(1, 999)})"
            out = {"question": q, "reason": "가짜 응답"}
        return ProviderResult(text=json.dumps(out, ensure_ascii=False), tokens_in=10, tokens_out=10)
