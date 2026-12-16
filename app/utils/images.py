"""Uploaded pictures (logos, profile photos): opened and saved again by Pillow (name and type aren't trusted), which
drops scripts, extra data and EXIF."""
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 4 * 1024 * 1024             # what we accept (the whole request may be 4 MB)
Image.MAX_IMAGE_PIXELS = 40_000_000     # a "decompression bomb" larger than this is refused
FORMATS = {"PNG", "JPEG", "WEBP", "GIF"}


class ImageError(ValueError):
    pass


def _open(file):
    data = file.read(MAX_BYTES + 1) if file else b""
    if not data:
        raise ImageError("Choose a picture.")
    if len(data) > MAX_BYTES:
        raise ImageError("That picture is too big: 4 MB at most.")
    try:
        probe = Image.open(BytesIO(data))
        probe.verify()                                  # a broken or fake file stops here
        img = Image.open(BytesIO(data))
        if img.format not in FORMATS:
            raise ImageError("Upload a PNG, JPEG or WebP picture.")
        img.load()
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ImageError("That file isn't a picture. Upload a PNG, JPEG or WebP.") from None
    return ImageOps.exif_transpose(img)                 # photos taken sideways come out upright


def logo_png(file, size=600):
    """A logo: transparency kept, at most size × size, as PNG bytes."""
    img = _open(file).convert("RGBA")
    box = img.getbbox()                                 # trim fully transparent borders
    if box:
        img = img.crop(box)
    img.thumbnail((size, size), Image.LANCZOS)
    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def photo_jpeg(file, size=256):
    """A profile picture: the middle square, size × size, as JPEG bytes."""
    img = _open(file)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        white = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(white, img)
    img = ImageOps.fit(img.convert("RGB"), (size, size), Image.LANCZOS)
    out = BytesIO()
    img.save(out, "JPEG", quality=86, optimize=True)
    return out.getvalue()


def picture_jpeg(file, size=1600):
    """A photo kept as evidence (an audit): the whole picture, at most size on its longest side, as JPEG bytes."""
    img = _open(file)
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        white = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(white, img)
    img = img.convert("RGB")
    img.thumbnail((size, size), Image.LANCZOS)
    out = BytesIO()
    img.save(out, "JPEG", quality=82, optimize=True)
    return out.getvalue()


def product_jpeg(file, width=1200, height=900):
    """A product photo: cut to the same 4:3 shape from the middle (so every photo, and the pop-up showing it, has
    the same size) and made width × height, as JPEG bytes."""
    from PIL import ImageOps

    img = _open(file)
    img = ImageOps.exif_transpose(img)                 # phones save some photos sideways with a "turn me" note
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        white = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(white, img)
    img = ImageOps.fit(img.convert("RGB"), (width, height), Image.LANCZOS, centering=(0.5, 0.5))
    out = BytesIO()
    img.save(out, "JPEG", quality=84, optimize=True)
    return out.getvalue()


def signature_png(data, width=900):
    """A signature drawn on the screen (PNG bytes): checked, trimmed to the ink and kept small."""
    if not data or len(data) > MAX_BYTES:
        raise ImageError("Sign in the box.")
    try:
        img = Image.open(BytesIO(data))
        if img.format != "PNG":
            raise ImageError("Sign in the box.")
        img.load()
    except ImageError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ImageError("Sign in the box.") from None
    img = img.convert("RGBA")
    box = img.getchannel("A").getbbox()
    if box is None or (box[2] - box[0]) < 20:
        raise ImageError("Sign in the box.")
    img = img.crop(box)
    img.thumbnail((width, width // 3), Image.LANCZOS)
    out = BytesIO()
    img.save(out, "PNG", optimize=True)
    return out.getvalue()


def share_png(logo, name, color="#0a2a31", size=600):
    """The square picture of a link preview (WhatsApp, Telegram …): the business's logo on white, or, without a logo,
    the first letters of its name on its top bar colour. PNG bytes."""
    from PIL import ImageDraw, ImageFont

    if logo:
        img = Image.new("RGBA", (size, size), (255, 255, 255, 255))
        mark = Image.open(BytesIO(logo)).convert("RGBA")
        mark.thumbnail((int(size * 0.74), int(size * 0.74)), Image.LANCZOS)
        img.alpha_composite(mark, ((size - mark.width) // 2, (size - mark.height) // 2))
    else:
        img = Image.new("RGBA", (size, size), color)
        letters = "".join(w[0] for w in (name or "").split()[:2]).upper() or "?"
        draw = ImageDraw.Draw(img)
        try:
            font = ImageFont.load_default(size=int(size * 0.36))
        except (TypeError, OSError):            # an old Pillow without its own scalable font: no letters
            font = None
        if font is not None:
            draw.text((size / 2, size / 2), letters, font=font, fill="white", anchor="mm")
    out = BytesIO()
    img.convert("RGB").save(out, "PNG", optimize=True)
    return out.getvalue()
