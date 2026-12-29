from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QPixmap, QPainter, QIcon
from PyQt6.QtSvg import QSvgRenderer
from functools import lru_cache

paths = {
    "accept": "M5 12L10 17L20 6",
    "download": "M12 3V15M7 10L12 15L17 10M4 16V20H20V16",
    "heart": "M12 20L4 12C-2 4 8 1 12 7C16 1 26 4 20 12Z",
    "stop": "M6 6H18V18H6Z",
    "speaker": "M3 9H7L12 5V19L7 15H3ZM15 9Q18 12 15 15M18 6Q24 12 18 18",
    "quiet": "M3 9H7L12 5V19L7 15H3ZM15 9Q18 12 15 15",
    "muted": "M3 9H7L12 5V19L7 15H3ZM16 10L21 15M16 15L21 10",
    "link": "M10 14L14 10M9 8L12 5A5 5 0 1 1 19 12L16 15M15 16L12 19A5 5 0 0 1 5 12L8 9",
    "open": "M3 6h7l2 2h9v3H6L3 19z M3 19h16l3-8H6z",
    "list": "M8 6h13M8 12h13M8 18h13M3 6h.5M3 12h.5M3 18h.5",
    "bookmark": "M6 4Q6 3 7 3H17Q18 3 18 4V21L12 17 6 21Z",
    "saved": "M6 4Q6 3 7 3H17Q18 3 18 4V21L12 17 6 21Z",
    "full": "M4 9V4H9M15 4H20V9M20 15V20H15M9 20H4V15",
    "exit": "M9 4V9H4M20 9H15V4M15 20V15H20M4 15H9V20",
    "less": "M5 12H19",
    "plus": "M5 12H19M12 5V19",
    "down": "M6 9L12 15 18 9",
    "back": "M14 6L8 12 14 18",
    "next": "M10 6L16 12 10 18",
    "page": "M6 2H14L19 7V22H5V2ZM14 2V7H19M9 12H15M9 16H15",
    "book": "M12 6Q8 3 2 5V19Q8 17 12 20Q16 17 22 19V5Q16 3 12 6V20",
    "prev": "M5 5V19M19 5L9 12 19 19Z",
    "skip": "M19 5V19M5 5L15 12 5 19Z",
    "play": "M7 4L20 12 7 20Z",
    "pause": "M7 5H10V19H7ZM14 5H17V19H14Z",
    "wave": "M2 10V14M6 6V18M10 3V21M14 7V17M18 5V19M22 10V14",
    "clock": "M20 14A9 9 0 0 1 10 3A9.1 9.1 0 1 0 20 14Z",
    "close": "M6 6L18 18M6 18L18 6",
    "more": "M5 12h.1M12 12h.1M19 12h.1",
    "find": "M16 16L21 21M18 10.5A7.5 7.5 0 1 1 3 10.5A7.5 7.5 0 1 1 18 10.5",
    "mark": "M12 20C10 16 6 15 2 15V5C7 5 10 8 12 12C14 8 17 5 22 5V15C18 15 14 16 12 20Z",
}


paths["loved"] = paths["heart"]


@lru_cache(maxsize=140)
def icon(key, color):
    fill = (
        color if key in ("play", "pause", "saved", "mark", "stop", "loved") else "none"
    )
    width = 3.5 if key == "more" else 1.8 if key in ("wave", "skip", "prev") else 1.6
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="{paths[key]}" fill="{fill}" stroke="{color}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round"/></svg>'
    pix = QPixmap(96, 96)
    pix.fill(Qt.GlobalColor.transparent)
    q = QPainter(pix)
    QSvgRenderer(svg.encode()).render(q, QRectF(0, 0, 96, 96))
    q.end()
    return QIcon(pix)
