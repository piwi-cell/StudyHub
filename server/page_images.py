"""PDF-Seiten und Fotos als JPEG, für Bildanfragen an die KI (MCP view_pages) und handschriftliche Abgaben.

Auf dem Mac über Quartz (kommt mit pywebview), sonst über `pdftoppm`, falls installiert (Entwicklung unter Linux).
"""

import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

# Quartz (PyObjC) lädt Symbole erst beim ersten Zugriff; zwei gleichzeitige erste Anfragen scheiterten mit KeyError
_LOCK = threading.Lock()
PAGE_EDGE = 1568  # Pixel an der langen Seite; größere Bilder verkleinert Claude ohnehin
QUALITY = 0.85


class PageImageError(Exception):
    pass


def _quartz():
    try:
        import Quartz
    except ImportError:
        return None
    return Quartz


def available() -> bool:
    return _quartz() is not None or shutil.which("pdftoppm") is not None


def _jpeg(quartz, image) -> bytes:
    from Foundation import NSMutableData

    data = NSMutableData.data()
    destination = quartz.CGImageDestinationCreateWithData(data, "public.jpeg", 1, None)
    quartz.CGImageDestinationAddImage(destination, image, {quartz.kCGImageDestinationLossyCompressionQuality: QUALITY})
    if not quartz.CGImageDestinationFinalize(destination):
        raise PageImageError("Ein Bild ließ sich nicht speichern")
    return bytes(data)


def pdf_pages(file: Path, start: int = 1, count: int = 1000, edge: int = PAGE_EDGE) -> tuple[int, list[bytes]]:
    """Seiten, wie sie auf dem Bildschirm aussehen: auch Handschrift, Grafiken und Text ohne Textebene.
    Liefert (Seitenzahl der PDF, Bilder ab Seite start)."""
    with _LOCK:
        return _pdf_pages(file, start, count, edge)


def _pdf_pages(file: Path, start: int, count: int, edge: int) -> tuple[int, list[bytes]]:
    quartz = _quartz()
    if quartz is None:
        return _pdf_pages_poppler(file, start, count, edge)
    from Foundation import NSURL

    document = quartz.CGPDFDocumentCreateWithURL(NSURL.fileURLWithPath_(str(file)))
    if document is None:
        raise PageImageError("PDF nicht lesbar")
    total = quartz.CGPDFDocumentGetNumberOfPages(document)
    images = []
    for number in range(start, min(total, start + count - 1) + 1):
        page = quartz.CGPDFDocumentGetPage(document, number)
        box = quartz.CGPDFPageGetBoxRect(page, quartz.kCGPDFCropBox)
        width, height = box.size.width, box.size.height
        if quartz.CGPDFPageGetRotationAngle(page) % 180:  # Querformat durch /Rotate
            width, height = height, width
        scale = edge / max(width, height)
        pixels = (round(width * scale), round(height * scale))
        context = quartz.CGBitmapContextCreate(None, *pixels, 8, 0, quartz.CGColorSpaceCreateDeviceRGB(),
                                               quartz.kCGImageAlphaNoneSkipLast)
        quartz.CGContextSetRGBFillColor(context, 1, 1, 1, 1)  # weißer Hintergrund statt transparent
        quartz.CGContextFillRect(context, quartz.CGRectMake(0, 0, *pixels))
        quartz.CGContextScaleCTM(context, scale, scale)
        quartz.CGContextSaveGState(context)
        # Drehung und Seitenrand übernimmt Quartz; das Ziel ist so groß wie die Seite (Faktor 1)
        quartz.CGContextConcatCTM(context, quartz.CGPDFPageGetDrawingTransform(
            page, quartz.kCGPDFCropBox, quartz.CGRectMake(0, 0, width, height), 0, True))
        quartz.CGContextDrawPDFPage(context, page)
        quartz.CGContextRestoreGState(context)  # PDFKit rechnet Drehung und Rand selbst noch einmal ein
        _draw_annotations(quartz, file, number, context)
        images.append(_jpeg(quartz, quartz.CGBitmapContextCreateImage(context)))
    return total, images


