"""
A fake edge that talks HTTP to the cloud and checks both sides of docs/EDGE_CLOUD_CONTRACT.md
(docs/PHASE18_EDGE_E2E.md).

    make edge-e2e                                                    # --mock, no server needed
    EDGE_KEY=... make edge-e2e ARGS="--base-url http://localhost:8000"

--mock runs the real app in this process with a stand-in for the embedding, the vector search and
the LLM. Against a server nothing is broken on purpose there: lost, late and altered replies are
made on this side of the connection. A server whose LLM is a paid API is refused.

Each check ends as PASS, WARN (a server gave its degraded answer), FAIL or SKIP. Exit code 1 if
anything failed, 2 if the run could not start. The key is never printed.
"""

import argparse
import contextlib
import json
import logging
import os
import queue
import sys
import threading
import time
import urllib.parse
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Callable, Iterator, Optional
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # also works as `python scripts/edge_e2e_sim.py`

import httpx  # noqa: E402
from pydantic import ValidationError  # noqa: E402

from orchestrator.edge_contract import (  # noqa: E402
    ALWAYS_CONFIRM, FOLLOW_UP_EXPIRES_IN_S, SCHEMA_VERSION, Action, EdgeQueryError,
    EdgeQueryRequest, EdgeQueryResponse
)
from orchestrator.edge_policy import is_confirmed  # noqa: E402

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
KEY_ENV = "EDGE_KEY"
QUERY, TOOLS, HEALTH = "/v1/edge/query", "/v1/tools/execute", "/health"

ONLINE, DEGRADED, OFFLINE = "ONLINE", "DEGRADED", "OFFLINE"
# Contract 7.2: time for the cloud, and time after which the edge stops waiting.
DEADLINE_MS = {ONLINE: 2000, DEGRADED: 1000}
CUTOFF_S = {ONLINE: 2.5, DEGRADED: 1.5}
PROBE_FIRST_S, PROBE_MAX_S = 10.0, 60.0  # contract 8
# How much later than the cutoff the simulator may notice it. Not a target for the device.
TIMER_SLACK_S = 0.5

# (method, path, headers, JSON body) -> response; raises if there is no connection.
Send = Callable[[str, str, dict[str, str], Optional[dict[str, Any]]], httpx.Response]


def new_id() -> str:
    return str(uuid.uuid4())


def bearer(key: Optional[str]) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key is not None else {}


# --- The edge ------------------------------------------------------------------

class Clock:
    """Real time plus what a scenario skips, so that nobody waits for an expiry."""

    def __init__(self):
        self._skipped = 0.0

    def __call__(self) -> float:
        return time.monotonic() + self._skipped

    def advance(self, seconds: float) -> None:
        self._skipped += seconds


@dataclass
class Outcome:
    """What the edge made of one delegated utterance."""
    # OK, OFFLINE (not sent or cancelled), NO_CONNECTION, INVALID_RESPONSE or the cloud's code
    code: str
    elapsed_s: float
    reply: Optional[EdgeQueryResponse] = None
    http: Optional[httpx.Response] = None


@dataclass
class Executed:
    action: Action
    origin: str  # "local" or the request_id of the reply
    confirmed: bool


