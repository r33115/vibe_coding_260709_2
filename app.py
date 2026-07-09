import streamlit as st

from docx_service import build_docx, default_download_name
from gemini_service import structure_meeting_memo

st.set_page_config(page_title="회의결과 보고서 생성기", page_icon="📋", layout="wide")

FIELD_LABELS = {
    "date": "일시",
    "location": "회의 장소",
    "attendees": "참석자",
    "reporter": "보고자",
    "title": "회의명",
    "agenda": "회의 안건",
    "content": "회의 내용",
    "tasks": "향후 업무 계획",
    "references": "참고 자료",
}

FIELD_HEIGHTS = {
    "agenda": 120,
    "content": 300,
    "tasks": 220,
}


def init_session_state():
    if "report" not in st.session_state:
        st.session_state.report = None
    if "memo" not in st.session_state:
        st.session_state.memo = ""


def render_edit_form(report: dict) -> dict:
    edited = {}
    st.subheader("2. AI 정리 결과 확인 및 수정")
    st.caption("아래 내용을 검토한 뒤 필요하면 직접 수정하세요.")

    col1, col2 = st.columns(2)
    with col1:
        edited["date"] = st.text_input(FIELD_LABELS["date"], value=report.get("date", ""))
        edited["location"] = st.text_input(FIELD_LABELS["location"], value=report.get("location", ""))
        edited["attendees"] = st.text_input(FIELD_LABELS["attendees"], value=report.get("attendees", ""))
    with col2:
        edited["reporter"] = st.text_input(FIELD_LABELS["reporter"], value=report.get("reporter", ""))
        edited["title"] = st.text_input(FIELD_LABELS["title"], value=report.get("title", ""))

    for field in ("agenda", "content", "tasks"):
        edited[field] = st.text_area(
            FIELD_LABELS[field],
            value=report.get(field, ""),
            height=FIELD_HEIGHTS[field],
            help=(
                "회의 내용: 소제목은 ■ 로, 항목은 - 로 시작"
                if field == "content"
                else "향후 업무: 담당자별로 묶어서 작성"
                if field == "tasks"
                else "각 항목은 - 로 시작"
            ),
        )

    edited["references"] = st.text_input(
        FIELD_LABELS["references"],
        value=report.get("references", "없음") or "없음",
    )
    return edited


def get_gemini_model() -> str | None:
    try:
        model = st.secrets["GEMINI_MODEL"]
        return str(model).strip() or None
    except Exception:
        return None


def get_gemini_api_key() -> str | None:
    try:
        key = st.secrets["GEMINI_API_KEY"]
        return str(key).strip() or None
    except Exception:
        return None


def main():
    init_session_state()

    st.title("📋 회의결과 보고서 생성기")
    st.markdown(
        "회의 메모를 입력하면 AI가 보고서 형식으로 정리하고, "
        "Word 템플릿에 채워 **docx** 파일로 다운로드할 수 있습니다."
    )

    api_key = get_gemini_api_key()
    if not api_key:
        st.error(
            "Gemini API 키가 설정되지 않았습니다. "
            "`.streamlit/secrets.toml` 파일에 `GEMINI_API_KEY`를 추가해 주세요."
        )
        st.code('GEMINI_API_KEY = "your-api-key"', language="toml")
        st.stop()

    st.subheader("1. 회의 메모 입력")
    memo = st.text_area(
        "회의 메모 (대화 내용 그대로 붙여넣기)",
        value=st.session_state.memo,
        height=280,
        placeholder="예)\n김팀장: 오늘 안건은 Q3 예산안 검토입니다.\n이대리: 외주 견적은 3곳 받았고...\n...",
    )

    if st.button("AI로 보고서 정리하기", type="primary", use_container_width=False):
        if not memo.strip():
            st.warning("회의 메모를 입력해 주세요.")
        else:
            with st.spinner("Gemini가 회의 메모를 정리하는 중..."):
                try:
                    st.session_state.memo = memo
                    st.session_state.report = structure_meeting_memo(
                        api_key,
                        memo,
                        model=get_gemini_model(),
                    )
                    st.success("보고서 초안이 생성되었습니다. 아래에서 확인·수정하세요.")
                except Exception as exc:
                    st.error(f"AI 정리 중 오류가 발생했습니다.\n\n{exc}")

    if st.session_state.report:
        edited_report = render_edit_form(st.session_state.report)
        st.session_state.report = edited_report

        st.subheader("3. Word 파일 다운로드")
        try:
            docx_bytes = build_docx(edited_report)
            filename = default_download_name(edited_report.get("title", ""))
            st.download_button(
                label="📥 회의결과 보고서 다운로드 (.docx)",
                data=docx_bytes,
                file_name=filename,
                mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                type="primary",
            )
        except Exception as exc:
            st.error(f"Word 파일 생성 중 오류: {exc}")


if __name__ == "__main__":
    main()
