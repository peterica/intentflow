"""
What the words of an utterance ask for, read with fixed rules.

edge_disambiguation.question_action compares a proposed action with these answers. An
unclear utterance is read the strict way, because the only consequence is a question:
several commands rather than one, and a value that was not asked for rather than a guess.
"""

import re
from typing import Optional, Union

# --- Several commands ------------------------------------------------------------

# A command followed by another one: "켜고 ...", "안내하면서 ...", "틀어 주고 ...", "끈 다음 ...".
# Only verbs of controls: "신나고 조용한 노래" and "운전하면서 들을 노래" are one command.
_THEN = r"(?:고(?:\s*나서|서)?|으?면서|으?며)"
_JOINED = re.compile(
    r"(?:(?:켜|끄|틀|멈추|맞추|돌리|바꾸|올리|내리|높이|낮추|줄이|키우|넘기|걸|끊|열|닫|닦|들|듣|"
    r"(?:안내|전화|통화|연결|재생|정지|중지|설정|조정|조절|변경|해제|작동)\s*하|(?:로|\d도)\s*하|"
    r"(?:켜|꺼|틀어|멈춰|맞춰|돌려|바꿔|올려|내려|높여|낮춰|줄여|키워|넘겨|걸어|열어|닫아|들려|해)\s*(?:주|놓|두))" + _THEN +
    r"|가고(?=\s)"
    r"|(?:켠|끈|튼|멈춘|맞춘|돌린|바꾼|올린|내린|높인|낮춘|건|준|(?:안내|전화|통화|연결|재생|정지|중지|설정|조정|조절|변경|해제|로)\s*한)\s*(?:다음|뒤|후)(?:에)?(?=\s)"
    # Two complete requests: "켜줘. 재즈도 틀어줘".
    r"|(?:줘|주세요)요?(?=[\s.,!?]+\S.*(?:줘|주세요|줄래|꺼|켜|틀어)요?[\s.,!?~]*$)"
    r"|\S\s*(?:그리고|그\s?다음에?|그러고))"
    # "듣고 싶어", "켜고 있어" and "틀고요" do not start another command.
    r"(?!\s*(?:싶|있|계시|요[\s.,!?~]*$))(?=[\s.,!?]*[^\s.,!?~])"
)
_SINO = "영공일이삼사오육칠팔구십백"
_NUMBER_WORD = rf"(?:\d+|[{_SINO}]+|(?:열|스물|스무|서른)\s*(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉)?)"
# aircon_set holds both: "에어컨 켜고 22도로 맞춰줘".
_ON_AND_TEMPERATURE = re.compile(
    rf"(?:켜고(?:\s*나서|서)?|(?:켜|틀어)\s*주고|틀고|켜줘[.,]?(?:\s*그리고)?)\s*(?=(?:온도\S*\s*)?{_NUMBER_WORD}\s*도(?:로|루|에|\s|$))"
)

_TIME_LIMIT = re.compile(rf"{_NUMBER_WORD}\s*(?:시간|시|분)(?:\s*반)?\s*까지|(?<=[도때끝])까지|(?:지금|이제|여태)까지")
# The control that each group of words names. A radio and music share one, because
# "라디오에서 음악 틀어줘" is one command.
_CONTROLS = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in {
    "aircon": r"에어\s?[컨콘]|냉방|난방|(?<!시트)(?<!시트\s)(?<!좌석\s)히터|(?<!열선\s)(?<!시트\s)온도"
              r"|풍량|송풍|바람\s*세기",
    "defrost": r"성에|서리\s*제거|김\s*서림|디프로스트|(?:앞|뒷|뒤)\s?유리\s*열\s?선",
    "audio": r"라디오|주파수|채널|방송(?!국)|(?<![a-z])fm|에프엠"
             r"|(?:음악|노래|뮤직|재즈|클래식|발라드|팝송|힙합|트로트|(?:다음|이전|한)\s?곡|(?<![가-힣])곡).*(?:틀|재생|들려|들으|듣|켜|꺼|끄|멈|정지|중지|중단|넘[겨기])"
             # Without a word for music: "재생 중지", "일시정지". Not "에어컨 일시정지".
             r"|재생\s*(?:을|를|좀|만)?\s*(?:일시\s*)?(?:정지|중지|중단|멈|꺼|끄|그만|해|시켜)"
             r"|(?<![컨콘선썬내을를])(?<![컨콘선썬내을를]\s)일시\s*(?:정지|중지)",
    "seat": r"열\s?[선썬]|엉뜨|(?:시트|좌석)\s*(?:히터|난방)",
    "phone": r"(?:전화|통화)\s*(?:를|도|좀)?\s*(?:걸|해|하(?!는|게|다)|연결)",
    "navigation": r"안내(?!\s*방송)|경로|목적지|길\s*찾|가는\s*길|[가-힣]까지"
                  r"|(?<!노래)(?<!곡으)(?<!다음으)(?<!이전으)로\s*(?:가(?=줘|자|고|는|요|\s|$|[.,!?])|출발|데려)",
    "other": r"창문|[선썬]루프|와이퍼|트렁크|비상등|실내등|전조등|조명|볼륨|블루투스",
}.items()}
_SEATS = [re.compile(rf"{seat}(?!\s*(?:은|는)?\s*말고)") for seat in ("운전석", "(?:조수|보조)석")]


# A verb that asks for something. "재생 중지" and "작동을 꺼 줘" are one request.
_REQUEST_VERB = re.compile(
    r"(?<!시)켜|켠|켤|꺼|끄|끌|틀|튼|맞춰|맞추|맞출|돌려|돌리|바꿔|바꾸|올려|올리|내려|내리|높여|낮춰|낮추|멈춰|멈추"
    r"|들려|들을|들으|듣|넘겨|넘기|정지|중지|설정|조정|조절|변경"
    r"|(?:재생|작동)(?!\s*(?:을|를|좀)?\s*(?:켜|꺼|끄|정지|중지|멈))"
)
_RADIO_NAMED = re.compile(r"라디오|주파수|채널|(?<![a-z])fm|에프엠", re.IGNORECASE)
_MUSIC_NAMED = re.compile(r"음악|노래|뮤직|재즈|클래식(?!\s*(?:fm|에프엠|방송))|발라드|팝송|힙합|트로트|(?<![가-힣])곡", re.IGNORECASE)


def _requests(text: str) -> int:
    """How many things the verbs ask for. What plays already ("재생하던 음악") is none."""
    return len(_REQUEST_VERB.findall(_MEDIA_ASIDE.sub(" ", text)))


