"""Hanzi -> Pinyin conversion and subtitle stacking. Knows nothing about game files."""
from __future__ import annotations

import logging
import re
import warnings

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
# Markup and variables copied through untouched: <color=#FFD201>, <sprite name="x">, {0}, {[NAME]}, {{time}}.
TAG_RE = re.compile(r"<[^<>\r\n]+>|\{\{[^{}\r\n]*\}\}|\{[^{}\r\n]*\}")
# Tags that only style the text around them. All others (images, variables) stand for a word.
STYLE_TAG_RE = re.compile(r"</|<(?:i|b|u|s|sup|sub|color|size|shake|wave|wiggle|bounce|swing)\b(?![^>]*/>)", re.IGNORECASE)
BREAK = "\n"
# The game writes line breaks in three ways; the last is a backslash and an "n"
BREAK_RE = re.compile(r"(\r\n|\n|\r|<br\s*/?>|\\n)", re.IGNORECASE)
# Menu labels: "yǐncáng · Hide"
LABEL_SEPARATOR = " · "
LABEL_LENGTH = 20
SENTENCE_RE = re.compile(r"[。！？；…]|[.!?;](?:\s|$)")
PARAGRAPH_RE = re.compile(r"(?:\s*(?:<br\s*/?>|\r?\n|\\n)\s*)+", re.IGNORECASE)
ENDS_IN_BREAK = re.compile(r"(?:\n|<br\s*/?>|\\n)\s*$", re.IGNORECASE)
PIECE_RE = re.compile(
    r"(?P<cjk>[\u3400-\u4dbf\u4e00-\u9fff]+)"
    r"|(?P<space>\s+)"
    r"|(?P<dots>…+|\.{2,})"
    r"|(?P<dash>[—–]+)"
    r"|(?P<word>(?:[+\-](?=\d))?[A-Za-z0-9]+(?:['’._\-/][A-Za-z0-9]+)*%?)"
    r"|(?P<char>(.)\7*)"
)
CLOSERS = {
    "，": ",", "。": ".", "！": "!", "？": "?", "、": ",", "：": ":", "；": ";", "）": ")",
    "】": "]", "》": '"', "”": '"', "’": "'", "」": '"', "』": '"', "～": "~",
    ",": ",", ".": ".", "!": "!", "?": "?", ":": ":", ";": ";", ")": ")", "]": "]", "%": "%",
}
OPENERS = {"（": "(", "【": "[", "《": '"', "“": '"', "‘": "'", "「": '"', "『": '"',
           "(": "(", "[": "["}
# Interjections pypinyin reads as syllables without a plain tone vowel
SOUNDS = {"嗯": "en", "呣": "m", "姆": "mǔ", "唔": "wú", "欸": "ei", "诶": "ei", "噷": "hm"}
# The same mark opens and closes: *grunts*, "quoted", |note|
PAIRED = set('*"|')

# Names of people and places: one word, capitalised, never given an erhua ending
NAMES = ("拉陶", "拉陶鼠", "夏尔巴", "罗剎", "海洛布", "弗内乌", "克劳内克", "索佐", "索佐尼斯", "哈洛", "拉图", "迈达斯",
         "莱蟋", "赫凯特", "凯拉鰢", "沙穆拉", "普霖波", "弗林基", "克朗科", "巴普", "舒朗米", "安度西亚", "华利弗",
         "巴巴妥司", "亚加雷斯", "古辛", "埃力格斯", "桀派", "巴钦", "塞列欧斯", "哈拜利", "巴力西卜", "亚斯塔录",
         "弗卡洛", "威沛", "豪拉斯", "亚洛瑟", "巴尔", "埃姆", "莽蜞", "榭梅克", "谢梅克", "库鐽伊", "贝瑞丝", "夏甲",
         "马可西亚斯", "巴拉克", "安尼尔", "戈芬农", "科卡", "查扎克", "拉米", "萨里尔", "佛尔佛尔", "冰牴", "斯库拉",
         "卡律布迪斯", "殷亚", "斯伯纳克", "因波斯", "玛门", "埃登", "阿扎", "卡鲁", "约拉巴", "埃利姆", "扎瓦", "泰米",
         "斯特尔", "瓦拉茨", "阿巴斯", "托阿斯", "戈尔戈", "梅斯托尔", "费斯托尔", "内斯特", "奥芬斯", "波耶尔", "阿斯比尔",
         "埃莱莱斯", "加米埃尔", "里克贝尔", "哈鲁特", "莱拉赫", "努里", "葛瓦", "狄恩", "马丹")
