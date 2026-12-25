"""방금 읽은 글의 나무를 잠깐 기억한다.

중점을 뽑을 때와 마인드맵을 만들 때 같은 글을 두 번 읽지 않으려고 둔다. 메모리에만 있고, 몇 분 뒤나 서버가 다시 뜨면 사라진다.
"""
import copy
import hashlib
import threading
import time
from collections import OrderedDict
from typing import Callable

from app.services.mindmap.parse import Node

KEEP = 4
KEEP_SEC = 15 * 60


class RecentTrees:
    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._trees: OrderedDict[str, tuple[float, Node]] = OrderedDict()

    def get(self, user_id: int, text: str, file_name: str | None, make: Callable[[], Node]) -> Node:
        key = hashlib.sha256(f"{user_id}\0{file_name}\0{text}".encode("utf-8", "surrogatepass")).hexdigest()
        with self._lock:
            now = self._clock()
            for old in [k for k, (at, _) in self._trees.items() if now - at > KEEP_SEC]:
                del self._trees[old]
            found = self._trees.get(key)
        if found is None:
            found = (self._clock(), make())
            with self._lock:
                self._trees[key] = found
                while len(self._trees) > KEEP:
                    self._trees.popitem(last=False)
        return copy.deepcopy(found[1])  # 이름을 바꾸거나 가지를 접어도 기억한 것은 그대로