# A complete request at the start of a clause: "틀어 ", "꺼줘, ". Not "틀어 놓은 노래" or "켜 볼까".
_CLAUSE_REQUEST = re.compile(
    r"(?P<verb>틀어|켜|꺼|끄자|넘겨|건너\s*뛰어|멈춰|맞춰|돌려|바꿔|올려|내려|높여|낮춰|들려|"
    r"(?:재생|일시\s*정지|정지|중지|설정|조정|조절|변경)\s*해)"
    r"(?:\s*(?:줘|주세요|줄래|봐))?요?(?=[\s.,!?])(?!\s*(?:놓|놨|둔|둘|뒀|두|있|본|볼|보|주|달|가면|가지))[\s.,!?]+"
)
_REQUEST_KINDS = [(kind, re.compile(pattern)) for kind, pattern in (
    ("skip", r"넘겨|넘기|건너\s*뛰"),
    ("off", r"꺼|끄|끌|멈|정지|중지"),
    ("on", r"켜(?!져|졌)|켤|틀|들려|재생|듣고\s*싶"),
    ("set", r"맞춰|맞추|돌려|돌리|바꿔|바꾸|올려|올리|내려|내리|높여|낮춰|낮추|설정|조정|조절|변경"),
)]


def _request_kind(text: str) -> Optional[str]:
    return next((kind for kind, pattern in _REQUEST_KINDS if pattern.search(text)), None)


def two_requests(utterance: str, name: str, slots: dict) -> bool:
    """
    True if two different requests for one control follow each other without a connective:
    "음악 틀어 다음 곡으로 넘겨줘".

    Unlike `_requests` this is safe without "complex": a request that is repeated, that
    describes what is there ("안 켜져 있네 켜줘") or that one action covers ("에어컨 켜
    22도로 맞춰줘") does not count, nor do two verbs in a row ("바꿔 틀어줘"), unless one
    of them stops something ("넘겨 일시정지해줘").
    """
    if name not in ("aircon_set", "media_play", "radio_tune", "seat_heat", "fan_set", "defrost_set"):
        return False
    text = _MEDIA_ASIDE.sub(" ", utterance)
    for match in _CLAUSE_REQUEST.finditer(text):
        rest = text[match.end():]
        kinds = {_request_kind(match["verb"]), _request_kind(rest)}
        if None in kinds or len(kinds) < 2:
            continue
        if "off" not in kinds and _REQUEST_VERB.match(rest):
            continue
        if kinds == {"on", "set"} and ("temp" in slots or name in ("radio_tune", "fan_set")):
            continue  # the value implies that it is on
        return True
    return False


def several_commands(utterance: str, name: str, slots: dict) -> bool:
    """True if the action (name, slots) can only be a part of what the utterance asks for."""
    text = utterance
    if name == "aircon_set" and "temp" in slots:
        text = _ON_AND_TEMPERATURE.sub(" ", text)
    if _JOINED.search(text):
        return True
    if name == "seat_heat" and (
        all(seat.search(text) for seat in _SEATS) or re.search(r"양쪽|둘\s*다", text)
    ):
        return True
    # One control, but two requests: "음악 틀어 라디오 91.9로 맞춰줘".
    if name in ("media_play", "radio_tune") and (
        _RADIO_NAMED.search(text) and _MUSIC_NAMED.search(text) and _requests(text) > 1
    ):
        return True
    if two_requests(utterance, name, slots):
        return True
    if name == "fan_set" and requested_numbers(text, "temp"):  # "22도에 바람 3단계로"
        return True
    if name == "defrost_set":  # the heating wires of the rear glass are not those of a seat
        text = _GLASS_WIRES.sub(" ", text)
    # A place or a person can be called after a control: "에어컨 수리점으로 안내해줘".
    for key in ("dest", "target"):
        if slots.get(key):
            text = text.replace(slots[key], " ")
    text = _TIME_LIMIT.sub(" ", text)
    named = {control for control, pattern in _CONTROLS.items() if pattern.search(text)}
    named.add({
        "aircon_set": "aircon", "media_play": "audio", "radio_tune": "audio",
        "seat_heat": "seat", "phone_call": "phone", "nav_destination": "navigation",
        "fan_set": "aircon", "defrost_set": "defrost",
    }[name])
    return len(named) > 1


def seat_to_fill(utterance: str, power: object) -> Optional[str]:
    """
    The seat for a proposal without a valid one, or None if the driver has to be asked.

    With the seat the action runs without a confirmation. So the whole utterance has to be
    one plain command with the proposed power: "켜지 마" or "켜줘 아니 됐어" is none.
    """
    named = [name for name, seat in zip(("driver", "passenger"), _SEATS) if seat.search(utterance)]
    asked = {"on": _ON.search(utterance) or re.search(r"작동", utterance), "off": _OFF.search(utterance)}
    if len(named) != 1 or not isinstance(power, str) or not asked.get(power):
        return None
    if not single_command(utterance, "seat_heat", {"seat": named[0], "power": power}):
        return None
    return named[0]


# "회사에 전화해줘", "삼촌한테 전화 좀 걸어줘". Not "저녁에", "3시에": those say when.
_TARGET = re.compile(
    r"^\s*(?P<target>[가-힣A-Za-z0-9]+(?:\s[가-힣A-Za-z0-9]+)?)(?:에게|한테|께|에)\s*(?:전화|통화)"
    r"\s*(?:를|도|좀|한\s?통)?\s*(?:걸|해|하|연결|부탁)(?!지)"
)
_NO_TARGET = re.compile(
    r"누구|아무|어디|거기|여기|저기|[시분초일월년]$|(?:아침|점심|저녁|오전|오후|밤|새벽|낮|나중|이따|다음|이번|전|후|뒤|중간|때|시\s*반)$"
    r"|지금|바로|빨리|다시|말고|있다가|주말|평일"
)


# When to call, or how: "내일 엄마한테", "3시에 엄마한테". It is no part of the name.
_CALL_ASIDE = re.compile(
    r"^\s*(?:(?:오늘|내일|모레|지금|이제|당장|바로|빨리|얼른|다시|혹시|일단|이따가?|있다가|나중에|주말에|평일에"
    r"|(?:(?:오늘|내일|모레)\s*)?(?:아침|점심|저녁|오전|오후|밤|새벽|낮)(?:에|(?=\s*\d))"
    r"|(?:\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|열한|열두)\s*(?:시간|시|분)(?:\s*반)?(?:\s*(?:뒤|후))?에)[\s,]+)+"
)


def call_target(utterance: str) -> Optional[str]:
    """Whom a plain request for a call names, or None if that is not clear."""
    match = _TARGET.search(_CALL_ASIDE.sub("", utterance))
    if match is None or _NO_TARGET.search(match["target"]):
        return None
    return match["target"]


# --- Refused requests -------------------------------------------------------------

