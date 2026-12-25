import base64
import binascii
import struct
import xml.etree.ElementTree as ET
import zlib
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

from shared.actions import action
from shared.import_export import Row
from shared.records import stamp

from .models import ReportContent

IMAGE_NAMES = {
    "interest-badges-qr.png": "image/png",
    "interest-badges-qr.svg": "image/svg+xml",
}
ADDRESS_NAME = "interest-badges-url.txt"
MAX_IMAGE_SIZE = 256 * 1024


def valid_png(image):
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        return False
    offset, kinds = 8, []
    while offset + 12 <= len(image):
        size = struct.unpack_from(">I", image, offset)[0]
        end = offset + 12 + size
        if end > len(image):
            return False
        chunk = image[offset + 4 : end - 4]
        if zlib.crc32(chunk) != struct.unpack_from(">I", image, end - 4)[0]:
            return False
        kind = chunk[:4]
        kinds.append(kind)
        if kind == b"IEND":
            return (
                size == 0
                and end == len(image)
                and kinds[0] == b"IHDR"
                and b"IDAT" in kinds
            )
        offset = end
    return False


@action(kind="propose", level="owner")
def propose_report_content(person, files, mode):
    """Validate the optional Interest Badge resources picture and address."""
    if not files:
        return None, None
    try:
        if mode != "update":
            raise ValueError("Choose Update to import report content")
        images = [name for name in files if name in IMAGE_NAMES]
        if len(images) != 1 or ADDRESS_NAME not in files or len(files) != 2:
            raise ValueError("Choose one QR picture and its address file together")
        name = images[0]
        image = base64.b64decode(files[name], validate=True)
        if not image or len(image) > MAX_IMAGE_SIZE:
            raise ValueError("QR picture must be no larger than 256 KB")
        if name.endswith(".png"):
            if not valid_png(image):
                raise ValueError("Not a PNG picture")
        else:
            svg = image.decode("utf-8-sig")
            if "<!DOCTYPE" in svg.upper() or "<!ENTITY" in svg.upper():
                raise ValueError("Invalid SVG picture")
            if ET.fromstring(svg).tag != "{http://www.w3.org/2000/svg}svg":
                raise ValueError("Invalid SVG picture")
        address = (
            base64.b64decode(files[ADDRESS_NAME], validate=True)
            .decode("utf-8-sig")
            .strip()
        )
        URLValidator(schemes=["https"])(address)
        parsed = urlsplit(address)
        if (
            len(address) > 200
            or any(c.isspace() or ord(c) < 32 for c in address)
            or parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Use a short HTTPS web address")
        return {
            "image": image,
            "image_type": IMAGE_NAMES[name],
            "address": address,
        }, None
    except (ValueError, UnicodeError, ET.ParseError, binascii.Error, ValidationError):
        return None, Row(
            "Interest Badge resources",
            reason="Choose a valid PNG or SVG and a short HTTPS address (Update only)",
        )


@action(kind="change", level="owner")
def save_report_content(person, files, mode):
    """Save Interest Badge resources for every parent report."""
    content, problem = propose_report_content(person, files, mode)
    if problem or content is None:
        raise ValueError("Invalid report content")
    record = ReportContent.objects.filter(pk=1).first() or ReportContent(pk=1)
    is_new = record._state.adding
    for key, value in content.items():
        setattr(record, key, value)
    stamp(record, person)
    if is_new:
        record.created_by, record.created_at = record.changed_by, record.changed_at
    record.save()


@action(kind="read", level="view")
def get_report_content(person):
    """Read the Interest Badge resources for a parent report."""
    record = ReportContent.objects.filter(pk=1).first()
    if record:
        return {
            "address": record.address,
            "image": f"data:{record.image_type};base64,{base64.b64encode(record.image).decode('ascii')}",
        }
