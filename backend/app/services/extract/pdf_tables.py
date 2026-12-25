"""PDF 한 쪽에 그어진 선으로 표를 찾는다. PDF에는 표라는 정보가 없고 선과 글자만 있다."""
import ctypes
from dataclasses import dataclass, field

NEAR = 3.0  # 이만큼(포인트) 떨어진 선은 같은 선으로 본다
MAX_POINTS = 20_000  # 그림이 많은 쪽은 표 찾기를 건너뛴다

Span = tuple[float, float]


@dataclass
class Table:
    left: float
    right: float
    rows: list[float]  # 가로줄 높이, 위에서 아래로
    cols: list[list[float]]  # 줄마다 칸을 나누는 세로줄 자리 (양 끝 빼고)
    cells: dict[tuple[int, int], list[str]] = field(default_factory=dict)

    def row_at(self, x: float, y: float) -> int | None:
        if not self.left - NEAR <= x <= self.right + NEAR:
            return None
        return next((i for i, (a, b) in enumerate(zip(self.rows, self.rows[1:])) if b <= y <= a), None)

    def cell_at(self, x: float, y: float) -> tuple[int, int] | None:
        row = self.row_at(x, y)
        return None if row is None else (row, sum(c < x for c in self.cols[row]))


def _edges(page) -> tuple[list[tuple[float, Span]], list[tuple[float, Span]]]:
    """(가로선 [(y, x구간)], 세로선 [(x, y구간)]). 네모를 칠한 테두리도 선으로 본다."""
    import pypdfium2.raw as c

    across: list[tuple[float, Span]] = []
    down: list[tuple[float, Span]] = []
    seen = 0
    x, y, m = ctypes.c_float(), ctypes.c_float(), c.FS_MATRIX()
    for i in range(c.FPDFPage_CountObjects(page)):
        obj = c.FPDFPage_GetObject(page, i)
        if c.FPDFPageObj_GetType(obj) != c.FPDF_PAGEOBJ_PATH:
            continue
        n = c.FPDFPath_CountSegments(obj)
        seen += max(n, 0)
        if seen > MAX_POINTS:
            return [], []
        if not c.FPDFPageObj_GetMatrix(obj, m):
            continue
        first = last = None
        for k in range(n):
            seg = c.FPDFPath_GetPathSegment(obj, k)
            c.FPDFPathSegment_GetPoint(seg, x, y)
            at = (m.a * x.value + m.c * y.value + m.e, m.b * x.value + m.d * y.value + m.f)
            kind = c.FPDFPathSegment_GetType(seg)
            pairs = []
            if kind == c.FPDF_SEGMENT_MOVETO:
                first = at
            elif kind == c.FPDF_SEGMENT_LINETO and last is not None:
                pairs.append((last, at))
            if c.FPDFPathSegment_GetClose(seg) and first is not None:
                pairs.append((at, first))
            for (x0, y0), (x1, y1) in pairs:
                if abs(y0 - y1) < 0.5 and abs(x0 - x1) > NEAR:
                    across.append(((y0 + y1) / 2, (min(x0, x1), max(x0, x1))))
                elif abs(x0 - x1) < 0.5 and abs(y0 - y1) > NEAR:
                    down.append(((x0 + x1) / 2, (min(y0, y1), max(y0, y1))))
            last = at
    return across, down


def _merge(lines: list[tuple[float, Span]]) -> list[tuple[float, list[Span]]]:
    """같은 자리의 선 토막을 잇는다. 칸마다 따로 그은 테두리가 한 줄이 된다."""
    groups: list[tuple[float, list[Span]]] = []
    for at, span in sorted(lines):
        if groups and at - groups[-1][0] <= NEAR:
            groups[-1][1].append(span)
        else:
            groups.append((at, [span]))
    out = []
    for at, spans in groups:
        joined: list[Span] = []
        for a, b in sorted(spans):
            if joined and a - joined[-1][1] <= NEAR:
                joined[-1] = (joined[-1][0], max(joined[-1][1], b))
            else:
                joined.append((a, b))
        out.append((at, joined))
    return out


