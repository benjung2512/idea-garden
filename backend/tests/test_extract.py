"""파일 → 글: 문서 읽기, 줄 잇기, 손글씨 줄 배치, 올리기 API. 음성·손글씨 모델은 CI에 없어 여기서 돌리지 않는다."""
import time
import zipfile

import pytest

from app.services.extract import ExtractError, kind_of
from app.services.extract.documents import decode, read_docx, open_pdf, read_hwpx, read_pdf, reflow, join_pages

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def docx(path, body, styles=""):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{body}</w:body></w:document>")
        z.writestr("word/styles.xml", f"<w:styles {W}>{styles}</w:styles>")
    return path


def p(text, ppr=""):
    return f"<w:p><w:pPr>{ppr}</w:pPr><w:r><w:t>{text}</w:t></w:r></w:p>"


CHAT_BODY = (
    p("나의 말:") + p("자취방 빨래가 고민이야")
    + p("ChatGPT의 말:") + p("보관 공간", '<w:pStyle w:val="3"/>')
    + p("중간 지대 만들기", '<w:numPr><w:ilvl w:val="0"/></w:numPr>') + p("의자 대신 걸이", '<w:numPr><w:ilvl w:val="1"/></w:numPr>')
)
KO_STYLE = '<w:style w:styleId="3"><w:name w:val="heading 3"/></w:style>'


def test_docx_keeps_speakers_headings_lists(tmp_path):
    text = read_docx(docx(tmp_path / "a.docx", CHAT_BODY, KO_STYLE))
    assert text == (
        "나의 말:\n\n자취방 빨래가 고민이야\n\nChatGPT의 말:\n\n### 보관 공간\n\n- 중간 지대 만들기\n  - 의자 대신 걸이"
    )


def test_docx_text_feeds_mindmap_speakers(tmp_path):
    from app.services.mindmap.parse import split_turns

    _, turns = split_turns(read_docx(docx(tmp_path / "a.docx", CHAT_BODY, KO_STYLE)))
    assert [t.who for t in turns] == ["me", "ai"]


def test_docx_skips_deleted_text(tmp_path):
    body = "<w:p><w:r><w:t>남은 글</w:t></w:r><w:del><w:r><w:t>지운 글</w:t></w:r></w:del></w:p>"
    assert read_docx(docx(tmp_path / "a.docx", body)) == "남은 글"


def test_broken_zip_has_friendly_error(tmp_path):
    f = tmp_path / "a.docx"
    f.write_bytes(b"not a zip")
    with pytest.raises(ExtractError):
        read_docx(f)


def test_hwpx_paragraphs_and_table(tmp_path):
    ns = 'xmlns:hp="http://www.hancom.co.kr/hwpml/2011/paragraph"'
    f = tmp_path / "a.hwpx"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr(
            "Contents/section0.xml",
            f"<sec {ns}><hp:p><hp:run><hp:t>첫 문단</hp:t></hp:run></hp:p>"
            f"<hp:p><hp:run><hp:t>표 앞</hp:t><hp:tbl><hp:p><hp:run><hp:t>칸 하나</hp:t></hp:run></hp:p></hp:tbl></hp:run></hp:p></sec>",
        )
    assert read_hwpx(f) == "첫 문단\n\n표 앞\n\n칸 하나"


