"""Turn long checklist questions into short report labels.
«هل يتم الالتزام بنظافة التكييف و فتحات التهوية ...؟» -> «نظافة التكييف وفتحات التهوية…»"""
import re

_LEADS = [
    r"^هل\s+", r"^يتم\s+الالتزام\s+من\s+[^ ]+\s+[^ ]+\s+ب", r"^يتم\s+الالتزام\s+ب", r"^تم\s+", r"^يتم\s+",
    r"^يوجد\s+", r"^توجد\s+", r"^جميع\s+",
]
MAX_WORDS = 6


def auto_short(text):
    s = " ".join(str(text or "").split())
    s = re.sub(r"[؟?]\s*$", "", s).strip()
    for pat in _LEADS:
        s = re.sub(pat, "", s)
    s = re.sub(r"\s+و\s+", " و", s)            # "و " glued to the next word
    words = s.split()
    if len(words) > MAX_WORDS:
        words = words[:MAX_WORDS]
        while words and words[-1] in {"و", "أو", "من", "في", "علي", "على", "عن", "مع", "بين", "ب"} or (
                words and len(words[-1]) <= 1):
            words.pop()
        s = " ".join(words) + "…"
    else:
        s = " ".join(words)
    return s[:1].upper() + s[1:]