# Whole phrases that jieba's dictionary lists as one word
NOT_WORDS = ("我会", "我爱你", "别过来", "别怪", "那就好", "是因为", "你家", "那本书", "这趟路", "没路可走", "由谁来", "绝地", "肚子饿", "谢谢您", "并存")
WORDS = ("圣羊", "圣冠", "红眼冠", "咒术", "众神", "腐烧", "距骨", "距骨骰", "反教者", "圣化", "蓄能", "狂兽", "食材", "圣画",
         "教服", "教主", "教徒", "教会", "教众", "教条", "教团", "入教", "神血", "噬心", "待终冠主", "血月", "奉拜", "奉拜者",
         "储仓", "告解", "告解室", "暴击", "改信", "调饮", "调饮室", "调饮师", "驱魔", "圣日", "役器", "莓果", "隐修者",
         "新入教", "天选之子", "灵液", "神杖", "唤灵", "召魔师", "起乱者", "雪果", "神祉", "猎神", "祷辞", "叛教者", "雨淞", "重拾", "呛辣",
         "夜狐", "降神会", "五朔花", "牧杖", "侍祭", "蘑菇魔", "暗林", "无尾林", "锚渊沼", "羊堕雪山", "羊绒仙境", "无尾",
         "找着", "他妈", "他妈的", "重伤", "触碰", "起见", "锁上", "异界", "下界", "生命值", "伤害值", "信仰值", "忠诚度", "反教", "本教")
VOWEL_INITIALS = set("aoeāáǎàōóǒòēéěè")
TONES = {c: t for t, row in enumerate(("āēīōūǖ", "áéíóúǘ", "ǎěǐǒǔǚ", "àèìòùǜ"), 1) for c in row}
FULL_ER = ("女儿", "孤儿", "婴儿", "胎儿", "幼儿", "少儿", "育儿", "健儿", "男儿")
DE_WORDS = ("难得", "不得", "获得", "取得", "赢得", "所得", "心得", "没得", "夺得", "应得", "求得")
DE2_WORDS = ("得到", "得救", "得了", "得知", "得以", "得分", "得意", "得手", "得逞", "得罪", "得出",
             "得体", "得力", "得当", "得失", "得奖", "得病", "得来")
# A lone 得 after one of these (or at the start of a clause) is děi, "must"
MUST_AFTER = set("我你您他她它咱们还也就又总都可须定许来去谁")
DEGREE_AFTER = ("很", "太", "真", "更", "这么", "那么", "像", "不", "多", "好", "挺")
PERCEIVE = ("听", "看", "找", "办", "做", "想", "见", "拿")
ORDINAL_BEFORE = set("第十〇零一二三四五六七八九")
ORDINAL_AFTER = set("十〇零二三四五六七八九月号楼")
TAUGHT = tuple("我你您他她它")
YI_SPOKEN = set("同任每某这那下上另再哪")


def _reading_rules(*rules: tuple[str, str]) -> tuple:
    return tuple((re.compile(pattern), syllable) for syllable, pattern in rules)


