"""Convierte docs/GUIA-DEMO.md en docs/latex/GUIA-DEMO.tex (luego: pdflatex GUIA-DEMO.tex).

Soporta lo que usa la guía: títulos #/##, párrafos con **negrita** y `código`, listas numeradas,
bloques de código, citas (>) y tablas (longtable con anchos según el contenido).
"""
import pathlib
import re

HERE = pathlib.Path(__file__).resolve().parent
SRC = HERE.parent / "GUIA-DEMO.md"
OUT = HERE / "GUIA-DEMO.tex"

ESC = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
       "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
       "<": r"\textless{}", ">": r"\textgreater{}", "×": r"$\times$", "→": r"$\rightarrow$",
       "−": r"$-$", "–": "--", "—": "---", "…": r"\dots{}", "≈": r"$\approx$", "·": r"\textperiodcentered{}",
       "≥": r"$\geq$", "≤": r"$\leq$", "⚠": "", "✅": "", "\ufe0f": ""}


def esc(t: str) -> str:
    return "".join(ESC.get(ch, ch) for ch in t)


def inline(t: str) -> str:
    out = []
    for part in re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", t):
        if not part:
            continue
        if part.startswith("**"):
            out.append(r"\textbf{" + inline(part[2:-2]) + "}")
        elif part.startswith("`"):
            code = part[1:-1]
            if code.startswith("http"):
                out.append(r"\url{" + code + "}")
            else:
                out.append(r"\texttt{" + esc(code).replace("/", r"/\allowbreak{}") + "}")
        else:
            out.append(re.sub(r"\*([^*]+)\*", r"\\textit{\1}", esc(part)))
    return "".join(out)


def table(rows):
    ncol = len(rows[0])
    # Ancho de cada columna proporcional a su texto más largo (acotado), sobre el ancho útil.
    # Mínimo: que quepa la palabra más larga de la columna (encabezado incluido) sin desbordar.
    w = [min(max(max(len(r[c]) for r in rows), 8,
                 int(2.2 * max(len(word) for r in rows for word in r[c].replace("`", "").split() or [""]))), 60)
         for c in range(ncol)]
    usable = 0.99 - 0.035 * ncol
    spec = "|" + "|".join(f">{{\\raggedright\\arraybackslash}}p{{{usable * x / sum(w):.3f}\\linewidth}}" for x in w) + "|"
    lines = [r"{\small", r"\begin{longtable}{" + spec + "}", r"\hline"]
    for i, r in enumerate(rows):
        cells = [inline(c) for c in r]
        if i == 0:
            cells = [r"\textbf{" + c + "}" for c in cells]
        lines.append(" & ".join(cells) + r" \\ \hline")
        if i == 0:
            lines.append(r"\endhead")
    lines += [r"\end{longtable}", "}"]
    return "\n".join(lines)


def main():
    md = SRC.read_text(encoding="utf-8").splitlines()
    body, title = [], ""
    i = 0
    while i < len(md):
        line = md[i]
        if line.startswith("# "):
            title = esc(line[2:])
        elif line.startswith("## "):
            body.append(r"\section*{" + inline(line[3:]) + "}")
        elif line.startswith("```"):
            i += 1
            code = []
            while not md[i].startswith("```"):
                code.append(esc(md[i]))
                i += 1
            body.append(r"\begin{quote}\raggedright\ttfamily\small " + r"\\ ".join(code) + r"\end{quote}")
        elif line.startswith("|"):
            rows = []
            while i < len(md) and md[i].startswith("|"):
                if not re.match(r"^\|[-| :]+\|$", md[i]):
                    rows.append([c.strip() for c in md[i].strip().strip("|").split("|")])
                i += 1
            body.append(table(rows))
            continue
        elif line.startswith("> "):
            quote = []
            while i < len(md) and md[i].startswith(">"):
                quote.append(inline(md[i].lstrip("> ").strip()))
                i += 1
            body.append(r"\begin{quote}\small " + " ".join(quote) + r"\end{quote}")
            continue
        elif re.match(r"^\d+\. ", line):
            start = int(line.split(".")[0])                 # una lista partida por un párrafo sigue numerando
            items = [r"\setcounter{enumi}{" + str(start - 1) + "}"] if start > 1 else []
            while i < len(md) and (re.match(r"^\d+\. ", md[i]) or md[i].startswith("```") or not md[i].strip()):
                if re.match(r"^\d+\. ", md[i]):
                    items.append(r"\item " + inline(re.sub(r"^\d+\. ", "", md[i])))
                elif md[i].startswith("```"):           # bloque de código dentro de la lista
                    i += 1
                    code = []
                    while not md[i].startswith("```"):
                        code.append(esc(md[i]))
                        i += 1
                    items.append(r"\begin{quote}\raggedright\ttfamily\small " + r"\\ ".join(code) + r"\end{quote}")
                elif i + 1 < len(md) and not (re.match(r"^\d+\. ", md[i + 1]) or md[i + 1].startswith("```")):
                    break
                i += 1
            body.append(r"\begin{enumerate}" + "\n" + "\n".join(items) + "\n" + r"\end{enumerate}")
            continue
        elif line.strip():
            body.append(inline(line) + "\n")
        i += 1

    tex = r"""\documentclass[11pt,letterpaper,landscape]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[spanish,es-noshorthands]{babel}
\usepackage{lmodern}
\usepackage[margin=1.8cm]{geometry}
\usepackage{longtable}
\usepackage{array}
\usepackage[hidelinks]{hyperref}
\setlength{\parindent}{0pt}
\setlength{\parskip}{5pt}
\renewcommand{\arraystretch}{1.3}
\pagestyle{plain}
\begin{document}
{\LARGE\bfseries """ + title + r"""\par}
\medskip
""" + "\n".join(body) + "\n\\end{document}\n"
    OUT.write_text(tex, encoding="utf-8")
    print("ok ->", OUT)


if __name__ == "__main__":
    main()
