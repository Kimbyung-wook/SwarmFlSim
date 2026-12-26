"""경량 결정론적 Behavior Tree(BT) 및 유한 상태 기계(FSM) 공용 부품 (IMP-AGT-062, DEC-120, PRP-BHV-001).

외부 의존성 없이 순수 Python으로 작성하며, 틱 단위 실행에서 100% 결정론적이다.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any


class Status(Enum):
    SUCCESS = auto()
    FAILURE = auto()
    RUNNING = auto()


class Node:
    """Behavior Tree 기본 노드."""

    def __init__(self, name: str = "") -> None:
        self.name = name or type(self).__name__

    def tick(self, bb: dict[str, Any]) -> Status:
        raise NotImplementedError

    def reset(self) -> None:
        pass


class Condition(Node):
    """블랙보드 조건을 평가해 SUCCESS / FAILURE를 반환한다."""

    def __init__(self, fn: Callable[[dict[str, Any]], bool], name: str = "Condition") -> None:
        super().__init__(name)
        self._fn = fn

    def tick(self, bb: dict[str, Any]) -> Status:
        return Status.SUCCESS if self._fn(bb) else Status.FAILURE


class Action(Node):
    """블랙보드에 행동을 수행하고 Status를 반환한다."""

    def __init__(self, fn: Callable[[dict[str, Any]], Status], name: str = "Action") -> None:
        super().__init__(name)
        self._fn = fn

    def tick(self, bb: dict[str, Any]) -> Status:
        return self._fn(bb)


class Sequence(Node):
    """자식 노드를 왼쪽부터 순서대로 실행한다. 하나라도 FAILURE/RUNNING이면 즉시 반환한다."""

    def __init__(self, children: Sequence[Node], name: str = "Sequence", memory: bool = False) -> None:
        super().__init__(name)
        self.children = list(children)
        self.memory = memory
        self._idx = 0

    def reset(self) -> None:
        self._idx = 0
        for c in self.children:
            c.reset()

    def tick(self, bb: dict[str, Any]) -> Status:
        start = self._idx if self.memory else 0
        for i in range(start, len(self.children)):
            st = self.children[i].tick(bb)
            if st == Status.RUNNING:
                self._idx = i if self.memory else 0
                return Status.RUNNING
            if st == Status.FAILURE:
                self._idx = 0
                return Status.FAILURE
        self._idx = 0
        return Status.SUCCESS


class Selector(Node):
    """자식 노드를 왼쪽부터 시도해 첫 번째 SUCCESS/RUNNING을 반환한다(우선순위 폴백)."""

    def __init__(self, children: Sequence[Node], name: str = "Selector", memory: bool = False) -> None:
        super().__init__(name)
        self.children = list(children)
        self.memory = memory
        self._idx = 0

    def reset(self) -> None:
        self._idx = 0
        for c in self.children:
            c.reset()

    def tick(self, bb: dict[str, Any]) -> Status:
        start = self._idx if self.memory else 0
        for i in range(start, len(self.children)):
            st = self.children[i].tick(bb)
            if st == Status.RUNNING:
                self._idx = i if self.memory else 0
                return Status.RUNNING
            if st == Status.SUCCESS:
                self._idx = 0
                return Status.SUCCESS
        self._idx = 0
        return Status.FAILURE


class Inverter(Node):
    """자식의 SUCCESS/FAILURE를 반전한다. RUNNING은 그대로 둔다."""

    def __init__(self, child: Node, name: str = "Inverter") -> None:
        super().__init__(name)
        self.child = child

    def reset(self) -> None:
        self.child.reset()

    def tick(self, bb: dict[str, Any]) -> Status:
        st = self.child.tick(bb)
        if st == Status.SUCCESS:
            return Status.FAILURE
        if st == Status.FAILURE:
            return Status.SUCCESS
        return Status.RUNNING


class RepeatUntilFail(Node):
    """자식이 FAILURE를 낼 때까지 RUNNING을 유지한다(틱당 1회 평가)."""

    def __init__(self, child: Node, name: str = "RepeatUntilFail") -> None:
        super().__init__(name)
        self.child = child

    def reset(self) -> None:
        self.child.reset()

    def tick(self, bb: dict[str, Any]) -> Status:
        st = self.child.tick(bb)
        return Status.SUCCESS if st == Status.FAILURE else Status.RUNNING


@dataclass
class State:
    """결정론적 FSM 상태."""

    name: str
    on_tick: Callable[[dict[str, Any]], None] | None = None
    on_enter: Callable[[dict[str, Any]], None] | None = None
    on_exit: Callable[[dict[str, Any]], None] | None = None


class FSM:
    """결정론적 유한 상태 기계. 등록된 전이 순서대로 첫 번째 참인 가드를 선택한다."""

    def __init__(self, initial: str) -> None:
        self._states: dict[str, State] = {}
        self._transitions: dict[str, list[tuple[Callable[[dict[str, Any]], bool], str]]] = {}
        self._initial = initial
        self.current: str = initial
        self._entered = False

    def add_state(self, state: State) -> "FSM":
        self._states[state.name] = state
        return self

    def add_transition(self, src: str, dst: str, guard: Callable[[dict[str, Any]], bool]) -> "FSM":
        self._transitions.setdefault(src, []).append((guard, dst))
        return self

    def tick(self, bb: dict[str, Any]) -> str:
        if not self._entered:
            self._entered = True
            st0 = self._states.get(self.current)
            if st0 is not None and st0.on_enter is not None:
                st0.on_enter(bb)
        for guard, dst in self._transitions.get(self.current, ()):
            if guard(bb):
                prev = self._states.get(self.current)
                if prev is not None and prev.on_exit is not None:
                    prev.on_exit(bb)
                self.current = dst
                nxt = self._states.get(dst)
                if nxt is not None and nxt.on_enter is not None:
                    nxt.on_enter(bb)
                break
        cur = self._states.get(self.current)
        if cur is not None and cur.on_tick is not None:
            cur.on_tick(bb)
        return self.current