# Readings that depend on the neighbouring characters. pypinyin falls back to each character's most
# common reading in words it does not list, such as 重置 or 倾尽. The group is the character to read.
READINGS = _reading_rules(
    ("chóng", r"(?<![严沉郑贵])(重)(?=[置塑整回振试赛组铸写设输启返归获演现建叠复])"),
    ("qiē", r"(?<=削)(切)|(?<![一亲密殷急迫确真热贴])(切)(?=[开下断割碎成片除掉肉换])"),
    ("jìn", r"(尽)(?![管快量早先]|可能)"),
    ("zhī", r"(?<=[两三四五六七八九十百千万几每半某])(只)|(只)(?=恶魔|小动物|羊从|怪兽|渡鸦|好老鼠)"),
    ("zhī", r"(?<=[一这那哪数多])(只)(?!不过|[是会有能算想要剩好得为在顾怪可需求见知用够限])"),
    ("jiào", r"(?<=一)(觉)(?!得)"),
    ("chù", r"(?<=用)(处)(?![理置罚决刑])|(?<=无)(处)(?=可)"),
    ("chǔ", r"(处)(?=得)"),
    ("zhòng", r"(?<=[选击命射猜砸抽])(中)(?![间心央])|(中)(?=了?毒|诅咒|了?招|了?计谋)"),
    ("zhòng", r"(重)(?=重捶)|(?<=重)(重)(?=捶)"),
    ("wéi", r"(?<=[成化变视结称最何转改作沦名译原换列奉尊归誉极更较甚颇分皆即均级夷融所而贬封立劈育诩派限蛋])(为)"),
    ("wéi", r"(?<!献)(?<=身)(为)|(?<=增长)(为)|(?<=称之)(为)"),
    ("wéi", r"(为)(?=[止零伍患怀奴荣傲证乐准例]|期(?!待)|主(?![人教])|首(?!领)|王(?!国)|敌(?!人)|难|空(?!中)"
            r"|食(?![物材])|家(?![人族园庭乡])|限|己所|默认|随机|你所用|役器|门徒[。！]|[低中高]等级)"
            r"|(?<!因)(为)$"),
    ("wèi", r"(为)(?=之惊)"),
    ("wéi", r"(?<![可所加予得难足])以(?![便及后前来免致])[^为]{1,4}(为)"),
    ("dì", r"(?<=[之触铺])(地)|(地)(?=[板面牢方上下图毯底狱区域])"),
    ("dé", r"(?<=[寻换钓炼求])(得)(?![很太不])|(?<=不)(得)(?=不)|(?<=只)(得)"),
    ("děi", r"(?<=[须常])(得)"),
    ("de", r"(?<=[看听闻说做办找想觉拿买用担过离受])(得)(?=[出起上下到见来去住着])"),
    ("zháo", r"(?<=用[得不])(着)"),
    ("hào", r"(好)(?=赌|斗|战(?!士)|色|客)|(?<=[嗜癖偏])(好)"),
    ("zhòng", r"(?<![一这那每各某几两三多何种物品播火兵人])(种)(?=[在下植些满])|(?<=[可要想去耕栽])(种)(?![类子族])"),
    ("xiàng", r"(?<=[真长吃照亮面])(相)(?![信同互似当])"),
    ("dàng", r"(?<!即)[把将拿][^当]{1,6}(当)(?![心前时场天年中然初])|(当)(?=回报|交换|宠物|真(?![相正]))"),
    ("fèn", r"(?<=过)(分)(?![钟开配享])"),
    ("fā", r"(?<=散)(发)"),
    ("zhǎng", r"(?<![越变太更很最好])(长)(?=[在大出得满成好]|不出)|(?<=族之)(长)"),
    ("cháng", r"(?<=[越变太更很最])(长)"),
    ("gèng", r"(更)(?=深)"),
    ("huán", r"(还)(?=人情|债|钱|清(?!醒)|击|魂|它们自)|(?<=会)(还)(?=[你我他她]的)"),
    ("jǐ", r"(几)(?=[十百千万天个次只])"),
    ("jī", r"(几)(?=近|乎|率)"),
    ("zhuǎn", r"(?<=运)(转)"),
    ("dǎo", r"(?<=[击打推摔绊放跌撞扑])(倒)|(?<=砍不)(倒)"),
    ("sì", r"(似)(?![的地])"),
    ("yùn", r"(晕)(?=影)"),
    ("juàn", r"(?<=[古画])(卷)"),
    ("luò", r"(落)(?=下)"),
    ("tiǎo", r"(挑)(?=起)"),
    ("gōng", r"(供)(?=养)"),
    ("háng", r"(?<=[在内同外银])(行)(?!动|走|驶|进|刑|善|凶|事|程|为)"),
    ("nìng", r"(宁)(?=[杀死可愿])"),
    ("zǎi", r"(?<=[数年千百])(载)"),
    ("tiáo", r"(调)(?=出了?糊)"),
    ("jiāo", r"(教)(?=别人|羊钓)"),
)