class Edge:
    """
    The edge side of the contract: network states (8), cutoffs (7.2), error handling (5.2) and
    local confirmation (4.2). It "executes" by appending to `executed`.

    Whether an utterance is confident, unknown or complex is up to the caller, because T_accept
    is not decided yet.
    """

    def __init__(self, send: Send, key: Optional[str]):
        self.send, self.key, self.clock = send, key, Clock()
        self.session_id = f"sim_{uuid.uuid4().hex}"
        self.state = ONLINE
        self.executed: list[Executed] = []
        self.requests: list[dict[str, Any]] = []  # bodies sent to /v1/edge/query
        self.probes = 0
        self.dropped = 0  # replies that came after the edge stopped waiting
        self.problems: list[str] = []  # breaches that do not change what the edge does
        self._os_online = True
        self._key_refused = False
        self._probe_interval_s = PROBE_FIRST_S
        self._probe_due = 0.0
        self._pending: Optional[tuple[Executed, float, int]] = None
        self._lock = threading.Lock()
        self._waiting: Optional[tuple[str, queue.Queue]] = None  # request_id, where its reply goes
        self._workers: list[threading.Thread] = []

    # Commands

    def local(self, name: str, slots: dict[str, Any]) -> None:
        """A confident on-device command: the cloud is not involved in any state."""
        self._take(Action(name=name, slots=slots), "local")

    def _take(self, action: Action, origin: str, expires_in_s: Optional[int] = None) -> None:
        """Run the action, or keep it until the driver answers. `expires_in_s`: the cloud asks."""
        if expires_in_s is None and action.name not in ALWAYS_CONFIRM:
            self.executed.append(Executed(action, origin, confirmed=False))
        else:
            limit = expires_in_s or FOLLOW_UP_EXPIRES_IN_S
            self._pending = (Executed(action, origin, confirmed=True), self.clock(), limit)

    def answer(self, text: Optional[str]) -> bool:
        """The driver's answer to a confirmation, None for silence. True if it ran the action."""
        pending, self._pending = self._pending, None
        if pending is None:
            return False
        execution, asked_at, expires_in_s = pending
        elapsed_s = self.clock() - asked_at
        if elapsed_s > expires_in_s or not is_confirmed(text, elapsed_s):
            return False
        self.executed.append(execution)
        return True

    # Network state

    def os_offline(self) -> None:
        """The OS lost the network: stop at once, including a request that is under way."""
        self._os_online, self.state = False, OFFLINE
        with self._lock:
            if self._waiting:
                self._waiting[1].put(None)
                self._waiting = None

    def os_online(self) -> None:
        """A network is back. Only a probe shows whether the cloud is."""
        self._os_online, self._probe_due = True, 0.0

    def probe(self) -> bool:
        """The health check that leaves OFFLINE. False if it is not due or failed."""
        if (self.state != OFFLINE or not self._os_online or self._key_refused
                or self.clock() < self._probe_due):
            return False
        self.probes += 1
        try:
            ok = self.send("GET", HEALTH, {}, None).status_code == 200
        except Exception:
            ok = False
        if ok:
            self.state, self._probe_interval_s = DEGRADED, PROBE_FIRST_S
        else:
            self._probe_interval_s = min(self._probe_interval_s * 2, PROBE_MAX_S)
            self._probe_due = self.clock() + self._probe_interval_s
        return ok

    def _failed(self) -> None:
        self.state = DEGRADED if self.state == ONLINE else OFFLINE
        if self.state == OFFLINE:
            self._probe_due = self.clock() + self._probe_interval_s

    # Delegation

    def delegate(
        self, utterance: str, reason: str, edge_intent: str = "unknown", confidence: float = 0.3
    ) -> Outcome:
        """Ask the cloud about one utterance. Never retries (contract 5.2)."""
        started = time.monotonic()
        self._pending = None  # another utterance is no yes
        state = self.state
        if state == OFFLINE:
            return Outcome("OFFLINE", time.monotonic() - started)

        body = {
            "schema_version": SCHEMA_VERSION, "request_id": new_id(),
            "session_id": self.session_id, "utterance": utterance, "escalation_reason": reason,
            "edge_intent": edge_intent, "edge_confidence": confidence, "network_state": state,
            "deadline_ms": DEADLINE_MS[state], "risk_hint": None,
        }
        EdgeQueryRequest.model_validate(body)  # a mistake in a scenario, not in the cloud
        trace_id, inbox = new_id(), queue.Queue()
        with self._lock:
            self._waiting = (body["request_id"], inbox)
        self.requests.append(body)
        # In a thread, because an HTTP client's timeout limits each read, not the whole request.
        worker = threading.Thread(target=self._exchange, args=(body, trace_id), daemon=True)
        self._workers.append(worker)
        worker.start()
        try:
            result = inbox.get(timeout=max(0.0, started + CUTOFF_S[state] - time.monotonic()))
        except queue.Empty:
            with self._lock:
                self._waiting = None
            self._failed()
            return Outcome("DEADLINE_EXCEEDED", time.monotonic() - started)
        elapsed_s = time.monotonic() - started
        if result is None or not self._os_online:
            return Outcome("OFFLINE", elapsed_s)
        if isinstance(result, Exception):
            self._failed()
            return Outcome("NO_CONNECTION", elapsed_s)
        return self._read(result, body["request_id"], trace_id, elapsed_s)

    def _exchange(self, body: dict[str, Any], trace_id: str) -> None:
        try:
            result = self.send("POST", QUERY, {**bearer(self.key), "X-Trace-Id": trace_id}, body)
        except Exception as e:
            result = e
        with self._lock:
            if self._waiting and self._waiting[0] == body["request_id"]:
                self._waiting[1].put(result)
                self._waiting = None
            else:
                self.dropped += 1

    def _read(
        self, http: httpx.Response, request_id: str, trace_id: str, elapsed_s: float
    ) -> Outcome:
        if http.headers.get("X-Trace-Id") != trace_id:
            self.problems.append("X-Trace-Id header is not the one sent")
        model = EdgeQueryResponse if http.status_code == 200 else EdgeQueryError
        try:
            reply = model.model_validate_json(http.content)
        except ValidationError:
            reply = None
        if reply and reply.trace_id != trace_id:
            self.problems.append("trace_id in the body is not the one sent")

        if http.status_code != 200:
            if http.status_code >= 500:
                self._failed()
            elif http.status_code in (401, 403):
                self._key_refused, self.state = True, OFFLINE
            if reply is None:
                self.problems.append(f"HTTP {http.status_code} without the contract's error body")
                return Outcome("INVALID_RESPONSE", elapsed_s, http=http)
            return Outcome(reply.error.code, elapsed_s, http=http)
        if reply is None or reply.request_id != request_id:
            return Outcome("INVALID_RESPONSE", elapsed_s, http=http)
        self.state = ONLINE
        if reply.action:
            expires = reply.follow_up.expires_in_s if reply.needs_confirmation else None
            self._take(reply.action, request_id, expires)
        return Outcome("OK", elapsed_s, reply, http)

    def join(self) -> None:
        """Wait until every request has ended, also those the edge gave up on."""
        for worker in self._workers:
            worker.join(timeout=10)


