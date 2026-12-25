"""글 파일·문서 → 글. 제목은 "# ", 목록은 "- "로 살리고, 대화의 말한 사람 표시와 줄바꿈을 그대로 둔다."""
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from app.services.extract import MB, ExtractError
from app.services.mindmap.words import join_lines

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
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


def _docx_paragraphs(node: ET.Element):
    for c in node:
        if c.tag.endswith("}Fallback"):
            continue
        if c.tag == f"{W}p":
            yield c
        yield from _docx_paragraphs(c)


def read_docx(path: Path) -> str:
    with _open_zip(path) as z:
        if "word/document.xml" not in z.namelist():
            raise ExtractError("docx 문서가 아니에요.")
        headings = _docx_headings(z)
        blocks: list[tuple[bool, str]] = []  # (목록인가, 글)
        for p in _docx_paragraphs(_xml(z, "word/document.xml")):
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
        if c.tag.endswith("}p"):
            at = len(out)
            out.append("")
            out[at] = _hwpx_text(c, out)
        else:
            _hwpx_paragraphs(c, out)


def _hwpx_text(node: ET.Element, out: list[str]) -> str:
    s = ""
    for c in node:
        if c.tag.endswith("}p"):
            _hwpx_paragraphs([c], out)
        elif c.tag.endswith("}t"):
            s += (c.text or "") + "".join(("\n" if x.tag.endswith("}lineBreak") else " " if x.tag.endswith("}tab") else x.text or "") + (x.tail or "") for x in c)
        else:
            s += _hwpx_text(c, out)
    return s


# ---------------- pdf ----------------
_BLOCK_START = re.compile(r"^\s*(#|[-*•·▪◦]\s|\d{1,2}[.)]\s|[가-하][.)]\s|\S{1,12}(의 말|의 응답| said)?\s*[:：])")
_SENTENCE_END = re.compile(r"[.!?。…:：][\"'”’)\]]?$")


NEW_BLOCK = 9.0  # 다른 덩어리로 넘어갔다는 뜻의 줄 간격


def reflow(lines: list[tuple[str, float, float]]) -> str:
    """(글, 오른쪽 끝, 앞줄과의 간격/글자 높이) → 문단. 종이 끝에 닿아 넘어간 줄만 앞줄에 잇는다."""
    if not lines:
        return ""
    right = sorted(r for _, r, _ in lines)[int(len(lines) * 0.9)]
    out = lines[0][0]
    for (prev, r, _), (cur, _, gap) in zip(lines, lines[1:]):
        if gap > 1.6:
            out += "\n\n" + cur
        elif r >= right * 0.9 and not _SENTENCE_END.search(prev) and not _BLOCK_START.match(cur):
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


def _pdf_lines(page) -> list[tuple[str, float, float]]:
    """한 쪽에서 눈에 보이는 줄들: (글, 오른쪽 끝, 앞줄과의 간격/글자 높이).

    피그마 같은 도구로 뽑은 PDF에는 화면 밖에 잘려 나간 글이 수만 자씩 숨어 있어, 쪽 안에 있는 글자만 쓴다.
    """
    import pypdfium2.raw as pdfium_c

    left, bottom, right, top = page.get_cropbox()
    tp = page.get_textpage()
    try:
        lines: list[tuple[str, float, float]] = []
        prev = None  # 앞줄의 (왼쪽, 아래, 오른쪽, 위)
        codes: list[int] = []
        boxes: list[tuple] = []

        def flush():
            nonlocal prev
            # 이모지처럼 두 칸으로 나뉘어 온 글자를 다시 붙인다
            text = "".join(map(chr, codes)).encode("utf-16", "surrogatepass").decode("utf-16", "ignore").strip()
            if text and boxes:
                x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
                x1, y1 = max(b[2] for b in boxes), max(b[3] for b in boxes)
                gap = 0.0
                if prev is not None:
                    gap = (prev[1] - y1) / max(y1 - y0, 1)
                    if y0 >= prev[3] or x0 > prev[2] or x1 < prev[0]:  # 위로 올라갔거나 옆 덩어리로 옮겨 감
                        gap = NEW_BLOCK
                lines.append((text, x1, gap))
                prev = (x0, y0, x1, y1)
            codes.clear()
            boxes.clear()

        for i in range(tp.count_chars()):
            code = pdfium_c.FPDFText_GetUnicode(tp, i)
            if code in (10, 13):
                flush()
                continue
            if chr(code).isspace():
                codes.append(32)
                continue
            box = tp.get_charbox(i)
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            if left <= x <= right and bottom <= y <= top:
                codes.append(code)
                boxes.append(box)
        flush()
        return lines
    finally:
        tp.close()


def read_pdf(pdf, page_no: int) -> str:
    """한 쪽의 글자 정보. 스캔하거나 손으로 쓴 쪽이면 빈 글에 가깝다."""
    page = pdf[page_no]
    try:
        return tidy(reflow(_pdf_lines(page)))
    finally:
        page.close()
