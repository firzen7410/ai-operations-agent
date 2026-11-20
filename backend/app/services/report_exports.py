from decimal import Decimal
from io import BytesIO
from textwrap import wrap
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from backend.app.schemas.report import ReportRead
from backend.app.services.analytics import TAIPEI

Cell = str | int | Decimal | None
SHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACKAGE_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"
ANOMALY_NAMES = {
    "sales_spike": "銷量異常增加", "sales_drop": "銷量異常下降",
    "low_stock": "低庫存", "stockout_risk": "缺貨風險",
}


def report_rows(report: ReportRead) -> list[tuple[Cell, ...]]:
    metrics = report.metrics
    current, previous, comparison = metrics.current, metrics.previous, metrics.comparison
    rows = [
        ("營運週報", str(report.period_start), str(report.period_end), "結束日不含"),
        ("指標", "本週", "上週", "增減（%）"),
        ("營收", current.revenue, previous.revenue, comparison.revenue_pct),
        ("銷售件數", current.units_sold, previous.units_sold, comparison.units_pct),
        ("完成訂單", current.order_count, previous.order_count, comparison.orders_pct),
        (), ("每日銷售", "件數", "營收"),
    ]
    rows.extend((str(point.day), point.units_sold, point.revenue) for point in metrics.daily)
    rows.extend(((), ("熱銷商品", "SKU", "銷量", "營收")))
    rows.extend((item.name, item.sku, item.units_sold, item.revenue) for item in metrics.best_sellers)
    snapshot_time = metrics.inventory_as_of.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M")
    rows.extend(((), ("低庫存商品", "SKU", "庫存", snapshot_time)))
    rows.extend((item.name, item.sku, item.stock) for item in metrics.low_stock)
    rows.extend(((), ("本週異常", metrics.anomaly_count), ("商品", "SKU", "事件", "嚴重度")))
    rows.extend(
        (item.product_name, item.sku, ANOMALY_NAMES[item.kind], "高" if item.severity == "high" else "中")
        for item in metrics.anomalies
    )
    if len(metrics.anomalies) < metrics.anomaly_count:
        rows.append(("列出最新事件", len(metrics.anomalies)))
    rows.extend(((), ("AI 摘要與建議",)))
    summary = report.ai_summary or report.error_message or "等待生成"
    rows.extend((line,) for line in summary.splitlines())
    return rows


def _write_xml(archive: ZipFile, name: str, node: ET.Element) -> None:
    archive.writestr(name, ET.tostring(node, encoding="utf-8", xml_declaration=True))


def _xml_text(value: str) -> str:
    return "".join(
        char for char in value if char in "\t\n\r" or 0x20 <= ord(char) <= 0xD7FF
        or 0xE000 <= ord(char) <= 0xFFFD or ord(char) >= 0x10000
    )


def export_xlsx(rows: list[tuple[Cell, ...]]) -> bytes:
    document = BytesIO()
    with ZipFile(document, "w", compression=ZIP_DEFLATED) as archive:
        types = ET.Element("Types", xmlns=CONTENT_NS)
        ET.SubElement(types, "Default", Extension="rels",
                      ContentType="application/vnd.openxmlformats-package.relationships+xml")
        ET.SubElement(types, "Default", Extension="xml", ContentType="application/xml")
        ET.SubElement(types, "Override", PartName="/xl/workbook.xml",
                      ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml")
        ET.SubElement(types, "Override", PartName="/xl/worksheets/sheet1.xml",
                      ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
        _write_xml(archive, "[Content_Types].xml", types)

        for path, kind, target in (
            ("_rels/.rels", "officeDocument", "xl/workbook.xml"),
            ("xl/_rels/workbook.xml.rels", "worksheet", "worksheets/sheet1.xml"),
        ):
            relationships = ET.Element("Relationships", xmlns=PACKAGE_NS)
            ET.SubElement(relationships, "Relationship", Id="rId1", Type=f"{REL_NS}/{kind}", Target=target)
            _write_xml(archive, path, relationships)

        workbook = ET.Element("workbook", {"xmlns": SHEET_NS, "xmlns:r": REL_NS})
        sheets = ET.SubElement(workbook, "sheets")
        ET.SubElement(sheets, "sheet", {"name": "營運週報", "sheetId": "1", "r:id": "rId1"})
        _write_xml(archive, "xl/workbook.xml", workbook)

        sheet = ET.Element("worksheet", xmlns=SHEET_NS)
        columns = ET.SubElement(sheet, "cols")
        ET.SubElement(columns, "col", min="1", max="1", width="34", customWidth="1")
        ET.SubElement(columns, "col", min="2", max="4", width="21", customWidth="1")
        data = ET.SubElement(sheet, "sheetData")
        for index, values in enumerate(rows, 1):
            row = ET.SubElement(data, "row", r=str(index))
            for column, value in zip("ABCD", values):
                if value is None:
                    continue
                cell = ET.SubElement(row, "c", r=f"{column}{index}")
                if isinstance(value, str):
                    # User and model text is always an inline string, including a leading '='.
                    cell.set("t", "inlineStr")
                    ET.SubElement(ET.SubElement(cell, "is"), "t", {"xml:space": "preserve"}).text = _xml_text(value)
                else:
                    ET.SubElement(cell, "v").text = str(value)
        _write_xml(archive, "xl/worksheets/sheet1.xml", sheet)
    return document.getvalue()


def export_pdf(rows: list[tuple[Cell, ...]]) -> bytes:
    # Predefined Adobe-CNS1 encoding lets compatible PDF readers substitute a local CJK font.
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"",  # Pages tree is filled after the page objects are numbered.
        b"<< /Type /Font /Subtype /Type0 /BaseFont /MSung-Light /Encoding /UniCNS-UTF16-H "
        b"/DescendantFonts [4 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /MSung-Light "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (CNS1) /Supplement 4 >> "
        b"/FontDescriptor 5 0 R /DW 1000 >>",
        b"<< /Type /FontDescriptor /FontName /MSung-Light /Flags 4 /FontBBox [-160 -250 1040 1000] "
        b"/ItalicAngle 0 /Ascent 880 /Descent -120 /CapHeight 700 /StemV 80 >>",
    ]
    lines = []
    for row in rows:
        text = "  |  ".join(str(value) if value is not None else "—" for value in row)
        lines.extend(wrap(text, width=46) or [""])
    pages = []
    for start in range(0, len(lines), 43):
        page = len(objects) + 1
        pages.append(f"{page} 0 R")
        objects.append((
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {page + 1} 0 R >>"
        ).encode("ascii"))
        commands = ["BT /F1 11 Tf 17 TL 42 792 Td"]
        for line in lines[start:start + 43]:
            commands.append(f"<{line.encode('utf-16-be', errors='replace').hex()}> Tj T*")
        commands.append("ET")
        body = "\n".join(commands).encode("ascii")
        objects.append(f"<< /Length {len(body)} >>\nstream\n".encode("ascii") + body + b"\nendstream")
    objects[1] = f"<< /Type /Pages /Count {len(pages)} /Kids [{' '.join(pages)}] >>".encode("ascii")
    result = BytesIO()
    result.write(b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, body in enumerate(objects, 1):
        offsets.append(result.tell())
        result.write(f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = result.tell()
    result.write(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        result.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    result.write(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return result.getvalue()
