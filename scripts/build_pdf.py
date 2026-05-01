"""
Génère output/code_travail_libere.pdf à partir du markdown via markdown + xhtml2pdf.
"""
from __future__ import annotations
import sys
from pathlib import Path

import markdown
from xhtml2pdf import pisa

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "output" / "code_travail_libere.md"
DST = ROOT / "output" / "code_travail_libere.pdf"

CSS = """
@page {
    size: A4;
    margin: 2cm 2cm 2.5cm 2cm;
    @frame footer {
        -pdf-frame-content: footerContent;
        bottom: 1cm;
        margin-left: 2cm;
        margin-right: 2cm;
        height: 0.6cm;
    }
}
body { font-family: "Helvetica", "Arial", sans-serif; font-size: 10pt; line-height: 1.45; color: #1a1a1a; }
h1 { font-size: 22pt; color: #0a3d62; border-bottom: 2px solid #0a3d62; padding-bottom: 6pt; margin-top: 24pt; page-break-before: always; }
h1:first-of-type { page-break-before: auto; }
h2 { font-size: 15pt; color: #0a3d62; margin-top: 20pt; border-bottom: 1px solid #ccc; padding-bottom: 4pt; }
h3 { font-size: 11pt; color: #c0392b; margin-top: 14pt; margin-bottom: 4pt; }
p { margin: 4pt 0 8pt 0; text-align: justify; }
em { color: #555; font-size: 9pt; }
strong { color: #0a3d62; }
ul, ol { margin: 4pt 0 8pt 18pt; }
li { margin-bottom: 2pt; }
blockquote { border-left: 3px solid #0a3d62; padding-left: 10pt; color: #555; font-style: italic; margin: 12pt 0; }
hr { border: none; border-top: 1px solid #ccc; margin: 16pt 0; }
table { width: 100%; border-collapse: collapse; margin: 12pt 0; font-size: 9pt; }
th, td { border: 1px solid #ccc; padding: 4pt 6pt; text-align: left; vertical-align: top; }
th { background: #f0f4f8; color: #0a3d62; font-weight: bold; }
.cover-title { font-size: 32pt; color: #0a3d62; text-align: center; margin-top: 6cm; font-weight: bold; }
.cover-sub { font-size: 14pt; color: #555; text-align: center; margin-top: 12pt; }
.cover-meta { font-size: 10pt; color: #888; text-align: center; margin-top: 4cm; }
"""

COVER_HTML = """
<div class="cover-title">Code du travail libéré</div>
<div class="cover-sub">Réécriture flexicurité-conforme-UE, 223 articles</div>
<div class="cover-sub">Modèle hybride : Suisse + Danemark + Royaume-Uni + Nouvelle-Zélande</div>
<div class="cover-meta">
    Compression vs ancien Code : 45 739 articles → 223 (÷205)<br/>
    Pipeline LLM (DeepSeek Flash) en 5 phases<br/>
    Audit UE intégral · 15 directives mappées<br/>
    Mai 2026
</div>
<pdf:nextpage/>
"""

FOOTER = '<div id="footerContent" style="font-size: 8pt; color: #888; text-align: center;">Code du travail libéré · 223 articles · github.com/anonyme2704/code_du_travail · page <pdf:pagenumber/></div>'


def main():
    src = SRC.read_text(encoding="utf-8")
    body_html = markdown.markdown(
        src,
        extensions=["tables", "fenced_code", "toc", "sane_lists", "nl2br"],
    )
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>{CSS}</style></head>
<body>
{COVER_HTML}
{FOOTER}
{body_html}
</body></html>"""

    with open(DST, "wb") as f:
        result = pisa.CreatePDF(html, dest=f, encoding="utf-8")
    if result.err:
        print(f"PDF: {result.err} erreurs", file=sys.stderr)
        return 1
    print(f"PDF généré : {DST} ({DST.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
