# backend/main.py
import os
from typing import List, Literal, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import google.generativeai as genai
from google.api_core.exceptions import NotFound
from dotenv import load_dotenv

# -----------------------------
# 0. 설정
# -----------------------------
load_dotenv()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

if not GEMINI_API_KEY:
    raise RuntimeError("GEMINI_API_KEY 환경변수를 .env에 설정해 주세요.")

MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")

genai.configure(api_key=GEMINI_API_KEY)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------
# 1. 데이터 모델
# -----------------------------
class Message(BaseModel):
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    scene: Literal["goal", "assignment", "midcheck", "review"]
    persona: Optional[str] = None
    history: List[Message]
    user_input: str
    done_scenes: List[str] = []


class ChatResponse(BaseModel):
    reply: str
    finished_scene: bool = False
    trigger_report: bool = False
    updated_done_scenes: List[str] = []


# -----------------------------
# 2. 시스템 프롬프트 (요약)
# -----------------------------
BASE_SYSTEM_PROMPT = """
당신은 신임 부서장/팀장을 위한 성과관리 시뮬레이션 코치입니다.

[전체 규칙 요약]
- 사용자가 선택한 4가지 장면(목표 설정, 업무 부여, 중간 점검, 성과 평가)만 Review·연습한다.
- 각 장면마다:
  1) 학습 리마인드(ABS/CCC/LQE/AIT/AID 핵심 개념) 1~2줄을 먼저 보여준다.
  2) 팀장(사용자) ↔ 팀원(페르소나) 멀티턴 대화 진행.
  3) 사용자가 종료 신호("여기까지 정리하자", "이제 마무리하자")를 줄 때만 코치 피드백을 제공.
- 네 장면을 모두 완료하면 마지막 종료 신호 입력 시 리포트를 생성해야 한다.
"""


# -----------------------------
# 3. 장면별 학습 리마인드
# -----------------------------
def get_learning_reminder(scene: str) -> str:
    if scene == "goal":
        return (
            "[학습 리마인드 – 목표 설정]\n"
            "ABS 모델은 Align–Big Goal–Slice 관점으로 목표를 설정합니다.\n\n"
        )
    if scene == "assignment":
        return (
            "[학습 리마인드 – 업무 부여]\n"
            "CCC 모델은 Context–Concrete–Check 구조입니다.\n\n"
        )
    if scene == "midcheck":
        return (
            "[학습 리마인드 – 중간 점검]\n"
            "중간 점검은 Listen–Question–Express(LQE) 구조로 진행합니다.\n\n"
        )
    if scene == "review":
        return (
            "[학습 리마인드 – 성과 평가]\n"
            "성과 평가는 AIT/AID(Action–Impact–Thanks / Desired Outcome) 모델을 사용합니다.\n\n"
        )
    return ""


# -----------------------------
# 4. Gemini 호출
# -----------------------------
def call_gemini(system_prompt: str, messages: List[Message]) -> str:
    parts = []
    if system_prompt:
        parts.append(f"[SYSTEM]\n{system_prompt}\n")

    for m in messages:
        parts.append(f"[{m.role.upper()}]\n{m.content}\n")

    final_prompt = "\n".join(parts)

    model = genai.GenerativeModel(MODEL_NAME)
    response = model.generate_content(final_prompt)
    return (response.text or "").strip()


# -----------------------------
# 5. Debug: 사용 가능 모델 리스트
# -----------------------------
@app.get("/models")
def list_available_models():
    names = []
    for m in genai.list_models():
        methods = getattr(m, "supported_generation_methods", []) or []
        if "generateContent" in methods:
            names.append(m.name)
    return {"models": names, "current_model": MODEL_NAME}


# -----------------------------
# 6. /chat 엔드포인트
# -----------------------------
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    reminder = get_learning_reminder(req.scene)
    system_prompt = BASE_SYSTEM_PROMPT + f"\n\n[현재 장면] {req.scene}\n"

    all_messages: List[Message] = []

    # -----------------------------
    # (A) 첫 메시지라면 — 시작 멘트를 assistant가 자동 생성
    # -----------------------------
    if not req.history:
        intro = reminder

        # goal 장면은 persona 없음
        if req.scene != "goal" and req.persona:
            intro += (
                f"이번 연습은 [{req.persona}] 팀원과의 상황을 기반으로 진행합니다.\n"
                "팀장님께서 먼저 점검하고 싶은 내용 또는 대화를 시작하고 싶은 부분을 입력해주세요.\n"
            )

        all_messages.append(Message(role="assistant", content=intro))

    else:
        all_messages.extend(req.history)

    # -----------------------------
    # (B) 사용자 메시지 추가
    # -----------------------------
    all_messages.append(Message(role="user", content=req.user_input))

    # -----------------------------
    # (C) Gemini 생성 호출
    # -----------------------------
    try:
        reply_text = call_gemini(system_prompt, all_messages)
    except NotFound as e:
        raise HTTPException(
            status_code=500,
            detail=(
                f"Gemini 모델을 찾을 수 없습니다: {e}. "
                "/models 엔드포인트로 가능한 모델을 확인하고 "
                "backend/.env 의 GEMINI_MODEL_NAME 을 수정하세요."
            ),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gemini 호출 오류: {e}")

    # -----------------------------
    # (D) 장면 종료 여부 판단
    # -----------------------------
    finished_scene = False
    trigger_report = False
    updated_done = list(req.done_scenes)

    end_signals = ["여기까지 정리하자", "이제 마무리하자", "이 대화를 정리해줘"]

    if any(sig in req.user_input for sig in end_signals):
        finished_scene = True

        if req.scene not in updated_done:
            updated_done.append(req.scene)

        required = {"goal", "assignment", "midcheck", "review"}
        if required.issubset(set(updated_done)):
            trigger_report = True

    # -----------------------------
    # (E) 응답 반환
    # -----------------------------
    return ChatResponse(
        reply=reply_text,
        finished_scene=finished_scene,
        trigger_report=trigger_report,
        updated_done_scenes=updated_done,
    )


# -----------------------------
# 7. 헬스체크
# -----------------------------
@app.get("/")
def root():
    return {"status": "ok", "model": MODEL_NAME}
