"""PDF report generation with reportlab.

English only in v1 (the UI is bilingual; the PDF is the document of record and
English is the lingua franca of referrals). The layout mirrors the on-screen
report: header, red-flag banner, measurements, findings with evidence, model
probabilities, next steps, disclaimer.
"""

from __future__ import annotations

from io import BytesIO
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable

RED = colors.HexColor("#b91c1c")
AMBER = colors.HexColor("#b45309")
GREEN = colors.HexColor("#15803d")
GREY = colors.HexColor("#475569")


def build_pdf(report: dict[str, Any]) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=16 * mm, rightMargin=16 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm)
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=16, spaceAfter=2, textColor=colors.HexColor("#0f172a"))
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4, textColor=colors.HexColor("#1e293b"))
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9.5, leading=13, spaceAfter=4)
    small = ParagraphStyle("small", parent=styles["BodyText"], fontSize=8, leading=10, textColor=GREY)
    bold = ParagraphStyle("bold", parent=body, fontName="Helvetica-Bold")

    story: list[Any] = []
    # ---- header --------------------------------------------------------- #
    story.append(Paragraph("ECG Insight — Clinical decision support report", h1))
    story.append(Paragraph(f"Report id {report['id']} · generated {report['created_at']} · ruleset {report['model']['ruleset_version']}", small))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1")))
    story.append(Spacer(1, 4 * mm))

    src = report["source"]
    story.append(Paragraph("Source", h2))
    meta_rows = [
        ["Kind", src["kind"].upper()],
        ["File (de-identified)", src["filename"]],
        ["Duration", f"{src['duration_s']} s"],
        ["Sampling rate", f"{src['sampling_rate_hz']} Hz"],
        ["Leads present", ", ".join(src["leads_present"]) or "—"],
        ["Leads missing", ", ".join(src["leads_missing"]) or "none"],
        ["Calibration", f"{src['calibration']['mm_per_mv']} mm/mV · {src['calibration']['mm_per_s']} mm/s ({src['calibration']['source']})"],
        ["Fidelity", f"{src['fidelity']:.2f}"],
        ["Quality score", f"{report['quality']['score']:.2f} ({'accepted' if report['quality']['accepted'] else 'rejected'})"],
    ]
    t = Table(meta_rows, colWidths=[42 * mm, 128 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                          ("FONTSIZE", (0, 0), (-1, -1), 9),
                          ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                          ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    story.append(t)

    # ---- red flag banner ------------------------------------------------ #
    reds = report.get("red_flags", [])
    if reds:
        story.append(Spacer(1, 3 * mm))
        banner = Table([[Paragraph("RED FLAG — " + "; ".join(f["title_en"] for f in reds),
                                   ParagraphStyle("rf", parent=body, fontName="Helvetica-Bold", textColor=colors.white))]],
                       colWidths=[170 * mm])
        banner.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), RED),
                                   ("LEFTPADDING", (0, 0), (-1, -1), 8),
                                   ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                   ("TOPPADDING", (0, 0), (-1, -1), 6),
                                   ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        story.append(banner)

    # ---- measurements --------------------------------------------------- #
    story.append(Paragraph("Measurements", h2))
    m = report["measurements"]
    iv = m["intervals"]
    meas_rows = [
        ["Heart rate", f"{m['hr_bpm']} bpm"],
        ["PR", _ms(iv.get("pr_ms"))],
        ["QRS", _ms(iv.get("qrs_ms"))],
        ["QT", _ms(iv.get("qt_ms"))],
        ["QTc (Bazett)", _ms(iv.get("qtc_ms"))],
        ["QTc (Fridericia)", _ms(iv.get("qtc_fridericia_ms"))],
        ["Axis", f"{m['axis_deg']}° ({m['axis_category']})" if m["axis_deg"] is not None else "—"],
        ["Rhythm", m["rhythm"]["label"]],
    ]
    t = Table(meas_rows, colWidths=[42 * mm, 128 * mm])
    t.setStyle(TableStyle([("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                          ("FONTSIZE", (0, 0), (-1, -1), 9),
                          ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                          ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    story.append(t)

    # ---- findings ------------------------------------------------------- #
    story.append(Paragraph("Findings", h2))
    for f in report["findings"]:
        sev_color = RED if f["severity"] == "critical" else (AMBER if f["severity"] == "warning" else GREEN)
        head = Paragraph(f"<b>{f['title_en']}</b>  <font color='{sev_color.hexval()}'>[{f['severity'].upper()} · {f['confidence']:.2f}]</font>", body)
        story.append(head)
        story.append(Paragraph(f"Leads: {', '.join(f['leads']) or '—'}", small))
        story.append(Paragraph(f["why_en"], body))
        if f.get("actions_en"):
            for a in f["actions_en"]:
                story.append(Paragraph(f"• {a}", small))
        story.append(Spacer(1, 2 * mm))

    # ---- differential --------------------------------------------------- #
    if report.get("differential"):
        story.append(Paragraph("Model differential", h2))
        drows = [[d["superclass"], f"{d['probability']:.3f}"] for d in report["differential"]]
        t = Table([ ["Superclass", "Probability"] ] + drows, colWidths=[42 * mm, 128 * mm])
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                              ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                              ("FONTSIZE", (0, 0), (-1, -1), 9),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                              ("TOPPADDING", (0, 0), (-1, -1), 2)]))
        story.append(t)
        story.append(Paragraph(f"Model used: {report['model']['used']}", small))

    # ---- next steps ----------------------------------------------------- #
    story.append(Paragraph("Next steps", h2))
    for s in report["next_steps"]:
        story.append(Paragraph(f"• {s}", body))

    # ---- disclaimer ----------------------------------------------------- #
    story.append(Spacer(1, 4 * mm))
    story.append(HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#cbd5e1")))
    story.append(Paragraph(report["disclaimer"], small))
    story.append(Paragraph("Generated by ECG Insight. Decision support only — not a diagnosis.", small))

    doc.build(story)
    return buf.getvalue()


def _ms(v: Any) -> str:
    return f"{v:.0f} ms" if v is not None else "—"
