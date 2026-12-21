"""Real offline Indic dictionary spell-checker powered by LibreOffice Hunspell .dic wordlists.

Covers:
- Hindi    (hi_IN.dic — ~207,000 words)
- Telugu   (te_IN.dic — ~125,000 words)
- Bengali  (bn_BD.dic — ~79,000 words)
- Assamese (as_IN.dic — ~88,000 words)

Uses NFC Unicode normalization, O(1) lookup, and fast same-script candidate generation
guided by genuine Indic orthographic confusions (short/long vowel matras, sibilants,
aspirated/unaspirated pairs, anusvara/chandrabindu, Assamese ৰ/ৱ vs Bengali র/ব).

Suggestions are ALWAYS returned in the EXACT same language & script — never translated.
"""
from __future__ import annotations
import difflib
import unicodedata
from collections import defaultdict
from pathlib import Path
from typing import Any

DICTS_DIR = Path(__file__).resolve().parent.parent / "data" / "dicts"

_DICT_FILES = {
    "hi": "hi_IN.dic",
    "te": "te_IN.dic",
    "bn": "bn_BD.dic",
    "as": "as_IN.dic",
}

# Language-specific orthographic confusion swaps for high-accuracy 1-edit Indic corrections
_CONFUSION_PAIRS: dict[str, list[tuple[str, str]]] = {
    "hi": [
        ("ु", "ू"), ("ू", "ु"), ("ि", "ी"), ("ी", "ि"),
        ("ष", "श"), ("श", "ष"), ("स", "श"), ("श", "स"), ("ष", "स"), ("स", "ष"),
        ("ब", "व"), ("व", "ब"), ("ण", "न"), ("न", "ण"),
        ("ं", "ँ"), ("ँ", "ं"), ("ङ", "ं"), ("ञ", "ं"),
        ("ृ", "रि"), ("रि", "ृ"), ("ज", "ज़"), ("फ", "फ़"), ("क", "क़"),
        ("ड़", "ड"), ("ड", "ड़"), ("ढ़", "ढ"), ("ढ", "ढ़"),
    ],
    "te": [
        ("ా", ""), ("", "ా"),  # missing/extra aa-kar (e.g., అవగహన -> అవగాహన)
        ("ు", "ూ"), ("ూ", "ు"), ("ి", "ీ"), ("ీ", "ి"), ("ె", "ే"), ("ే", "ె"), ("ొ", "ో"), ("ో", "ొ"),
        ("బ", "భ"), ("భ", "బ"), ("ద", "ధ"), ("ధ", "ద"), ("గ", "ఘ"), ("ఘ", "గ"),
        ("ప", "ఫ"), ("ఫ", "ప"), ("త", "థ"), ("థ", "త"), ("ట", "ఠ"), ("ఠ", "ట"),
        ("క", "ఖ"), ("ఖ", "క"), ("చ", "ఛ"), ("ఛ", "చ"), ("జ", "ఝ"), ("ఝ", "జ"),
        ("డ", "ఢ"), ("ఢ", "డ"), ("శ", "ష"), ("ష", "శ"), ("స", "శ"), ("శ", "స"),
        ("ణ", "న"), ("న", "ణ"), ("ళ", "ల"), ("ల", "ళ"), ("ఱ", "ర"), ("ర", "ఱ"),
        ("వ", "ా"), ("ా", "వ"),
    ],
    "bn": [
        ("ন", "ণ"), ("ণ", "ন"), ("ি", "ী"), ("ী", "ি"), ("ু", "ূ"), ("ূ", "ু"),
        ("স", "শ"), ("শ", "স"), ("ষ", "শ"), ("শ", "ষ"), ("স", "ষ"), ("ষ", "স"),
        ("ক্ষ", "খ"), ("খ", "ক্ষ"), ("ৰ", "র"), ("ৱ", "ব"),
        ("য়", "য়"), ("ড়", "ড়"), ("ঢ়", "ঢ়"), ("ঁ", ""), ("", "ঁ"),
        ("ৎ", "ত"), ("ত", "ৎ"), ("ং", "ঙ"), ("ঙ", "ং"),
    ],
    "as": [
        ("র", "ৰ"), ("ব", "ৱ"), ("ৱ", "ব"),
        ("ি", "ী"), ("ী", "ি"), ("ু", "ূ"), ("ূ", "ু"),
        ("ন", "ণ"), ("ণ", "ন"), ("স", "শ"), ("শ", "স"), ("ষ", "শ"),
        ("ৎ", "ত"), ("ত", "ৎ"), ("ং", "ঙ"), ("ঙ", "ং"),
        ("য়", "য়"), ("য", "য়"), ("য়", "য"),
    ],
}