def find_tables(page, boxes: list[tuple[float, float, float, float]]) -> list[Table]:
    """줄이 둘, 칸이 둘 넘는 표들. boxes는 쪽에 보이는 글자들의 자리 (세로줄이 없는 표의 칸을 나눌 때 쓴다)."""
    across, down = _edges(page)
    columns = _merge(down)
    grids: list[tuple[Span, list[float]]] = []  # 양 끝이 같은 가로줄끼리
    for y, spans in reversed(_merge(across)):
        for span in spans:
            grid = next((g for g in grids if abs(g[0][0] - span[0]) <= 2 * NEAR and abs(g[0][1] - span[1]) <= 2 * NEAR), None)
            if grid:
                grid[1].append(y)
            else:
                grids.append((span, [y]))
    out = []
    for (left, right), rows in grids:
        inside = [b for b in boxes if left <= (b[0] + b[2]) / 2 <= right and rows[-1] <= (b[1] + b[3]) / 2 <= rows[0]]
        if len(rows) < 3 or not inside:
            continue
        cols = [
            [x for x, spans in columns if left + 2 * NEAR < x < right - 2 * NEAR
             and any(a <= bottom + NEAR and b >= top - NEAR for a, b in spans)]
            for top, bottom in zip(rows, rows[1:])
        ]
        ruled = any(cols)
        if not ruled:
            cols = [_gutters([b for b in inside if low <= (b[1] + b[3]) / 2 <= high]) for high, low in zip(rows, rows[1:])]
        # 폭이 같은 두 표 사이의 줄글까지 한 표로 보지 않게, 칸이 없는 줄에서 나눈다
        start = 0
        for end in range(len(cols) + 1):
            if end < len(cols) and cols[end]:
                continue
            if ruled and end - start >= 2:
                out.append(Table(left, right, rows[start : end + 1], cols[start:end]))
            elif not ruled:
                for a, b, shared in _split(rows, start, end, inside):
                    out.append(Table(left, right, rows[a : b + 1], [shared] * (b - a)))
            start = end + 1
    for t in out:
        _add_head(t, boxes)
    return out


def _within(boxes, top: float, bottom: float):
    return [b for b in boxes if bottom <= (b[1] + b[3]) / 2 <= top]


def _clearer(counts: list[int], whole: int) -> bool:
    return min(counts) >= whole and max(counts) > whole


def _split(rows: list[float], start: int, end: int, boxes) -> list[tuple[int, int, list[float]]]:
    """[시작, 끝, 칸 자리] 목록. 폭이 같은 두 표가 이어져 있으면 그 사이의 글(소제목 등)에서 칸이 흐트러지므로 거기서 나눈다."""
    if end - start < 2:
        return []

    def shared(a: int, b: int) -> list[float]:
        found = _within(boxes, rows[a], rows[b])
        return _gutters(found) if b - a >= 2 and found else []

    whole = shared(start, end)
    best, at = (0, 0), None
    for k in range(start, end):
        sides = [(b - a, len(shared(a, b))) for a, b in ((start, k), (k + 1, end))]
        # 이미 칸이 나뉘면, 이 줄을 뺀 양쪽(한 줄뿐인 쪽은 빼고)에서 칸이 더 뚜렷해질 때만 나눈다
        if whole and (max(size for size, _ in sides) < 3 or not _clearer([n for size, n in sides if size >= 2], len(whole))):
            continue
        score = (sum(size for size, n in sides if n), sum(n for _, n in sides))
        if score > best:
            best, at = score, k
    if at is None:
        return [(start, end, whole)] if whole else []
    return _split(rows, start, at, boxes) + _split(rows, at + 1, end, boxes)


def _add_head(t: Table, boxes) -> None:
    """맨 윗줄 위에 선 없이 놓인 머리글("항목 | 내용")을 표의 첫 줄로 넣는다."""
    first = _within(boxes, t.rows[0], t.rows[1])
    if not first:
        return
    height = sorted(b[3] - b[1] for b in first)[len(first) // 2]
    near = [b for b in _within(boxes, t.rows[0] + 3 * height, t.rows[0]) if t.left - NEAR <= b[0] and b[2] <= t.right + NEAR]
    if not near:
        return
    low = min(b[1] for b in near)
    line = [b for b in near if (b[1] + b[3]) / 2 <= low + 1.2 * height]
    edges = [t.left, *t.cols[0], t.right]
    filled = [[b for b in line if x0 <= (b[0] + b[2]) / 2 <= x1] for x0, x1 in zip(edges, edges[1:])]
    if sum(map(bool, filled)) < 2 or len(line) != sum(map(len, filled)):
        return
    used = [(min(b[0] for b in c), max(b[2] for b in c)) for c in filled if c]
    if all(b[0] - a[1] > height for a, b in zip(used, used[1:])):
        t.rows.insert(0, max(b[3] for b in line) + 1)
        t.cols.insert(0, t.cols[0])


def _gutters(boxes: list[tuple[float, float, float, float]]) -> list[float]:
    """모든 줄에서 비어 있는 세로 틈의 가운데."""
    height = sorted(b[3] - b[1] for b in boxes)[len(boxes) // 2]
    out, end = [], None
    for a, b in sorted((b[0], b[2]) for b in boxes):
        if end is not None and a - end > height:
            out.append((a + end) / 2)
        end = b if end is None else max(end, b)
    return out
