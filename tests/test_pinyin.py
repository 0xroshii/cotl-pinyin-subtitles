from pathlib import Path

import pytest

from fonts import PINYIN_TONE_VOWELS
from pinyin_text import CJK_RE, expected_tags, long_text, menu_separator, stack, tags

CASES = [
    ("我们得赶紧离开这里。", "wǒmen děi gǎnjǐn líkāi zhèlǐ."),
    ("他高兴地点了点头。", "tā gāoxìng de diǎn le diǎntóu."),
    ("[1] 点伤害", "[1] diǎn shānghài"),
    ("信仰值 +20。", "xìnyǎngzhí +20."),
    # readings that need their neighbours
    ("重置", "chóngzhì"), ("重重捶击", "zhòngzhòng chuíjī"),
    ("一只小羊", "yìzhī xiǎoyáng"), ("只是一次", "zhǐshì yícì"),
    ("中了毒素", "zhòng le dúsù"),
    ("把圣冠还给我", "bǎ shèngguān huángěi wǒ"), ("我会还你的", "wǒ huì huán nǐ de"),
    ("趁着我还清醒时", "chènzhe wǒ hái qīngxǐng shí"),
    ("令人为之惊叹", "lìngrén wèi zhī jīngtàn"), ("因为", "yīnwèi"),
    ("挑起争端", "tiǎoqǐ zhēngduān"), ("宁杀勿纵", "nìng shā wù zòng"),
]


@pytest.mark.parametrize("hanzi,pinyin", CASES)
def test_conversion(converter, hanzi, pinyin):
    assert converter.convert(hanzi) == pinyin


@pytest.mark.parametrize("hanzi,syllable", [
    ("击倒敌人", "dǎo"), ("散发力量", "fā"), ("倒下", "dǎoxià"), ("落下", "luòxià"), ("古卷", "juàn"),
    ("选中", "zhòng"), ("为你所用", "wéi"), ("为你升级", "wèi"), ("最长", "cháng"), ("孩子长大", "zhǎng"),
    ("本教", "jiào"), ("教你", "jiāo"), ("好赌", "hào")])
def test_reading(converter, hanzi, syllable):
    assert syllable in converter.convert(hanzi)


def test_sample_lines_convert_completely(converter):
    lines = (Path(__file__).parent / "sample_lines.txt").read_text(encoding="utf-8").splitlines()
    assert len(lines) >= 150
    for line in lines:
        out = converter.convert(line)
        assert not CJK_RE.search(out), line
        assert tags(out) == tags(line), line
        assert not set("ńňǹḿê") & set(out), line
    assert len(PINYIN_TONE_VOWELS) == 25


@pytest.mark.parametrize("mode", "123")
@pytest.mark.parametrize("hanzi,english", [
    ("<wave>好</wave>。", "<wave>Good</wave>."), ("好<br>", "Good<br>"), ("好", ""), ("好{0}", "Good {0}"),
    ("好<sprite name=\"icon_Faith\">", "<sprite name=\"icon_Faith\"> Good")])
def test_every_tag_is_kept(converter, mode, hanzi, english):
    separator = menu_separator(hanzi, english)
    text = stack(mode, hanzi, converter.convert(hanzi), english, separator)
    assert tags(text) == expected_tags(mode, hanzi, english, separator)
    text, expected = long_text(mode, f"{hanzi}\n\n{hanzi}", f"{english}\n\n{english}", converter.convert)
    assert tags(text) == expected