# Common grammatical suffixes we allow to strip during lookup to avoid false positives on valid inflections
_SUFFIXES: dict[str, tuple[str, ...]] = {
    "hi": ("ों", "ओं", "यों", "ियां", "ियाँ", "ने", "कर", "ता", "ती", "ते", "ना", "नी", "गा", "गी", "गे"),
    "te": ("లు", "లను", "లకు", "లో", "తో", "ను", "ని", "కు", "కి", "గా", "ము", "మై", "చే", "పై", "వల్ల", "కోసం", "అయిన", "ఉన్న", "ఇచ్చే", "చేసి", "యొక్క", "అనే", "కూడా", "నుండి", "ద్వారా", "తర్వాత"),
    "bn": ("গুলো", "গুলি", "দের", "র", "ের", "কে", "তে", "য়ে", "য়", "টি", "টা", "খানা", "সমূহ", "ভাবে", "কারী"),
    "as": ("বোৰ", "সমূহ", "সকল", "ৰ", "ৰপৰা", "লৈ", "ক", "ত", "ৰে", "য়ে", "ই", "টো", "জন", "গৰাকী", "খন", "ভাবে"),
}


class IndicDictionary:
    def __init__(self, lang_code: str, words: set[str]):
        self.lang_code = lang_code
        self.words = words
        # Index by (first_char, len_bucket) for super fast fuzzy lookup fallback
        self._by_prefix: dict[str, list[str]] = defaultdict(list)
        for w in words:
            if len(w) >= 2:
                self._by_prefix[w[0]].append(w)

    def is_valid(self, word: str) -> bool:
        wn = unicodedata.normalize("NFC", word.strip())
        if not wn or len(wn) < 2:
            return True
        if wn in self.words:
            return True
        # Check common Indic inflected forms so valid grammar isn't falsely flagged
        for suf in _SUFFIXES.get(self.lang_code, ()):
            if wn.endswith(suf) and len(wn) > len(suf) + 2:
                stem = wn[: -len(suf)]
                if stem in self.words or (stem + "ం") in self.words or (stem + "া") in self.words:
                    return True
        return False

    def suggest(self, word: str, max_results: int = 3) -> list[str]:
        wn = unicodedata.normalize("NFC", word.strip())
        candidates: list[str] = []
        seen: set[str] = set()

        # 1. Orthographic confusion substitutions (single & pairwise — highest precision!)
        for a, b in _CONFUSION_PAIRS.get(self.lang_code, []):
            if a == "":
                # Skip blanket insertions except common missing vowel handled explicitly
                continue
            start = 0
            while True:
                idx = wn.find(a, start)
                if idx == -1:
                    break
                cand = wn[:idx] + b + wn[idx + len(a):]
                if cand != wn and cand in self.words and cand not in seen:
                    seen.add(cand)
                    candidates.append(cand)
                start = idx + 1

        # Also check Telugu missing aa-kar after internal consonants (e.g., అవగహన -> అవగాహన)
        if self.lang_code == "te" and not candidates:
            for i in range(1, len(wn)):
                if "\u0C15" <= wn[i] <= "\u0C39":
                    cand = wn[: i + 1] + "\u0C3E" + wn[i + 1 :]
                    if cand in self.words and cand not in seen:
                        seen.add(cand)
                        candidates.append(cand)

        if candidates:
            return candidates[:max_results]

        # 2. Fast prefix+length-bounded difflib similarity search (same script only!)
        pool = [w for w in self._by_prefix.get(wn[0], []) if abs(len(w) - len(wn)) <= 2]
        if len(pool) > 3500:
            # Narrow to same first 2 chars first for speed
            two = [w for w in pool if len(w) >= 2 and len(wn) >= 2 and w[1] == wn[1]]
            pool = two if two else pool[:3500]
        if pool:
            matches = difflib.get_close_matches(wn, pool, n=max_results, cutoff=0.78)
            for m in matches:
                if m != wn and m not in seen:
                    seen.add(m)
                    candidates.append(m)

        return candidates[:max_results]


_CACHE: dict[str, IndicDictionary | None] = {}


def get_indic_dictionary(lang_code: str) -> IndicDictionary | None:
    if lang_code not in _DICT_FILES:
        return None
    if lang_code in _CACHE:
        return _CACHE[lang_code]
    dic_path = DICTS_DIR / _DICT_FILES[lang_code]
    if not dic_path.exists():
        _CACHE[lang_code] = None
        return None
    words: set[str] = set()
    try:
        lines = dic_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        for line in lines[1:]:
            w = line.strip().split("/")[0].split("\t")[0].split(" ")[0].strip()
            if w and len(w) >= 2:
                words.add(unicodedata.normalize("NFC", w))
        dic = IndicDictionary(lang_code, words)
        _CACHE[lang_code] = dic
        return dic
    except Exception:
        _CACHE[lang_code] = None
        return None


def get_loaded_dictionary_stats() -> dict[str, Any]:
    stats = {}
    for code, fname in _DICT_FILES.items():
        p = DICTS_DIR / fname
        if p.exists():
            dic = get_indic_dictionary(code)
            stats[code] = {"file": fname, "loaded": dic is not None, "word_count": len(dic.words) if dic else 0}
        else:
            stats[code] = {"file": fname, "loaded": False, "word_count": 0}
    return stats
