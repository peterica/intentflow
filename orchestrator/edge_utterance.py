"""
What the words of an utterance ask for, read with fixed rules.

edge_disambiguation.question_action compares a proposed action with these answers. An
unclear utterance is read the strict way, because the only consequence is a question:
several commands rather than one, and a value that was not asked for rather than a guess.
"""

import re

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
_CONTROLS = {name: re.compile(pattern) for name, pattern in {
    "aircon": r"에어\s?[컨콘]|냉방|난방|(?<!시트)(?<!시트\s)(?<!좌석\s)히터|(?<!열선\s)(?<!시트\s)온도",
    "audio": r"라디오|주파수|채널|방송(?!국)"
             r"|(?:음악|노래|뮤직|(?:다음|이전)\s?곡).*(?:틀|재생|들려|들으|듣|켜|꺼|끄|멈|정지|넘겨)",
    "seat": r"열\s?[선썬]|엉뜨|(?:시트|좌석)\s*(?:히터|난방)",
    "phone": r"(?:전화|통화)\s*(?:를|도|좀)?\s*(?:걸|해|하(?!는|게|다)|연결)",
    "navigation": r"안내(?!\s*방송)|경로|목적지|길\s*찾|가는\s*길|[가-힣]까지"
                  r"|(?<!노래)(?<!곡으)(?<!다음으)(?<!이전으)로\s*(?:가(?=줘|자|고|는|요|\s|$|[.,!?])|출발|데려)",
    "other": r"창문|[선썬]루프|와이퍼|트렁크|비상등|실내등|전조등|조명|볼륨|블루투스",
}.items()}
_SEATS = [re.compile(rf"{seat}(?!\s*(?:은|는)?\s*말고)") for seat in ("운전석", "조수석")]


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
    # A place or a person can be called after a control: "에어컨 수리점으로 안내해줘".
    for key in ("dest", "target"):
        if slots.get(key):
            text = text.replace(slots[key], " ")
    text = _TIME_LIMIT.sub(" ", text)
    named = {control for control, pattern in _CONTROLS.items() if pattern.search(text)}
    named.add({
        "aircon_set": "aircon", "media_play": "audio", "radio_tune": "audio",
        "seat_heat": "seat", "phone_call": "phone", "nav_destination": "navigation",
    }[name])
    return len(named) > 1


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
    return len(name) > 1 and any(
        not _STATION_NOT_REQUESTED.match(said, match.end())
        for match in re.finditer(re.escape(name), said)
    )
