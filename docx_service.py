import io
from pathlib import Path

from docxtpl import DocxTemplate, RichText


def find_template_path(base_dir: str | Path | None = None) -> Path:
    base = Path(base_dir or Path(__file__).parent)
    candidates = sorted(base.glob("*.docx"))
    if not candidates:
        raise FileNotFoundError("Word 템플릿(.docx) 파일을 찾을 수 없습니다.")
    return candidates[0]


def _to_rich_text(text: str) -> RichText:
    rt = RichText()
    lines = str(text).split("\n")
    for index, line in enumerate(lines):
        if index > 0:
            rt.add("\a")
        rt.add(line)
    return rt


def build_docx(report: dict, template_path: str | Path | None = None) -> bytes:
    path = Path(template_path) if template_path else find_template_path()
    if not path.exists():
        raise FileNotFoundError(f"템플릿 파일을 찾을 수 없습니다: {path}")

    doc = DocxTemplate(str(path))
    context = {
        "date": report.get("date", ""),
        "location": report.get("location", ""),
        "attendees": report.get("attendees", ""),
        "reporter": report.get("reporter", ""),
        "title": report.get("title", ""),
        "agenda": _to_rich_text(report.get("agenda", "")),
        "content": _to_rich_text(report.get("content", "")),
        "tasks": _to_rich_text(report.get("tasks", "")),
        "references": report.get("references", "없음") or "없음",
    }
    doc.render(context)

    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer.getvalue()


def default_download_name(title: str) -> str:
    safe = "".join(c for c in title if c not in r'\/:*?"<>|').strip() or "회의결과보고서"
    return f"{safe}.docx"
