"""Parser e codec de copybooks COBOL (registros de tamanho fixo <-> dicionários).

Este módulo lê o **mesmo arquivo .cpy** que o compilador GnuCOBOL usa, então o
layout é definido uma única vez. Com ele é possível:

* ``Layout.decode(bytes)``  -> ``dict``   (registro COBOL  -> JSON)
* ``Layout.encode(dict)``   -> ``bytes``  (JSON            -> registro COBOL)

Suporte (o suficiente para a maioria dos arquivos legados):

* ``PIC X(n)`` / ``PIC A(n)``             alfanumérico
* ``PIC 9(n)`` / ``PIC 9(n)V9(m)``        numérico sem sinal (casas implícitas)
* ``PIC S9(n)V9(m)``                      numérico com sinal (DISPLAY)
* ``SIGN IS LEADING|TRAILING SEPARATE``   sinal como caractere "+" / "-"
  (inclusive declarado no grupo e herdado pelos campos subordinados)
* sinal "overpunch" no primeiro/último dígito (padrão do GnuCOBOL em ASCII)
* ``COMP-3`` / ``PACKED-DECIMAL``         decimal empacotado (nibbles + sinal
  ``C``/``F`` positivo, ``D`` negativo — o formato dos arquivos mainframe)
* grupos aninhados, ``FILLER`` (inclusive grupo), ``VALUE`` em qualquer
  posição da declaração e registro ``01`` elementar

Não suportado (falha com mensagem clara): ``COMP``/``BINARY`` (a ordem de
bytes depende da plataforma), ``OCCURS``, ``REDEFINES``, figuras editadas
(``Z``, ``.``, ``,``).

Limites de segurança: o layout inteiro tem no máximo ``MAX_LAYOUT_SIZE``
bytes e repetições de ``PIC`` absurdas são recusadas na leitura, para que um
copybook hostil não force alocações gigantes na conversão.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

#: Teto do tamanho de um registro (bytes). Registros legados reais são bem
#: menores; o limite existe para conter copybooks hostis/errados.
MAX_LAYOUT_SIZE = 1_000_000

#: Profundidade máxima de aninhamento aceita ao codificar (dicts JSON).
MAX_NESTING_DEPTH = 64


class CopybookError(ValueError):
    """O texto do copybook é inválido ou usa recursos não suportados."""


class RecordError(ValueError):
    """Um registro (ou um valor) não respeita o layout do copybook."""


# --------------------------------------------------------------------------- #
# Modelo
# --------------------------------------------------------------------------- #

SIGN_NONE = "none"
SIGN_OVERPUNCH = "trailing_overpunch"
SIGN_LEADING_OVERPUNCH = "leading_overpunch"
SIGN_LEADING_SEPARATE = "leading_separate"
SIGN_TRAILING_SEPARATE = "trailing_separate"

USAGE_DISPLAY = "display"
USAGE_COMP3 = "comp-3"

_NEGATIVE_OVERPUNCH = "pqrstuvwxy"  # '0'..'9' com sinal negativo (ASCII/GnuCOBOL)
_POSITIVE_PACKED_SIGNS = {0xA, 0xC, 0xE, 0xF}
_NEGATIVE_PACKED_SIGNS = {0xB, 0xD}


@dataclass(frozen=True)
class Field:
    """Campo elementar de um registro."""

    name: str  # nome COBOL, ex.: CUST-BALANCE
    path: tuple[str, ...]  # chave(s) JSON, ex.: ("balance",)
    offset: int
    length: int
    numeric: bool
    pic: str
    digits: int = 0
    scale: int = 0
    signed: bool = False
    sign_mode: str = SIGN_NONE
    usage: str = USAGE_DISPLAY
    filler: bool = False

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "key": ".".join(self.path),
            "type": "numeric" if self.numeric else "alphanumeric",
            "pic": self.pic,
            "usage": self.usage,
            "offset": self.offset,
            "length": self.length,
            "scale": self.scale,
            "signed": self.signed,
        }


@dataclass(frozen=True)
class Layout:
    """Layout de um registro de tamanho fixo."""

    name: str
    fields: tuple[Field, ...]
    size: int
    prefix: str = field(default="", compare=False)

    @property
    def binary(self) -> bool:
        """True se algum campo é binário (COMP-3): o registro não é texto."""
        return any(f.usage == USAGE_COMP3 for f in self.fields)

    # -- decode -------------------------------------------------------------
    def decode(self, data: bytes | str) -> dict[str, Any]:
        raw = data.encode("utf-8") if isinstance(data, str) else bytes(data)
        if len(raw) > self.size:
            raise RecordError(
                f"{self.name}: registro com {len(raw)} bytes excede o layout ({self.size})"
            )
        raw = raw.ljust(self.size, b" ")
        out: dict[str, Any] = {}
        for f in self.fields:
            if f.filler:
                continue
            chunk = raw[f.offset : f.offset + f.length]
            value = _decode_numeric(f, chunk) if f.numeric else _decode_text(chunk)
            _set_path(out, f.path, value)
        return out

    # -- encode -------------------------------------------------------------
    def encode(self, values: Mapping[str, Any]) -> bytes:
        expected = {".".join(f.path) for f in self.fields if not f.filler}
        provided = set(_flatten_keys(values))
        unknown = provided - expected
        if unknown:
            raise RecordError(f"{self.name}: campos desconhecidos: {sorted(unknown)}")
        missing = expected - provided
        if missing:
            raise RecordError(f"{self.name}: campos ausentes: {sorted(missing)}")

        buf = bytearray()
        for f in self.fields:
            if f.filler:
                buf += (b"\x00" if f.usage == USAGE_COMP3 else b" ") * f.length
                continue
            value = _get_path(values, f.path)
            buf += _encode_numeric(f, value) if f.numeric else _encode_text(f, value)
        assert len(buf) == self.size
        return bytes(buf)

    def describe(self) -> list[dict[str, Any]]:
        return [f.describe() for f in self.fields if not f.filler]


# --------------------------------------------------------------------------- #
# Decodificação / codificação de campos
# --------------------------------------------------------------------------- #

_DIGITS = re.compile(r"[0-9]+")


def _decode_text(chunk: bytes) -> str:
    return chunk.decode("utf-8", errors="replace").rstrip(" ")


def _decode_packed(f: Field, chunk: bytes) -> int | Decimal:
    nibbles: list[int] = []
    for byte in chunk:
        nibbles.append(byte >> 4)
        nibbles.append(byte & 0x0F)
    sign = nibbles.pop()
    if sign in _POSITIVE_PACKED_SIGNS:
        negative = False
    elif sign in _NEGATIVE_PACKED_SIGNS:
        negative = True
    else:
        raise RecordError(f"{f.name}: nibble de sinal COMP-3 inválido ({sign:X})")
    if negative and not f.signed:
        raise RecordError(f"{f.name}: valor COMP-3 negativo em PIC sem sinal ({f.pic})")
    if any(n > 9 for n in nibbles):
        raise RecordError(f"{f.name}: dígito COMP-3 inválido em {chunk.hex()}")
    digits = "".join(str(n) for n in nibbles).lstrip("0") or "0"
    if len(digits) > f.digits:
        raise RecordError(f"{f.name}: valor COMP-3 excede PIC {f.pic}")
    number = int(digits)
    if negative:
        number = -number
    if f.scale:
        return Decimal(number).scaleb(-f.scale)
    return number


def _decode_numeric(f: Field, chunk: bytes) -> int | Decimal:
    if f.usage == USAGE_COMP3:
        return _decode_packed(f, chunk)
    raw = chunk.decode("ascii", errors="replace")
    if raw.strip() == "":
        return Decimal(0).scaleb(-f.scale) if f.scale else 0

    negative = False
    body = raw
    if f.signed:
        if f.sign_mode == SIGN_LEADING_SEPARATE:
            sign, body = raw[0], raw[1:]
            if sign not in "+- ":
                raise RecordError(f"{f.name}: sinal inválido {sign!r}")
            negative = sign == "-"
        elif f.sign_mode == SIGN_TRAILING_SEPARATE:
            body, sign = raw[:-1], raw[-1]
            if sign not in "+- ":
                raise RecordError(f"{f.name}: sinal inválido {sign!r}")
            negative = sign == "-"
        elif f.sign_mode == SIGN_LEADING_OVERPUNCH:
            first = raw[0]
            if first in _NEGATIVE_OVERPUNCH:
                negative = True
                body = chr(ord(first) - 0x40) + raw[1:]
        else:  # overpunch no último dígito
            last = raw[-1]
            if last in _NEGATIVE_OVERPUNCH:
                negative = True
                body = raw[:-1] + chr(ord(last) - 0x40)

    if not _DIGITS.fullmatch(body):
        raise RecordError(f"{f.name}: conteúdo numérico inválido {raw!r}")

    number = int(body)
    if negative:
        number = -number
    if f.scale:
        return Decimal(number).scaleb(-f.scale)
    return number


def _encode_text(f: Field, value: Any) -> bytes:
    if value is None:
        text = ""
    elif isinstance(value, str):
        text = value
    elif isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        text = str(value)
    else:
        raise RecordError(f"{f.name}: tipo {type(value).__name__} não é texto")
    if any(ord(c) < 0x20 or ord(c) == 0x7F for c in text):
        # Evita "injeção de registro": quebras de linha ou NUL quebrariam o protocolo.
        raise RecordError(f"{f.name}: caracteres de controle não são permitidos")
    encoded = text.encode("utf-8")
    if len(encoded) > f.length:
        raise RecordError(
            f"{f.name}: valor com {len(encoded)} bytes excede PIC {f.pic} ({f.length} bytes)"
        )
    return encoded.ljust(f.length, b" ")


def _to_decimal(f: Field, value: Any) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise RecordError(f"{f.name}: valor numérico inválido {value!r}")
    try:
        if isinstance(value, Decimal):
            return value
        if isinstance(value, int):
            return Decimal(value)
        if isinstance(value, str):
            text = value.strip()
            # Decimal aceita "1_000" e "nan"/"inf": nenhum é número de registro.
            if not text or "_" in text:
                raise InvalidOperation
            return Decimal(text)
        if isinstance(value, float):
            return Decimal(repr(value))
    except InvalidOperation:
        pass
    raise RecordError(f"{f.name}: valor numérico inválido {value!r}")


def _scaled_int(f: Field, value: Any) -> tuple[int, bool]:
    """Valida ``value`` contra o PIC e devolve (inteiro escalado, negativo)."""
    dec = _to_decimal(f, value)
    if not dec.is_finite():
        raise RecordError(f"{f.name}: valor numérico inválido {value!r}")
    if dec != 0:
        # Checagens por ordem de grandeza ANTES de materializar o inteiro:
        # "1E+100000000" não pode virar um int de 100 milhões de dígitos.
        if dec.adjusted() >= f.digits - f.scale:
            raise RecordError(f"{f.name}: valor excede PIC {f.pic}")
        if dec.adjusted() < -f.scale:
            raise RecordError(f"{f.name}: máximo de {f.scale} casas decimais (PIC {f.pic})")
    scaled = dec.scaleb(f.scale)
    if scaled != scaled.to_integral_value():
        raise RecordError(f"{f.name}: máximo de {f.scale} casas decimais (PIC {f.pic})")
    number = int(scaled)
    negative = number < 0
    if negative and not f.signed:
        raise RecordError(f"{f.name}: PIC {f.pic} não aceita valores negativos")
    if abs(number) >= 10**f.digits:
        raise RecordError(f"{f.name}: valor excede PIC {f.pic}")
    return number, negative


def _encode_packed(f: Field, number: int, negative: bool) -> bytes:
    digits = str(abs(number)).zfill(f.length * 2 - 1)
    sign = 0xD if negative else (0xC if f.signed else 0xF)
    nibbles = [int(c) for c in digits] + [sign]
    return bytes((nibbles[i] << 4) | nibbles[i + 1] for i in range(0, len(nibbles), 2))


def _encode_numeric(f: Field, value: Any) -> bytes:
    number, negative = _scaled_int(f, value)
    if f.usage == USAGE_COMP3:
        return _encode_packed(f, number, negative)

    body = str(abs(number)).zfill(f.digits)
    if not f.signed:
        text = body
    elif f.sign_mode == SIGN_LEADING_SEPARATE:
        text = ("-" if negative else "+") + body
    elif f.sign_mode == SIGN_TRAILING_SEPARATE:
        text = body + ("-" if negative else "+")
    elif f.sign_mode == SIGN_LEADING_OVERPUNCH:
        text = (chr(ord(body[0]) + 0x40) if negative else body[0]) + body[1:]
    else:
        text = body[:-1] + (chr(ord(body[-1]) + 0x40) if negative else body[-1])
    return text.encode("ascii")


# --------------------------------------------------------------------------- #
# Utilidades de dicionário aninhado
# --------------------------------------------------------------------------- #


def _set_path(target: dict[str, Any], path: tuple[str, ...], value: Any) -> None:
    for key in path[:-1]:
        target = target.setdefault(key, {})
    target[path[-1]] = value


def _get_path(source: Mapping[str, Any], path: tuple[str, ...]) -> Any:
    cur: Any = source
    for key in path:
        cur = cur[key]
    return cur


def _flatten_keys(values: Mapping[str, Any], prefix: str = "", depth: int = 0) -> list[str]:
    if depth > MAX_NESTING_DEPTH:
        raise RecordError("dados aninhados demais para um registro")
    keys: list[str] = []
    for key, val in values.items():
        full = f"{prefix}{key}"
        if isinstance(val, Mapping):
            keys.extend(_flatten_keys(val, f"{full}.", depth + 1))
        else:
            keys.append(full)
    return keys


# --------------------------------------------------------------------------- #
# Parser de copybook
# --------------------------------------------------------------------------- #

_UNSUPPORTED_USAGE = {
    "COMP", "COMP-1", "COMP-2", "COMP-4", "COMP-5", "COMP-X",
    "COMPUTATIONAL", "COMPUTATIONAL-1", "COMPUTATIONAL-2",
    "COMPUTATIONAL-4", "COMPUTATIONAL-5", "BINARY", "INDEX", "POINTER",
}  # fmt: skip
_PACKED_USAGE = {"COMP-3", "COMPUTATIONAL-3", "PACKED-DECIMAL"}
_UNSUPPORTED_CLAUSES = {
    "OCCURS", "REDEFINES", "RENAMES", "DEPENDING", "JUSTIFIED", "JUST",
    "SYNC", "SYNCHRONIZED", "BLANK",
}
_FIGURATIVE = {
    "ZERO", "ZEROS", "ZEROES", "SPACE", "SPACES", "QUOTE", "QUOTES",
    "NULL", "NULLS", "HIGH-VALUE", "HIGH-VALUES", "LOW-VALUE", "LOW-VALUES",
}  # fmt: skip
_PIC_ITEM = re.compile(r"([SV9XA])(?:\((\d+)\))?")
_TOKEN = re.compile(r'''"[^"]*"|'[^']*'|\S+''')


@dataclass
class _Node:
    level: int
    name: str
    pic: str | None = None
    sign_position: str | None = None  # "LEADING" | "TRAILING"
    sign_separate: bool = False
    usage: str = USAGE_DISPLAY
    children: list[_Node] = field(default_factory=list)


def _strip_comments(text: str) -> str:
    """Remove comentários ``*>`` e linhas ``*`` sem tocar em literais."""
    lines = []
    for line in text.splitlines():
        if line.lstrip().startswith("*"):
            continue
        out: list[str] = []
        quote: str | None = None
        i = 0
        while i < len(line):
            ch = line[i]
            if quote:
                out.append(ch)
                if ch == quote:
                    quote = None
                i += 1
            elif ch in "\"'":
                quote = ch
                out.append(ch)
                i += 1
            elif line.startswith("*>", i):
                break
            else:
                out.append(ch)
                i += 1
        lines.append("".join(out))
    return " ".join(lines)


def _split_statements(text: str) -> list[str]:
    """Divide em declarações pelo ponto final, respeitando literais."""
    statements: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    for i, ch in enumerate(text):
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
            buf.append(ch)
        elif ch == "." and (i + 1 == len(text) or text[i + 1].isspace()):
            statements.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    if "".join(buf).strip():
        statements.append("".join(buf))
    return [s.strip() for s in statements if s.strip()]


def _parse_statement(stmt: str) -> _Node | None:
    tokens = _TOKEN.findall(stmt)
    if not tokens or len(tokens[0]) > 2 or not tokens[0].isdigit():
        raise CopybookError(f"declaração sem nível: {stmt!r}")
    level = int(tokens[0])
    if level == 88:
        return None  # nome de condição: não ocupa espaço
    if level in (66, 77):
        raise CopybookError(f"nível {level} não suportado: {stmt!r}")
    if not 1 <= level <= 49:
        raise CopybookError(f"nível {level} inválido (01-49): {stmt!r}")
    name = tokens[1].upper() if len(tokens) > 1 else "FILLER"
    node = _Node(level=level, name=name)

    i = 2
    while i < len(tokens):
        tok = tokens[i].upper()
        if tok in ("PIC", "PICTURE"):
            i += 1
            if i < len(tokens) and tokens[i].upper() == "IS":
                i += 1
            if i >= len(tokens):
                raise CopybookError(f"PIC sem definição em {stmt!r}")
            if node.pic is not None:
                raise CopybookError(f"{node.name}: PIC duplicado em {stmt!r}")
            node.pic = tokens[i].upper()
        elif tok == "SIGN":
            i += 1
            if i < len(tokens) and tokens[i].upper() == "IS":
                i += 1
            if i >= len(tokens) or tokens[i].upper() not in ("LEADING", "TRAILING"):
                raise CopybookError(f"SIGN inválido em {stmt!r}")
            node.sign_position = tokens[i].upper()
            if i + 1 < len(tokens) and tokens[i + 1].upper() == "SEPARATE":
                node.sign_separate = True
                i += 1
                if i + 1 < len(tokens) and tokens[i + 1].upper() == "CHARACTER":
                    i += 1
        elif tok in ("VALUE", "VALUES"):
            # Valor inicial não afeta o layout, mas as cláusulas seguintes
            # (ex.: OCCURS) continuam valendo e precisam ser examinadas.
            i += 1
            if i < len(tokens) and tokens[i].upper() in ("IS", "ARE"):
                i += 1
            if i < len(tokens) and tokens[i].upper() == "ALL":
                i += 1
            if i >= len(tokens):
                raise CopybookError(f"VALUE sem valor em {stmt!r}")
            # consome o literal/figurativo; o laço segue nas próximas cláusulas
        elif tok in _PACKED_USAGE:
            node.usage = USAGE_COMP3
        elif tok in ("USAGE", "IS", "DISPLAY", "CHARACTER"):
            pass
        elif tok in _UNSUPPORTED_USAGE or tok in _UNSUPPORTED_CLAUSES:
            raise CopybookError(
                f"{node.name}: cláusula {tok} não é suportada por este conversor"
            )
        else:
            raise CopybookError(f"{node.name}: cláusula desconhecida {tok!r}")
        i += 1
    return node


def _analyze_pic(node: _Node) -> tuple[bool, int, int, bool, int]:
    """Retorna (numérico, dígitos, escala, com_sinal, bytes_de_dados DISPLAY)."""
    pic = node.pic or ""
    pos = 0
    signed = False
    after_v = False
    int_digits = frac_digits = text_chars = 0
    for m in _PIC_ITEM.finditer(pic):
        if m.start() != pos:
            break
        pos = m.end()
        symbol = m.group(1)
        rep_text = m.group(2)
        if rep_text is not None and len(rep_text) > 7:
            raise CopybookError(f"{node.name}: repetição absurda em PIC {pic}")
        rep = int(rep_text or 1)
        if rep < 1 or rep > MAX_LAYOUT_SIZE:
            raise CopybookError(f"{node.name}: repetição inválida em PIC {pic}")
        if symbol == "S":
            if pos - len(m.group(0)) != 0 or rep != 1:
                raise CopybookError(f"{node.name}: 'S' deve ser o primeiro símbolo de PIC {pic}")
            signed = True
        elif symbol == "V":
            if after_v or rep != 1:
                raise CopybookError(f"{node.name}: 'V' só pode ocorrer uma vez em PIC {pic}")
            after_v = True
        elif symbol == "9":
            if after_v:
                frac_digits += rep
            else:
                int_digits += rep
        else:  # X ou A
            text_chars += rep
    if pos != len(pic) or not pic:
        raise CopybookError(f"{node.name}: PIC {pic!r} não suportado")
    if after_v and frac_digits == 0:
        raise CopybookError(f"{node.name}: PIC {pic} com 'V' sem casas decimais")

    digits = int_digits + frac_digits
    if text_chars:
        if signed or after_v:
            raise CopybookError(f"{node.name}: PIC {pic} mistura texto com sinal/decimal")
        return False, 0, 0, False, digits + text_chars
    if digits == 0:
        raise CopybookError(f"{node.name}: PIC {pic} sem dígitos")
    return True, digits, frac_digits, signed, digits


def _to_key(name: str, prefix: str) -> str:
    key = name.upper()
    if prefix and key.startswith(prefix.upper()) and len(key) > len(prefix):
        key = key[len(prefix) :]
    return key.replace("-", "_").lower()


def parse_copybook(text: str, *, name: str = "", prefix: str = "") -> Layout:
    """Interpreta o texto de um copybook com **um** registro de nível 01.

    ``prefix`` é removido dos nomes COBOL ao gerar as chaves JSON
    (``prefix="CUST-"``: ``CUST-BALANCE`` -> ``balance``).
    """
    root = _Node(level=0, name="__ROOT__")
    stack = [root]
    for stmt in _split_statements(_strip_comments(text)):
        node = _parse_statement(stmt)
        if node is None:
            continue
        while stack and stack[-1].level >= node.level:
            stack.pop()
        if not stack:
            raise CopybookError(f"hierarquia de níveis inválida em {stmt!r}")
        stack[-1].children.append(node)
        stack.append(node)

    if len(root.children) != 1 or root.children[0].level != 1:
        raise CopybookError("o copybook deve conter exatamente um registro de nível 01")
    record = root.children[0]
    if not record.children and record.pic is None:
        raise CopybookError("registro 01 sem campos")

    fields: list[Field] = []
    offset = 0

    def walk(
        node: _Node,
        path: tuple[str, ...],
        inherited_sign: tuple[str | None, bool],
        inside_filler: bool,
    ) -> None:
        nonlocal offset
        if node.sign_position is not None:
            # SIGN próprio substitui o do grupo por inteiro.
            sign_position, sign_separate = node.sign_position, node.sign_separate
            sign_explicit = True
        else:
            sign_position, sign_separate = inherited_sign
            sign_explicit = False
        is_filler = inside_filler or node.name == "FILLER"
        if node.pic is not None:
            if node.children:
                raise CopybookError(f"{node.name}: item elementar não pode ter filhos")
            numeric, digits, scale, signed, nbytes = _analyze_pic(node)
            sign_mode = SIGN_NONE
            length = nbytes
            if node.usage == USAGE_COMP3:
                if not numeric:
                    raise CopybookError(f"{node.name}: COMP-3 exige PIC numérico")
                if sign_explicit:
                    raise CopybookError(f"{node.name}: SIGN não se aplica a COMP-3")
                length = digits // 2 + 1
            elif sign_explicit and not numeric:
                raise CopybookError(f"{node.name}: SIGN exige PIC numérico com sinal")
            elif signed:
                if sign_position == "LEADING" and sign_separate:
                    sign_mode, length = SIGN_LEADING_SEPARATE, nbytes + 1
                elif sign_position == "TRAILING" and sign_separate:
                    sign_mode, length = SIGN_TRAILING_SEPARATE, nbytes + 1
                elif sign_position == "LEADING":
                    sign_mode = SIGN_LEADING_OVERPUNCH
                else:
                    sign_mode = SIGN_OVERPUNCH
            elif sign_explicit and sign_position is not None:
                # SIGN herdado do grupo só alcança numéricos com sinal;
                # o SIGN declarado no próprio campo sem 'S' é erro, como
                # no compilador.
                raise CopybookError(
                    f"{node.name}: SIGN exige 'S' no PIC (como no compilador)"
                )
            if offset + length > MAX_LAYOUT_SIZE:
                raise CopybookError(
                    f"registro excede o tamanho máximo suportado ({MAX_LAYOUT_SIZE} bytes)"
                )
            key = _to_key(node.name, prefix)
            fields.append(
                Field(
                    name=node.name,
                    path=path + (key,),
                    offset=offset,
                    length=length,
                    numeric=numeric,
                    pic=node.pic,
                    digits=digits,
                    scale=scale,
                    signed=signed,
                    sign_mode=sign_mode,
                    usage=node.usage,
                    filler=is_filler,
                )
            )
            offset += length
            return
        if not node.children:
            raise CopybookError(f"{node.name}: grupo sem campos")
        if node.usage == USAGE_COMP3:
            raise CopybookError(f"{node.name}: COMP-3 em grupo não é suportado")
        child_path = path if node is record else path + (_to_key(node.name, prefix),)
        for child in node.children:
            walk(child, child_path, (sign_position, sign_separate), is_filler)

    # Registro 01 elementar também passa por aqui: a chave JSON é o
    # próprio nome do registro.
    walk(record, (), (None, False), False)

    seen: set[tuple[str, ...]] = set()
    for f in fields:
        if f.filler:
            continue
        # Colisão exata ou grupo/folha com o mesmo prefixo de chave
        # (ex.: grupo G com filho X e uma folha G) corromperia o JSON.
        conflict = f.path in seen or any(
            f.path[:cut] in seen for cut in range(1, len(f.path))
        ) or any(len(s) > len(f.path) and s[: len(f.path)] == f.path for s in seen)
        if conflict:
            raise CopybookError(
                f"chave JSON duplicada: {'.'.join(f.path)} (use um prefixo)"
            )
        seen.add(f.path)

    return Layout(name=name or record.name, fields=tuple(fields), size=offset, prefix=prefix)


def load_copybook(path: str | Path, *, prefix: str = "") -> Layout:
    p = Path(path)
    return parse_copybook(p.read_text(encoding="utf-8"), name=p.stem, prefix=prefix)
