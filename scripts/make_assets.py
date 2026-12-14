#!/usr/bin/env python3
"""Gera as imagens do README (requer Pillow).

Identidade: ponte estaiada à noite sobre o rio de dados — petróleo escuro,
menta, âmbar de sinalização e creme, tudo em fonte mono local (sem fontes
externas). Os dados exibidos vêm do codec e da implementação de referência;
com ``--live URL`` a sessão do terminal/GIF é capturada de uma instância
real da API::

    python scripts/make_assets.py --live http://localhost:8000 --out docs/assets
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.parse
import urllib.request
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import __version__  # noqa: E402
from app.cobol.copybook import load_copybook, parse_copybook  # noqa: E402

MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"
MONO_B = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
SANS = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
SANS_B = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

BG = (9, 32, 36)          # petróleo escuro
PANEL = (13, 44, 49)
PANEL2 = (17, 56, 61)
BORDER = (38, 92, 96)
CREAM = (244, 239, 230)
MUTED = (150, 183, 178)
MINT = (127, 231, 196)
AMBER = (255, 180, 84)
CORAL = (255, 122, 89)
SKY = (126, 200, 227)


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def rounded(d: ImageDraw.ImageDraw, box, r, fill, outline=None, width=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=width)


def perforation(d: ImageDraw.ImageDraw, w: int, y: int, color=BORDER):
    """Fileira de furos de cartão perfurado."""
    for x in range(24, w - 12, 34):
        d.ellipse([x, y, x + 12, y + 12], outline=color, width=2)


def stays(d: ImageDraw.ImageDraw, cx: int, top: int, deck_y: int, span: int, color):
    """Estais da ponte: torre central e cabos para o tabuleiro."""
    d.line([cx, top, cx, deck_y], fill=color, width=5)
    for i in range(1, 7):
        dx = span * i // 6
        d.line([cx, top + i * 14, cx - dx, deck_y], fill=color, width=2)
        d.line([cx, top + i * 14, cx + dx, deck_y], fill=color, width=2)


# --------------------------------------------------------------------------- #
def cover(out: Path) -> None:
    w, h = 1280, 440
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    # rio de dados: linhas de registro ao fundo
    mono = font(MONO, 15)
    rows = [
        "000001ANA BEATRIZ SOUZA      11144477735   +00001523050A20190312",
        "000002CARLOS EDUARDO LIMA    52998224725   +00000082000A20200721",
        "000003MARIANA FERREIRA       39053344705   -00000012590A20210105",
        "000004TECH SOLUCOES LTDA     11222333000181+00009840000A20180530",
    ]
    for i, row in enumerate(rows):
        d.text((700, 36 + i * 26), row, font=mono, fill=(24, 68, 72))
    perforation(d, w, 16)
    perforation(d, w, h - 28)
    stays(d, 1030, 120, 330, 210, (52, 120, 122))
    d.line([790, 330, 1270, 330], fill=MINT, width=4)
    for x in range(810, 1270, 46):
        d.line([x, 330, x, 344], fill=MINT, width=3)
    d.text((64, 64), "LEGACY", font=font(SANS_B, 74), fill=CREAM)
    d.text((64, 142), "BRIDGE", font=font(SANS_B, 74), fill=MINT)
    d.rectangle([68, 232, 300, 238], fill=AMBER)
    d.text(
        (64, 256),
        "Rotinas COBOL viram API REST —\nsem reescrever uma linha do legado.",
        font=font(SANS, 27),
        fill=CREAM,
        spacing=8,
    )
    chips = [f"v{__version__}", "5 rotinas COBOL", "COMP-3", "JWT + escopos", "122 testes"]
    x = 64
    for chip in chips:
        tw = d.textlength(chip, font=font(MONO_B, 17))
        rounded(d, [x, 356, x + tw + 28, 396], 20, PANEL2, BORDER, 2)
        d.text((x + 14, 365), chip, font=font(MONO_B, 17), fill=AMBER)
        x += tw + 44
    img.save(out / "cover.png")


def architecture(out: Path) -> None:
    w, h = 1280, 520
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    perforation(d, w, 14)
    d.text((56, 44), "COMO A PONTE FUNCIONA", font=font(MONO_B, 26), fill=MINT)
    boxes = [
        (56, 120, 300, 330, "CLIENTE", ["web · mobile", "outro sistema", "", "JSON + JWT", "ou X-API-Key"], SKY),
        (372, 120, 700, 330, "LEGACYBRIDGE (FastAPI)", ["valida (Pydantic)", "monta o registro pelo .cpy", "executa o binário (timeout,", "fila, flock nas escritas)", "converte a resposta p/ JSON"], MINT),
        (772, 120, 1020, 330, "ROTINAS COBOL", ["CUSTINQ · CUSTLIST", "CUSTADD · CUSTDOC", "LOANCALC", "", "stdin → stdout"], AMBER),
        (1076, 120, 1224, 330, "DADOS", ["customers", ".dat", "", "101 bytes/", "registro"], CORAL),
    ]
    for x0, y0, x1, y1, title, lines, color in boxes:
        rounded(d, [x0, y0, x1, y1], 14, PANEL, color, 3)
        d.text((x0 + 20, y0 + 18), title, font=font(MONO_B, 19), fill=color)
        for i, line in enumerate(lines):
            d.text((x0 + 20, y0 + 62 + i * 30), line, font=font(MONO, 18), fill=CREAM)
    for x0, x1 in [(300, 372), (700, 772), (1020, 1076)]:
        d.line([x0 + 8, 225, x1 - 14, 225], fill=AMBER, width=4)
        d.polygon([(x1 - 14, 216), (x1 - 14, 234), (x1 - 2, 225)], fill=AMBER)
        d.line([x1 - 14, 255, x0 + 14, 255], fill=MUTED, width=3)
        d.polygon([(x0 + 14, 247), (x0 + 14, 263), (x0 + 2, 255)], fill=MUTED)
    rounded(d, [56, 372, 1224, 452], 14, PANEL2, BORDER, 2)
    d.text(
        (84, 392),
        "O copybook (.cpy) é a fonte única do layout: o mesmo arquivo alimenta o cobc e o conversor Python.",
        font=font(SANS, 21),
        fill=CREAM,
    )
    d.text(
        (84, 420),
        "Logs JSON · métricas Prometheus · /monitoring com p95 por programa · erros padronizados com request_id.",
        font=font(SANS, 21),
        fill=MUTED,
    )
    img.save(out / "architecture.png")


def record_to_json(out: Path) -> None:
    layout = load_copybook(ROOT / "cobol/copybooks/CUSTREC.cpy", prefix="CUST-")
    raw = (ROOT / "cobol/data/customers.dat").read_bytes().split(b"\n")[0]
    data = layout.decode(raw)
    packed = parse_copybook("01 R.\n 05 SALDO PIC S9(5)V99 COMP-3.")
    packed_hex = packed.encode({"saldo": Decimal("-12345.67")}).hex(" ")

    w, h = 1280, 560
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    perforation(d, w, 14)
    d.text((56, 44), "REGISTRO DE 101 BYTES → JSON", font=font(MONO_B, 26), fill=MINT)
    rounded(d, [56, 96, 1224, 196], 12, (7, 24, 27), BORDER, 2)
    d.text((64, 116), raw.decode("utf-8"), font=font(MONO, 18), fill=AMBER)
    marks = [("id", 0, 6, SKY), ("name", 6, 36, MINT), ("document", 36, 50, CORAL),
             ("email", 50, 80, SKY), ("balance", 80, 92, AMBER), ("status", 92, 93, CORAL),
             ("since", 93, 101, MINT)]
    char_w = d.textlength("0", font=font(MONO, 18))
    for label, start, end, color in marks:
        x0 = 64 + start * char_w
        x1 = 64 + end * char_w
        d.line([x0, 152, x1 - 4, 152], fill=color, width=4)
        label_x = x0 - 56 if label == "status" else x0 + 6 if label == "since" else x0
        d.text((label_x, 162), label, font=font(MONO_B, 15), fill=color)
    pretty = {
        "id": data["id"], "name": data["name"], "document": data["document"],
        "email": data["email"], "balance": float(data["balance"]),
        "status": "ACTIVE", "customer_since": "2019-03-12",
    }
    lines = json.dumps(pretty, ensure_ascii=False, indent=2).splitlines()
    rounded(d, [56, 224, 760, 224 + 34 + len(lines) * 27], 12, PANEL, BORDER, 2)
    for i, line in enumerate(lines):
        d.text((84, 242 + i * 27), line, font=font(MONO, 20), fill=CREAM)
    rounded(d, [792, 224, 1224, 224 + 34 + len(lines) * 27], 12, PANEL2, AMBER, 2)
    d.text((820, 242), "E o decimal empacotado:", font=font(SANS_B, 21), fill=AMBER)
    d.text((820, 286), "PIC S9(5)V99 COMP-3", font=font(MONO, 19), fill=CREAM)
    d.text((820, 322), "-12345.67", font=font(MONO_B, 30), fill=MINT)
    d.text((820, 372), f"bytes: {packed_hex}", font=font(MONO_B, 24), fill=AMBER)
    d.text((820, 416), "nibbles de dígito +\nsinal D (negativo)", font=font(SANS, 19), fill=MUTED, spacing=6)
    img.save(out / "record-to-json.png")


# --------------------------------------------------------------------------- #
def _live_session(base: str) -> list[tuple[str, list[str]]]:
    def call(path, headers=None, data=None, form=False):
        body = None
        hdrs = dict(headers or {})
        if data is not None:
            if form:
                body = urllib.parse.urlencode(data).encode()
                hdrs["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                body = json.dumps(data).encode()
                hdrs["Content-Type"] = "application/json"
        req = urllib.request.Request(base.rstrip("/") + path, data=body, headers=hdrs)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return json.loads(exc.read())

    tok = call("/auth/token", data={"username": "demo-client", "password": "demo-secret"}, form=True)
    auth = {"Authorization": "Bearer " + tok["access_token"]}
    tok["access_token"] = tok["access_token"][:36] + "…"
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=2).splitlines()  # noqa: E731
    return [
        ("curl -s -X POST :8000/auth/token -d 'username=demo-client&password=***'", dump(tok)),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/customers/by-document/11144477735",
         dump(call("/api/v1/customers/by-document/11144477735", headers=auth))),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/loans/simulations \\",
         ["     -d '{\"principal\":25000,\"annual_rate_percent\":12,\"months\":36}'"]
         + dump(call("/api/v1/loans/simulations", headers=auth,
                     data={"principal": 25000, "annual_rate_percent": 12, "months": 36}))),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/convert/layout -d @copybook.json",
         _layout_lines(call("/api/v1/convert/layout", headers=auth, data={
             "copybook": "01 REG.\n 05 REG-ID PIC 9(4).\n 05 REG-VALOR PIC S9(5)V99 COMP-3.",
             "strip_prefix": "REG-"}))),
    ]


def _layout_lines(body: dict) -> list[str]:
    lines = [
        "{",
        f'  "layout": "{body["layout"]}", "record_size": {body["record_size"]},'
        f' "binary": {str(body["binary"]).lower()},',
        '  "fields": [',
    ]
    for f in body["fields"]:
        lines.append(
            f'    {{"name": "{f["name"]}", "offset": {f["offset"]}, "length": {f["length"]},'
            f' "usage": "{f["usage"]}", "scale": {f["scale"]}}},'
        )
    lines += ["  ]", "}"]
    return lines


def _reference_session() -> list[tuple[str, list[str]]]:
    sys.path.insert(0, str(ROOT / "tests"))
    import reference_cobol as ref

    layout = load_copybook(ROOT / "cobol/copybooks/CUSTREC.cpy", prefix="CUST-")
    raw = (ROOT / "cobol/data/customers.dat").read_bytes().split(b"\n")[0]
    data = layout.decode(raw)
    customer = {
        "id": data["id"], "name": data["name"], "document": data["document"],
        "email": data["email"], "balance": float(data["balance"]),
        "status": "ACTIVE", "customer_since": "2019-03-12",
    }
    r = ref.price_installment(Decimal(25000), Decimal(12), 36)
    loan = {
        "principal": 25000.0, "annual_rate_percent": 12.0, "months": 36,
        "monthly_rate_percent": 1.0, "installment": float(r["installment"]),
        "total_paid": float(r["total_paid"]), "total_interest": float(r["total_interest"]),
    }
    dump = lambda o: json.dumps(o, ensure_ascii=False, indent=2).splitlines()  # noqa: E731
    return [
        ("curl -s -X POST :8000/auth/token -d 'username=demo-client&password=***'",
         ["{", '  "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9…",',
          '  "token_type": "bearer",', '  "expires_in": 3600,',
          '  "scope": "customers:read customers:write loans:simulate …"', "}"]),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/customers/by-document/11144477735",
         dump(customer)),
        ("curl -s -H \"Authorization: Bearer $TOKEN\" :8000/api/v1/loans/simulations \\",
         ["     -d '{\"principal\":25000,\"annual_rate_percent\":12,\"months\":36}'"] + dump(loan)),
    ]


def _terminal_frame(lines: list[tuple[str, str]], w=1280, h=800) -> Image.Image:
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    rounded(d, [40, 36, w - 40, h - 36], 16, (7, 24, 27), BORDER, 2)
    for i, color in enumerate([CORAL, AMBER, MINT]):
        d.ellipse([68 + i * 34, 58, 86 + i * 34, 76], fill=color)
    d.text((190, 56), "legacybridge — sessão real da API", font=font(MONO, 18), fill=MUTED)
    y = 104
    for text, kind in lines[-26:]:
        color = {"cmd": MINT, "json": CREAM, "dim": MUTED}.get(kind, CREAM)
        d.text((68, y), text[:118], font=font(MONO, 18), fill=color)
        y += 25
    return img


def terminal_and_demo(out: Path, session: list[tuple[str, list[str]]]) -> None:
    history: list[tuple[str, str]] = []
    frames: list[Image.Image] = []
    durations: list[int] = []

    def add(frame: Image.Image, ms: int):
        frames.append(frame)
        durations.append(ms)

    for cmd, output in session:
        shown = cmd
        for cut in range(12, len(shown) + 1, 14):
            add(_terminal_frame(history + [("$ " + shown[:cut] + "▌", "cmd")]), 60)
        history.append(("$ " + shown, "cmd"))
        for i in range(0, len(output), 3):
            history.extend((line, "json") for line in output[i : i + 3])
            add(_terminal_frame(history), 130)
        history.append(("", "dim"))
        add(_terminal_frame(history), 650)
    add(_terminal_frame(history + [("$ ▌", "cmd")]), 1400)
    frames[0].save(
        out / "demo.gif", save_all=True, append_images=frames[1:],
        duration=durations, loop=0, optimize=True,
    )
    # Print estático começa numa fronteira de comando, não no meio do JSON.
    window = history[-26:]
    for i, (text, _kind) in enumerate(window):
        if text.startswith("$ "):
            window = window[i:]
            break
    _terminal_frame(window).save(out / "terminal.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", metavar="URL", help="captura a sessão de uma API real")
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "assets")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    cover(args.out)
    architecture(args.out)
    record_to_json(args.out)
    session = _live_session(args.live) if args.live else _reference_session()
    terminal_and_demo(args.out, session)
    print(f"assets gerados em {args.out}: cover.png architecture.png "
          "record-to-json.png terminal.png demo.gif")


if __name__ == "__main__":
    main()
