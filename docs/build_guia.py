"""Convierte docs/GUIA-DEMO.md en docs/GUIA-DEMO.docx (estilo simple, todo negro)."""
import pathlib
import re

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

HERE = pathlib.Path(__file__).resolve().parent
md = (HERE / "GUIA-DEMO.md").read_text(encoding="utf-8").splitlines()

doc = Document()
sec = doc.sections[0]
sec.orientation = WD_ORIENT.LANDSCAPE
sec.page_width, sec.page_height = sec.page_height, sec.page_width
for m in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
    setattr(sec, m, Cm(1.8))
for name in ("Normal", "Title", "Heading 1", "Heading 2"):
    st = doc.styles[name]
    st.font.name, st.font.color.rgb = "Calibri", RGBColor(0, 0, 0)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "Calibri")
doc.styles["Normal"].font.size = Pt(10.5)


def runs(p, text, size=None):
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text):
        if not part:
            continue
        if part.startswith("**"):
            r = p.add_run(part[2:-2]); r.bold = True
        elif part.startswith("`"):
            r = p.add_run(part[1:-1]); r.font.name = "Consolas"
        else:
            r = p.add_run(part.replace("*", ""))
        if size:
            r.font.size = Pt(size)


i = 0
while i < len(md):
    line = md[i]
    if line.startswith("# "):
        doc.add_heading(line[2:], 0)
    elif line.startswith("## "):
        doc.add_heading(line[3:], 1)
    elif line.startswith("```"):
        i += 1
        while not md[i].startswith("```"):
            p = doc.add_paragraph(); r = p.add_run(md[i]); r.font.name = "Consolas"; r.bold = True
            p.paragraph_format.left_indent = Cm(1)
            i += 1
    elif line.startswith("|"):
        rows = []
        while i < len(md) and md[i].startswith("|"):
            if not re.match(r"^\|[-| ]+\|$", md[i]):
                rows.append([c.strip() for c in md[i].strip("|").split("|")])
            i += 1
        t = doc.add_table(rows=len(rows), cols=len(rows[0]))
        t.style = "Table Grid"
        for ri, row in enumerate(rows):
            for ci, cell in enumerate(row):
                c = t.cell(ri, ci); c.text = ""
                runs(c.paragraphs[0], f"**{cell}**" if ri == 0 else cell, 9.5)
        doc.add_paragraph()
        continue
    elif line.startswith("> "):
        p = doc.add_paragraph(); p.paragraph_format.left_indent = Cm(1); runs(p, line[2:])
    elif re.match(r"^\d+\. ", line):
        runs(doc.add_paragraph(style="List Number"), re.sub(r"^\d+\. ", "", line))
    elif line.strip():
        runs(doc.add_paragraph(), line)
    i += 1

doc.save(HERE / "GUIA-DEMO.docx")
print("ok", HERE / "GUIA-DEMO.docx")