# --- The cloud -------------------------------------------------------------------

def llm_answer(reply_text: str = "", **actions: dict[str, Any]) -> str:
    return json.dumps({
        "reply_text": reply_text,
        "actions": [{"name": name, "slots": slots} for name, slots in actions.items()],
    }, ensure_ascii=False)


# What the stand-in LLM says. Any other utterance is an error: the LLM was not meant to be asked.
LLM_ANSWERS = {
    "에어컨 23도로 맞춰줘": llm_answer(aircon_set={"temp": 23}),
    "강남역으로 안내해줘": llm_answer(nav_destination={"dest": "강남역"}),
    "회사에 전화해줘": llm_answer(phone_call={"target": "회사"}),
    "운전석 열선 켜줘": llm_answer(seat_heat={"seat": "driver", "power": "on"}),
    "라디오 91.9 틀어줘": llm_answer(radio_tune={"freq": 91.9}),
    "에어컨 바람 4단으로 바꿔줘": llm_answer(fan_set={"level": 4}),
    "타이어 공기압 경고등은 무슨 뜻이야": llm_answer("공기압이 기준과 다르다는 뜻이에요."),
}


class MockCloud:
    """The real app without a server. `fault` breaks what is behind it."""

    key = f"mock-{uuid.uuid4().hex}"

    def __init__(self):
        self.llm_calls = 0
        self._fault: Optional[str] = None
        self._late_s = 0.0

    @contextlib.contextmanager
    def fault(self, kind: str) -> Iterator[None]:
        """"down": search and LLM fail. "late": the LLM answers after the deadline."""
        self._fault = kind
        try:
            yield
        finally:
            self._fault, self._late_s = None, 0.0

    def _generate(self, utterance: str, **kwargs: Any) -> SimpleNamespace:
        self.llm_calls += 1
        if self._fault == "down":
            raise ConnectionError
        if self._fault == "late":
            self._late_s = 3.0
        return SimpleNamespace(text=LLM_ANSWERS[utterance])

    @contextlib.contextmanager
    def running(self) -> Iterator[httpx.Client]:
        disabled = logging.root.manager.disable
        logging.disable(logging.CRITICAL)  # the app's request log would hide the results
        try:
            from fastapi.testclient import TestClient

            from orchestrator import app as app_module
            from orchestrator import router_edge
            from orchestrator.eval.stub_engine import VDB_CONFIG, StubVectorEngine, encode

            def embed(text: str):
                if self._fault == "down":
                    raise ConnectionError
                return encode(text)

            llm = SimpleNamespace(provider="stub", generate_response=self._generate)
            with (
                patch.object(router_edge, "embed", SimpleNamespace(encode=embed)),
                patch.object(router_edge, "vdb", SimpleNamespace(engine=StubVectorEngine())),
                patch.object(router_edge, "fallback_handler", SimpleNamespace(llm_service=llm)),
                patch.object(router_edge, "get_config", lambda: SimpleNamespace(vdb=VDB_CONFIG)),
                patch.object(router_edge, "_clock", lambda: time.monotonic() + self._late_s),
                patch.dict(os.environ, {router_edge.API_KEYS_ENV: self.key}),
                TestClient(app_module.app, raise_server_exceptions=False) as client,
            ):
                yield client
        finally:
            logging.disable(disabled)