_STEM = r"(?:켜|끄|틀|멈추|맞추|돌리|바꾸|올리|내리|높이|낮추|줄이|키우|넘기|건너뛰|걸|하|가|주|놓|두|듣|시키|보내)"
# Only verbs of controls, so that "길이 막히면 곤란하니까 음악 틀어줘" stays a command.
_UNWELCOME = (
    r"(?:(?:켜|끄|틀|멈추|맞추|돌리|바꾸|올리|내리|높이|낮추|줄이|키우|넘기|들으|끊|"
    r"(?:켜|꺼|틀어|멈춰|맞춰|돌려|바꿔|올려|내려|넘겨|들려|해)\s*(?:주|놓으|두)|켜지|꺼지|나오|"
    r"(?:안내|전화|통화|연결|재생|정지|중지|설정|조정|조절|변경|작동)\s*(?:을|를)?\s*(?:하|되|시키))면"
    r"|(?:켜|끄|트|멈추|돌리|바꾸|넘기|듣|(?:안내|재생|정지|중지|작동)\s*(?:하|되))는\s*(?:건|거는|것은|게))"
    r"\s*(?:(?:좀|조금|너무|정말|진짜|많이|아주|매우|오히려|내가|제가)\s*)*"
    r"(?:곤란|난감|난처|싫|별로|불편|거슬|짜증|큰일|민폐|방해|부담|안\s*좋|좋지\s*(?:않|못))"
)
# The request itself is refused or taken back, whatever the action: "켜지 마", "켜면 안 돼",
# "안 켜도 돼", "켤 필요 없어", "켜줘 아니 됐어", "안내 취소해줘".
_REFUSED = re.compile(
    rf"{_STEM}지(?:는|도|를)?\s*(?:마(?=세|셔|시|요|라|[\s.,!?~]|$)|말(?!고)|않)"
    r"|(?:면|건|거는|것은)\s*안\s*(?:돼|되|된|됨)"
    # Not "차 안 온도", "안내" or the state "안 켜져 있네".
    r"|(?<![가-힣])(?<!차\s)(?<!실내\s)[안못]\s*(?:(?:켜|꺼|틀어)(?!져|졌|진|지)|(?:맞춰|돌려|바꿔|올려|낮춰|넘겨|걸어|해|가)도)"
    r"|[켤틀끌할출릴길갈걸]\s*필요(?:는|가|도)?\s*없"
    r"|(?:켜|끄|틀|듣|가|하)기\s*싫(?!은\s)"
    # After a complete request only: "25도 아니 22도로" and "아니 다음 곡" go on with one.
    r"|(?:줘|주세요|줄래|꺼|켜|틀어|해)요?[\s.,!?]+아니"
    r"|(?:아니야?|이제|이젠|그냥)[\s.,]*됐|\s됐(?:어|다|네|거든|습니다)요?[\s.,!?~]*$"
    r"|(?<!정지)(?<!정지\s)(?<!정지를\s)취소(?!\s*(?:없이|(?:하지\s*)?말고))|그만\s?둬|그만두|관둬|냅둬|내버려"
    # "틀어서는 안 돼", "재생 금지", "틀어줘 그냥 없던 걸로". Not "시끄러워서 안 돼 꺼줘" or
    # "아까 없던 걸로 틀어줘".
    r"|(?:켜|꺼|틀어|맞춰|돌려|바꿔|올려|내려|높여|낮춰|넘겨|걸어|해|가)(?:서는|선)\s*안\s*(?:돼|된다|됩니다|됨)요?[\s.,!?~]*$"
    r"|금지(?:야|예요|입니다)?[\s.,!?~]*$"
    # What would happen is unwelcome: "재생하면 곤란해", "켜는 건 별로야".
    rf"|{_UNWELCOME}"
    r"|(?:줘|주세요|줄래|꺼|켜|틀어|해)요?[\s.,!?]+(?:아니\s*)?(?:그냥\s*)?없던\s*(?:걸|거|것으|일|얘기|이야기)로"
)
# What is over before the command starts: "이제 됐어 음악 틀어줘", "약속 취소됐어 집으로 안내해줘".
_SETTLED = re.compile(
    r"^(?P<before>.*?)(?:(?:아니야?|이제|이젠|그냥)[\s.,]*됐|취소\s*(?:됐|돼|되|했))[^\s.,!?]*[\s.,!?]+(?P<command>.+)$"
)
_COMMAND_END = re.compile(r"(?:줘|주세요|줄래|켜|꺼|틀어|해|가|자)요?[\s.,!?~]*$")
# The part "X지 말고" refuses X only: "끄지 말고 계속 틀어줘", "켜지 말고 꺼줘".
_NOT_ON = re.compile(r"(?:켜|틀)지\s*말고|그만\s*(?:켜|틀)|필요(?:는|가|도)?\s*없")
_NOT_OFF = re.compile(r"(?:끄|멈추|(?:정지|중지)\s*하)지\s*말고")
# "열선은 필요 없어" may mean "do not turn it on" as well as "turn it off". With "꺼줘" it is clear.
_NOT_NEEDED = re.compile(r"필요(?:는|가|도)?\s*없")
_OFF_WORD = re.compile(r"꺼|끄|끌|멈|정지|중지|중단|스톱|그만|종료")


def _without_settled(text: str, name: str, slots: dict, turned: Optional[str]) -> str:
    """
    The text without an opening that takes nothing back: "이제 됐어 음악 틀어줘".

    Unchanged unless the opening asks for nothing, does not name what the action is about,
    and a complete command for this action follows. "음악 이제 됐어 꺼줘" may name it.
    """
    match = _SETTLED.search(text)
    if match is None or not _COMMAND_END.search(match["command"]):
        return text
    before, command = match["before"], match["command"]
    if _REQUEST_VERB.search(before) or re.search(rf"안내|전화|통화|줘|주세요|줄래|{_NAME}", before):
        return text
    named = [_MUSIC_NAMED, _RADIO_NAMED, *_SEATS, *_CONTROLS.values()]
    if turned != "off" and any(pattern.search(before) for pattern in named):
        return text
    if name == "media_play":
        fits = slots.get("action") in (media_actions(command) or ())
    elif turned:
        fits = bool((_ON if turned == "on" else _OFF).search(command))
    else:
        fits = bool(_REQUEST_VERB.search(command) or re.search(rf"안내|전화|통화|{_NAME}", command))
    return command if fits else text


_NAME = "\0"  # stands for a place, a person or a station, which may contain any word


def request_refused(utterance: str, name: str, slots: dict) -> bool:
    """True if the utterance refuses or takes back the action (name, slots)."""
    text = utterance
    for key in ("dest", "target", "station"):
        if slots.get(key):
            text = text.replace(slots[key], f" {_NAME} ")
    turned = slots.get("power") or {"play": "on", "pause": "off", "stop": "off"}.get(slots.get("action"))
    text = _without_settled(text, name, slots, turned).replace(f" {_NAME} ", " ")
    if _REFUSED.search(text):
        return True
    if turned == "off" and _NOT_NEEDED.search(text) and not _OFF_WORD.search(text):
        return True
    return bool(turned == "on" and _NOT_ON.search(text) or turned == "off" and _NOT_OFF.search(text))


# --- Media -----------------------------------------------------------------------

