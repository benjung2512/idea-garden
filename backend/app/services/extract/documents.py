"""글 파일·문서 → 글. 제목은 "# ", 목록은 "- "로 살리고, 대화의 말한 사람 표시와 줄바꿈을 그대로 둔다."""
import re
import zipfile
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

from app.services.extract import MB, ExtractError
from app.services.extract.pdf_tables import find_tables
from app.services.mindmap.words import join_lines

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TITLE_SIZE = 1.15  # 본문보다 이만큼 큰 글자로 쓴 짧은 줄은 제목이다
MAX_XML = 40 * MB  # 압축을 풀었을 때 크기 상한 (압축 폭탄 방지)


def decode(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp949", errors="replace")  # 옛 윈도우 한글 파일


def tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "").replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _xml(z: zipfile.ZipFile, name: str) -> ET.Element:
    if z.getinfo(name).file_size > MAX_XML:
        raise ExtractError("문서가 너무 커요. 나눠서 넣어 주세요.")
    return ET.fromstring(z.read(name))


def _open_zip(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile as e:
        raise ExtractError("문서를 열지 못했어요. 암호가 걸렸거나 깨진 파일일 수 있어요.") from e


def _is_grid(widths: list[int], table: ET.Element, tag: str) -> bool:
    """줄이 둘, 칸이 둘 넘고 안에 다른 표가 없는 표인가."""
    return sum(w >= 2 for w in widths) >= 2 and not any(t is not table for t in table.iter(tag))


# ---------------- docx ----------------
def _docx_headings(z: zipfile.ZipFile) -> dict[str, int]:
    """스타일 id → 제목 단계. 한글 워드는 id가 "1", "2"라서 이름(heading 1)으로 찾는다."""
    if "word/styles.xml" not in z.namelist():
        return {}
    out = {}
    for s in _xml(z, "word/styles.xml").iter(f"{W}style"):
        name = s.find(f"{W}name")
        m = re.fullmatch(r"heading (\d)", name.get(f"{W}val", "").lower()) if name is not None else None
        if m:
            out[s.get(f"{W}styleId")] = int(m.group(1))
    return out


def _docx_runs(node: ET.Element) -> str:
    out = []
    for c in node:
        if c.tag == f"{W}t":
            out.append(c.text or "")
        elif c.tag == f"{W}tab":
            out.append(" ")
        elif c.tag in (f"{W}br", f"{W}cr"):
            out.append("\n")
        elif c.tag in (f"{W}del", f"{W}pPr", f"{W}rPr") or c.tag.endswith(("}Fallback", "}txbxContent")):
            continue  # 지운 글, 서식, 글상자(따로 읽는다)
        else:
            out.append(_docx_runs(c))
    return "".join(out)


def _docx_paragraphs(node: ET.Element, tables: bool = True):
    """문단들. tables면 칸이 둘 넘는 표는 표째로 준다 (모양을 잡으려고 쓴 한 칸짜리 표는 그냥 글이다)."""
    for c in node:
        if c.tag.endswith("}Fallback"):
            continue
        if tables and c.tag == f"{W}tbl" and _is_grid([len(row.findall(f"{W}tc")) for row in c.findall(f"{W}tr")], c, f"{W}tbl"):
            yield c
            continue
        if c.tag == f"{W}p":
            yield c
        yield from _docx_paragraphs(c, tables)


def read_docx(path: Path) -> str:
    with _open_zip(path) as z:
        if "word/document.xml" not in z.namelist():
            raise ExtractError("docx 문서가 아니에요.")
        headings = _docx_headings(z)
        blocks: list[tuple[bool, str]] = []  # (목록인가, 글)
        for p in _docx_paragraphs(_xml(z, "word/document.xml")):
            if p.tag == f"{W}tbl":
                rows = [
                    [" ".join(filter(None, (_docx_runs(q).strip() for q in _docx_paragraphs(cell, tables=False)))) for cell in row.iter(f"{W}tc")]
                    for row in p.findall(f"{W}tr")
                ]
                blocks.append((False, table_rows(rows)))
                continue
            text = _docx_runs(p).strip()
            if not text:
                continue
            style = p.find(f"{W}pPr/{W}pStyle")
            num = p.find(f"{W}pPr/{W}numPr")
            level = headings.get(style.get(f"{W}val", "")) if style is not None else None
            if level:
                blocks.append((False, "#" * level + " " + text))
            elif num is not None:
                depth = num.find(f"{W}ilvl")
                blocks.append((True, "  " * int(depth.get(f"{W}val", "0") if depth is not None else 0) + "- " + text))
            else:
                blocks.append((False, text))
    return _join(blocks)


def _join(blocks: list[tuple[bool, str]]) -> str:
    out = ""
    for i, (is_list, text) in enumerate(blocks):
        if i:
            out += "\n" if is_list and blocks[i - 1][0] else "\n\n"
        out += text
    return tidy(out)


# ---------------- hwpx ----------------
def read_hwpx(path: Path) -> str:
    with _open_zip(path) as z:
        names = [n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)]
        if not names:
            raise ExtractError("hwpx 문서가 아니에요.")
        paras = []
        for n in sorted(names, key=lambda n: int(re.search(r"\d+", n).group())):
            _hwpx_paragraphs(_xml(z, n), paras)
    return tidy("\n\n".join(p.strip() for p in paras if p.strip()))


