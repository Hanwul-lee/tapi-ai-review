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

# ✅ 기본 모델: 404 덜 나는 'gemini-1.5-flash' 로 시작
#   나중에 필요하면 .env 에 GEMINI_MODEL_NAME 을 추가해서 변경 가능
MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-2.5-flash")

genai.configure(api_key=GEMINI_API_KEY)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 나중에 프론트 도메인으로 제한 가능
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
# 2. Instructions (시스템 프롬프트 요약 버전)
#    — 긴 Instruction 전문은 이 문자열 아래에 그대로 붙여넣으면 됨
# -----------------------------
BASE_SYSTEM_PROMPT = """
당신은 신임 부서장/팀장을 위한 성과관리 시뮬레이션 코치입니다.

[전체 규칙 요약]
- 사용자가 선택한 4가지 장면(목표 설정, 업무 부여, 중간 점검, 성과 평가)만 Review·연습한다.
- 각 장면마다:
  1) 학습 리마인드(ABS/CCC/LQE/AIT/AID 핵심 개념) 1~2줄을 먼저 보여준다.
  2) (해당 시) 6명의 팀원 페르소나 중 하나를 선택하게 한다.
  3) 팀장(사용자) ↔ 팀원(또는 코치) 멀티턴 대화를 진행한다.
  4) 사용자가 "여기까지 정리하자", "정리해줘" 등 종료 신호를 줄 때만
     모델이 코치 피드백을 제공한다.
- 4가지 장면을 모두 한 번 이상 연습한 뒤 마지막 장면에서 사용자가
  "여기까지 정리하자", "이제 마무리하자"라고 말하면,
  추가 질문 없이 결과 리포트를 생성해야 한다.

(세부 규칙과 장면별 흐름, ABS/CCC/LQE/AIT/AID 설명은
네가 정리한 최종 Instructions 전문을 이 아래에 그대로 이어서 붙이면 됨)
"""


# -----------------------------
# 3. 장면별 학습 리마인드
# -----------------------------
def get_learning_reminder(scene: str) -> str:
    if scene == "goal":
        return (
            "[학습 리마인드 – 목표 설정]\n"
            "ABS 모델은 Align–Big Goal–Slice 관점으로 목표를 설정합니다. "
            "조직 및 상사의 핵심 과제와 팀 성과 목표를 얼라인(Align)하고 → "
            "팀의 가장 중요한 목표(Big-Goal)를 설정한 뒤 → "
            "그 목표를 세부 과제(Slice)로 잘게 나누는 과정입니다.\n\n"
        )
    if scene == "assignment":
        return (
            "[학습 리마인드 – 업무 부여]\n"
            "CCC 모델은 Context–Concrete–Check 구조입니다. "
            "업무의 배경·이유·맥락을 공유하고(Context) → "
            "명확한 기대 결과와 기준을 구체적으로 말한 뒤(Concrete) → "
            "팀원이 이해했는지 확인하고 질문을 받는 과정(Check)입니다.\n\n"
        )
    if scene == "midcheck":
        return (
            "[학습 리마인드 – 중간 점검]\n"
            "중간 점검은 Listen–Question–Express(LQE) 관점으로 진행합니다. "
            "팀원이 말할 때 끊지 않고 의견을 경청하고(Listen) → "
            "상황을 함께 정리할 수 있는 질문을 던지고(Question) → "
            "마지막에 팀장의 의견과 기대, 지원 의사를 분명하게 표현(Express)합니다.\n\n"
        )
    if scene == "review":
        return (
            "[학습 리마인드 – 성과 평가(AIT/AID)]\n"
            "성과 평가는 AIT/AID 모델로 정리할 수 있습니다. "
            "AIT는 Action–Impact–Thanks, "
            "AID는 Action–Impact–Desired Outcome 관점의 피드백입니다.\n\n"
        )
    return ""


# -----------------------------
# 4. Gemini 호출 함수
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
# 4-1. 사용 가능한 모델 리스트 확인용 (디버그)
# -----------------------------
@app.get("/models")
def list_available_models():
    """
    현재 API 키로 사용할 수 있는 모델 중
    generateContent 지원하는 모델 목록을 반환
    """
    names = []
    for m in genai.list_models():
        methods = getattr(m, "supported_generation_methods", []) or []
        if "generateContent" in methods:
            names.append(m.name)
    return {"models": names, "current_model": MODEL_NAME}


# -----------------------------
# 5. /chat 엔드포인트
# -----------------------------
@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    reminder = get_learning_reminder(req.scene)

    system_prompt = BASE_SYSTEM_PROMPT + f"\n\n[현재 장면] {req.scene}\n"

    all_messages: List[Message] = []

    # history가 비어 있으면, 리마인드를 assistant 첫 멘트로 넣어주기
    if not req.history:
        all_messages.append(
            Message(role="assistant", content=reminder)
        )
    else:
        all_messages.extend(req.history)

    # 최신 유저 발화 추가
    all_messages.append(Message(role="user", content=req.user_input))

    try:
        reply_text = call_gemini(system_prompt, all_messages)
    except NotFound as e:
        # 모델 이름이 잘못되었거나, 이 키에서 지원 안 되는 경우
        raise HTTPException(
            status_code=500,
            detail=(
                f"Gemini 모델을 찾을 수 없습니다: {e}. "
                "http://localhost:800/models 엔드포인트를 호출해 "
                "사용 가능한 모델 목록을 먼저 확인하고, "
                "backend/.env 의 GEMINI_MODEL_NAME 값을 그 중 하나로 설정해 주세요."
            ),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Gemini 호출 오류: {e}")

    # 장면 완료 & 리포트 트리거 판단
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

    return ChatResponse(
        reply=reply_text,
        finished_scene=finished_scene,
        trigger_report=trigger_report,
        updated_done_scenes=updated_done,
    )


# -----------------------------
# 6. 간단 헬스체크
# -----------------------------
@app.get("/")
def root():
    return {"status": "ok", "model": MODEL_NAME}
