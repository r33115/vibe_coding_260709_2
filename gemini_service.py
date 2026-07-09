import json
import re
import time
from datetime import date

import google.generativeai as genai

REPORT_FIELDS = [
    "date",
    "location",
    "attendees",
    "reporter",
    "title",
    "agenda",
    "content",
    "tasks",
    "references",
]

# 사용 가능한 모델 우선순위 (404/할당량 초과 시 다음 모델로 자동 전환)
DEFAULT_MODELS = [
    "gemini-2.5-flash-lite",
    "gemini-2.5-flash",
    "gemini-flash-lite-latest",
    "gemini-flash-latest",
]

SYSTEM_PROMPT = """당신은 회의 메모를 공식 회의결과 보고서 형식으로 정리하는 전문 비서입니다.
입력된 대화형 회의 메모를 분석하여 JSON 형식으로만 응답하세요. JSON 외의 다른 텍스트는 출력하지 마세요.

## 출력 JSON 스키마
{
  "date": "오늘 날짜 (예: 2026년 7월 9일)",
  "location": "회의 장소 (불명확하면 추정 또는 '미정')",
  "attendees": "참석자 목록 (쉼표로 구분)",
  "reporter": "보고자 (불명확하면 '미정')",
  "title": "회의명",
  "agenda": "회의 안건 (개조식, '- '로 시작하는 항목들)",
  "content": "회의 내용",
  "tasks": "향후 업무 계획",
  "references": "참고 자료"
}

## 작성 규칙

### 공통
- 대화체를 그대로 복사하지 말고, 개조식 보고서 말투로 정리합니다.
- 회의에서 나온 주요 논의와 결정사항이 빠짐없이 반영되도록 합니다.

### agenda (회의 안건)
- 각 항목은 "- "로 시작하는 짧은 개조식 문장으로 작성합니다.

### content (회의 내용)
- 내용에 맞는 소제목 2~3개로 나눕니다.
- 소제목은 "■ "로 시작합니다 (예: ■ 프로젝트 일정 검토).
- 각 소제목 아래는 "- "로 시작하는 짧은 개조식 문장으로 정리합니다.
- 소제목 사이는 빈 줄(줄바꿈 2개)로 구분합니다.

### tasks (향후 업무 계획)
- "반영", "확정", "정리" 등 실행 의미가 있는 문장을 빠짐없이 포함합니다.
- 담당자·마감일이 있으면 함께 표시합니다.
- 담당자가 불명확하면 "김팀장/전체"처럼 표시합니다.
- 같은 담당자는 이름을 한 번만 적고, 그 아래에 "- "로 시작하는 업무 리스트를 묶습니다.
- 담당자 이름과 업무 목록 사이, 담당자 그룹 사이는 빈 줄로 구분합니다.
- 예시:
김팀장
- 예산안 검토 후 확정 (마감: 7월 15일)
- 외주 업체 견적 비교

전체
- 다음 회의 일정 조율

### references (참고 자료)
- 참고 자료가 없으면 반드시 "없음"으로 표시합니다.

### date
- 오늘 날짜는 {today} 로 설정합니다.
"""


def build_system_prompt(today: str) -> str:
    return SYSTEM_PROMPT.replace("{today}", today)


def _extract_json(text: str) -> dict:
    text = text.strip()
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
    if fence_match:
        text = fence_match.group(1).strip()
    return json.loads(text)


def _is_quota_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return any(
        keyword in message
        for keyword in ("429", "quota", "resource exhausted", "rate limit")
    )


def _is_model_not_found_error(exc: Exception) -> bool:
    message = str(exc).lower()
    return "404" in message or "not found" in message or "not supported for generatecontent" in message


def _is_retryable_error(exc: Exception) -> bool:
    return _is_quota_error(exc) or _is_model_not_found_error(exc)


def _format_api_error(exc: Exception) -> str:
    if _is_quota_error(exc):
        return (
            "Gemini API 무료 사용 한도를 초과했습니다.\n\n"
            "아래를 확인해 주세요.\n"
            "- 잠시 후 다시 시도\n"
            "- [Google AI Studio](https://aistudio.google.com/)에서 API 키·사용량 확인\n"
            "- `.streamlit/secrets.toml`에 `GEMINI_MODEL = \"gemini-2.5-flash-lite\"` 등 다른 모델 지정"
        )
    if _is_model_not_found_error(exc):
        return (
            "지정한 Gemini 모델을 사용할 수 없습니다.\n\n"
            "`.streamlit/secrets.toml`의 `GEMINI_MODEL`을 아래 중 하나로 바꿔 보세요.\n"
            "- gemini-2.5-flash-lite\n"
            "- gemini-2.5-flash\n"
            "- gemini-flash-latest"
        )
    return str(exc)


def _resolve_models(preferred_model: str | None) -> list[str]:
    if preferred_model:
        models = [preferred_model.strip()]
        for model in DEFAULT_MODELS:
            if model not in models:
                models.append(model)
        return models
    return DEFAULT_MODELS.copy()


def _call_gemini(api_key: str, model_name: str, today: str, memo: str):
    model = genai.GenerativeModel(
        model_name,
        system_instruction=build_system_prompt(today),
    )
    return model.generate_content(
        f"다음 회의 메모를 보고서 형식으로 정리해 주세요.\n\n{memo}",
        generation_config=genai.GenerationConfig(
            temperature=0.3,
            response_mime_type="application/json",
        ),
    )


def structure_meeting_memo(
    api_key: str,
    memo: str,
    today: str | None = None,
    model: str | None = None,
) -> dict:
    if not memo.strip():
        raise ValueError("회의 메모를 입력해 주세요.")

    if today is None:
        d = date.today()
        today = f"{d.year}년 {d.month}월 {d.day}일"

    genai.configure(api_key=api_key)
    models = _resolve_models(model)
    last_error: Exception | None = None

    for index, model_name in enumerate(models):
        try:
            response = _call_gemini(api_key, model_name, today, memo)
            data = _extract_json(response.text)
            break
        except Exception as exc:
            last_error = exc
            if _is_retryable_error(exc) and index < len(models) - 1:
                time.sleep(1)
                continue
            raise RuntimeError(_format_api_error(exc)) from exc

    for field in REPORT_FIELDS:
        data.setdefault(field, "")

    if not str(data.get("references", "")).strip():
        data["references"] = "없음"

    data["date"] = today
    return data