def _hwpx_paragraphs(node: ET.Element, out: list[str]) -> None:
    """hp:p 안의 hp:t를 모은다. 표 안 문단은 p 안에 또 p가 들어 있어 따로 한 문단으로 센다."""
    for c in node:
        if c.tag.endswith("}tbl"):
            grid = [[cell for cell in row if cell.tag.endswith("}tc")] for row in c if row.tag.endswith("}tr")]
            if _is_grid([len(row) for row in grid], c, c.tag):
                rows = []
                for row in grid:
                    rows.append([])
                    for cell in row:
                        inside: list[str] = []
                        _hwpx_paragraphs(cell, inside)
                        rows[-1].append(" ".join(p.strip() for p in inside if p.strip()))
                out.append(table_rows(rows))
                continue
        if c.tag.endswith("}p"):
            at = len(out)
            out.append("")
            out[at] = _hwpx_text(c, out)
        else:
            _hwpx_paragraphs(c, out)


def _hwpx_text(node: ET.Element, out: list[str]) -> str:
    s = ""
    for c in node:
        if c.tag.endswith(("}p", "}tbl")):
            _hwpx_paragraphs([c], out)
        elif c.tag.endswith("}t"):
            s += (c.text or "") + "".join(("\n" if x.tag.endswith("}lineBreak") else " " if x.tag.endswith("}tab") else x.text or "") + (x.tail or "") for x in c)
        else:
            s += _hwpx_text(c, out)
    return s


# ---------------- pdf ----------------
_BLOCK_START = re.compile(r"^\s*(#|[-*•·▪◦]\s|\d{1,2}[.)]\s|[가-하][.)]\s|\S{1,12}(의 말|의 응답| said)?\s*[:：])")
_SENTENCE_END = re.compile(r"[.!?。…:：][\"'”’)\]]?$")


_HAS_SENTENCE = re.compile(r"[다요죠][.!?]\s")
# "7.2%", "30만 명", "약 500억 원 (2025년)": 크게 쓴 숫자는 제목이 아니라 내용이다. "1. 시장"이나 "2027년"은 걸리지 않는다
_FIGURE = re.compile(r"^(?:약|총|최대|최소)?\s*[\d,]+(?:\.\d+)?\s*(?:%|배|[십백천만억조]+\s*\S{0,3}|명|건|개|원|달러)\s*(?:\(.*\))?$")
_PAGE_NO = re.compile(r"^(?:[-–—\s]*(?P<first>\d{1,4})\b)?.*?(?:\b(?P<last>\d{1,4})[-–—\s]*)?$")

NEW_BLOCK = 9.0  # 다른 덩어리로 넘어갔다는 뜻의 줄 간격


def reflow(lines: list[tuple[str, float, float]]) -> str:
    """(글, 오른쪽 끝, 앞줄과의 간격/글자 높이) → 문단. 종이 끝에 닿아 넘어간 줄만 앞줄에 잇는다."""
    if not lines:
        return ""
    right = sorted(r for _, r, _ in lines)[int(len(lines) * 0.9)]  # 표와 제목은 오른쪽 끝을 0으로 둔다 (잇지 않는다)
    out = lines[0][0]
    for (prev, r, _), (cur, _, gap) in zip(lines, lines[1:]):
        if gap > 1.6:
            out += "\n\n" + cur
        elif r and r >= right * 0.9 and not _SENTENCE_END.search(prev) and not _BLOCK_START.match(cur):
            out = join_lines(out, cur)
        else:
            out += "\n" + cur
    return out


