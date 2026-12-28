"""Stift-Anmerkungen auf Seitenbildern (nur macOS, dort zeichnet PDFKit)."""

import io
import sys

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, RectangleObject

import page_images

pytestmark = pytest.mark.skipif(sys.platform != "darwin", reason="Quartz gibt es nur auf dem Mac")


def _inked(rotate: int, crop: tuple | None):
    """400 × 400 Punkte mit einem dicken Strich um (55, 345), also links oben."""
    writer = PdfWriter()
    page = writer.add_blank_page(400, 400)
    if crop:
        page.cropbox = RectangleObject(crop)
    numbers = [FloatObject(n) for n in (40, 345, 70, 345)]
    ink = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"), NameObject("/Subtype"): NameObject("/Ink"),
        NameObject("/Rect"): RectangleObject((30, 330, 80, 360)), NameObject("/F"): NumberObject(4),
        NameObject("/InkList"): ArrayObject([ArrayObject(numbers)]),
        NameObject("/C"): ArrayObject([FloatObject(0)] * 3),
        NameObject("/BS"): DictionaryObject({NameObject("/W"): FloatObject(12)})})
    page[NameObject("/Annots")] = ArrayObject([writer._add_object(ink)])
    page.rotate(rotate)
    return writer


def _center(jpeg: bytes) -> tuple[float, float]:
    """Schwerpunkt der dunklen Felder in einem Raster aus 40 × 40, von links oben."""
    import Quartz
    from Foundation import NSData

    source = Quartz.CGImageSourceCreateWithData(NSData.dataWithBytes_length_(jpeg, len(jpeg)), None)
    pixels = bytearray(1600)
    context = Quartz.CGBitmapContextCreate(pixels, 40, 40, 8, 40, Quartz.CGColorSpaceCreateDeviceGray(),
                                           Quartz.kCGImageAlphaNone)
    Quartz.CGContextDrawImage(context, Quartz.CGRectMake(0, 0, 40, 40),
                              Quartz.CGImageSourceCreateImageAtIndex(source, 0, None))
    dark = [(i % 40, i // 40) for i, value in enumerate(pixels) if value < 160]
    assert dark, "Der Strich fehlt"
    return sum(x for x, _ in dark) / len(dark), sum(y for _, y in dark) / len(dark)


@pytest.mark.parametrize(("rotate", "crop", "expected"), [
    (0, None, (5, 5)), (90, None, (34, 5)), (180, None, (34, 34)), (270, None, (5, 34)),
    (0, (0, 200, 200, 400), (11, 11))])
def test_ink_stays_in_place_on_rotated_and_cropped_pages(tmp_path, rotate, crop, expected):
    file = tmp_path / "strich.pdf"
    buffer = io.BytesIO()
    _inked(rotate, crop).write(buffer)
    file.write_bytes(buffer.getvalue())
    _, (image,) = page_images.pdf_pages(file)
    assert _center(image) == pytest.approx(expected, abs=1.6)


def test_pen_strokes_stand_out_from_the_empty_page(tmp_path):
    empty, inked = PdfWriter(), _inked(0, None)
    empty.add_blank_page(400, 400)
    pages = []
    for name, writer in (("leer.pdf", empty), ("stift.pdf", inked)):
        writer.write(tmp_path / name)
        pages += page_images.pdf_pages(tmp_path / name)[1]
    assert page_images.changed_pixels(pages[0], pages[0]) == 0
    assert page_images.changed_pixels(pages[0], pages[1]) > 500