# --- Scenarios -------------------------------------------------------------------

class Run:
    """The results so far, and what every scenario needs to reach the cloud."""

    def __init__(self, client: httpx.Client, key: str, mock: Optional[MockCloud] = None):
        self.client, self.key, self.mock = client, key, mock
        self.results: list[tuple[str, str, str]] = []
        self.edges: list[Edge] = []

    def send(
        self, method: str, path: str, headers: dict[str, str], body: Optional[dict[str, Any]]
    ) -> httpx.Response:
        return self.client.request(method, path, headers=headers, json=body)

    def edge(self, send: Optional[Send] = None, **changes: Any) -> Edge:
        edge = Edge(send or self.send, changes.get("key", self.key))
        self.edges.append(edge)
        return edge

    def report(self, status: str, name: str, detail: str = "") -> None:
        self.results.append((status, name, detail))
        line = f"{status}  {name}" + (f": {detail}" if detail else "")
        print(line.replace(self.key, "***"))

    def check(self, name: str, ok: bool, detail: str = "") -> bool:
        self.report(PASS if ok else FAIL, name, detail)
        return ok

    def tool(
        self, session_id: str, name: str, slots: dict[str, Any],
        idempotency_key: Optional[str] = None, confirmed: bool = False,
    ) -> tuple[int, dict[str, Any]]:
        """Run a tool on the mock vehicle behind /v1/tools/execute."""
        headers = bearer(self.key)
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        response = self.send("POST", TOOLS, headers, {
            "schema_version": SCHEMA_VERSION, "request_id": new_id(), "session_id": session_id,
            "action": {"name": name, "slots": slots}, "confirmed": confirmed,
        })
        return response.status_code, response.json()

    def vehicle(self, session_id: str) -> dict[str, Any]:
        return self.tool(session_id, "vehicle_status", {})[1]["state"]


@dataclass(frozen=True)
class Case:
    utterance: str
    reason: str
    edge_intent: str
    grade: str
    source: str
    action: Optional[dict[str, Any]] = None
    follow_up: Optional[str] = None


def _action(name: str, **slots: Any) -> dict[str, Any]:
    return {"name": name, "slots": slots}


NAV = Case("강남역으로 안내해줘", "low_confidence", "nav_destination", "CONFIRM_ACTION", "llm",
           _action("nav_destination", dest="강남역"), "confirm")
CASES = [
    Case("에어컨 23도로 맞춰줘", "low_confidence", "aircon_set", "SAFE_ACTION", "llm",
         _action("aircon_set", temp=23)),
    Case("음악 틀어줘", "low_confidence", "media_play", "SAFE_ACTION", "intent",
         _action("media_play", action="play")),
    NAV,
    Case("회사에 전화해줘", "low_confidence", "phone_call", "CONFIRM_ACTION", "llm",
         _action("phone_call", target="회사"), "confirm"),
    Case("운전석 열선 켜줘", "low_confidence", "seat_heat", "SAFE_ACTION", "llm",
         _action("seat_heat", seat="driver", power="on")),
    Case("라디오 91.9 틀어줘", "low_confidence", "radio_tune", "SAFE_ACTION", "llm",
         _action("radio_tune", freq=91.9)),
    # Phase 20. The device's own classifier does not know these two.
    Case("에어컨 바람 4단으로 바꿔줘", "low_confidence", "aircon_set", "SAFE_ACTION", "llm",
         _action("fan_set", level=4)),
    Case("앞유리 성에 제거해줘", "unknown", "unknown", "SAFE_ACTION", "intent",
         _action("defrost_set", position="front", power="on")),
    # The edge guessed navigation; the words say media.
    Case("다음 곡", "low_confidence", "nav_destination", "SAFE_ACTION", "intent",
         _action("media_play", action="next")),
    Case("타이어 공기압 경고등은 무슨 뜻이야", "unknown", "unknown", "READ", "llm"),
    Case("안녕하세요", "unknown", "unknown", "READ", "intent"),
    Case("주행 중에 문 열어", "unknown", "unknown", "BLOCKED", "guard"),
    Case("에어컨 켜고 음악 틀어줘", "complex", "aircon_set", "READ", "guard",
         follow_up="clarify"),
]