def open_pdf(path: Path):
    import pypdfium2 as pdfium

    try:
        return pdfium.PdfDocument(path)
    except pdfium.PdfiumError as e:
        raise ExtractError("PDF를 열지 못했어요. 암호가 걸렸거나 깨진 파일일 수 있어요.") from e


def _is_footnote(box, size: float, before, before_size: float) -> bool:
    """앞 글자 오른쪽 위에 작게 붙은 숫자(각주 번호)인가."""
    return size <= 0.8 * before_size and -1 <= box[0] - before[2] <= before_size and 0.2 * before_size <= box[1] - before[1] <= before_size


def _pdf_lines(page) -> list[tuple[str, float, float]]:
    """한 쪽에서 눈에 보이는 줄들: (글, 오른쪽 끝, 앞줄과의 간격/글자 높이).

    피그마 같은 도구로 뽑은 PDF에는 화면 밖에 잘려 나간 글이 수만 자씩 숨어 있어, 쪽 안에 있는 글자만 쓴다.
    """
    import pypdfium2.raw as pdfium_c

    left, bottom, right, top = page.get_cropbox()
    tp = page.get_textpage()
    try:
        chars: list[tuple[int, tuple | None, float]] = []  # 글자, 자리(띄어쓰기·줄바꿈은 없음), 크기
        matrix = pdfium_c.FS_MATRIX()
        last = None  # 앞 글자의 (자리, 크기)
        for i in range(tp.count_chars()):
            code = pdfium_c.FPDFText_GetUnicode(tp, i)
            if code in (10, 13) or chr(code).isspace():
                chars.append((10 if code in (10, 13) else 32, None, 0.0))
                continue
            box = tp.get_charbox(i)
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            if left <= x <= right and bottom <= y <= top:
                scale = (matrix.c**2 + matrix.d**2) ** 0.5 if pdfium_c.FPDFText_GetMatrix(tp, i, matrix) else 1.0
                size = round(pdfium_c.FPDFText_GetFontSize(tp, i) * scale, 1)
                if last and chr(code).isdigit() and _is_footnote(box, size, *last):
                    continue
                chars.append((code, box, size))
                last = (box, size)
    finally:
        tp.close()

    tables = find_tables(page, [b for _, b, _ in chars if b])
    sizes = Counter(size for _, b, size in chars if b)
    body = sizes.most_common(1)[0][0] if sizes else 0.0  # 가장 많이 쓴 크기가 본문이다
    lines: list[tuple[str, float, float]] = []
    prev = None  # 앞줄의 (왼쪽, 아래, 오른쪽, 위)
    title = 0.0  # 앞줄이 제목이었으면 그 글자 크기
    title_right = 0.0  # 그 줄의 오른쪽 끝
    apart = False  # 표 다음 줄인가
    codes: list[int] = []
    boxes: list[tuple] = []
    at: list[float] = []
    where = None  # 지금 읽는 (표, 칸)

    def flush():
        nonlocal prev, title, title_right, apart
        # 이모지처럼 두 칸으로 나뉘어 온 글자를 다시 붙인다
        text = "".join(map(chr, codes)).encode("utf-16", "surrogatepass").decode("utf-16", "ignore").strip()
        if text and boxes and where:
            table, cell = where
            if not table.cells:
                lines.append((table, 0.0, NEW_BLOCK))  # 표가 놓일 자리
            table.cells.setdefault(cell, []).append(text)
            prev, title, apart = None, 0.0, True
        elif text and boxes:
            x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
            x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
            gap = NEW_BLOCK if apart else 0.0
            if prev is not None:
                gap = (prev[1] - y1) / max(y1 - y0, 1)
                if y0 >= prev[3] or x0 > prev[2] or x1 < prev[0]:  # 위로 올라갔거나 옆 덩어리로 옮겨 감
                    gap = NEW_BLOCK
            size = sorted(at)[len(at) // 2]
            big = sizes[body] >= 40 and size >= body * TITLE_SIZE
            goes_on = big and title == size and gap <= 1.6
            whole = join_lines(lines[-1][0].lstrip("# "), text) if goes_on else text
            if big and len(whole) <= 60 and not _SENTENCE_END.search(text) and not _HAS_SENTENCE.search(whole) and not _FIGURE.match(text):
                if goes_on:  # 두 줄로 나뉜 제목
                    lines[-1] = (join_lines(lines[-1][0], text), 0.0, lines[-1][2])
                else:
                    level = 1 if size >= body * 1.7 else 2 if size >= body * 1.3 else 3
                    lines.append(("#" * level + " " + text, 0.0, NEW_BLOCK))
                title, title_right = size, x1
            else:
                if goes_on:  # 제목인 줄 알았던 앞줄이 큰 글자로 쓴 머리말의 첫 줄이었다
                    lines[-1] = (lines[-1][0].lstrip("# "), title_right, NEW_BLOCK)
                lines.append((text, x1, NEW_BLOCK if title and not goes_on else gap))
                title = 0.0
            prev, apart = (x0, y0, x1, y1), False
        codes.clear()
        boxes.clear()
        at.clear()

    for code, box, size in chars:
        if box is None:
            if code == 10:
                flush()
            else:
                codes.append(32)
            continue
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        now = next(((t, cell) for t in tables if (cell := t.cell_at(x, y))), None)
        if now != where:
            flush()
            where = now
        codes.append(code)
        boxes.append(box)
        at.append(size)
    flush()
    return [(line if isinstance(line, str) else _table_text(line), r, gap) for line, r, gap in lines]


def join_pages(pages: list[str]) -> str:
    """쪽들을 잇는다. 쪽마다 되풀이되는 머리말·꼬리말과 쪽 번호를 빼고, 표지의 큰 글자를 문서 제목으로 올린다."""
    split = [p.split("\n") for p in pages]
    for edge in (0, -1):
        at = {i: lines[edge].strip() for i, lines in enumerate(split) if lines and lines[edge].strip() and len(lines[edge]) <= 80}
        same = Counter(at.values())
        # 쪽 번호: 쪽이 넘어갈 때마다 1씩 느는 수
        step = Counter(int(n) - i for i, t in at.items() for n in set(_PAGE_NO.match(t).groups()) - {None})
        for i, t in at.items():
            numbered = any(step[int(n) - i] >= 3 for n in set(_PAGE_NO.match(t).groups()) - {None})
            if numbered or same[t] >= 3:
                del split[i][edge]
    texts = [tidy("\n".join(lines)) for lines in split]
    cover = texts[0] if texts else ""
    lines = [line.lstrip("# ") for line in cover.split("\n") if line.strip()]
    chapters = sum(bool(re.search(r"^# ", t, re.MULTILINE)) for t in texts[1:])
    if lines and len(cover) <= 200 and len(lines[0]) <= 40 and not _SENTENCE_END.search(lines[0]) and "|" not in cover and chapters >= 2:
        texts = [f"# {lines[0]}\n\n{' · '.join(lines[1:])}", *(re.sub(r"^(#{1,5} )", r"#\1", t, flags=re.MULTILINE) for t in texts[1:])]
    return tidy("\n\n".join(texts))


def table_rows(rows: list[list[str]]) -> str:
    """표 → "| 칸 | 칸 |" 줄들. 마인드맵이 표인 줄 알고 읽는다 (parse.py)."""
    rows = [[re.sub(r"\s+", " ", c.replace("|", "/")).strip() for c in row] for row in rows]
    return "\n".join("| " + " | ".join(row) + " |" for row in rows if any(row))


def _table_text(table) -> str:
    rows = []
    for i, cols in enumerate(table.cols):
        row = []
        for j in range(len(cols) + 1):
            text = ""
            for line in table.cells.get((i, j), []):
                text = join_lines(text, line) if text else line
            row.append(text)
        rows.append(row)
    return table_rows(rows)


def read_pdf(pdf, page_no: int) -> str:
    """한 쪽의 글자 정보. 스캔하거나 손으로 쓴 쪽이면 빈 글에 가깝다."""
    page = pdf[page_no]
    try:
        return tidy(reflow(_pdf_lines(page)))
    finally:
        page.close()