def pdf_bytes(lines):
    """(글, x, y)를 Helvetica로 찍은 가장 작은 PDF."""
    stream = "BT /F1 12 Tf " + " ".join(f"1 0 0 1 {x} {y} Tm ({t}) Tj" for t, x, y in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
    return (out + f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF").encode()


def test_pdf_joins_wrapped_lines_and_splits_paragraphs(tmp_path):
    f = tmp_path / "a.pdf"
    f.write_bytes(pdf_bytes([("User: where do I put clothes worn", 20, 260), ("only once at home", 20, 245), ("ChatGPT: Try a middle zone.", 20, 200)]))
    assert read_pdf(open_pdf(f), 0) == "User: where do I put clothes worn only once at home\n\nChatGPT: Try a middle zone."


def test_pdf_ignores_text_outside_page_and_splits_blocks(tmp_path):
    """피그마 PDF: 화면 밖 글은 빼고, 옆 덩어리로 넘어가면 문단을 나눈다."""
    f = tmp_path / "a.pdf"
    f.write_bytes(pdf_bytes([("hidden frame", -900, 260), ("left note", 20, 260), ("second line", 20, 245), ("right note", 180, 260)]))
    assert read_pdf(open_pdf(f), 0) == "left note\nsecond line\n\nright note"


def test_scanned_pdf_without_model_says_why(client, auth, settings):
    client.app.state.app_state.extract.model_dir = settings.extract_model_dir / "none"
    r = client.post("/api/extract", params={"name": "a.pdf"}, content=pdf_bytes([]), headers=auth).json()
    out = wait(client, auth, r["id"])
    assert out["status"] == "failed" and "스캔" in out["error"]


def test_pages_with_only_a_repeated_header_do_not_crash():
    from app.services.extract.documents import join_pages

    assert join_pages(["회의록", "회의록\n첫 안건", "회의록", "회의록\n둘째 안건"]) == "첫 안건\n\n둘째 안건"


def fake_reader(monkeypatch, tmp_path):
    """모델 없이 쪽수 제한만 본다."""
    import sys
    import types

    mod = types.ModuleType("app.services.extract.handwriting")
    mod.MAX_SIDE = 100
    pages = iter(range(100))  # 쪽마다 다른 글이어야 머리말로 보고 지우지 않는다
    mod.Reader = lambda models: types.SimpleNamespace(read=lambda img: (f"손글씨 {chr(0xAC00 + 29 * next(pages))}", []))
    monkeypatch.setitem(sys.modules, mod.__name__, mod)
    (tmp_path / "handwriting").mkdir()
    (tmp_path / "handwriting" / "rec.onnx").touch()


def blank_pdf(path, pages):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument.new()
    for _ in range(pages):
        pdf.new_page(100, 100)
    pdf.save(path)
    return path


@pytest.mark.parametrize("pages,read", [(30, 30), (33, 30)])
def test_scanned_pages_up_to_30(tmp_path, monkeypatch, pages, read):
    from app.services.extract import worker

    fake_reader(monkeypatch, tmp_path)
    text, _, note, scanned = worker.read_pdf(blank_pdf(tmp_path / "a.pdf", pages), tmp_path, lambda p: None)
    assert text.count("손글씨") == read and scanned
    assert (note is None) == (pages == read)
    assert note is None or (f"{pages}쪽" in note and f"{read}쪽" in note)


def test_slow_server_returns_what_it_read(tmp_path, monkeypatch):
    from app.services.extract import worker

    fake_reader(monkeypatch, tmp_path)
    monkeypatch.setattr(worker, "MAX_SCAN_SEC", -1)
    text, _, note, _ = worker.read_pdf(blank_pdf(tmp_path / "a.pdf", 5), tmp_path, lambda p: None)
    assert text.count("손글씨") == 1 and "1쪽만" in note


def test_pdf_may_be_larger_than_other_documents():
    from app.services.extract import MB, max_bytes

    assert max_bytes("a.PDF") >= 60 * MB > max_bytes("a.docx")


def test_reflow_keeps_short_lines_and_list_items():
    assert reflow([("우유", 50, 0), ("계란", 52, 0.3), ("종이 끝까지 꽉 차게 쓴 줄이", 300, 0.3), ("이어진 말", 80, 0.3), ("- 목록", 290, 0.3)]) == (
        "우유\n계란\n종이 끝까지 꽉 차게 쓴 줄이 이어진 말\n- 목록"
    )


def test_decode_old_korean_file():
    assert decode("빨래 고민".encode("cp949")) == "빨래 고민"
    assert decode("빨래 고민".encode("utf-16")) == "빨래 고민"


def test_kind_of():
    assert [kind_of(n) for n in ("a.TXT", "b.docx", "c.m4a", "d.JPG")] == ["text", "document", "audio", "handwriting"]
    for n in ("a.hwp", "a.heic", "a.exe", "noext"):
        with pytest.raises(ExtractError):
            kind_of(n)


# ---------------- API ----------------
def wait(client, auth, job_id):
    for _ in range(100):
        r = client.get(f"/api/extract/{job_id}", headers=auth).json()
        if r["status"] in ("done", "failed"):
            return r
        time.sleep(0.1)
    raise AssertionError("끝나지 않음")


def test_upload_docx_end_to_end(client, auth, tmp_path):
    raw = docx(tmp_path / "a.docx", CHAT_BODY, KO_STYLE).read_bytes()
    r = client.post("/api/extract", params={"name": "../빨래 대화.docx"}, content=raw, headers=auth)
    assert r.status_code == 202, r.text
    out = wait(client, auth, r.json()["id"])
    assert out["status"] == "done" and out["file_name"] == "빨래 대화.docx" and "보관 공간" in out["text"]
    m = client.post("/api/mindmaps/from-text", json={"text": out["text"], "file_name": out["file_name"]}, headers=auth)
    assert m.status_code == 200, m.text
    assert client.delete(f"/api/extract/{out['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/extract/{out['id']}", headers=auth).status_code == 404


def test_other_user_cannot_read(client, auth):
    r = client.post("/api/extract", params={"name": "a.txt"}, content="비밀 메모".encode(), headers=auth).json()
    wait(client, auth, r["id"])
    other = client.post("/api/auth/login", json={"invite_code": "TEST", "nickname": "남", "consent_ai_transfer": True}).json()
    h = {"Authorization": f"Bearer {other['token']}"}
    assert client.get(f"/api/extract/{r['id']}", headers=h).status_code == 404


def test_broken_file_reports_reason_and_leaves_nothing(client, auth, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    r = client.post("/api/extract", params={"name": "a.pdf"}, content=b"broken", headers=auth).json()
    out = wait(client, auth, r["id"])
    assert out["status"] == "failed" and "PDF" in out["error"]
    assert not list(tmp_path.glob("extract-*"))


def test_upload_limits(client, auth, monkeypatch, tmp_path):
    from app.services import extract

    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    monkeypatch.setitem(extract.MAX_BYTES, "text", 10)
    post = lambda name, data: client.post("/api/extract", params={"name": name}, content=data, headers=auth)  # noqa: E731
    assert post("a.txt", b"x" * 11).status_code == 413
    assert post("a.txt", b"").status_code == 400
    assert post("a.exe", b"x").status_code == 415
    assert client.post("/api/extract", params={"name": "a.txt"}, content=b"x").status_code == 401
    assert not list(tmp_path.glob("extract-*"))


def test_kinds_without_model_are_off(client, auth, settings):
    client.app.state.app_state.extract.model_dir = settings.extract_model_dir / "none"
    assert client.get("/api/extract/options", headers=auth).json() == {"audio": False, "handwriting": False}
    assert client.post("/api/extract", params={"name": "a.m4a"}, content=b"x", headers=auth).status_code == 503


# ---------------- 표 ----------------
def test_docx_table_is_read_by_rows(tmp_path):
    def cell(t):
        return f"<w:tc><w:p><w:r><w:t>{t}</w:t></w:r></w:p></w:tc>"

    rows = "".join(f"<w:tr>{cell(a)}{cell(b)}</w:tr>" for a, b in [("항목", "내용"), ("수익 모델", "월 이용료")])
    box = f"<w:tbl><w:tr>{cell('한 칸짜리 상자')}</w:tr></w:tbl>"
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    f = tmp_path / "a.docx"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body><w:tbl>{rows}</w:tbl>{box}</w:body></w:document>")
    assert read_docx(f) == "| 항목 | 내용 |\n| 수익 모델 | 월 이용료 |\n\n한 칸짜리 상자"


def test_hwpx_table_is_read_by_rows(tmp_path):
    def cell(t):
        return f"<hp:tc><hp:subList><hp:p><hp:run><hp:t>{t}</hp:t></hp:run></hp:p></hp:subList></hp:tc>"

    rows = "".join(f"<hp:tr>{cell(a)}{cell(b)}</hp:tr>" for a, b in [("항목", "내용"), ("수익 모델", "월 이용료")])
    f = tmp_path / "a.hwpx"
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("Contents/section0.xml", f'<hs:sec xmlns:hs="s" xmlns:hp="p"><hp:p><hp:run><hp:t>앞 글</hp:t><hp:tbl>{rows}</hp:tbl></hp:run></hp:p></hs:sec>')
    assert read_hwpx(f) == "앞 글\n\n| 항목 | 내용 |\n| 수익 모델 | 월 이용료 |"


def drawn_pdf(path, ops):
    """영문 글자와 선만 있는 한 쪽짜리 PDF."""
    body = "\n".join(ops).encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 400] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, start=1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at)
    path.write_bytes(out + b"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % xref)


def put(x, y, text, size=10):
    return f"BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET"


@pytest.mark.parametrize("upright", [True, False], ids=["세로줄 있음", "가로줄만"])
def test_pdf_table_and_big_titles(tmp_path, upright):
    lines = [f"40 {y} m 360 {y} l S" for y in (340, 320, 280, 260)]
    if upright:
        lines += [f"{x} 340 m {x} 260 l S" for x in (40, 140, 360)]
    f = tmp_path / "a.pdf"
    drawn_pdf(f, [
        *lines, put(40, 360, "Shop summary", 16),
        put(50, 326, "Item"), put(150, 326, "Content"),
        put(50, 296, "Revenue"), put(150, 304, "Monthly fee paid by"), put(150, 290, "nearby cafes"),
        put(50, 266, "Name"), put(150, 266, "Dawn bakery"),
        put(40, 230, "The shop opens before the first bus and closes at noon."),
    ])
    assert read_pdf(open_pdf(f), 0) == (
        "## Shop summary\n\n| Item | Content |\n| Revenue | Monthly fee paid by nearby cafes |\n| Name | Dawn bakery |\n\n"
        "The shop opens before the first bus and closes at noon."
    )


def test_pdf_rules_between_paragraphs_are_not_a_table(tmp_path):
    f = tmp_path / "a.pdf"
    drawn_pdf(f, [*(f"40 {y} m 360 {y} l S" for y in (340, 300, 260)), put(40, 315, "First part of the note."), put(40, 275, "Second part of the note.")])
    assert "|" not in read_pdf(open_pdf(f), 0)


def test_pdf_head_above_rules_and_two_tables_of_same_width(tmp_path):
    """머리글이 선 위에 있고, 폭이 같은 표 둘 사이에 소제목이 있는 쪽."""
    f = tmp_path / "a.pdf"
    ops = [put(40, 222, "Things that can go wrong here", 14)]
    for top, a, b, c in ((330, "Item", "Content", ""), (190, "Risk", "Effect", "Answer")):
        ops += [f"40 {y} m 360 {y} l S" for y in (top, top - 25, top - 50, top - 75)]
        rows = [(a, b, c), *((f"{a} {n}", f"{b} number {n}", c and f"{c} {n}") for n in "xyz")]
        ops += [put(x, top + 6 - 25 * i, t) for i, row in enumerate(rows) for x, t in zip((50, 150, 270), row) if t]
    ops.insert(12, ops.pop(0))  # 첫 표 다음에 그린다
    ops += [put(40, 60, "A closing line that is plain text on this page.")]
    drawn_pdf(f, ops)
    text = read_pdf(open_pdf(f), 0)
    assert "| Item | Content |\n| Item x | Content number x |" in text
    assert "Things that can go wrong here\n\n| Risk | Effect | Answer |\n| Risk x | Effect number x | Answer x |" in text


def test_pdf_lead_lines_figures_and_footnotes(tmp_path):
    f = tmp_path / "a.pdf"
    drawn_pdf(f, [
        put(40, 360, "Bakery plan", 20), put(40, 330, "We bake at dawn and sell to", 12), put(40, 314, "people on the first bus.", 12),
        put(40, 280, "7.25%", 20), put(40, 260, "of all visitors come before seven"), put(188, 264, "1", 6),
        put(40, 230, "The shop opens early and closes at noon every single day."),
    ])
    text = read_pdf(open_pdf(f), 0)
    assert text.startswith("# Bakery plan\n\nWe bake at dawn") and text.count("#") == 1
    assert "\n7.25%\n" in text and "before seven\n" in text


def test_pages_lose_running_lines_and_cover_becomes_title():
    pages = ["빵집 계획서\n\n새벽에 여는 가게\n\n2026년 12월"]
    pages += [f"# {i}. 장\n\n본문 {i}\n\n빵집 계획서 | {i}. 장 {i + 1}" for i in range(1, 5)]
    text = join_pages(pages)
    assert text.startswith("# 빵집 계획서\n\n새벽에 여는 가게 · 2026년 12월\n\n## 1. 장\n\n본문 1\n\n## 2. 장") and "|" not in text
    assert join_pages(["첫 쪽 2024", "둘째 쪽 7"]) == "첫 쪽 2024\n\n둘째 쪽 7"


def test_long_speech_is_cut_at_the_quietest_spot():
    np = pytest.importorskip("numpy")
    from app.services.extract.speech import RATE, _split

    pcm = np.full(50 * RATE, 5000, np.int16)
    pcm[15 * RATE : 15 * RATE + RATE // 2] = 10  # 15초쯤에 잠깐 조용하다
    spans = _split(pcm, [(0, 3 * RATE), (4 * RATE, 50 * RATE)])
    assert spans[0] == (0, 3 * RATE)  # 짧은 구간은 그대로
    assert 15 <= spans[1][1] / RATE <= 15.5
    assert all(b - a <= 20 * RATE for a, b in spans)
    assert spans[1][0] == 4 * RATE and spans[-1][1] == 50 * RATE
    assert all(x[1] == y[0] for x, y in zip(spans[1:], spans[2:]))  # 빠지는 소리가 없다