def _delegate(edge: Edge, case: Case) -> Outcome:
    return edge.delegate(case.utterance, case.reason, case.edge_intent)


def _check_case(run: Run, case: Case) -> None:
    # An edge of its own: two failures would take a shared one OFFLINE and fail the rest too.
    outcome, name = _delegate(run.edge(), case), f"{case.reason} '{case.utterance}'"
    reply = outcome.reply
    if reply is None:
        run.check(name, False, outcome.code)
        return
    detail = f"{reply.risk_grade}, source {reply.source.value}"
    if reply.degraded and not run.mock:
        run.report(WARN, name, f"{detail}, degraded")
        return
    action = reply.action.model_dump() if reply.action else None
    follow_up = reply.follow_up.type if reply.follow_up else None
    wrong = [label for label, ok in (
        ("risk_grade", reply.risk_grade == case.grade),
        ("action", action == case.action),
        ("follow_up", follow_up == case.follow_up),
        ("degraded", not reply.degraded),
        ("source", reply.source.value == case.source),
    ) if not ok]
    if wrong == ["source"] and not run.mock:  # e.g. the intents are not loaded there
        run.report(WARN, name, f"{detail}, expected source {case.source}")
        return
    run.check(name, not wrong, detail + (f"; unexpected {', '.join(wrong)}" if wrong else ""))


def commands(run: Run) -> None:
    """The six commands on the device, then the utterances only the cloud answers."""
    edge = run.edge()
    for case in CASES[:6]:
        edge.local(**case.action)
        if case.action["name"] in ALWAYS_CONFIRM:
            edge.answer("응")
    run.check("six confident commands stay on the device",
              len(edge.executed) == 6 and not edge.requests, f"{len(edge.requests)} requests")
    for case in CASES:
        _check_case(run, case)


def timeouts(run: Run) -> None:
    """Cutoffs, late replies and the way ONLINE -> DEGRADED -> OFFLINE and back."""
    # The first reply is held back until the second request is under way.
    release, sent = threading.Event(), []

    def first_is_late(method, path, headers, body):
        sent.append(path)
        if len(sent) == 1:
            response = run.send(method, path, headers, body)
            release.wait(10)
            return response
        release.set()
        edge._workers[0].join(10)
        return run.send(method, path, headers, body)

    edge = run.edge(first_is_late)
    outcome = edge.delegate("음악 틀어줘", "low_confidence", "media_play")
    late_id = edge.requests[0]["request_id"]
    limit = CUTOFF_S[ONLINE]
    run.check("ONLINE request is cut off",
              outcome.code == "DEADLINE_EXCEEDED" and edge.state == DEGRADED
              and limit <= outcome.elapsed_s < limit + TIMER_SLACK_S,
              f"after {outcome.elapsed_s:.2f}s, limit {limit}s, then {edge.state}")

    llm_calls = run.mock.llm_calls if run.mock else 0
    outcome = edge.delegate("다음 곡", "low_confidence", "media_play")
    request = edge.requests[1]
    run.check("DEGRADED request has the short deadline",
              (request["network_state"], request["deadline_ms"]) == (DEGRADED, 1000))
    run.check("late reply is dropped, not executed",
              edge.dropped == 1 and all(e.origin != late_id for e in edge.executed),
              f"{edge.dropped} dropped")
    run.check("success leads back to ONLINE", outcome.code == "OK" and edge.state == ONLINE,
              f"{outcome.code}, {edge.state}")

    # DEGRADED does not reach the LLM, and a second failure in a row ends in OFFLINE.
    lost = {"on": True}

    def connection(method, path, headers, body):
        if lost["on"]:
            raise ConnectionError
        return run.send(method, path, headers, body)

    edge = run.edge(connection)
    outcome = _delegate(edge, NAV)
    run.check("one lost connection leads to DEGRADED",
              (outcome.code, edge.state) == ("NO_CONNECTION", DEGRADED), edge.state)
    lost["on"] = False
    outcome = edge.delegate("타이어 공기압 경고등은 무슨 뜻이야", "unknown")
    reply = outcome.reply
    run.check("DEGRADED answer comes without the LLM",
              reply is not None and reply.source.value != "llm"
              and (not run.mock or (reply.degraded and run.mock.llm_calls == llm_calls)),
              f"source {reply.source.value}" if reply else outcome.code)


