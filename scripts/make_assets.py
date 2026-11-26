#!/usr/bin/env python3
"""Gera as imagens do README em docs/assets (requer Pillow).

Os dados exibidos vêm do codec e da implementação de referência do contrato
COBOL. Para regravar o GIF com respostas de uma instância real::

    python scripts/make_assets.py --live http://localhost:8000
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "docs" / "assets"

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

BG, PANEL, BORDER = (13, 17, 23), (22, 27, 34), (48, 54, 61)
TEXT, MUTED = (230, 237, 243), (139, 148, 158)
GREEN, CYAN, YELLOW, PINK, ORANGE, BLUE, RED = (63, 185, 80), (121, 192, 255), (240, 200, 110), (210, 160, 255), (255, 166, 87), (88, 166, 255), (255, 123, 114)


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def gradient(w: int, h: int, a=(20, 40, 90), b=(10, 14, 24)) -> Image.Image:
    img = Image.new("RGB", (w, h))
    px = img.load()
    for x in range(w):
        for y in range(h):
            t = (x / w * 0.6 + y / h * 0.4)
            px[x, y] = tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
    return img


def rounded(d: ImageDraw.ImageDraw, box, r, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


# --------------------------------------------------------------------------- #
def banner() -> None:
    w, h = 1280, 360
    img = gradient(w, h)
    d = ImageDraw.Draw(img)
    # "ponte" estilizada: arco parabólico entre as duas torres
    def arch_y(x):
        return 250 - 95 * (1 - ((x - 980) / 220) ** 2)

    for x in range(780, 1190, 41):
        d.line([(x, 250), (x, arch_y(x))], fill=(88, 166, 255), width=3)
    d.line([(x, arch_y(x)) for x in range(760, 1201, 8)], fill=(121, 192, 255), width=5)
    d.line([(740, 250), (1230, 250)], fill=(139, 148, 158), width=8)
    rounded(d, (700, 235, 760, 300), 8, (33, 38, 45), BORDER, 2)
    rounded(d, (1200, 235, 1260, 300), 8, (33, 38, 45), BORDER, 2)
    d.text((712, 255), "COBOL", font=font(MONO_B, 13), fill=ORANGE)
    d.text((1215, 255), "REST", font=font(MONO_B, 13), fill=GREEN)
    d.text((60, 70), "LegacyBridge", font=font(SANS_B, 78), fill=(255, 255, 255))
    d.text((64, 175), "Exponha rotinas COBOL como APIs REST.", font=font(SANS, 29), fill=(200, 215, 235))
    d.text((64, 220), "Sem reescrever o legado.", font=font(SANS, 29), fill=(200, 215, 235))
    x = 64
    for label, col in [("GnuCOBOL", ORANGE), ("Python", YELLOW), ("FastAPI", GREEN), ("Docker", BLUE)]:
        f = font(MONO_B, 18)
        tw = d.textlength(label, font=f)
        rounded(d, (x, 290, x + tw + 28, 326), 18, (22, 27, 34), col, 2)
        d.text((x + 14, 297), label, font=f, fill=col)
        x += tw + 46
    img.save(OUT / "banner.png", optimize=True)


# --------------------------------------------------------------------------- #
def architecture() -> None:
    w, h = 1280, 520
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((40, 28), "Arquitetura", font=font(SANS_B, 30), fill=TEXT)
    boxes = [
        (40, "Cliente", "Web · Mobile · ERP", BLUE),
        (330, "FastAPI", "Auth JWT / API Key\nValidação · Swagger", GREEN),
        (620, "Conversor", "copybook ⇄ JSON\nDecimal · estrito", YELLOW),
        (910, "GnuCOBOL", "custinq · custlist\ncustadd · loancalc", ORANGE),
    ]
    y0, bw, bh = 130, 230, 150
    for x, title, sub, col in boxes:
        rounded(d, (x, y0, x + bw, y0 + bh), 16, PANEL, col, 3)
        d.text((x + 20, y0 + 20), title, font=font(SANS_B, 26), fill=col)
        d.multiline_text((x + 20, y0 + 70), sub, font=font(SANS, 17), fill=TEXT, spacing=8)
    for i in range(3):
        xa = boxes[i][0] + bw + 6
        xb = boxes[i + 1][0] - 6
        d.line([(xa, y0 + 75), (xb - 10, y0 + 75)], fill=MUTED, width=3)
        d.polygon([(xb, y0 + 75), (xb - 12, y0 + 68), (xb - 12, y0 + 82)], fill=MUTED)
    labels = ["HTTPS + JSON", "registro 101 bytes", "stdin / stdout"]
    for i, t in enumerate(labels):
        mid = boxes[i][0] + bw + 30
        tw = d.textlength(t, font=font(MONO, 12))
        d.text((mid - tw / 2, y0 - 26), t, font=font(MONO, 12), fill=MUTED)
        d.line([(mid, y0 - 8), (mid, y0 + 66)], fill=BORDER, width=1)
    # dados
    rounded(d, (910, 330, 1140, 400), 14, PANEL, BORDER, 2)
    d.text((930, 340), "customers.dat", font=font(MONO_B, 18), fill=TEXT)
    d.text((930, 368), "arquivo legado", font=font(SANS, 14), fill=MUTED)
    d.line([(1025, 280), (1025, 330)], fill=MUTED, width=3)
    # copybooks
    rounded(d, (620, 330, 850, 400), 14, PANEL, YELLOW, 2)
    d.text((640, 340), "*.cpy copybooks", font=font(MONO_B, 18), fill=YELLOW)
    d.text((640, 368), "fonte única do layout", font=font(SANS, 14), fill=MUTED)
    d.line([(735, 280), (735, 330)], fill=YELLOW, width=3)
    # observabilidade
    rounded(d, (40, 330, 560, 470), 16, PANEL, PINK, 2)
    d.text((60, 345), "Observabilidade", font=font(SANS_B, 22), fill=PINK)
    d.multiline_text(
        (60, 385),
        "• logs JSON  (legacybridge.log · errors.log)\n• /metrics Prometheus  + dashboard Grafana\n• /api/v1/monitoring  (operações e p95)",
        font=font(SANS, 16), fill=TEXT, spacing=7,
    )
    d.line([(445, 280), (445, 330)], fill=PINK, width=3)
    img.save(OUT / "architecture.png", optimize=True)


# --------------------------------------------------------------------------- #
def record_to_json() -> None:
    from app.cobol.copybook import load_copybook

    layout = load_copybook(ROOT / "cobol/copybooks/CUSTREC.cpy", prefix="CUST-")
    raw = (ROOT / "cobol/data/customers.dat").read_bytes().split(b"\n")[0].decode()
    data = layout.decode(raw)
    since = str(data["since"])
    api_shape = {
        "id": data["id"], "name": data["name"], "document": data["document"], "email": data["email"],
        "balance": float(data["balance"]),
        "status": {"A": "ACTIVE", "I": "INACTIVE", "B": "BLOCKED"}[data["status"]],
        "customer_since": f"{since[:4]}-{since[4:6]}-{since[6:]}",
    }
    js = json.dumps(api_shape, ensure_ascii=False, indent=2).splitlines()
    w, h = 1280, 520
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.text((40, 28), "Registro COBOL → JSON", font=font(SANS_B, 30), fill=TEXT)
    # esquerda: registro colorido por campo
    rounded(d, (40, 90, 640, 480), 16, PANEL, BORDER, 2)
    d.text((62, 106), "customers.dat  ·  CUSTREC.cpy  ·  101 bytes", font=font(MONO, 14), fill=MUTED)
    colors = [BLUE, GREEN, YELLOW, PINK, ORANGE, CYAN, RED]
    f = font(MONO_B, 16)
    cw = d.textlength("M", font=f)
    y = 150
    for f_ in layout.fields:
        col = colors[layout.fields.index(f_) % len(colors)]
        txt = raw[f_.offset : f_.offset + f_.length] if f_.length else ""
        shown = txt if f_.length <= 30 else txt[:30]
        rounded(d, (62, y, 62 + cw * max(len(shown), 4) + 20, y + 34), 8, (13, 17, 23), col, 2)
        d.text((72, y + 6), shown.replace(" ", "·"), font=f, fill=col)
        meta = f"{f_.name}  PIC {f_.pic}"
        d.text((62 + cw * max(len(shown), 4) + 36, y + 8), meta, font=font(MONO, 13), fill=MUTED)
        y += 42
    # seta
    d.polygon([(660, 270), (700, 270), (700, 250), (740, 285), (700, 320), (700, 300), (660, 300)], fill=GREEN)
    # direita: JSON
    rounded(d, (760, 90, 1240, 480), 16, PANEL, BORDER, 2)
    d.text((782, 106), "GET /api/v1/customers/1", font=font(MONO, 14), fill=MUTED)
    draw_json(d, js, 782, 150, font(MONO, 17), 25)
    img.save(OUT / "record-to-json.png", optimize=True)


TOKEN = re.compile(r'("(?:[^"\\]|\\.)*")(\s*:)?|(-?\d+(?:\.\d+)?)|(true|false|null)')


def draw_json(d, lines, x, y, f, lh):
    for line in lines:
        cx = x
        pos = 0
        for m in TOKEN.finditer(line):
            if m.start() > pos:
                seg = line[pos : m.start()]
                d.text((cx, y), seg, font=f, fill=TEXT)
                cx += d.textlength(seg, font=f)
            if m.group(1) and m.group(2):
                col, seg = CYAN, m.group(1) + m.group(2)
            elif m.group(1):
                col, seg = YELLOW, m.group(1)
            elif m.group(3):
                col, seg = PINK, m.group(3)
            else:
                col, seg = ORANGE, m.group(0)
            d.text((cx, y), seg, font=f, fill=col)
            cx += d.textlength(seg, font=f)
            pos = m.end()
        if pos < len(line):
            d.text((cx, y), line[pos:], font=f, fill=TEXT)
        y += lh


# --------------------------------------------------------------------------- #
def offline_session() -> list[tuple[str, list[str]]]:
    from tests import reference_cobol as ref

    def customer_json(cid: int) -> list[str]:
        raw = ref.custinq(f"{cid:06d}".encode(), ROOT / "cobol/data/customers.dat")[1]
        c = ref.CUSTOMER.decode(raw)
        s = str(c["since"])
        body = {
            "id": c["id"], "name": c["name"], "document": c["document"], "email": c["email"],
            "balance": float(c["balance"]), "status": {"A": "ACTIVE", "I": "INACTIVE", "B": "BLOCKED"}[c["status"]],
            "customer_since": f"{s[:4]}-{s[4:6]}-{s[6:]}",
        }
        return json.dumps(body, ensure_ascii=False, indent=2).splitlines()

    r = ref.price_installment(Decimal("25000"), Decimal("12"), 36)
    loan = {
        "principal": 25000.0, "annual_rate_percent": 12.0, "months": 36,
        "monthly_rate_percent": float(r["monthly_rate"] * 100), "installment": float(r["installment"]),
        "total_paid": float(r["total_paid"]), "total_interest": float(r["total_interest"]),
    }
    return [
        ("curl -s -X POST :8000/auth/token -d 'username=demo-client&password=demo-secret'",
         ['{', '  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9…",', '  "token_type": "bearer",', '  "expires_in": 3600,',
          '  "scope": "customers:read customers:write loans:simulate …"', '}']),
        ('curl -s -H "Authorization: Bearer $TOKEN" :8000/api/v1/customers/1', customer_json(1)),
        ('curl -s -H "Authorization: Bearer $TOKEN" :8000/api/v1/customers/4242',
         ['{', '  "error": {', '    "code": "not_found",', '    "message": "Cliente não encontrado.",',
          '    "request_id": "5f0c9d3a7b1e4c2a8d6e0f1a2b3c4d5e",', '    "details": {"cobol_status": "04"}', '  }', '}']),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/loans/simulations -d '{\"principal\":25000,\"annual_rate_percent\":12,\"months\":36}'",
         json.dumps(loan, indent=2).splitlines()),
    ]


def live_session(base: str) -> list[tuple[str, list[str]]]:
    def call(path, data=None, headers=None, form=False):
        body = None
        hdr = dict(headers or {})
        if data is not None:
            body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
            hdr["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        req = urllib.request.Request(base + path, data=body, headers=hdr)
        try:
            with urllib.request.urlopen(req) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return json.loads(e.read())

    tok = call("/auth/token", {"username": "demo-client", "password": "demo-secret"}, form=True)
    auth = {"Authorization": "Bearer " + tok["access_token"]}
    tok["access_token"] = tok["access_token"][:36] + "…"
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=2).splitlines()  # noqa: E731
    return [
        ("curl -s -X POST :8000/auth/token -d 'username=demo-client&password=demo-secret'", dump(tok)),
        ('curl -s -H "Authorization: Bearer $TOKEN" :8000/api/v1/customers/1', dump(call("/api/v1/customers/1", headers=auth))),
        ('curl -s -H "Authorization: Bearer $TOKEN" :8000/api/v1/customers/4242', dump(call("/api/v1/customers/4242", headers=auth))),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/loans/simulations -d '{\"principal\":25000,\"annual_rate_percent\":12,\"months\":36}'",
         dump(call("/api/v1/loans/simulations", {"principal": 25000, "annual_rate_percent": 12, "months": 36}, auth))),
    ]


def terminal_gif(session: list[tuple[str, list[str]]]) -> None:
    W, H = 1000, 560
    fm, lh, pad = font(MONO, 15), 21, 22
    frames: list[Image.Image] = []
    durations: list[int] = []
    history: list[tuple[str, tuple[int, int, int]]] = []

    def render(current: str = "", cursor: bool = True) -> Image.Image:
        img = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(img)
        rounded(d, (0, 0, W - 1, H - 1), 14, PANEL, BORDER, 2)
        d.rectangle((2, 2, W - 3, 38), fill=(33, 38, 45))
        for i, c in enumerate([RED, YELLOW, GREEN]):
            d.ellipse((18 + i * 24, 13, 32 + i * 24, 27), fill=c)
        d.text((W // 2 - 90, 11), "legacybridge — terminal", font=font(SANS, 14), fill=MUTED)
        visible = history + ([("$ " + current + ("▌" if cursor else ""), GREEN)] if current is not None else [])
        max_lines = (H - 60) // lh
        y = 52
        for text, col in visible[-max_lines:]:
            if col == "json":
                draw_json(d, [text], pad, y, fm, lh)
            else:
                d.text((pad, y), text, font=fm, fill=col)
            y += lh
        return img

    def add(img, ms):
        frames.append(img)
        durations.append(ms)

    for cmd, out in session:
        shown = cmd if len(cmd) < 92 else cmd[:89] + "…"
        for i in range(0, len(shown) + 1, 6):
            add(render(shown[:i]), 40)
        add(render(shown, False), 350)
        history.append(("$ " + shown, GREEN))
        for i in range(0, len(out), 3):
            history.extend((l, "json") for l in out[i : i + 3])
            add(render(None), 70)  # type: ignore[arg-type]
        history.append(("", TEXT))
        add(render(""), 1400)
    pal = [f.convert("P", palette=Image.ADAPTIVE, colors=64) for f in frames]
    pal[0].save(OUT / "demo.gif", save_all=True, append_images=pal[1:], duration=durations, loop=0, optimize=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", metavar="URL", help="grava o GIF a partir de uma instância em execução")
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    banner()
    architecture()
    record_to_json()
    terminal_gif(live_session(args.live.rstrip("/")) if args.live else offline_session())
    print("imagens geradas em", OUT)


if __name__ == "__main__":
    main()
