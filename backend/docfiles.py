"""Builds the Word and Excel files of backend/documents.py. No database and no LLM here."""
import re
from datetime import datetime, timezone
from io import BytesIO

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from PIL import Image

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOTICE = "Training use only. Not operational aviation guidance."
NAVY, MUTED = RGBColor(0x10, 0x2A, 0x4C), RGBColor(0x5B, 0x67, 0x78)
IMAGE_PIXELS = 1500          # enough for a printed page; the stored images are larger
IMAGE_WIDTH_CM, IMAGE_HEIGHT_CM = 14, 11
CONTROL = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")   # not allowed in an Office file


def clean(text):
    return CONTROL.sub("", str(text))


def today():
    d = datetime.now(timezone.utc)
    return f"{d.day} {d:%B %Y}"


class WordFile:
    def __init__(self, title, subtitle):
        self.doc = Document()
        self.doc.core_properties.title = clean(title)
        self.doc.core_properties.author = "FlightWise"
        for section in self.doc.sections:
            section.page_width, section.page_height = Cm(21), Cm(29.7)
            section.left_margin = section.right_margin = Cm(2.5)
            section.top_margin = section.bottom_margin = Cm(2.2)
        styles = self.doc.styles
        styles["Normal"].font.name, styles["Normal"].font.size = "Calibri", Pt(11)
        styles["Normal"].paragraph_format.space_after = Pt(8)
        for name, size in (("Title", 26), ("Heading 1", 16), ("Heading 2", 13)):
            font = styles[name].font
            font.name, font.size, font.color.rgb = "Calibri", Pt(size), NAVY
            fonts = styles[name].element.rPr.rFonts     # the theme font would win over the name
            for key in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                fonts.attrib.pop(qn("w:" + key), None)
        self.doc.add_paragraph(clean(title), style="Title")
        self.note(subtitle)
        self._footer()

    def _footer(self):
        p = self.doc.sections[0].footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._run(p, f"FlightWise. {NOTICE} Page ", size=8.5, color=MUTED)
        run = self._run(p, "", size=8.5, color=MUTED)
        for kind, text in (("begin", None), (None, "PAGE"), ("end", None)):
            el = OxmlElement("w:fldChar" if kind else "w:instrText")
            if kind:
                el.set(qn("w:fldCharType"), kind)
            else:
                el.text = text
            run._r.append(el)

    @staticmethod
    def _run(p, text, size=None, color=None, bold=None, italic=None):
        run = p.add_run(clean(text))
        run.bold, run.italic = bold, italic
        if size:
            run.font.size = Pt(size)
        if color is not None:
            run.font.color.rgb = color
        return run

    def heading(self, text, level=1):
        self.doc.add_heading(clean(text), level)

    def text(self, text, bold=None, keep=False, indent=0):
        p = self.doc.add_paragraph()
        p.paragraph_format.keep_with_next = keep
        p.paragraph_format.left_indent = Cm(indent)
        self._run(p, text, bold=bold)
        return p

    def note(self, text):
        self._run(self.doc.add_paragraph(), text, size=9.5, color=MUTED)

    def bullets(self, items):
        for item in items:
            self.doc.add_paragraph(clean(item), style="List Bullet")

    def page_break(self):
        self.doc.add_page_break()

    def image(self, path, caption):
        """The picture and its caption, kept together. Nothing if the file cannot be read."""
        try:
            with Image.open(path) as im:
                im = im.convert("RGB")
                im.thumbnail((IMAGE_PIXELS, IMAGE_PIXELS))
                data = BytesIO()
                im.save(data, "JPEG", quality=85)
                ratio = im.height / im.width
        except OSError:
            return False
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        data.seek(0)
        p.add_run().add_picture(data, width=Cm(min(IMAGE_WIDTH_CM, IMAGE_HEIGHT_CM / ratio)))
        c = self.doc.add_paragraph()
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._run(c, caption, size=9.5, color=MUTED)
        return True

    def source(self, number, text, url=None):
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Cm(0.9), Cm(-0.9)
        self._run(p, f"[{number}]  {text}", size=10)
        if url:
            self._run(p, "  ", size=10)
            link = OxmlElement("w:hyperlink")
            link.set(qn("r:id"), p.part.relate_to(clean(url), RELATIONSHIP_TYPE.HYPERLINK, is_external=True))
            run = self._run(p, "Open the page", size=10, color=RGBColor(0x1D, 0x5F, 0xBF))
            run.underline = True
            link.append(run._r)
            p._p.append(link)

    def bytes(self):
        out = BytesIO()
        self.doc.save(out)
        return out.getvalue()