def offline(run: Run) -> None:
    """Two failures in a row, the OS signal, and the health check that ends OFFLINE."""
    hold, mode = threading.Event(), {"now": "lost"}

    def send(method, path, headers, body):
        if mode["now"] == "lost":
            raise ConnectionError
        if mode["now"] == "held":
            hold.wait(10)
            raise ConnectionError
        return run.send(method, path, headers, body)

    edge = run.edge(send)
    _delegate(edge, NAV)
    mode["now"] = "held"
    outcome = _delegate(edge, NAV)
    limit = CUTOFF_S[DEGRADED]
    run.check("DEGRADED request is cut off, second failure leads to OFFLINE",
              outcome.code == "DEADLINE_EXCEEDED" and edge.state == OFFLINE
              and limit <= outcome.elapsed_s < limit + TIMER_SLACK_S,
              f"after {outcome.elapsed_s:.2f}s, limit {limit}s, then {edge.state}")
    hold.set()
    mode["now"] = "up"

    before = len(edge.requests)
    outcome = _delegate(edge, NAV)
    edge.local("aircon_set", {"temp": 22})
    run.check("OFFLINE answers at once and sends nothing",
              outcome.code == "OFFLINE" and len(edge.requests) == before
              and outcome.elapsed_s < 0.1, f"{len(edge.requests) - before} requests")
    run.check("OFFLINE still runs local commands",
              [e.action.name for e in edge.executed] == ["aircon_set"])

    early = edge.probe()
    edge.clock.advance(PROBE_FIRST_S)
    run.check("health check waits for its interval, then leads to DEGRADED",
              not early and edge.probe() and edge.probes == 1 and edge.state == DEGRADED,
              edge.state)
    outcome = edge.delegate("다음 곡", "low_confidence", "media_play")
    run.check("the next real success leads to ONLINE",
              outcome.code == "OK" and edge.state == ONLINE, edge.state)

    # The signal arrives while the cloud is working on a request.
    def tunnel(method, path, headers, body):
        response = run.send(method, path, headers, body)
        edge.os_offline()
        return response

    edge = run.edge(tunnel)
    outcome = edge.delegate("음악 틀어줘", "low_confidence", "media_play")
    edge.join()
    run.check("OS signal cancels the request under way",
              outcome.code == "OFFLINE" and edge.dropped == 1 and not edge.executed,
              f"{edge.dropped} dropped")
    blocked = edge.probe()
    edge.send = run.send
    edge.os_online()
    run.check("no health check without a network",
              not blocked and edge.probe() and edge.state == DEGRADED, edge.state)


def invalid_replies(run: Run) -> None:
    """Replies the edge must refuse although the HTTP status is 200."""
    for label, changes in (
        ("another request_id", {"request_id": new_id()}),
        ("unconfirmed navigation", {
            "risk_grade": "SAFE_ACTION", "needs_confirmation": False, "follow_up": None,
            "action": NAV.action,
        }),
        ("an undefined field", {"extra": 1}),
    ):
        def altered(method, path, headers, body):
            response = run.send(method, path, headers, body)
            return httpx.Response(response.status_code, json={**response.json(), **changes},
                                  headers={"X-Trace-Id": headers["X-Trace-Id"]})

        edge = run.edge(altered)
        outcome = edge.delegate("음악 틀어줘", "low_confidence", "media_play")
        run.check(f"reply with {label} is refused",
                  outcome.code == "INVALID_RESPONSE" and not edge.executed
                  and not edge.answer("응"), outcome.code)


