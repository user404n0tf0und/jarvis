"""Small text helpers: speech cleanup, sentence splitting, language guess."""
import re

_EMOJI = re.compile(
    "[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍]+", flags=re.UNICODE
)
_URL = re.compile(r"https?://\S+")
_SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")


def clean_for_speech(text: str) -> str:
    """Strip markdown, links and emoji so the TTS only reads words."""
    t = re.sub(r"```.*?```", " code omitted ", text, flags=re.S)
    t = _URL.sub(" link ", t)
    t = re.sub(r"^\s*[-•*]\s+", "", t, flags=re.M)
    t = re.sub(r"[*_`#>~|]+", "", t)
    t = _EMOJI.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def pop_sentences(buf: str):
    """Split streamed text into finished sentences and an unfinished remainder."""
    parts = _SPLIT.split(buf)
    if len(parts) == 1:
        if len(buf) > 240:  # very long run without punctuation: cut at a comma/space
            cut = max(buf.rfind(", ", 0, 240), buf.rfind(" ", 0, 240))
            if cut > 40:
                return [buf[: cut + 1].strip()], buf[cut + 1 :].lstrip()
        return [], buf
    return [p for p in parts[:-1] if p.strip()], parts[-1]


_NL = {
    "de", "het", "een", "ik", "je", "jij", "niet", "en", "dat", "is", "van", "op",
    "te", "wat", "hoe", "kan", "kun", "ook", "maar", "voor", "met", "zijn", "heb",
    "hebt", "wil", "naar", "mijn", "dit", "deze", "als", "nog", "wel", "geen", "dan",
    "doe", "zet", "waarom", "welke", "wie", "waar", "alsjeblieft", "bedankt",
}
_EN = {
    "the", "a", "an", "i", "you", "is", "are", "and", "to", "of", "in", "it", "that",
    "what", "how", "can", "my", "this", "with", "for", "do", "does", "why", "who",
    "where", "please", "thanks", "me", "on", "be", "have",
}


def guess_lang(text: str) -> str:
    if re.search("[\u0400-\u04FF]", text):
        return "ru"
    words = re.findall(r"[a-zA-Z']+", text.lower())
    if not words:
        return "en"
    nl = sum(w in _NL for w in words)
    en = sum(w in _EN for w in words)
    return "nl" if nl >= 2 and nl > en else "en"
