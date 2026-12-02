"""Create downloads from finished results."""
from __future__ import annotations

import io
import json
from xml.sax.saxutils import escape

from docx import Document as WordDocument
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .models import Job

DISCLAIMER = ("This plain-English version is for general understanding only. It is not "
              "legal advice and does not replace the original judgment.")
TYPES = {
    "txt": "text/plain; charset=utf-8",
    "json": "application/json",
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def _lines(job: Job) -> list[str]:
    return [("[Original wording kept] " if u.final == u.source else "") + u.final
            for u in job.units]


def _details(job: Job) -> str:
    when = job.released_at or job.created_at
    return (f"Simplified by a computer on {when:%d %B %Y}. Not checked by a person. "
            f"Result ID: {job.id}")


def export(job: Job, kind: str) -> bytes:
    title = job.document.title
    if kind == "json":
        return json.dumps({
            "title": title, "result_id": job.id,
            "finished_at": (job.released_at or job.created_at).isoformat(), "disclaimer": DISCLAIMER,
            "manifest": job.manifest,
            "units": [{"ordinal": u.ordinal, "page": u.page, "start": u.start, "end": u.end,
                       "role": u.role, "original": u.source, "final": u.final,
                       "original_kept": u.final == u.source,
                       "machine_result": u.disposition, "reasons": u.reasons}
                      for u in job.units],
        }, ensure_ascii=False, indent=2).encode()
    if kind == "txt":
        return "\n\n".join([title, DISCLAIMER, _details(job), *_lines(job)]).encode()

    buffer = io.BytesIO()
    if kind == "docx":
        doc = WordDocument()
        doc.add_heading(title, 1)
        for text in (DISCLAIMER, _details(job), *_lines(job)):
            # Word files cannot contain most control characters.
            doc.add_paragraph("".join(c for c in text if c >= " " or c in "\n\t"))
        doc.save(buffer)
    else:
        styles = getSampleStyleSheet()
        story = [Paragraph(escape(title), styles["Title"])]
        for text in (DISCLAIMER, _details(job), *_lines(job)):
            # The built-in PDF fonts have no rupee sign.
            story += [Paragraph(escape(text.replace("₹", "Rs. ")), styles["BodyText"]),
                      Spacer(1, 6)]
        SimpleDocTemplate(buffer, pagesize=A4, title=title).build(story)
    return buffer.getvalue()