class ExcelFile:
    def __init__(self):
        self.book = Workbook()
        self.book.remove(self.book.active)

    @staticmethod
    def put(sheet, row, column, value):
        """Text is always stored as text: "=..." typed by a user must never become a formula."""
        cell = sheet.cell(row, column)
        if isinstance(value, datetime) and value.tzinfo:
            value = value.astimezone(timezone.utc).replace(tzinfo=None)      # Excel has no time zones
        if isinstance(value, str):
            cell.value = clean(value)[:32767]
            cell.data_type = "s"
        else:
            cell.value = value
        if isinstance(value, datetime):
            cell.number_format = "yyyy-mm-dd hh:mm"
        return cell

    def table(self, name, columns, rows, links=None, percent=()):
        """columns: [(title, width)]. A frozen header, filters, and wrapped text in wide columns.
        links: {column position: text shown}: the value of that column is a web address."""
        sheet = self.book.create_sheet(name)
        for c, (title, width) in enumerate(columns, 1):
            cell = self.put(sheet, 1, c, title)
            cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="102A4C")
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            sheet.column_dimensions[get_column_letter(c)].width = width
        for r, row in enumerate(rows, 2):
            for c, value in enumerate(row, 1):
                shown = links[c - 1] if links and c - 1 in links and value else value
                cell = self.put(sheet, r, c, shown)
                cell.alignment = Alignment(vertical="top", wrap_text=columns[c - 1][1] >= 40)
                if shown is not value:
                    cell.hyperlink = clean(value)
                    cell.font = Font(color="1D5FBF", underline="single")
                if c - 1 in percent:
                    cell.number_format = "0.0%"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(len(rows) + 1, 2)}"
        self._one_page_wide(sheet)
        sheet.print_title_rows = "1:1"
        return sheet

    def facts(self, name, title, rows, percent=()):
        """A first sheet with one number per line. rows: (label, value, explanation); value None = "n/a".
        percent: the labels whose value is a share."""
        sheet = self.book.create_sheet(name)
        self.put(sheet, 1, 1, title).font = Font(bold=True, size=16, color="102A4C")
        for r, (label, value, meaning) in enumerate(rows, 3):
            self.put(sheet, r, 1, label).font = Font(bold=True)
            cell = self.put(sheet, r, 2, "n/a" if value is None else value)
            cell.alignment = Alignment(horizontal="right")
            if label in percent:
                cell.number_format = "0.0%"
            self.put(sheet, r, 3, meaning).font = Font(color="5B6778")
        for column, width in (("A", 34), ("B", 24), ("C", 80)):
            sheet.column_dimensions[column].width = width
        self._one_page_wide(sheet)
        return sheet

    @staticmethod
    def _one_page_wide(sheet):
        sheet.page_setup.orientation, sheet.page_setup.fitToWidth, sheet.page_setup.fitToHeight = "landscape", 1, 0
        sheet.sheet_properties.pageSetUpPr.fitToPage = True

    @staticmethod
    def bar_chart(sheet, title, column, count, anchor):
        chart = BarChart()
        chart.title, chart.legend, chart.height, chart.width = title, None, 8, 20
        chart.add_data(Reference(sheet, min_col=column, min_row=2, max_row=count + 1))
        chart.set_categories(Reference(sheet, min_col=1, min_row=2, max_row=count + 1))
        chart.series[0].graphicalProperties.solidFill = "1D5FBF"
        chart.x_axis.delete = chart.y_axis.delete = False
        top = max((sheet.cell(r, column).value or 0) for r in range(2, count + 2))
        chart.y_axis.numFmt, chart.y_axis.scaling.min, chart.y_axis.majorUnit = "0", 0, max(1, -(-top // 5))
        chart.title.overlay = False
        sheet.add_chart(chart, anchor)

    def bytes(self):
        out = BytesIO()
        self.book.save(out)
        return out.getvalue()
