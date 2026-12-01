"""Build a simple PDF guide from docs/SIMPLE_GUIDE.md.

    python -m scripts.build_guide_pdf

Creates:
    docs/architecture_diagram.png
    docs/BLR_Flight_Streaming_Guide.pdf
"""
import re
from pathlib import Path
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (HRFlowable, Image, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle, XPreformatted)

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
MD = DOCS / "SIMPLE_GUIDE.md"
DIAGRAM = DOCS / "architecture_diagram.png"
PDF = DOCS / "BLR_Flight_Streaming_Guide.pdf"

AVAIL = A4[0] - 1.2 * inch
INK = "#0f172a"
MUTED = "#64748b"


# ---------------------------------------------------------------------------
# Architecture diagram
# ---------------------------------------------------------------------------
def draw_architecture_diagram(path):
    fig, ax = plt.subplots(figsize=(15, 9), dpi=170)
    fig.patch.set_facecolor("white")
    ax.set_xlim(0, 130)
    ax.set_ylim(0, 100)
    ax.axis("off")
    fig.subplots_adjust(left=0, right=1, bottom=0, top=1)

    def add_box(x, y, w, h, text, fc, ec="#334155", dashed=False, fs=8.2):
        patch = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.35,rounding_size=1.1",
            linewidth=1.0, edgecolor=ec, facecolor=fc,
            linestyle="--" if dashed else "-",
        )
        ax.add_patch(patch)
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center",
                fontsize=fs, color=INK, linespacing=1.25)

    def add_arrow(x1, y1, x2, y2, color="#475569", dashed=False, lw=1.1):
        ax.annotate(
            "", xy=(x2, y2), xytext=(x1, y1),
            arrowprops=dict(arrowstyle="-|>", color=color, lw=lw,
                            linestyle="--" if dashed else "-",
                            shrinkA=0, shrinkB=0, mutation_scale=10),
        )

    sx, sw = 2, 20
    px, pw = 27, 23
    kx, kw = 55, 18
    cx, cw = 78, 23
    dx, dw = 106, 22

    sources = [
        ("AviationStack\nAPI", 82),
        ("aviationweather.gov\nMETAR", 70),
        ("adsb.lol\nADS-B", 58),
    ]
    producers = [
        ("flight_producer.py\n--loop", 82),
        ("weather_producer.py\n--loop", 70),
        ("positions_producer.py\n--loop", 58),
    ]
    topics = [
        ("flights.raw", 83, 8),
        ("weather.raw", 72, 8),
        ("positions.raw", 61, 8),
    ]
    processing = [
        ("consumer_public.py\npublic_board_group", 82),
        ("consumer_ops.py\nops_control_group", 70),
        ("flink_runway_job.py\nflink_runway_group", 58),
    ]

    for text, y in sources:
        add_box(sx, y, sw, 9, text, "#dbeafe")
    for text, y in producers:
        add_box(px, y, pw, 9, text, "#dcfce7")
    for text, y, h in topics:
        add_box(kx, y, kw, h, text, "#fef3c7")
    for text, y in processing:
        add_box(cx, y, cw, 9, text, "#ffedd5")

    add_box(sx, 44, sw, 9, "common/offline_data.py\n(--offline only)", "#f1f5f9",
            ec="#94a3b8", dashed=True, fs=7.5)
    add_box(kx, 45, kw, 8, "airport.dlq", "#fee2e2", ec="#ef4444", fs=8)
    add_box(dx, 58, dw, 20, "PostgreSQL flight_db\n\ntables + 22 views\ndashboard_ro (read-only)",
            "#ede9fe", fs=8.2)
    add_box(dx, 28, dw, 18, "Flask web app\n\n/  public board\n/ops  operations\n/map  live map",
            "#cffafe", fs=8.2)
    add_box(dx, 6, dw, 14, "Apache Superset :8088\n\nseeded dashboard\nreads dashboard_ro views",
            "#fae8ff", ec="#a855f7", fs=8.0)

    for (_, sy), (_, py), (_, ty, _) in zip(sources, producers, topics):
        add_arrow(sx + sw, sy + 4.5, px, py + 4.5)
        add_arrow(px + pw, py + 4.5, kx, ty + 4)

    for (_, ty, _), (_, cy) in zip(topics, processing):
        add_arrow(kx + kw, ty + 4, cx, cy + 4.5)

    for _, py in producers:
        add_arrow(sx + sw, 48.5, px, py + 4.5, color="#94a3b8", dashed=True)

    for cy in (86.5, 74.5, 62.5):
        add_arrow(cx + cw, cy, dx, 68 - (cy - 62.5) * 0.3)

    add_arrow(dx + dw / 2, 58, dx + dw / 2, 46, color="#0ea5e9", lw=1.4)
    add_arrow(dx + dw * 0.35, 58, dx + dw * 0.35, 20, color="#a855f7", lw=1.2)
    add_arrow(cx, 74.5, kx + kw, 49, color="#ef4444", dashed=True)
    add_arrow(cx, 62.5, kx + kw, 49, color="#ef4444", dashed=True)
    add_arrow(kx + kw, 49, dx, 61, color="#ef4444", dashed=True)

    ax.text((sx + sw + px) / 2, 93, "live APIs", ha="center", fontsize=8, color=MUTED)
    ax.text((kx + kw + cx) / 2, 93, "Kafka events", ha="center", fontsize=8, color=MUTED)
    ax.text((cx + dx) / 2, 93, "processing", ha="center", fontsize=8, color=MUTED)
    ax.text(49, 52, "--offline only", ha="center", fontsize=7.5, color="#94a3b8")
    ax.text(67, 55, "invalid", ha="center", fontsize=7.5, color="#ef4444")

    ax.set_title("BLR Flight Streaming — End-to-End Architecture", fontsize=14,
                 fontweight="bold", color=INK, pad=10)
    fig.savefig(path, dpi=180, facecolor="white", bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Tiny Markdown → ReportLab converter
# ---------------------------------------------------------------------------
def make_styles():
    ss = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("title", parent=ss["Title"], fontName="Helvetica-Bold",
                                fontSize=19, leading=23, textColor=colors.HexColor(INK),
                                spaceAfter=8),
        "h1": ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold",
                             fontSize=14, leading=17, textColor=colors.HexColor("#1e3a8a"),
                             spaceBefore=12, spaceAfter=5),
        "h2": ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold",
                             fontSize=11, leading=14, textColor=colors.HexColor("#334155"),
                             spaceBefore=8, spaceAfter=4),
        "body": ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica",
                               fontSize=9, leading=12.5, textColor=colors.HexColor(INK),
                               spaceAfter=4),
        "bullet": ParagraphStyle("bullet", parent=ss["BodyText"], fontName="Helvetica",
                                 fontSize=9, leading=12.5, textColor=colors.HexColor(INK),
                                 leftIndent=14, bulletIndent=2, spaceAfter=2),
        "quote": ParagraphStyle("quote", parent=ss["BodyText"], fontName="Helvetica-Oblique",
                                fontSize=9, leading=12.5, textColor=colors.HexColor("#475569"),
                                leftIndent=12, rightIndent=8, spaceBefore=4, spaceAfter=8),
        "code": ParagraphStyle("code", fontName="Courier", fontSize=7.1, leading=8.8,
                               textColor=colors.HexColor("#0f172a")),
        "cell": ParagraphStyle("cell", fontName="Helvetica", fontSize=7.6, leading=9.6,
                               textColor=colors.HexColor(INK)),
        "cellhead": ParagraphStyle("cellhead", fontName="Helvetica-Bold", fontSize=7.6,
                                   leading=9.6, textColor=colors.HexColor("#0f172a")),
    }