# Words about the music that is there, or not wanted: "재생 중인 노래", "아까 멈춘 노래",
# "이 노래 말고", "끄지 말고". They are not the request.
_MEDIA_ASIDE = re.compile(
    r"(?:일시\s*)?(?:재생|정지|중지)\s*(?:중인|중이던|되고\s*있는|된|되는|되던|한|했던|하던|해\s*(?:둔|놓은|놨던))(?=\s)"
    r"|(?:듣|틀|나오|멈추|끄|켜)(?:던|고\s*있(?:는|던))(?=\s)"
    r"|(?:들었던|틀었던|나온|나오는|멈춘|끈|튼|켠|꺼진|꺼져\s*있는|멈춰\s*있는|틀어\s*(?:둔|놓은|놨던))(?=\s)"
    r"|(?:끄|멈추|틀|켜|넘기|건너뛰|(?:정지|중지|재생|취소)\s*하)지\s*말고|취소\s*(?:없이|말고)"
    # Which music, not a refusal: "듣기 싫은 노래", "안 들어 본 노래".
    r"|(?:듣기\s*)?싫은(?=\s)|(?<![가-힣])[안못]\s*(?:들어\s*(?:본|봤던)|들은|들었던|듣는|듣던|틀었던|튼)(?=\s)"
    r"|(?:(?:다음|이전|앞|이|그|지금)\s*)?(?:곡|노래|음악|거|것|꺼|건)\s*말고"
)
_MEDIA_REFUSED = re.compile(
    rf"지\s*(?:마|말|않)|싫|(?<![가-힣])[안못]\s*(?:틀|켜|들|듣|꺼|끄|멈)|{_UNWELCOME}"
)
# The verb names a case and not a request: "재생하면 어떻게 돼". Unlike "틀어주면 좋겠어".
_MEDIA_CONDITION = re.compile(
    r"(?:재생\s*(?:을|를)?\s*(?:하|되|시키)|틀|켜|들으|(?:틀어|켜|재생해|들려)\s*(?:주|놓으|두))면(?!서)"
    r"\s*(?!(?:참|정말|더|너무)?\s*(?:좋겠|좋을|돼|된다|됩니다|고맙|감사|어때|어떨까|안\s*(?:될까|되나|돼요?\s*\?)))"
)
_TRACK = r"\s*(?:(?:의\s*)?(?:곡|노래|음악|꼭|트랙|거|것|꺼|걸로)|(?:으로|로)?\s*(?:넘|가(?=줘|자|\s)|돌|틀|재생|들려|좀|$|[.,!?]))"
_NEXT = re.compile(rf"다음{_TRACK}|넘겨|넘어가|스킵|건너\s*뛰")
_PREVIOUS = re.compile(rf"(?:이전|직전|바로\s*전|(?<![가-힣])전|지난){_TRACK}|(?<![가-힣])앞\s*(?:곡|노래|음악)|(?:곡|노래|음악)(?:으)?로\s*되?돌아가")
# The first match decides. The first action is the usual reading, the others fit as well:
# "멈춰줘" may be a stop or a pause.
_MEDIA_ACTIONS = [(re.compile(pattern), actions) for pattern, actions in (
    (r"정지\s*(?:를|을|좀)?\s*(?:풀|해제|취소)", ("play",)),
    (r"일시\s*(?:정지|중지)|(?:잠깐|잠시)\s*(?:만\s*)?(?:멈|정지|중지)", ("pause",)),
    (r"(?:잠깐|잠시)\s*(?:만\s*)?(?:꺼|끄)", ("stop", "pause")),
    (r"꺼(?!\s*(?:틀|재생|들려|로|야|[를을]))|(?<![시미])끄|(?<!조)그만|종료", ("stop",)),
    (r"정지|중지|중단|멈춰|멈추|스톱", ("stop", "pause")),
    (r"(?:다른|딴)\s*(?:곡|노래|음악|거|것|꺼|걸로)|(?:곡|노래|음악)\s*(?:을|를|좀)?\s*바꿔", ("next", "play")),
    (r"틀|튤|재생|재개|들려|들으|듣|켜|켤|플레이", ("play",)),
)]


_MEDIA_RETRACTED = re.compile(r"(?<![가-힣])아니|안\s*(?:돼|되|된|됨)|필요\s*없|됐어|(?<!정지)(?<!정지\s)(?<!정지를\s)취소")


def media_retracted(utterance: str) -> bool:
    """True if a part of the utterance takes a request back: "틀어줘 아니 됐어"."""
    return _MEDIA_RETRACTED.search(_MEDIA_ASIDE.sub(" ", utterance)) is not None


def media_only_supposed(utterance: str) -> bool:
    """
    True if playing is only spoken of as a case: "음악 재생하면 졸려".

    Such words must not turn another proposal into `play`. A request elsewhere in the
    utterance ("음악 틀면 졸리니까 꺼줘") is read as usual.
    """
    text = _MEDIA_ASIDE.sub(" ", utterance)
    rest = _MEDIA_CONDITION.sub(" ", text)
    return rest != text and not media_actions(rest)


def media_actions(utterance: str) -> Optional[tuple[str, ...]]:
    """
    The media_play actions that fit the words, the most likely one first.

    Empty if the utterance has no word for an action, None if its words contradict each
    other or refuse the action ("노래 끄지 마").
    """
    text = _MEDIA_ASIDE.sub(" ", utterance)
    if _MEDIA_REFUSED.search(text):
        return None
    following, previous = _NEXT.search(text), _PREVIOUS.search(text)
    if previous:  # "이전 곡으로 넘겨줘" is no `next`
        return None if re.search(rf"다음{_TRACK}", text) else ("previous",)
    if following:
        return ("next",)
    for pattern, actions in _MEDIA_ACTIONS:
        if pattern.search(text):
            return actions
    return ()


# --- Utterances read completely ----------------------------------------------------

