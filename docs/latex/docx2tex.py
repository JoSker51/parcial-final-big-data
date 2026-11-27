"""Convierte docs/PARCIAL3-DOCUMENTO.docx en docs/latex/PARCIAL3-DOCUMENTO.tex (mismo contenido, en LaTeX).

Recorre el cuerpo del Word en orden: títulos -> \\section*, párrafos (con negrita/cursiva), viñetas -> itemize,
tablas -> longtable con los anchos relativos del Word, imágenes -> \\includegraphics.
Uso: python docs/latex/docx2tex.py   (luego: pdflatex dos veces)
"""
import pathlib
import re

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent / "PARCIAL3-DOCUMENTO.docx"
OUT = HERE / "PARCIAL3-DOCUMENTO.tex"
IMG = HERE / "img"
IMG.mkdir(exist_ok=True)

ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
       "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
       "<": r"\textless{}", ">": r"\textgreater{}",
       "×": r"$\times$", "→": r"$\rightarrow$", "●": r"$\bullet$", "·": r"\textperiodcentered{}",
       "–": "--", "—": "---", "…": r"\dots{}", "≈": r"$\approx$", "≥": r"$\geq$", "≤": r"$\leq$"}


def esc(t: str) -> str:
    return "".join(ESC.get(ch, ch) for ch in t)


def runs_tex(p: Paragraph) -> str:
    out = []
    for r in p.runs:
        t = esc(r.text)
        if not t:
            continue
        if r.font.name and "Consolas" in r.font.name or (r.font.name or "").startswith("Courier"):
            t = r"\texttt{" + t + "}"
        if r.bold:
            t = r"\textbf{" + t + "}"
        if r.italic:
            t = r"\textit{" + t + "}"
        out.append(t)
    text = "".join(out).replace("**", "")
    return re.sub(r"(https://[^\s,;)]+)", lambda m: r"\url{" + m.group(1) + "}", text)


def image_of(p: Paragraph, n: int):
    blips = p._p.xpath(".//a:blip")
    if not blips:
        return None
    rid = blips[0].get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
    part = p.part.related_parts[rid]
    name = f"figura{n}{pathlib.Path(part.partname).suffix}"
    (IMG / name).write_bytes(part.blob)
    return name


def table_tex(t: Table) -> str:
    grid = t._tbl.tblGrid
    widths = [int(gc.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w") or 1) for gc in grid.gridCol_lst]
    ncol = len(widths)
    total = sum(widths)
    usable = 0.99 - 0.032 * ncol
    spec = "|" + "|".join(f">{{\\raggedright\\arraybackslash}}p{{{usable * w / total:.3f}\\linewidth}}" for w in widths) + "|"
    lines = [r"{\small", r"\begin{longtable}{" + spec + "}", r"\hline"]
    for i, row in enumerate(t.rows):
        cells = []
        seen = set()
        for c in row.cells:
            if id(c._tc) in seen:          # celdas combinadas: python-docx las repite
                cells.append("")
                continue
            seen.add(id(c._tc))
            cells.append(r" \newline ".join(x for x in (runs_tex(par) for par in c.paragraphs) if x))
        cells = (cells + [""] * ncol)[:ncol]
        if i == 0:
            cells = [r"\textbf{" + x + "}" if x and not x.startswith(r"\textbf") else x for x in cells]
        lines.append(" & ".join(cells) + r" \\ \hline")
        if i == 0:
            lines.append(r"\endhead")
    lines += [r"\end{longtable}", "}"]
    return "\n".join(lines)


def main():
    d = docx.Document(str(SRC))
    body = []
    title_block, in_title = [], True
    in_list = False
    fig = 0
    for el in d.element.body.iterchildren():
        tag = el.tag.split("}")[1]
        if tag == "sectPr":
            continue
        if tag == "tbl":
            if in_list:
                body.append(r"\end{itemize}"); in_list = False
            (title_block if in_title else body).append(table_tex(Table(el, d)))
            continue
        p = Paragraph(el, d)
        style = p.style.name
        if style == "Heading 1":
            in_title = False
        if in_title:
            txt = runs_tex(p)
            if txt:
                sz = max([r.font.size.pt for r in p.runs if r.font.size] or [11])
                size = r"\Huge\bfseries " if sz >= 20 else r"\LARGE " if sz >= 14 else r"\large " if sz >= 12 else ""
                title_block.append("{" + size + txt + r"\par}\medskip")
            continue
        if style != "List Bullet" and in_list:
            body.append(r"\end{itemize}"); in_list = False
        img = image_of(p, fig + 1)
        if img:
            fig += 1
            body.append(r"\begin{center}\includegraphics[width=0.95\linewidth,keepaspectratio]{img/" + img + r"}\end{center}")
            continue
        txt = runs_tex(p)
        plain = esc(p.text)
        if style.startswith("Heading"):
            lvl = {"Heading 1": "section", "Heading 2": "subsection", "Heading 3": "subsubsection"}[style]
            body.append(f"\\{lvl}*{{{plain}}}\\addcontentsline{{toc}}{{{lvl}}}{{{plain}}}")
        elif style == "List Bullet":
            if not in_list:
                body.append(r"\begin{itemize}"); in_list = True
            body.append(r"\item " + txt)
        elif not txt:
            continue
        elif p.alignment is not None and int(p.alignment) == 1:          # centrado: pies de figura
            body.append(r"\begin{center}\small " + txt + r"\end{center}")
        else:
            body.append(txt + "\n")
    if in_list:
        body.append(r"\end{itemize}")

    tex = r"""\documentclass[11pt,letterpaper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[spanish,es-noshorthands]{babel}
\usepackage{lmodern}
\usepackage[margin=2.2cm]{geometry}
\usepackage{graphicx}
\usepackage{longtable}
\usepackage{array}
\usepackage[hidelinks]{hyperref}
\setlength{\parindent}{0pt}
\setlength{\parskip}{5pt}
\renewcommand{\arraystretch}{1.25}
\setcounter{tocdepth}{2}
\begin{document}
\begin{titlepage}
\centering
\vspace*{3cm}
""" + "\n".join(title_block) + r"""
\end{titlepage}
\tableofcontents
\newpage
""" + "\n".join(body) + "\n\\end{document}\n"
    OUT.write_text(tex, encoding="utf-8")
    print("ok ->", OUT, f"({fig} figuras)")


if __name__ == "__main__":
    main()