def inline(text):
    s = escape(text)
    s = re.sub(r"`([^`]+)`", r'<font face="Courier" size="8">\1</font>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    return s


def parse_table(lines, i, styles):
    raw = []
    while i < len(lines) and lines[i].strip().startswith("|"):
        raw.append(lines[i].strip())
        i += 1
    rows = []
    for idx, line in enumerate(raw):
        cells = [c.strip() for c in line.strip("|").split("|")]
        if idx == 1 and all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    if not rows:
        return None, i

    n = max(len(r) for r in rows)
    data = []
    for ri, row in enumerate(rows):
        padded = row + [""] * (n - len(row))
        style = styles["cellhead"] if ri == 0 else styles["cell"]
        data.append([Paragraph(inline(c), style) for c in padded])

    table = Table(data, colWidths=[AVAIL / n] * n, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8fafc")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table, i


def build_story(md_path, styles):
    lines = md_path.read_text(encoding="utf-8").splitlines()
    story = []
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        if stripped.startswith("```"):
            i += 1
            code = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            pre = XPreformatted(escape("\n".join(code)), styles["code"])
            box = Table([[pre]], colWidths=[AVAIL])
            box.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f1f5f9")),
                ("BOX", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]))
            story.append(Spacer(1, 3))
            story.append(box)
            story.append(Spacer(1, 6))
            continue

        if stripped.startswith("!["):
            match = re.match(r"!\[([^\]]*)\]\(([^)]+)\)", stripped)
            if match:
                img_path = (md_path.parent / match.group(2)).resolve()
                if img_path.exists():
                    iw, ih = ImageReader(str(img_path)).getSize()
                    width = AVAIL
                    height = width * ih / iw
                    story.append(Image(str(img_path), width=width, height=height))
                    story.append(Spacer(1, 6))
            i += 1
            continue

        if stripped.startswith("# "):
            story.append(Paragraph(inline(stripped[2:]), styles["title"]))
            i += 1
            continue

        if stripped.startswith("## "):
            story.append(Paragraph(inline(stripped[3:]), styles["h1"]))
            i += 1
            continue

        if stripped.startswith("### "):
            story.append(Paragraph(inline(stripped[4:]), styles["h2"]))
            i += 1
            continue

        if stripped == "---":
            story.append(HRFlowable(width="100%", thickness=0.6,
                                    color=colors.HexColor("#cbd5e1"),
                                    spaceBefore=4, spaceAfter=8))
            i += 1
            continue

        if stripped.startswith("|"):
            table, i = parse_table(lines, i, styles)
            if table:
                story.append(table)
                story.append(Spacer(1, 8))
            continue

        if stripped.startswith("> "):
            story.append(Paragraph(inline(stripped[2:]), styles["quote"]))
            i += 1
            continue

        bullet = re.match(r"^\s*-\s+(.*)$", line)
        if bullet:
            story.append(Paragraph(inline(bullet.group(1)), styles["bullet"], bulletText="•"))
            i += 1
            continue

        numbered = re.match(r"^\s*(\d+)\.\s+(.*)$", line)
        if numbered:
            story.append(Paragraph(inline(numbered.group(2)), styles["bullet"],
                                   bulletText=numbered.group(1) + "."))
            i += 1
            continue

        paragraph = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (not nxt or nxt.startswith(("#", "|", "```", "![", "> ", "---"))
                    or re.match(r"^\s*(-|\d+\.)\s+", nxt)):
                break
            paragraph.append(nxt)
            i += 1
        story.append(Paragraph(inline(" ".join(paragraph)), styles["body"]))
        story.append(Spacer(1, 3))

    return story


def add_footer(canvas, doc):
    canvas.saveState()
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.drawString(0.6 * inch, 0.35 * inch, "BLR Flight Streaming — Simple Guide")
    canvas.drawRightString(A4[0] - 0.6 * inch, 0.35 * inch, f"Page {doc.page}")
    canvas.restoreState()


def main():
    if not MD.exists():
        raise SystemExit(f"Missing source markdown: {MD}")
    draw_architecture_diagram(DIAGRAM)
    styles = make_styles()
    story = build_story(MD, styles)
    doc = SimpleDocTemplate(
        str(PDF), pagesize=A4,
        leftMargin=0.6 * inch, rightMargin=0.6 * inch,
        topMargin=0.55 * inch, bottomMargin=0.55 * inch,
        title="BLR Flight Streaming — Simple Guide",
        author="Realtime Analytics Assignment 04",
        onFirstPage=add_footer, onLaterPages=add_footer,
    )
    doc.build(story)
    print(f"wrote {DIAGRAM.relative_to(ROOT)}")
    print(f"wrote {PDF.relative_to(ROOT)} ({PDF.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