def tone(syllable: str) -> int:
    return next((TONES[c] for c in syllable if c in TONES), 0)


class PinyinConverter:
    def __init__(self) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # jieba's own regex strings warn on new Pythons
            import jieba
        from pypinyin import Style, lazy_pinyin, load_phrases_dict

        jieba.setLogLevel(logging.WARNING)
        load_phrases_dict({"找着": [["zhǎo"], ["zháo"]], "好长": [["hǎo"], ["cháng"]], "还给": [["huán"], ["gěi"]],
                           "重伤": [["zhòng"], ["shāng"]], "调饮": [["tiáo"], ["yǐn"]], "重拾": [["chóng"], ["shí"]],
                           "呛辣": [["qiàng"], ["là"]],
                           "罗剎": [["luó"], ["chà"]], "柏": [["bǎi"]]})
        self._cutter = jieba.Tokenizer()
        self._cutter.initialize()
        for word in NAMES + WORDS:
            self._cutter.add_word(word, freq=100000)
        for word in NOT_WORDS:
            self._cutter.del_word(word)
        self._read = lambda word: lazy_pinyin(word, style=Style.TONE, v_to_u=False,
                                              errors=lambda chars: list(chars))

    def words(self, run: str) -> list[str]:
        """Pinyin words for a run of pure Hanzi."""
        tokens = list(self._cutter.cut(run, HMM=False))
        tokens = self._split(tokens)
        syllables = [s for token in tokens for s in self._read(token)]
        if len(syllables) != len(run):
            raise ValueError(f"syllable count mismatch in {run!r}")
        position = 0
        for number, token in enumerate(tokens):
            previous = tokens[number - 1] if number else ""
            following = tokens[number + 1] if number + 1 < len(tokens) else ""
            self._fix_particles(token, previous, following, syllables, position)
            position += len(token)
        for pattern, syllable in READINGS:
            for match in pattern.finditer(run):
                syllables[match.start(match.lastindex)] = syllable
        original = list(syllables)
        position = 0
        out = []
        for token in tokens:
            for i, char in enumerate(token):
                if char in "一不":
                    self._sandhi(run, position + i, token, i, original, syllables)
            out.append(self._join(token, syllables[position:position + len(token)]))
            position += len(token)
        return out

    @staticmethod
    def _split(tokens: list[str]) -> list[str]:
        """Undo dictionary words that are two words in this position."""
        out: list[str] = []
        for number, token in enumerate(tokens):
            following = tokens[number + 1] if number + 1 < len(tokens) else ""
            if token == "地点" and following.startswith("了"):  # 高兴地点了点头
                out += ["地", "点"]
            elif token == "的话" and out and out[-1].endswith(("说", "讲")):  # 魔鬼说的话
                out += ["的", "话"]
            else:
                out.append(token)
        return out

    @staticmethod
    def _fix_particles(token, previous, following, syllables, at) -> None:
        if token == "得":
            must = (not previous or previous[-1] in MUST_AFTER) and not following.startswith(DEGREE_AFTER)
            syllables[at] = "děi" if must else "de"
        elif token == "得到" and previous[-1:] in PERCEIVE:
            syllables[at] = "de"  # 听得到, "can hear"
        elif token == "地" and previous and (following or (len(previous) == 2 and previous[0] == previous[1])):
            syllables[at] = "de"
        elif token == "长":
            syllables[at] = "zhǎng" if following.startswith(("得", "了", "出", "满", "成", "着")) else "cháng"
        elif token == "教":
            syllables[at] = "jiāo" if following[:1] in TAUGHT else "jiào"  # 教你, "teach you"; else "cult"
        elif len(token) == 2 and token[0] == "得" and token not in DE2_WORDS:
            syllables[at] = "děi"
        elif len(token) >= 2 and "得" in token[1:] and syllables[at + token.index("得", 1)] == "dé":
            place = token.index("得", 1)
            # 停得, 撑得住, 用得上: complement particle after a verb
            if token not in DE_WORDS and len(token) <= 3 and token[0] != "得":
                syllables[at + place] = "de"
        for i, char in enumerate(token):
            if char in SOUNDS:  # pypinyin gives ń, ḿ or ê, which are not among the 25 tone vowels
                syllables[at + i] = SOUNDS[char]

    @staticmethod
    def _sandhi(run, i, token, inside, original, syllables) -> None:
        before = run[i - 1] if i else ""
        after = run[i + 1] if i + 1 < len(run) else ""
        char = run[i]
        if before and before == after and before not in ORDINAL_BEFORE:
            syllables[i] = "yi" if char == "一" else "bu"  # 看一看, 是不是
        elif char == "不":
            if original[i] in ("bù", "bú"):
                syllables[i] = "bú" if after and tone(original[i + 1]) == 4 else "bù"
        elif original[i] in ("yī", "yí", "yì"):
            ends_word = inside == len(token) - 1 and inside > 0 and token[0] not in YI_SPOKEN
            if not after or ends_word or before in ORDINAL_BEFORE or after in ORDINAL_AFTER:
                syllables[i] = "yī"
            else:
                syllables[i] = "yí" if after == "个" or tone(original[i + 1]) == 4 else "yì"

    @staticmethod
    def _join(token: str, syllables: list[str]) -> str:
        if token == "得到" and syllables[0] == "de":
            return " ".join(syllables)
        word = ""
        for i, syllable in enumerate(syllables):
            if (token[i] == "儿" and i and i == len(token) - 1
                    and token not in NAMES and not token.endswith(FULL_ER)):
                word += "r"
            elif i and syllable[:1] in VOWEL_INITIALS:
                word += "'" + syllable
            else:
                word += syllable
        return word[:1].upper() + word[1:] if token in NAMES else word

    def convert(self, text: str) -> str:
        """Convert Hanzi and Chinese punctuation; tags and line breaks stay exactly as they are."""
        if not CJK_RE.search(TAG_RE.sub("", text)):
            return text
        return "".join(part if i % 2 else self._convert_line(part)
                       for i, part in enumerate(BREAK_RE.split(text)))

    def _convert_line(self, line: str) -> str:
        pieces: list[tuple[str, str]] = []  # (text, kind)
        last = 0
        for match in TAG_RE.finditer(line):
            pieces += self._pieces(line[last:match.start()])
            tag = match.group(0)
            kind = "word"
            if STYLE_TAG_RE.match(tag):
                kind = "tag_end" if tag.startswith("</") else "tag_start"
            pieces.append((tag, kind))
            last = match.end()
        pieces += self._pieces(line[last:])

        out = ""
        waiting: list[tuple[str, str]] = []  # style tags since the last visible piece
        glue = True
        opened: set[str] = set()
        for text, kind in pieces:
            if kind.startswith("tag"):
                waiting.append((text, kind))
                continue
            if kind == "paired":
                kind = "close" if text in opened else "open"
                opened ^= {text}
            if kind == "dots":
                kind = "open" if glue else "close"  # leading "..." belongs to the next word
            ends = 0
            while ends < len(waiting) and waiting[ends][1] == "tag_end":
                ends += 1
            out += "".join(t for t, _ in waiting[:ends])
            if not glue and kind != "close":
                out += " "
            out += "".join(t for t, _ in waiting[ends:]) + text
            waiting = []
            glue = kind == "open"
        return out + "".join(t for t, _ in waiting)

    def _pieces(self, text: str) -> list[tuple[str, str]]:
        pieces: list[tuple[str, str]] = []
        for match in PIECE_RE.finditer(text):
            kind, value = match.lastgroup, match.group(0)
            if kind == "cjk":
                pieces += [(word, "word") for word in self.words(value)]
            elif kind == "dots":
                pieces.append(("...", "dots"))
            elif kind == "dash":
                pieces.append(("-", "word"))
            elif kind == "word":
                pieces.append((value, "word"))
            elif kind == "char":
                if value[0] in CLOSERS:
                    pieces.append((CLOSERS[value[0]] * len(value), "close"))
                elif value[0] in OPENERS:
                    pieces.append((OPENERS[value[0]] * len(value), "open"))
                elif value[0] in PAIRED:
                    pieces.append((value, "paired"))
                elif value[0] != "·":
                    pieces.append((value, "word"))
        return pieces


