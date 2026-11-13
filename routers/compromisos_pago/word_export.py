import io
from html.parser import HTMLParser

from docx import Document
from docx.shared import Pt


class _QuillHtmlParser(HTMLParser):
    """Recorre el HTML de Quill (p/strong/b/em/i/u/ul/ol/li/br) y vuelca el
    texto en un Document de python-docx. Suficiente para el contenido real
    de un compromiso de pago (texto + formato básico) — no es un conversor
    HTML->docx genérico."""

    def __init__(self, document: Document):
        super().__init__()
        self.document = document
        self.paragraph = None
        self.bold = False
        self.italic = False
        self.underline = False
        self.list_prefix = None

    def _nueva_linea(self, style=None):
        self.paragraph = self.document.add_paragraph(style=style)

    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self._nueva_linea()
        elif tag in ("strong", "b"):
            self.bold = True
        elif tag in ("em", "i"):
            self.italic = True
        elif tag == "u":
            self.underline = True
        elif tag == "br":
            if self.paragraph is not None:
                self.paragraph.add_run().add_break()
        elif tag == "li":
            self._nueva_linea()
            self.paragraph.add_run("• ")

    def handle_endtag(self, tag):
        if tag in ("strong", "b"):
            self.bold = False
        elif tag in ("em", "i"):
            self.italic = False
        elif tag == "u":
            self.underline = False

    def handle_data(self, data):
        if not data.strip():
            return
        if self.paragraph is None:
            self._nueva_linea()
        run = self.paragraph.add_run(data)
        run.bold = self.bold
        run.italic = self.italic
        run.underline = self.underline


def generar_docx(contenido_html: str) -> io.BytesIO:
    document = Document()
    document.styles["Normal"].font.size = Pt(11)
    parser = _QuillHtmlParser(document)
    parser.feed(contenido_html)

    buffer = io.BytesIO()
    document.save(buffer)
    buffer.seek(0)
    return buffer