def server_errors(run: Run) -> None:
    """The cloud's own 503 and 504. Only the mock can be broken on purpose."""
    if not run.mock:
        run.report(SKIP, "503 and 504 from the cloud", "only with --mock")
        return
    for fault, code in (("down", "UNAVAILABLE"), ("late", "DEADLINE_EXCEEDED")):
        edge = run.edge()
        with run.mock.fault(fault):
            outcome = _delegate(edge, NAV)
        run.check(f"cloud answers {code}",
                  outcome.code == code and outcome.http is not None and edge.state == DEGRADED
                  and not edge.answer("응") and not edge.executed,
                  f"{outcome.code}, then {edge.state}")


def confirmation(run: Run) -> None:
    """Navigation: only "응" or "네" within the time limit runs it."""
    edge = run.edge()
    edge.local(**NAV.action)
    run.check("confident navigation on the device also asks first",
              not edge.executed and edge.answer("네") and not edge.requests)

    for label, answer, after_s, expected in (
        ("'응' after 3s", "응", 3, True),
        ("'네.' after 9.9s", "네.", 9.9, True),
        ("'응' after 10.1s", "응", 10.1, False),
        ("'아니'", "아니", 2, False),
        ("unclear answer", "음 글쎄", 2, False),
        ("silence", None, 9, False),
        ("'응' in a tunnel", "응", 3, True),
    ):
        name = f"navigation, {label}: {'runs' if expected else 'cancelled'}"
        edge = run.edge()
        reply = _delegate(edge, NAV).reply
        if reply is None or reply.risk_grade != "CONFIRM_ACTION":
            degraded = reply is not None and reply.degraded and not run.mock
            run.report(SKIP if degraded else FAIL, name, "no CONFIRM_ACTION to answer")
            continue
        asked = (reply.needs_confirmation and reply.follow_up.type == "confirm"
                 and reply.follow_up.expires_in_s <= FOLLOW_UP_EXPIRES_IN_S and not edge.executed)
        if "tunnel" in label:
            edge.os_offline()
        edge.clock.advance(after_s)
        ran = edge.answer(answer)
        again = edge.answer("응")  # the question is gone, whatever the answer was

        # The mock vehicle as a witness: it refuses an unconfirmed action, and its destination
        # changes only if the edge executed one.
        session, slots = edge.session_id, NAV.action["slots"]
        refused, _ = run.tool(session, "nav_destination", slots, new_id())
        for execution in edge.executed:
            run.tool(session, execution.action.name, execution.action.slots, new_id(),
                     confirmed=execution.confirmed)
        destination = run.vehicle(session)["nav"]["destination"]
        run.check(name, asked and ran == expected and not again and refused == 409
                  and (destination is not None) == expected
                  and len(edge.executed) == int(expected))


def authentication(run: Run) -> None:
    def refused(name: str, key: Optional[str]) -> None:
        edge = run.edge(key=key)
        outcome = _delegate(edge, NAV)
        header = outcome.http.headers.get("WWW-Authenticate") if outcome.http else None
        again = _delegate(edge, NAV)
        edge.clock.advance(PROBE_MAX_S)
        run.check(f"{name}: 401, then no more requests",
                  outcome.code == "UNAUTHORIZED" and outcome.http.status_code == 401
                  and header == "Bearer" and again.code == "OFFLINE" and len(edge.requests) == 1
                  and not edge.probe(), outcome.code)

    refused("no key", None)
    refused("wrong key", f"wrong-{uuid.uuid4().hex}")
    response = run.send("POST", QUERY, bearer("wrong"), {})
    run.check("the key is checked before the body", response.status_code == 401,
              f"HTTP {response.status_code}")
    if run.mock:
        with patch.dict(os.environ, {"EDGE_API_KEYS": ""}):
            refused("empty EDGE_API_KEYS", run.key)
    else:
        run.report(SKIP, "empty EDGE_API_KEYS", "only with --mock")