def _draw_annotations(quartz, file: Path, number: int, context) -> None:
    """CGContextDrawPDFPage lässt Anmerkungen weg. Stift-Eingaben aus „Dateien“ und Vorschau sind Anmerkungen,
    deshalb zeichnet PDFKit sie darüber."""
    from Foundation import NSURL

    document = quartz.PDFDocument.alloc().initWithURL_(NSURL.fileURLWithPath_(str(file)))
    page = document.pageAtIndex_(number - 1) if document else None
    for annotation in (page.annotations() if page else []) or []:
        if annotation.shouldDisplay():
            annotation.drawWithBox_inContext_(quartz.kPDFDisplayBoxCropBox, context)


def _pdf_pages_poppler(file: Path, start: int, count: int, edge: int) -> tuple[int, list[bytes]]:
    program = shutil.which("pdftoppm")
    if not program:
        raise PageImageError("Seiten als Bild gibt es nur in der Mac-App")
    from pypdf import PdfReader

    try:
        total = len(PdfReader(file).pages)
    except Exception:  # pypdf wirft je nach Schaden sehr verschiedene Fehler
        raise PageImageError("PDF nicht lesbar") from None
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run([program, "-jpeg", "-scale-to", str(edge), "-f", str(start), "-l",
                                 str(min(total, start + count - 1)), str(file), f"{tmp}/s"], capture_output=True)
        if result.returncode:
            raise PageImageError("PDF nicht lesbar")
        return total, [image.read_bytes() for image in sorted(Path(tmp).glob("s*.jpg"))]


def photo(file: Path, edge: int = PAGE_EDGE) -> bytes:
    """Foto (auch HEIC) aufrecht und verkleinert als JPEG."""
    with _LOCK:
        return _photo(file, edge)


def _photo(file: Path, edge: int) -> bytes:
    quartz = _quartz()
    if quartz is None:
        if file.suffix.lower() not in (".jpg", ".jpeg"):
            raise PageImageError("Dieses Bildformat liest nur die Mac-App")
        return file.read_bytes()
    from Foundation import NSURL

    source = quartz.CGImageSourceCreateWithURL(NSURL.fileURLWithPath_(str(file)), None)
    image = quartz.CGImageSourceCreateThumbnailAtIndex(source, 0, {
        quartz.kCGImageSourceCreateThumbnailFromImageAlways: True,
        quartz.kCGImageSourceCreateThumbnailWithTransform: True,
        quartz.kCGImageSourceThumbnailMaxPixelSize: edge}) if source else None
    if image is None:
        raise PageImageError("Das Bild ist nicht lesbar")
    return _jpeg(quartz, image)


def new_ink(image: bytes, empty: bytes, width: int = 784) -> int | None:
    """Punkte, die gegenüber der leeren Seite dunkler geworden sind, wo vorher weit und breit nichts gedruckt war.
    Neu gesicherte oder gerasterte PDFs weichen nur an gedruckten Rändern ab, auch dünner Bleistift dagegen auf freier
    Fläche. None ohne Quartz oder bei anderem Seitenformat."""
    quartz = _quartz()
    if quartz is None:
        return None
    pixels, blank = (_gray(quartz, data, width) for data in (image, empty))
    if not pixels or not blank or len(pixels) != len(blank):
        return None
    return count_ink(pixels, blank, width)


def count_ink(pixels: bytearray, blank: bytearray, width: int) -> int:
    """Schwellen am Mac gemessen: leere Seiten 0 Punkte, ein dünnes kleines Kreuz ab 32."""
    pairs = enumerate(zip(pixels, blank, strict=True))
    darker = [i for i, (now, before) in pairs if before > 200 and before - now > 40]
    return sum(all(min(blank[max(0, i + row * width - 2):i + row * width + 3], default=255) >= 150
                   for row in range(-2, 3) if i + row * width >= 0) for i in darker)


def _gray(quartz, data: bytes, width: int) -> bytearray | None:
    from Foundation import NSData

    source = quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(data, len(data)), None)
    image = quartz.CGImageSourceCreateImageAtIndex(source, 0, None) if source else None
    if image is None:
        return None
    height = round(width * quartz.CGImageGetHeight(image) / quartz.CGImageGetWidth(image))
    pixels = bytearray(width * height)
    context = quartz.CGBitmapContextCreate(pixels, width, height, 8, width, quartz.CGColorSpaceCreateDeviceGray(),
                                           quartz.kCGImageAlphaNone)
    quartz.CGContextDrawImage(context, quartz.CGRectMake(0, 0, width, height), image)
    return pixels