# Every word that a plain command may consist of, without spaces. A word that is not here
# may be another command, so nothing is concluded from an utterance that has one.
_COMMON_WORDS = """
을 를 이 가 은 는 도 만 좀 에 에서 로 으로 루 의 요 랑 이랑 하고 와 과 그리고 그다음 그다음에
지금 이제 바로 빨리 얼른 그냥 다시 제발 혹시 저기 한번 조금 살짝 아 어 음 나 내 우리 차 안 차안
켜 켜고 켜서 켜면서 켠 켤래 켜자 꺼 끄고 끄면서 끈 끌래 끄자 틀어 틀고 틀면서 튼 틀어서 틀자 맞춰 맞추고 맞춘 맞출래 돌려 돌리고
돌린 바꿔 바꾸고 바꾼 설정 조정 조절 변경 작동 해 하고 하면서 한 할래 하자 해서 줘 줘요 주세요 줄래 줄래요 주고 주면서 조 죠 봐 봐요
시켜 하던 잠깐 잠시 계속 이어서 전원 다음 다음에 뒤 뒤에 후 후에 싶어 싶어요 부탁 할게 놓고 두고
""".split()
_CONTROL_WORDS = {name: words.split() for name, words in {
    "aircon": "에어컨 에어콘 냉방 난방 온도 실내 도 올려 올리고 내려 내리고 높여 낮춰 낮추고 까지 "
              "바람 세기 풍량 송풍 단계 단 자동 오토 최대 최소 세게 약하게",
    "defrost": "앞유리 뒷유리 뒤유리 유리 창 앞 뒤 쪽 성에 서리 김 서림 김서림 습기 제거 없애 없애고 기능 디프로스트 열선",
    "seat": "운전석 조수석 보조석 열선 열썬 엉뜨 시트 좌석 히터",
    "audio": "음악 노래 뮤직 곡 재생 중 중인 듣던 나오는 일시 정지 중지 멈춰 멈추고 멈추면서 멈춘 들려 들으면서 듣고 들을래 넘겨 넘기고 이전 끝 까지 "
             "신나는 조용한 잔잔한 재즈 클래식 발라드 팝송 힙합 트로트 댄스 "
             "라디오 주파수 채널 방송 fm 에프엠 메가헤르츠 번",
    "phone": "전화 통화 연결 걸어 걸고 걸면서 건 에게 한테 께",
    "navigation": "안내 길 경로 목적지 까지 가는 가 가고 가자 찾아 찾고 알려 출발 시작 가까운 근처",
}.items()}
_ALL_WORDS = _COMMON_WORDS + sum(_CONTROL_WORDS.values(), [])
_ACTION_CONTROL = {
    "aircon_set": "aircon", "media_play": "audio", "radio_tune": "audio",
    "seat_heat": "seat", "phone_call": "phone", "nav_destination": "navigation",
    "fan_set": "aircon", "defrost_set": "defrost",
}
_ON = re.compile(r"켜|켠|켤|틀|튼")
_OFF = re.compile(r"꺼|끄|끈|끌")
_CLAUSE = re.compile(r"[아어여해줘고봐려켜꺼][\s,.]")
_PLACE = re.compile(
    r"(?<![가-힣A-Za-z0-9])(?![가-힣A-Za-z0-9]*(?:모드|기능)(?:으로|로|까지))[가-힣A-Za-z0-9]+?(?=(?:으로|로|까지)"
    r"(?:\s*(?:가는\s*)?길)?\s*(?:좀\s*)?(?:안내|찾아|알려|출발|가(?=줘|자|고|\s|$))|까지[\s.,!?]*$)"
    # "목적지를 서울역으로 설정해줘". Without 목적지 it may be anything: "시네마로 바꿔줘".
    r"|(?:(?<=목적지\s)|(?<=목적지[를는]\s))[가-힣A-Za-z0-9]+?(?=(?:으로|로)\s*(?:설정|변경|바꿔|잡아))"
)
# The first word of "시청 별관으로": not one that ends like a command or an object.
_PLACE_BEFORE = re.compile(r"[가-힣A-Za-z0-9]+(?<![고며서줘해어아여켜꺼도을를이가은는좀])\s*$")
_STATION = re.compile(r"[가-힣A-Za-z0-9]*방송(?=(?:으로|로|을|를|\s|$))")
_PERSON = re.compile(r"(?<![가-힣A-Za-z0-9])[가-힣A-Za-z0-9]+?(?=(?:에게|한테|께|에)\s*(?:전화|통화))")


def _consists_of(text: str, words: list[str], numbers: bool) -> bool:
    """True if the text without spaces is a sequence of these words, and of numbers if allowed."""
    text = re.sub(r"[\s,!?~]|\.(?!\d)", "", text).lower()
    reached = {0}
    for start in range(len(text)):  # not one regex: "열선" starts with the number 열
        if start in reached:
            reached.update(start + len(word) for word in words if text.startswith(word, start))
            number = _NUMBER.match(text, start) if numbers else None
            if number:
                reached.add(number.end())
    return len(text) in reached


def single_command(utterance: str, name: str, slots: dict) -> bool:
    """
    True only if every word of the utterance belongs to the one action (name, slots).

    The opposite of `several_commands` is not enough where the edge reports several
    commands: that one does not see a command whose words it does not know.
    """
    if several_commands(utterance, name, slots):
        return False
    control = _ACTION_CONTROL[name]
    text = utterance
    for key in ("dest", "target", "station"):
        value = slots.get(key)
        if value:
            if value not in text or key != "station" and (
                any(p.search(value) for p in _CONTROLS.values()) or _CLAUSE.search(value)
            ):  # a place or a person that swallowed a command
                return False
            text = text.replace(value, " ", 1)
    if _ON.search(text) and _OFF.search(text):
        return False
    if control in ("aircon", "audio", "seat"):
        # Two requests for one control consist of its words too: "에어컨 켜 온도 내려줘".
        single = _ON_AND_TEMPERATURE.sub(" ", text) if "temp" in slots else text
        if _requests(single) > 1:
            return False
        if name == "media_play" and slots["action"] in ("next", "previous") and re.search(
            r"정지|중지|멈|꺼|끄", single
        ):
            return False
    words = _COMMON_WORDS + _CONTROL_WORDS[control]
    if name == "fan_set":
        return _consists_of(text, words, True) and fan_level_named(text) == slots["level"]
    slot = "temp" if name == "aircon_set" else "freq"
    if slot in slots:
        return _consists_of(text, words, True) and requested_numbers(text, slot) == {float(slots[slot])}
    # A number that did not become a slot is a lost part.
    return _consists_of(text, words, False)


# "재생 중지 운전석 열선 켜 줘": a request of its own although nothing joins it.
_STOP_THEN = re.compile(r"(?:음악|노래|재생|일시)\s*(?:을|를)?\s*(?:정지|중지)[\s,.]+(?!중|된|한|하던|해)\S")


def only_known_commands(utterance: str) -> bool:
    """
    True if the utterance is certainly two or more commands for different known controls.

    Every word has to be known: something the voice may not control must still reach the
    rules that refuse it.
    """
    joined = _JOINED.search(utterance) or _STOP_THEN.search(utterance)
    if not joined or _CONTROLS["other"].search(utterance):
        return False
    named = {name for name, pattern in _CONTROLS.items() if pattern.search(utterance)}
    if len(named) < 2:
        return False
    place = _PLACE.search(utterance)
    text = utterance
    if place:
        text = _PLACE_BEFORE.sub(" ", text[:place.start()]) + " " + text[place.end():]
    text = _STATION.sub(" ", _PERSON.sub(" ", text))
    return _consists_of(text, _COMMON_WORDS + sum((_CONTROL_WORDS[name] for name in named), []), True)


# --- Requests for what the voice may not control -------------------------------------