def tags(text: str) -> list[str]:
    return TAG_RE.findall(text)


def _rows(mode: str, hanzi: str, pinyin: str, english: str) -> list[str]:
    if not english.strip() or english == hanzi:
        english = ""
    rows = {"1": (pinyin, english), "2": (hanzi, pinyin, english), "3": (hanzi, pinyin)}[mode]
    return [row for row in rows if row]


def menu_separator(hanzi: str, english: str) -> str:
    """Short labels stay on one line; sentences get rows."""
    if BREAK_RE.search(hanzi + english):
        return BREAK
    label = TAG_RE.sub("", hanzi).strip()
    return LABEL_SEPARATOR if len(label) <= LABEL_LENGTH and not SENTENCE_RE.search(label) else BREAK


def stack(mode: str, hanzi: str, pinyin: str, english: str, separator: str = BREAK) -> str:
    """The rows of a mode, divided by ``separator`` unless a row already ends in a break."""
    out = ""
    for row in _rows(mode, hanzi, pinyin, english):
        out += (separator if out and not ENDS_IN_BREAK.search(out) else "") + row
    return out


def expected_tags(mode: str, hanzi: str, english: str, separator: str = BREAK) -> list[str]:
    """The tags that ``stack`` must contain, in order: each row's own, plus the separators."""
    out: list[str] = []
    ended = True
    for row in _rows(mode, hanzi, hanzi, english):
        out += ([] if ended else tags(separator)) + tags(row)
        ended = bool(ENDS_IN_BREAK.search(row))
    return out