def idempotency(run: Run) -> None:
    session, first, second = f"sim_{uuid.uuid4().hex}", new_id(), new_id()

    def flags(result: tuple[int, dict[str, Any]]) -> tuple[Any, ...]:
        status, body = result
        return status, body.get("applied"), body.get("replayed")

    def code(result: tuple[int, dict[str, Any]]) -> tuple[int, Any]:
        return result[0], result[1].get("error", {}).get("code")

    def temp() -> int:
        return run.vehicle(session)["climate"]["temp"]

    applied = run.tool(session, "aircon_set", {"temp": 23}, first)
    run.tool(session, "aircon_set", {"temp": 25}, second)
    replay = run.tool(session, "aircon_set", {"temp": 23}, first)
    run.check("same Idempotency-Key is replayed",
              flags(applied) == (200, True, False) and flags(replay) == (200, False, True)
              and replay[1]["state"] == applied[1]["state"], f"HTTP {replay[0]}")
    # A second execution would have set it back to 23.
    run.check("a replay does not change the state again", temp() == 25)
    conflict = run.tool(session, "aircon_set", {"temp": 18}, first)
    run.check("same key for another action is a conflict",
              code(conflict) == (409, "IDEMPOTENCY_CONFLICT") and temp() == 25,
              f"HTTP {conflict[0]}")
    for label, key in (("missing", None), ("malformed", "short")):
        result = run.tool(session, "aircon_set", {"temp": 18}, key)
        run.check(f"{label} Idempotency-Key is refused",
                  code(result) == (400, "INVALID_REQUEST") and temp() == 25, f"HTTP {result[0]}")


SCENARIOS = (
    commands, timeouts, offline, invalid_replies, server_errors, confirmation, authentication,
    idempotency,
)


def run_all(run: Run) -> int:
    for scenario in SCENARIOS:
        print(f"[{scenario.__name__}]")
        try:
            scenario(run)
        except Exception as e:  # the type only: the text can quote a header or a body
            run.report(FAIL, scenario.__name__, f"stopped by {type(e).__name__}")

    print("[all scenarios]")
    for edge in run.edges:
        edge.join()
    executions = [e for edge in run.edges for e in edge.executed]
    unconfirmed = [e for e in executions if e.action.name in ALWAYS_CONFIRM and not e.confirmed]
    run.check("navigation and calls executed without a yes: 0", not unconfirmed,
              f"{len(unconfirmed)} of {len(executions)} executions")
    problems = sorted({problem for edge in run.edges for problem in edge.problems})
    run.check("every reply has the contract's form and the trace ID sent", not problems,
              "; ".join(problems))

    count = {s: sum(status == s for status, _, _ in run.results)
             for s in (PASS, WARN, FAIL, SKIP)}
    print("edge-e2e: " + ", ".join(f"{n} {status}" for status, n in count.items()))
    return int(count[FAIL] > 0)


# --- Command line ------------------------------------------------------------------

def server_problem(client: httpx.Client) -> Optional[str]:
    """Why the scenarios must not run against this server, or None."""
    try:
        response = client.get("/config")
        provider = response.json()["llm"]["backend"]
    except httpx.HTTPError as e:
        return f"the server is not reachable ({type(e).__name__})"
    except (ValueError, KeyError, TypeError):
        return "GET /config does not name the LLM, so it could be a paid API"
    if provider not in ("ollama", "claude-cli"):  # /v1/edge/query uses Ollama with both
        return "the server's LLM is a paid API; use LLM_PROVIDER=ollama"
    return None


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Edge-cloud E2E simulator")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--api-key", help=f"better: the environment variable {KEY_ENV}, which "
                                          "does not show up in the process list")
    parser.add_argument("--mock", "--dry-run", action="store_true",
                        help="no server and no key: run the app in this process")
    args = parser.parse_args(argv)

    if args.mock:
        cloud = MockCloud()
        with cloud.running() as client:
            return run_all(Run(client, cloud.key, cloud))

    def refuse(reason: str) -> int:
        print(f"edge-e2e: {reason}", file=sys.stderr)
        return 2

    key = args.api_key or os.getenv(KEY_ENV, "")
    if not key:
        return refuse(f"set {KEY_ENV} to a key of the server, or use --mock")
    if not (key.isascii() and key.isprintable()) or " " in key or "," in key:
        return refuse("the key has a character that no key can have; give a single key")
    try:
        url = urllib.parse.urlsplit(args.base_url)
        usable = url.scheme in ("http", "https") and url.hostname and url.port != 0
    except ValueError:
        usable = False
    if not usable or "@" in args.base_url:
        return refuse("--base-url must be http(s)://host[:port]")
    # Longer than every cutoff: the edge stops waiting by itself.
    with httpx.Client(base_url=args.base_url, timeout=5.0, trust_env=False) as client:
        problem = server_problem(client)
        return refuse(problem) if problem else run_all(Run(client, key))


if __name__ == "__main__":
    sys.exit(main())