# What follows a verb that asks for something now. Not "열어 둔", "켜 주는" or "닫아 줄 필요".
_ASKED = (
    r"(?:\s*(?:줘|주세요|줄래|주라|봐|놔|둬|라|주고|놓고|두고|주면서))?요?(?=[\s.,!?~]|$)"
    r"(?!\s*(?:주는|준|줄(?!래)|놓은|놨던|둔|뒀던|본|보고|볼|있|달라))"
)
_SWITCH = (
    r"(?:(?:켜|꺼|끄자|(?:작동|실행)\s*(?:해|시켜))" + _ASKED +
    r"|(?:켜|끄|(?:작동|실행)\s*(?:하|시키))(?:고|면서)(?=\s|$))"
)
_ADJUST = (
    r"(?:(?:맞춰|돌려|바꿔|올려|내려|높여|낮춰|줄여|키워|(?:설정|조정|조절|변경|전환|연결|해제)\s*해)" + _ASKED +
    r"|(?:맞추|돌리|바꾸|올리|내리|높이|낮추|줄이|키우|(?:설정|조정|조절|변경|전환|연결|해제)\s*하)(?:고|면서)(?=\s|$))"
)
# None of the known commands uses these verbs, so the object need not be known: "글로브박스 열어".
_FOREIGN = (
    r"(?:(?<![가-힣])(?:열어|닫아|접어|펴|펼쳐|쳐|닦아|잠가|잠궈|만져|눌러|눕혀|젖혀|뿌려|"
    r"(?:예약|주문|결제|녹음|녹화|촬영|충전|제거)\s*해)" + _ASKED +
    r"|(?<![가-힣])(?:열|닫|접|펴|펼치|닦|잠그|만지|누르|눕히|젖히|뿌리|(?:예약|주문|결제|녹음|녹화|촬영|제거)\s*하)"
    r"(?:고|면서)(?=\s|$))"
)
# The map belongs to the navigation: "지도 열어줘".
_FOREIGN_REQUEST = re.compile(r"(?<!지도\s)(?<!지도를\s)(?<!내비\s)(?<!네비\s)" + _FOREIGN)
_UNSUPPORTED = (
    r"(?:창문|차창|[선썬]루프|와이퍼|트렁크|비상등|비상\s?깜빡이|깜빡이|방향\s?지시등|실내등|무드등|독서등|안개등|"
    r"전조등|상향등|하향등|미등|헤드라이트|라이트|조명|볼륨|음량|소리(?!로|\s*(?:켜|꺼|끄))|블루투스|와이파이|글로브\s?박스|콘솔\s?박스|"
    r"(?:사이드|백|룸)\s?미러|앞\s?유리|뒷\s?유리|워셔액|커튼|블라인드|선바이저|등받이|의자|통풍\s?시트|"
    r"안마|마사지|공기\s?청정기|블랙박스|주유구|충전구|화면|디스플레이|밝기|속도|서스펜션|문자|메시지|카톡)"
)
# The object and its verb: "선루프 좀 만져", "볼륨을 두 칸만 올려", "조명 파란색으로 바꿔".
_UNSUPPORTED_REQUEST = re.compile(
    _UNSUPPORTED + r"(?P<between>[^.,!?]{0,14}?)(?<![가-힣])"
    rf"(?:{_SWITCH}|{_ADJUST}|{_FOREIGN}|보내{_ASKED}|보내고(?=\s|$))"
)
_UNSUPPORTED_LAST = re.compile(_UNSUPPORTED + r"(?:도|를|을)?[\s.,!?~]*$")
# A finished part or a reason in between: "창문 열려 있으니까 에어컨 끄고", "실내등 어둡네 켜줘".
_OTHER_CLAUSE = re.compile(r"(?:니까|어서|아서|라서|면|고|지만|는데|은데|네|아|어|로는|에서)(?=\s)")
# A known control in between: the verb belongs to that one. "까지" and "실내" name none.
_KNOWN_OBJECT = re.compile("|".join(
    word for word in sum(_CONTROL_WORDS.values(), []) if len(word) > 1 and word not in ("까지", "실내", "시트")
))
_MODE_REQUEST = re.compile(rf"(?:모드|기능)(?:을|를|으로|로|도)?\s*(?:좀\s*)?(?:{_SWITCH}|{_ADJUST}|가(?:자|줘)|주행\s*해)")
# An object that no list has: "음악 틀고 향기 켜줘", "음악 끄고 분위기를 바꿔줘".
_OBJECT_REQUEST = re.compile(
    rf"(?<![가-힣A-Za-z0-9])(?:(?P<switched>[가-힣A-Za-z0-9]+?)(?:을|를|도|은|는)?\s*(?:(?:좀|다|한번|빨리|바로|다시)\s*)*{_SWITCH}"
    rf"|(?P<adjusted>[가-힣A-Za-z0-9]+?)(?:을|를)\s+(?:(?:좀|더|조금|[가-힣A-Za-z0-9]+로)\s+)*{_ADJUST})"
)
# Not an object but a how, a why or a pointer: "조용하게 켜", "더우면 꺼", "그거 꺼".
_NO_OBJECT = re.compile(
    r"(?:게|히|면|서|고|니까|는데|은데|네|지|로|줘|야|에|만|요|같이|많이|이따가?|나중|[이그저]?(?:거|것|걸|건)|전부|모두|둘|하나|최대|최소|세기|단계?|때|뒤|후)$"
)
# Other words for the known commands, and what they play. The last part: KBS, MBC, tbn, YTN.
_RELATED = re.compile(
    r"풍량|풍향|[내네]비|지도|길|플레이\s*리스트|리스트|목록|앨범|가요|팝|pop|뉴스|[bcekmsty][bt][csn]", re.IGNORECASE
)
_ASKS_HOW = re.compile(r"어떻게|어떡|왜(?![가-힣])|언제|얼마|무슨|무엇|뭐|뭘")
_ASKS_ABOUT = re.compile(r"\s*\S*\s*(?:방법|법|알려|설명|이유)")


def _clauses(text: str) -> list[str]:
    """The parts of the text, each with its own verb: "음악 틀고" and "선루프 좀 만져줘"."""
    ends = [match.end() for match in _JOINED.finditer(text)]
    return [text[start:end] for start, end in zip([0, *ends], [*ends, len(text)])]


def unsupported_request(utterance: str) -> bool:
    """
    True if a part of the utterance asks for something outside the known commands.

    Only for utterances that the edge reports as "complex". It reads the plain wordings
    only. Anything else goes on to the model, whose answer edge_policy.decide checks.
    """
    if only_known_commands(utterance):
        return False
    # A place or a person may be called after anything: "조명 가게로 안내해줘".
    text = _PERSON.sub(" ", _PLACE.sub(" ", utterance))
    text = _DEFROST_REQUEST.sub(" ", text)  # its verb and its glass are on the lists below
    for clause in _clauses(text):
        if _ASKS_HOW.search(clause):
            continue
        match = _FOREIGN_REQUEST.search(clause) or _UNSUPPORTED_LAST.search(clause)
        if match and not _ASKS_ABOUT.match(clause, match.end()):
            return True
        for match in _UNSUPPORTED_REQUEST.finditer(clause):
            between = match["between"]
            if not (_KNOWN_OBJECT.search(between) or _OTHER_CLAUSE.search(between)):
                return True
        named = {name for name, pattern in _CONTROLS.items() if name != "other" and pattern.search(clause)}
        if any(pattern.search(clause) for pattern in (_MUSIC_NAMED, *_NAMED_BY.values())):
            continue  # the rest may be a detail of a known command: "에어컨 송풍 모드로 켜줘"
        if named <= {"navigation"} and _MODE_REQUEST.search(clause):  # "스포츠모드로 가자" is no place
            return True
        if named:
            continue
        for match in _OBJECT_REQUEST.finditer(clause):
            word = match["switched"] or match["adjusted"]
            if not (_NO_OBJECT.search(word) or _RELATED.search(_station_words(word) + word)
                    or _consists_of(word, _ALL_WORDS, True)):
                return True
    return False


# --- Requested numbers -----------------------------------------------------------

