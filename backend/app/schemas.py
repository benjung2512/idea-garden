from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    invite_code: str
    nickname: str = Field(min_length=1, max_length=40)
    university: str | None = None
    consent_ai_transfer: bool  # 입력 내용이 외부 AI 제공사로 전송됨에 동의 (필수)
    consent_training: bool = False  # 질문 로그 학습 활용 동의 (필수/선택 미정 → 우선 선택)


class LoginOut(BaseModel):
    token: str
    user_id: int
    nickname: str


class IdeaIn(BaseModel):
    raw_text: str = Field(min_length=1, max_length=2000)
    input_type: Literal["text", "voice"] = "text"


class CardOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    idea_id: int | None
    text: str
    is_solution_form: bool | None
    reverted_from: str | None
    source: str
    created_at: datetime


class QuestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stage: str
    question_type: str
    target_type: str
    target_id: int
    question_text: str
    reason_text: str | None
    raw_output: dict | None
    model_provider: str
    answer_text: str | None
    feedback: str | None
    created_at: datetime


class AnswerIn(BaseModel):
    answer_text: str = Field(min_length=1, max_length=2000)


class FeedbackIn(BaseModel):
    feedback: Literal["like", "dislike", "skip"]


class RevertIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class ClusterIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    statement: str | None = None


class ClusterPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    statement: str | None = None


class MemberIn(BaseModel):
    card_id: int
    added_by: Literal["user", "hint"] = "user"


class ClusterOut(BaseModel):
    id: int
    name: str
    statement: str | None
    card_ids: list[int]
    created_at: datetime


class HintOut(BaseModel):
    card: CardOut
    similarity: float


class FiveWhysOut(BaseModel):
    done: bool
    depth: int  # 지금까지 답한 "왜"의 수
    question: QuestionOut | None
    history: list[QuestionOut]