def _paragraphs(text: str) -> list[str]:
    return [part.strip() for part in PARAGRAPH_RE.split(text) if part.strip()]


def _balanced(text: str) -> bool:
    """Whether every style tag that opens in ``text`` also closes in it."""
    names = [t for t in tags(text) if STYLE_TAG_RE.match(t)]
    return sum(t.startswith("</") for t in names) * 2 == len(names)


def long_text(mode: str, hanzi: str, english: str, convert) -> tuple[str, list[str]]:
    """A text of several paragraphs, and the tags it must contain.

    Each paragraph is followed by its own English. Where the paragraphs of the two languages do not
    pair up, the whole English text follows the whole Pinyin text.
    """
    left, right = _paragraphs(hanzi), _paragraphs(english)
    if len(left) == len(right) == 1:
        separator = menu_separator(left[0], right[0])
        return (stack(mode, left[0], convert(left[0]), right[0], separator),
                expected_tags(mode, left[0], right[0], separator))
    if len(left) != len(right) or not all(map(_balanced, left + right)):
        gap = BREAK * 2
        return stack(mode, hanzi, convert(hanzi), english, gap), expected_tags(mode, hanzi, english, gap)
    parts, expected = [], []
    for zh, en in zip(left, right):
        if CJK_RE.search(TAG_RE.sub("", zh)):
            parts.append(stack(mode, zh, convert(zh), en))
            row_tags = expected_tags(mode, zh, en)
        else:  # nothing to read here, such as "[...]" or "- 3 -": once is enough
            parts.append(zh if mode == "3" else en)
            row_tags = tags(parts[-1])
        expected += row_tags
    return (BREAK * 2).join(parts), expected