_DIGITS = {char: value for value, char in enumerate("영일이삼사오육칠팔구")} | {"공": 0}
_UNITS = {"십": 10, "백": 100}
_NATIVE_TENS = {"열": 10, "스물": 20, "스무": 20, "서른": 30}
_NATIVE_ONES = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9}
_POINT = r"\s*(?:\.|점|쩜)\s*"
_NUMBER = re.compile(
    rf"(?P<arabic>\d+)(?:{_POINT}(?P<arabic_part>\d+))?"
    rf"|(?P<sino>[{_SINO}]+)(?:{_POINT}(?P<sino_part>[{_SINO[:-2]}]+))?"
    rf"|(?P<tens>{'|'.join(_NATIVE_TENS)})\s*(?P<ones>{'|'.join(_NATIVE_ONES)})?"
)
# "이십 이 도" is 22. The digit has to end the number: "이십 일단" is not 21.
_SPLIT_NUMBER = re.compile(rf"(?<=[십백])\s+(?=[일이삼사오육칠팔구](?:\s|$|도|점|쩜|로|루|에|\.))")

_RANGES = {"temp": (16, 30), "freq": (87.5, 108.0)}
_OTHER_UNIT = {
    "temp": r"\s*(?:시(?!원)|분|초|일(?!단)|월|년|대(?!신)|살|번|개|곡|명|킬로|km|미터|퍼센트|프로|%|단|층|원|호|위|주파수|메가|mhz)",
    "freq": r"\s*(?:시(?!원)|분|초|일(?!단)|월|년|대(?!신)|살|번째|번\s*(?:국도|도로|버스|출구)|올림픽|개|곡|명|킬로(?!헤르츠)|km|미터|퍼센트|프로|%|단|층|원|호|위|도(?!\s*(?:틀|들|좋)))",
}
# The value that is there now, or the one to leave: "25도인데", "25도 말고", "91.9 듣다가".
_NOT_REQUESTED = re.compile(
    r"\s*(?:도|메가\s*헤르츠|mhz|번)?\s*(?:"
    r"인|이[라니네야잖였]|이에요|입니다|라(?:서|고|니)|였|[야네](?=\s|$|[.,!?])|에서|보다|(?:은|는)?\s*말고|아니|대신|빼고|끄고"
    r"|(?:을|를)?\s*(?:듣(?:다|던|고\s*있|는|지)|들었|틀어져|나오(?:는|고|지|다|니)|나와)"
    r"|(?:으)?로\s*(?:되|돼|설정\s*(?:되|돼)|맞춰\s*(?:져|진)|해\s*(?:놨|놓은|놓았|뒀|둔)|올랐|올라|떨어|나오|더[운워우]|추[운워우]|듣(?:다|던|고\s*있))"
    r"|(?:은|는|이|가)?\s*(?:너무|싫|별로|덥|더[운워우]|춥|추[운워우]))", re.IGNORECASE
)
_STATE_BEFORE = re.compile(r"(?:지금|현재|바깥|밖|외부|실외|아까|어제)[^.,!?\d]*$")
_REQUESTED = re.compile(r"\s*(?:도|메가\s*헤르츠|mhz|번)?\s*(?:으?로|루|에|까지)(?=\s|$|[.,!?맞해돌바틀])", re.IGNORECASE)


def _sino_value(word: str) -> int:
    """이십이 -> 22, 백칠 -> 107; without a unit, digit by digit: 구일 -> 91."""
    if not any(char in _UNITS for char in word):
        return int("".join(str(_DIGITS[char]) for char in word))
    total, digit = 0, None
    for char in word:
        if char in _UNITS:
            total += (1 if digit is None else digit) * _UNITS[char]
            digit = None
        else:
            digit = _DIGITS[char]
    return total + (digit or 0)


def _value(match: re.Match) -> float:
    if match["arabic"]:
        return float(f"{match['arabic']}.{match['arabic_part'] or 0}")
    if match["sino"]:
        part = "".join(str(_DIGITS[char]) for char in match["sino_part"] or "영")
        return float(f"{_sino_value(match['sino'])}.{part}")
    return float(_NATIVE_TENS[match["tens"]] + _NATIVE_ONES.get(match["ones"], 0))


def requested_numbers(utterance: str, slot: str) -> set[float]:
    """
    The numbers the utterance asks for as `slot` ("temp" or "freq").

    Numbers out of the range of the slot, with another unit ("24시간"), and those that
    describe the present or are to be left ("지금 25도인데", "91.9 말고") do not count.
    More than one result means that the rules cannot tell which one is wanted.
    """
    text = _SPLIT_NUMBER.sub("", utterance)
    low, high = _RANGES[slot]
    other_unit = re.compile(_OTHER_UNIT[slot], re.IGNORECASE)
    numbers = set()
    for match in _NUMBER.finditer(text):
        value, before, after = _value(match), text[:match.start()], text[match.end():]
        if not low <= value <= high or other_unit.match(after) or _NOT_REQUESTED.match(after):
            continue
        if _STATE_BEFORE.search(before) and not _REQUESTED.match(after):
            continue
        numbers.add(value)
    return numbers


# --- Fan and defroster -----------------------------------------------------------

# How a request ends. "제거했어?", "3단계로 하면 시끄러워" and "성에 제거제 어디서 사" do not.
_ASKS_FOR_IT = re.compile(
    r"(?:줘|주세요|주십시오|줄래|주라|줄\s?수\s?있(?:어|나|니|을까)|부탁(?:해|드려|드릴게|합니다|드립니다)?|"
    r"켜|꺼|틀어|맞춰|설정|해|없애|제거|(?:단계|단|자동|최대|최소)(?:으?로)?)요?[\s.,!?~]*$"
)
_GLASS_WIRES = re.compile(r"(?:앞|뒷|뒤)\s?유리\s*열\s?선")
_FAN = r"바람|풍량|송풍|(?<![가-힣])팬(?![가-힣]*팅)"
_FAN_NAMED = re.compile(_FAN)
_LEVEL_UNIT = re.compile(r"\s*(?:단계|단(?!계|[가-힣]*[지체풍]))")
# "3단계로", "3단계 켜줘", "3단계". Not the relative "2단계 올려줘" or "2단계 더".
_LEVEL_WANTED = re.compile(r"\s*(?:(?:으?로|에)(?=\s|$|[.,!?맞해틀켜설])|(?:켜|틀어|맞춰|설정|해(?=\s?줘|\s|$)|[\s.,!?~]*$))")
_FAN_AUTO = re.compile(r"자동|오토")
_FAN_EXTREMES = {
    5: re.compile(r"최대|최고|(?:제일|가장)\s*(?:세|강)"), 1: re.compile(r"최소|최저|(?:제일|가장)\s*약"),
}


def fan_level_named(utterance: str) -> Union[int, str, None]:
    """The one fan level (1 to 5 or "auto") that the utterance asks for, or None."""
    if not _ASKS_FOR_IT.search(utterance):
        return None
    text = _SPLIT_NUMBER.sub("", utterance)
    levels: set[Union[int, str]] = set()
    for match in _NUMBER.finditer(text):
        after = text[match.end():]
        unit = _LEVEL_UNIT.match(after)
        if unit is None or match[0] == "일" and not after.lstrip().startswith("단계"):  # "일단"
            continue
        if _value(match) not in (1, 2, 3, 4, 5):
            return None
        if _NOT_REQUESTED.match(after, unit.end()):  # "3단계 말고"
            continue
        if not _LEVEL_WANTED.match(after, unit.end()):
            return None
        levels.add(int(_value(match)))
    if _FAN_NAMED.search(text):
        levels.update(level for level, pattern in _FAN_EXTREMES.items() if pattern.search(text))
        if _FAN_AUTO.search(text):
            levels.add("auto")
    return levels.pop() if len(levels) == 1 else None


_FAN_STRENGTH = re.compile(rf"(?:{_FAN}).*(?:세기|세게|쎄게|강하게|강풍|약하게|약풍|줄여|키워|올려|내려|높여|낮춰|자동|오토|최대|최소|\d\s*단)|풍량")


def fan_not_aircon(utterance: str) -> bool:
    """True if only the strength of the fan is meant: no temperature and no switching on or off."""
    return bool(
        _FAN_STRENGTH.search(utterance) and not requested_numbers(utterance, "temp")
        and not re.search(r"온도|켜|켠|꺼|끄", utterance)
    )


def fan_level_lost(utterance: str) -> bool:
    """True if an air conditioner action leaves out a fan level: "에어컨 3단계로 켜줘"."""
    return fan_level_named(utterance) is not None


_FROST = r"성에|서리(?!면|\s*내)|김\s*서림|디프로스트"
_DEFROST_REQUEST = re.compile(
    r"(?:(?:앞|뒷|뒤)\s?(?:쪽\s?)?유리(?:창)?(?:에|의)?\s*(?:좀\s*)?(?:낀\s*)?)?"
    rf"(?:{_FROST}|습기)(?:를|을|도|만)?\s*(?:좀\s*)?(?:제거|없애)(?:\s*(?:기능|모드))?\S*"
)
_GLASS = {
    "front": re.compile(r"(?<![가-힣])앞\s?(?:쪽\s?)?(?:유리|창)|전면\s?유리"),
    "rear": re.compile(r"(?:뒷|뒤)\s?(?:쪽\s?)?(?:유리|창)|후면\s?유리"),
}
_DEFROST_ON = re.compile(r"켜|켤|틀어|작동|제거|없애|녹여")


def defrost_named(utterance: str) -> tuple[Optional[str], Optional[str]]:
    """The glass and the power that the utterance states for the defroster, None if it does not."""
    named = [position for position, glass in _GLASS.items() if glass.search(utterance)]
    position = named[0] if len(named) == 1 else None
    if _ASKS_HOW.search(utterance) or not _ASKS_FOR_IT.search(utterance):
        return position, None  # a question about it
    if _OFF_WORD.search(utterance):  # "성에 제거 꺼줘"
        return position, None if _ON.search(utterance) else "off"
    return position, "on" if _DEFROST_ON.search(utterance) else None


# --- Station names ---------------------------------------------------------------

_LETTERS = [(re.compile(pattern), letters) for pattern, letters in (
    (r"케이\s*비\s*에스", "kbs"), (r"엠\s*비\s*씨", "mbc"), (r"에스\s*비\s*에스", "sbs"),
    (r"이\s*비\s*에스", "ebs"), (r"[씨시]\s*비\s*에스", "cbs"), (r"티\s*비\s*에스", "tbs"),
    (r"티\s*비\s*엔", "tbn"), (r"와이\s*티\s*엔", "ytn"), (r"에프\s*엠", "fm"),
)]
_GENERIC = re.compile(r"라디오|방송국?|채널|주파수|fm|\s|[.,!?~]")
_STATION_NOT_REQUESTED = re.compile(
    r"(?:은|는|을|를|이|가)?(?:말고|빼고|대신|아니|아닌|끄고|에서|듣(?:다|던|고있|는|지)|들었|나오(?:는|고|지|다|니)|나와)"
)


# "다른 방송국", "아무 채널이나": which station is left open.
_ANY_STATION = re.compile(r"(?:다른|딴|아무|어떤|어느|무슨)(?:거|것|데|곳)?(?:이?나)?(?:으?로)?")
_NUMBER_ONLY = re.compile(rf"(?:[\d.{_SINO}점쩜]|메가헤르츠|mhz|번)+(?:으?로|에)?")


def _station_words(text: str) -> str:
    text = text.lower()
    for pattern, letters in _LETTERS:
        text = pattern.sub(letters, text)
    return _GENERIC.sub("", text)


def station_requested(utterance: str, station: str) -> bool:
    """
    True if the utterance names the station and does not reject it.

    Words such as "라디오" and "방송" do not name one, so "라디오" alone is no station.
    """
    name, said = _station_words(station), _station_words(utterance)
    if _NUMBER_ONLY.fullmatch(name):  # a frequency that could not be read: "구십일쩜구"
        return False
    if _ANY_STATION.fullmatch(name):
        return False
    # "안 들어 본 음악을 틀어줘" describes music. "클래식 FM 틀어줘" names a station.
    if _MUSIC_NAMED.search(station) and not (_RADIO_NAMED.search(utterance) or _BROADCAST.search(utterance)):
        return False
    return len(name) > 1 and any(
        not _STATION_NOT_REQUESTED.match(said, match.end())
        for match in re.finditer(re.escape(name), said)
    )


# --- An action for another control ------------------------------------------------

_BROADCAST = re.compile(r"방송(?!국)")
_FEELS = r"히터|난방|따뜻|따듯|춥|추[운워우위]"
# Generous, also for typos: only an action without any such word is asked.
_NAMED_BY = {
    "aircon_set": re.compile(rf"{_FEELS}|에어|냉방|공조|온도|바람|송풍|환기|시원|차갑|덥|더[운워우위]|\d\s*도|습|김\s*서"),
    "seat_heat": re.compile(rf"{_FEELS}|열|엉|시트|석|의자|자리"),
    "fan_set": re.compile(rf"{_FAN}|에어|냉방|난방|공조|환기"),
    "defrost_set": re.compile(rf"{_FROST}|습기|김(?:이|을)?\s*(?:서|제거|없애|[낀꼈])|유리\s*열\s?선"),
}


def radio_not_media(utterance: str, action: Optional[str]) -> bool:
    """
    True if media_play is proposed for a request about the radio: "라디오 95.1로 맞춰줘".

    The radio can be stopped as media ("라디오 꺼줘"), and "라디오에서 음악 틀어줘" asks
    for music, unless it also names a frequency.
    """
    # "95.1에서 음악 틀어줘": the number is where the music is to come from.
    frequency = bool(requested_numbers(utterance.replace("에서", "에"), "freq"))
    if not (_RADIO_NAMED.search(utterance) or _BROADCAST.search(utterance)):
        return False
    if action in ("pause", "stop"):
        return action not in (media_actions(utterance) or ())
    return frequency or not _MUSIC_NAMED.search(utterance)


def control_named(utterance: str, name: str) -> bool:
    """False if no word of the utterance can mean the air conditioner or the seat heating."""
    pattern = _NAMED_BY.get(name)
    return pattern is None or pattern.search(utterance) is not None
