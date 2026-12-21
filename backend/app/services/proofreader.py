"""Modular multilingual spelling & grammar proofreading engine for BhashaProof AI.

Supports all 5 primary languages with genuine language-specific dictionaries & rules:
1. English  (en) — pyspellchecker + official typos + grammar/usage/punctuation/capitalization
2. Hindi    (hi) — LibreOffice hi_IN.dic (207k+ words) + orthography/matra/grammar/punctuation rules
3. Telugu   (te) — LibreOffice te_IN.dic (125k+ words) + gunintam/vattu/spelling/grammar/punctuation rules
4. Bengali  (bn) — LibreOffice bn_BD.dic (79k+ words)  + orthography/script-purity/grammar/punctuation rules
5. Assamese (as) — LibreOffice as_IN.dic (88k+ words)  + ৰ/ৱ script-purity/orthography/grammar/punctuation rules

Optional cloud/server layers when configured in backend/.env:
- LanguageTool server (LANGUAGETOOL_URL) — only for languages LanguageTool actually supports
- Gemini API (GEMINI_API_KEY) / OpenAI API (OPENAI_API_KEY) — contextual grammar checking

Strict rules:
- NEVER applies English grammar rules to Indian languages.
- NEVER translates an incorrect word into English.
- Corrections are ALWAYS returned in the exact same language & script as the original text.
- Protected government entities (dates, amounts, ref codes, legal refs, URLs, emails) are flagged for manual verification.
- Transparently reports supported vs partial automated grammar coverage per language.
"""
from __future__ import annotations
import json
import re
from typing import Any
import httpx
from spellchecker import SpellChecker

from app.config import settings
from app.languages import LANGUAGE_MAP
from app.services.indic_spell import get_indic_dictionary, get_loaded_dictionary_stats
from app.services.language_detect import detect_segment_language

_SPELL_CACHE: dict[str, SpellChecker] = {}


def _get_spellchecker(lang_code: str) -> SpellChecker | None:
    supported = {"en", "es", "fr", "de", "pt", "ru", "ar"}
    if lang_code not in supported:
        return None
    if lang_code not in _SPELL_CACHE:
        try:
            _SPELL_CACHE[lang_code] = SpellChecker(language=lang_code)
        except Exception:
            return None
    return _SPELL_CACHE[lang_code]


# Protected entity regexes — changes touching these require explicit human verification
_PROTECTED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Official reference/memo code", re.compile(r"\b(?:No\.|Memo|Ref|File|F\.No\.|Notification)\s*[A-Z0-9/\.\-]{4,}", re.I)),
    ("Reference code", re.compile(r"\b[A-Z]{2,}(?:/[A-Z0-9\-]+){2,}\b")),
    ("Financial amount", re.compile(r"(?:₹|Rs\.?|INR|USD|\$|EUR|€|£)\s*[\d,]+(?:\.\d+)?(?:\s*(?:lakh|lakhs|crore|crores|thousand|million|billion))?", re.I)),
    ("Date value", re.compile(r"\b(?:\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|\d{4}[/\-\.]\d{1,2}[/\-\.]\d{1,2})\b")),
    ("Legal section/act reference", re.compile(r"\b(?:Section|Sec\.|Article|Art\.|Clause|Rule|Act)\s+\d+[A-Za-z0-9\(\)\-]*", re.I)),
    ("Email/URL", re.compile(r"(?:https?://\S+|\b[\w\.\-]+@[\w\.\-]+\.\w+\b)")),
]

# ------------------------------------------------------------------
# 1. ENGLISH (en) — Curated official typos + grammar/usage rules
# ------------------------------------------------------------------
_EN_COMMON_TYPOS: dict[str, tuple[str, str]] = {
    "goverment": ("government", "Spelling error in official term 'government'."),
    "governement": ("government", "Spelling error in official term 'government'."),
    "depatment": ("department", "Spelling error in 'department'."),
    "departmant": ("department", "Spelling error in 'department'."),
    "offical": ("official", "Spelling error in 'official'."),
    "notificaton": ("notification", "Spelling error in 'notification'."),
    "notifcation": ("notification", "Spelling error in 'notification'."),
    "recieve": ("receive", "Spelling error ('i' before 'e' except after 'c')."),
    "recieved": ("received", "Spelling error in past tense 'received'."),
    "seperate": ("separate", "Spelling error in 'separate'."),
    "occured": ("occurred", "Double 'r' required in 'occurred'."),
    "accomodate": ("accommodate", "Double 'c' and double 'm' required in 'accommodate'."),
    "commitee": ("committee", "Spelling error in 'committee'."),
    "comittee": ("committee", "Spelling error in 'committee'."),
    "necesary": ("necessary", "Spelling error in 'necessary'."),
    "neccessary": ("necessary", "Spelling error in 'necessary'."),
    "maintanance": ("maintenance", "Spelling error in 'maintenance'."),
    "immediatly": ("immediately", "Spelling error in 'immediately'."),
    "documnet": ("document", "Spelling error in 'document'."),
    "minitry": ("ministry", "Spelling error in 'ministry'."),
    "minstry": ("ministry", "Spelling error in 'ministry'."),
    "finacial": ("financial", "Spelling error in 'financial'."),
    "finanacial": ("financial", "Spelling error in 'financial'."),
    "authoriy": ("authority", "Spelling error in 'authority'."),
    "autority": ("authority", "Spelling error in 'authority'."),
    "implimentation": ("implementation", "Spelling error in 'implementation'."),
    "implemetation": ("implementation", "Spelling error in 'implementation'."),
    "guidelins": ("guidelines", "Spelling error in 'guidelines'."),
    "enviroment": ("environment", "Spelling error in 'environment'."),
    "environmet": ("environment", "Spelling error in 'environment'."),
    "referance": ("reference", "Spelling error in 'reference'."),
    "refrence": ("reference", "Spelling error in 'reference'."),
    "aproval": ("approval", "Double 'p' required in 'approval'."),
    "approvel": ("approval", "Spelling error in 'approval'."),
    "amendemnt": ("amendment", "Spelling error in 'amendment'."),
    "amendmant": ("amendment", "Spelling error in 'amendment'."),
    "circuler": ("circular", "Spelling error in 'circular'."),
    "secratary": ("secretary", "Spelling error in 'secretary'."),
    "secretry": ("secretary", "Spelling error in 'secretary'."),
    "adress": ("address", "Double 'd' required in 'address'."),
    "benificiary": ("beneficiary", "Spelling error in 'beneficiary'."),
    "beneficary": ("beneficiary", "Spelling error in 'beneficiary'."),
    "tenderes": ("tenders", "Spelling error in 'tenders'."),
    "proccedure": ("procedure", "Spelling error in 'procedure'."),
    "proceduer": ("procedure", "Spelling error in 'procedure'."),
    "transperency": ("transparency", "Spelling error in 'transparency'."),
    "reponsibility": ("responsibility", "Spelling error in 'responsibility'."),
    "responsiblity": ("responsibility", "Spelling error in 'responsibility'."),
    "eligiblity": ("eligibility", "Spelling error in 'eligibility'."),
    "completly": ("completely", "Spelling error in 'completely'."),
    "calender": ("calendar", "Spelling error in 'calendar'."),
    "acheive": ("achieve", "Spelling error in 'achieve'."),
    "untill": ("until", "Only one 'l' in 'until'."),
    "thier": ("their", "Spelling error in 'their'."),
    "teh": ("the", "Transposed letters in 'the'."),
    "adn": ("and", "Transposed letters in 'and'."),
    "hte": ("the", "Transposed letters in 'the'."),
    "wich": ("which", "Spelling error in 'which'."),
    "bussiness": ("business", "Spelling error in 'business'."),
    "pubic": ("public", "Possible sensitive typo: 'pubic' instead of 'public'."),
    "statment": ("statement", "Spelling error in 'statement'."),
    "submited": ("submitted", "Double 't' required in 'submitted'."),
    "alloted": ("allotted", "Double 't' required in 'allotted'."),
    "writting": ("writing", "Single 't' in 'writing'."),
    "beggining": ("beginning", "Spelling error in 'beginning'."),
    "mispelled": ("misspelled", "Double 's' required in 'misspelled'."),
    "sucessful": ("successful", "Double 'c' and double 's' in 'successful'."),
    "sucessfully": ("successfully", "Spelling error in 'successfully'."),
    "developement": ("development", "No 'e' after 'p' in 'development'."),
    "educaton": ("education", "Spelling error in 'education'."),
    "heath": ("health", "Check spelling: 'health' vs 'heath'."),
    "welfaree": ("welfare", "Extra 'e' in 'welfare'."),
    "awarness": ("awareness", "Missing 'e' in 'awareness'."),
    "sanitaiton": ("sanitation", "Transposed letters in 'sanitation'."),
    "submisson": ("submission", "Missing 'i' in 'submission'."),
    "informaton": ("information", "Missing 'i' in 'information'."),
    "complaince": ("compliance", "Transposed letters in 'compliance'."),
    "regualtion": ("regulation", "Transposed letters in 'regulation'."),
    "adminstration": ("administration", "Missing 'i' in 'administration'."),
    "coordinaton": ("coordination", "Missing 'i' in 'coordination'."),
    "participaton": ("participation", "Missing 'i' in 'participation'."),
    "nominaton": ("nomination", "Missing 'i' in 'nomination'."),
    "conservaton": ("conservation", "Missing 'i' in 'conservation'."),
    "coopration": ("cooperation", "Missing 'e' in 'cooperation'."),
}

_EN_GRAMMAR_RULES: list[tuple[re.Pattern[str], Any, str, str, float]] = [
    (re.compile(r"\b(a)\s+([aeiouAEIOU][a-zA-Z]*)\b"),
     lambda m: None if m.group(2).lower().startswith(("uni", "eu", "one", "use", "usu", "eur")) else (f"an {m.group(2)}" if m.group(1) == "a" else f"An {m.group(2)}"),
     "grammar", "Use indefinite article 'an' before words starting with a vowel sound.", 0.86),
    (re.compile(r"\b(should|must|will|can|may|shall)\s+of\b", re.I),
     lambda m: f"{m.group(1)} have",
     "grammar", "Use 'have' instead of 'of' after modal verbs.", 0.96),
    (re.compile(r"\bmore\s+better\b", re.I), "better", "grammar", "Double comparative: use 'better' instead of 'more better'.", 0.95),
    (re.compile(r"\bin\s+order\s+to\s+to\b", re.I), "in order to", "repetition", "Duplicate preposition 'to'.", 0.97),
    (re.compile(r"\brevert\s+back\b", re.I), "revert", "usage", "Redundant expression: 'revert' already means reply/go back.", 0.84),
    (re.compile(r"\breturn\s+back\b", re.I), "return", "usage", "Redundant expression: remove 'back' after 'return'.", 0.85),
    (re.compile(r"\bdiscuss\s+about\b", re.I), "discuss", "grammar", "Transitive verb 'discuss' does not require 'about'.", 0.90),
    (re.compile(r"\bcomprises\s+of\b", re.I), "comprises", "usage", "Formal usage prefers 'comprises' without 'of' (or 'consists of').", 0.88),
    (re.compile(r"\b(informations|advices|furnitures|equipments)\b", re.I),
     lambda m: m.group(1)[:-1],
     "grammar", "Uncountable noun in English should not be pluralized with '-s'.", 0.92),
    (re.compile(r"\b(he|she|it|department|ministry|government|committee|board)\s+(are|were|have)\b", re.I),
     lambda m: f"{m.group(1)} {'is' if m.group(2).lower()=='are' else ('was' if m.group(2).lower()=='were' else 'has')}",
     "grammar", "Subject-verb agreement: singular subject takes a singular verb.", 0.80),
    (re.compile(r"\b(i)\b"), "I", "capitalization", "The first-person pronoun 'I' must always be capitalized.", 0.95),
    (re.compile(r"\bkindly\s+do\s+the\s+needful\b", re.I), "please take the necessary action", "usage", "Prefer clearer official wording: 'please take the necessary action'.", 0.72),
    (re.compile(r"\bpls\b", re.I), "please", "usage", "Avoid informal abbreviation 'pls' in official government documents.", 0.93),
    (re.compile(r"\bgovt\b(?!\.)", re.I), "Government", "usage", "Spell out 'Government' in formal correspondence.", 0.75),
    (re.compile(r"\bdept\b(?!\.)", re.I), "Department", "usage", "Spell out 'Department' in formal correspondence.", 0.75),
    (re.compile(r"\bno\s+any\b", re.I), "no", "grammar", "Redundant negation: use 'no' or 'not any'.", 0.90),
    (re.compile(r"\bwas\s+been\b", re.I), "has been", "grammar", "Incorrect auxiliary verb combination 'was been'.", 0.94),
    (re.compile(r"\bdoes\s+not\s+has\b", re.I), "does not have", "grammar", "Use base verb 'have' after 'does not'.", 0.96),
    (re.compile(r"\bdid\s+not\s+went\b", re.I), "did not go", "grammar", "Use base verb 'go' after 'did not'.", 0.96),
    (re.compile(r"\balot\b", re.I), "a lot", "spelling", "Write 'a lot' as two words.", 0.95),
    (re.compile(r"\binfront\b", re.I), "in front", "spelling", "'in front' should be written as two words.", 0.94),
]

_ALLOWLIST_WORDS = {
    "assam", "guwahati", "dispur", "telangana", "hyderabad", "andhra", "pradesh", "kolkata",
    "delhi", "mumbai", "india", "bharat", "bhashaproof", "nic", "gad", "pwd", "nhm", "rbi",
    "gst", "pan", "aadhaar", "ifsc", "upi", "pdfs", "docx", "xlsx", "pptx", "api", "ocr",
    "shri", "smt", "dr", "mr", "mrs", "ms", "prof", "hon", "ltd", "pvt", "rs", "inr", "crore",
    "crores", "lakh", "lakhs", "zilla", "panchayat", "tehsil", "taluk", "block", "gram",
    "nodal", "memorandum", "corrigendum", "addendum", "gazette", "directorate", "secretariat",
    "collectorate", "commissionerate", "docket", "sub-divisional", "annexure", "proforma",
}

# ------------------------------------------------------------------
# 2. HINDI (hi) — Official orthography, matra, sibilant & grammar rules
# ------------------------------------------------------------------
_HI_COMMON_TYPOS: dict[str, tuple[str, str]] = {
    "जागरुकता": ("जागरूकता", "Long u-matra (रू) required in Hindi word 'जागरूकता'."),
    "निर्देष": ("निर्देश", "Use palatal 'श' instead of retroflex 'ष' in 'निर्देश'."),
    "सुची": ("सूची", "Long u-matra (सू) required in 'सूची'."),
    "अधिसुचना": ("अधिसूचना", "Long u-matra (सू) required in official term 'अधिसूचना'."),
    "सरकारि": ("सरकारी", "Long i-matra (री) required in 'सरकारी'."),
    "कार्यलय": ("कार्यालय", "Missing 'ा' matra in 'कार्यालय'."),
    "मंञालय": ("मंत्रालय", "Incorrect conjunct character in 'मंत्रालय'."),
    "मन्त्रालय": ("मंत्रालय", "Standardize anusvara usage to 'मंत्रालय' per Central Hindi Directorate style."),
    "सूचंना": ("सूचना", "Extra anusvara in 'सूचना'."),
    "नियुक्ती": ("नियुक्ति", "Short i-matra (क्ति) required in 'नियुक्ति'."),
    "अवस्यक": ("आवश्यक", "Incorrect vowel and sibilant in 'आवश्यक'."),
    "आवस्यक": ("आवश्यक", "Use palatal 'श' instead of 'स' in 'आवश्यक'."),
    "समीक्षाआ": ("समीक्षा", "Duplicate vowel matra in 'समीक्षा'."),
    "दिनाक": ("दिनांक", "Missing anusvara in 'दिनांक'."),
    "अनुरोध्द": ("अनुरोध", "Extra halant/consonant in 'अनुरोध'."),
    "स्वच्छंता": ("स्वच्छता", "Extra anusvara in 'स्वच्छता'."),
    "स्वछता": ("स्वच्छता", "Missing half 'च' in 'स्वच्छता'."),
    "विकाश": ("विकास", "Use dental 'स' instead of palatal 'श' in 'विकास'."),
    "शासनिक": ("प्रशासनिक", "Verify official term: 'प्रशासनिक' is typically intended."),
    "सहीयोग": ("सहयोग", "Extra 'ी' matra in 'सहयोग'."),
    "सहयोगीता": ("सहयोगिता", "Short i-matra (गि) required in 'सहयोगिता'."),
    "प्रक्रीया": ("प्रक्रिया", "Short i-matra (क्रि) required in 'प्रक्रिया'."),
    "समितिी": ("समिति", "Duplicate vowel matra in 'समिति'."),
    "अधिकारीयों": ("अधिकारियों", "Short i-matra (रि) required before plural '-यों' in 'अधिकारियों'."),
    "कर्मचारि": ("कर्मचारी", "Long i-matra (री) required in 'कर्मचारी'."),
    "नागरिकता़": ("नागरिकता", "Unexpected nukta in 'नागरिकता'."),
    "अन्तिम": ("अंतिम", "Standardize anusvara usage to 'अंतिम'."),
    "किये": ("किए", "Standard formal Hindi spelling prefers 'किए'."),
    "दिये": ("दिए", "Standard formal Hindi spelling prefers 'दिए'."),
    "लिये": ("लिए", "Standard formal Hindi spelling prefers 'लिए'."),
    "गयी": ("गई", "Standard formal Hindi spelling prefers 'गई'."),
    "हुयी": ("हुई", "Standard formal Hindi spelling prefers 'हुई'."),
    "उपलब्घ": ("उपलब्ध", "Use 'ध' instead of 'घ' in 'उपलब्ध'."),
    "प्रमाणीत": ("प्रमाणित", "Short i-matra (णि) required in 'प्रमाणित'."),
    "अर्थात": ("अर्थात्", "Standard Sanskritized Hindi spelling includes halant: 'अर्थात्'."),
    "उपरोक्त": ("उपर्युक्त", "Preferred formal Hindi usage is 'उपर्युक्त' instead of 'उपरोक्त'."),
    "अनुसासर": ("अनुसार", "Extra 'स' in 'अनुसार'."),
    "आवेदनपञ": ("आवेदनपत्र", "Use 'त्र' instead of 'ञ' in 'आवेदनपत्र'."),
    "कार्रवायी": ("कार्रवाई", "Standard official Hindi spelling is 'कार्रवाई'."),
    "संरक्षन": ("संरक्षण", "Use 'ण' instead of 'न' in 'संरक्षण'."),
    "परिक्षा": ("परीक्षा", "Long i-matra (री) required in 'परीक्षा'."),
    "परिवारिक": ("पारिवारिक", "Initial 'ा' matra required in 'पारिवारिक'."),
    "व्यवहारिक": ("व्यावहारिक", "Initial 'ा' matra required in 'व्यावहारिक'."),
    "सामाजीक": ("सामाजिक", "Short i-matra (जि) required in 'सामाजिक'."),
    "प्राथमीक": ("प्राथमिक", "Short i-matra (मि) required in 'प्राथमिक'."),
    "स्वास्थ": ("स्वास्थ्य", "Missing '्य' at the end of 'स्वास्थ्य'."),
    "आशारित": ("आधारित", "Use 'ध' instead of 'श' in 'आधारित'."),
    "निरिछण": ("निरीक्षण", "Use 'री' and 'क्ष' in 'निरीक्षण'."),
    "निरीछण": ("निरीक्षण", "Use 'क्ष' instead of 'छ' in 'निरीक्षण'."),
    "उदेश्य": ("उद्देश्य", "Double 'द' (उद्देश्य) required in 'उद्देश्य'."),
    "पर्याप्तं": ("पर्याप्त", "Unnecessary anusvara at the end of 'पर्याप्त'."),
    "पर्यावरण्": ("पर्यावरण", "Trailing halant in 'पर्यावरण'."),
    "अनिवारय": ("अनिवार्य", "Missing reph 'र्' in 'अनिवार्य'."),
}

_HI_GRAMMAR_RULES: list[tuple[re.Pattern[str], str, str, str, float]] = [
    (re.compile(r"सभी\s+विभागों\s+को\s+सूचित\s+किया\s+जाता\s+है\s+की\b"), "सभी विभागों को सूचित किया जाता है कि", "grammar", "Use conjunction 'कि' (short i-matra), not 'की' (possessive), in this Hindi clause.", 0.92),
    (re.compile(r"\b(?:है|था|होगा)\s+की\b"), None, "grammar", "Check whether conjunction 'कि' (short i-matra) is intended instead of 'की'.", 0.72),
    (re.compile(r"\bबहत\s+अच्छा\b"), "बहुत अच्छा", "spelling", "Spelling error: use 'बहुत' instead of 'बहत'.", 0.90),
    (re.compile(r"\bआपका\s+आभारी\s+रहूगा\b"), "आपका आभारी रहूँगा", "spelling", "Chandrabindu required on 'रहूँगा'.", 0.88),
    (re.compile(r"के\s+अलावा\s+के\s+अलावा"), "के अलावा", "repetition", "Repeated Hindi phrase 'के अलावा'.", 0.95),
    (re.compile(r"किया\s+गया\s+है\s+गया"), "किया गया है", "repetition", "Repeated Hindi verb 'गया'.", 0.94),
    (re.compile(r"में\s+में\b"), "में", "repetition", "Repeated postposition 'में'.", 0.95),
    (re.compile(r"के\s+के\b"), "के", "repetition", "Repeated postposition 'के'.", 0.95),
    (re.compile(r"का\s+का\b"), "का", "repetition", "Repeated postposition 'का'.", 0.95),
    (re.compile(r"की\s+की\b"), "की", "repetition", "Repeated postposition 'की'.", 0.95),
    (re.compile(r"को\s+को\b"), "को", "repetition", "Repeated postposition 'को'.", 0.95),
    (re.compile(r"से\s+से\b"), "से", "repetition", "Repeated postposition 'से'.", 0.95),
    (re.compile(r"है\s+है\b"), "है", "repetition", "Repeated auxiliary verb 'है'.", 0.95),
    (re.compile(r"सभी\s+अधिकारी\s+ने\b"), "सभी अधिकारियों ने", "grammar", "Plural oblique case required before 'ने': 'सभी अधिकारियों ने'.", 0.87),
    (re.compile(r"हम\s+सब\s+ने\s+किया\s+हूँ"), "हम सबने किया है", "grammar", "Verb agreement error: plural subject 'हम सब' takes 'है'/'हैं', not 'हूँ'.", 0.90),
    (re.compile(r"वे\s+लोग\s+जा\s+रहा\s+है"), "वे लोग जा रहे हैं", "grammar", "Plural verb agreement required: 'जा रहे हैं'.", 0.92),
    (re.compile(r"कृपया\s+करके\b"), "कृपया", "usage", "Redundant phrase: 'कृपया' alone is sufficient in formal Hindi.", 0.84),
    (re.compile(r"पुनः\s+वापस\b"), "वापस", "usage", "Redundant expression: remove 'पुनः' before 'वापस'.", 0.85),
    (re.compile(r"केवल\s+मात्र\b"), "केवल", "usage", "Redundant expression: use either 'केवल' or 'मात्र'.", 0.85),
]

# ------------------------------------------------------------------
# 3. TELUGU (te) — Official spelling, gunintam, vattu & grammar rules
# ------------------------------------------------------------------
_TE_COMMON_TYPOS: dict[str, tuple[str, str]] = {
    "అవగహన": ("అవగాహన", "Missing long vowel sign (గా) in Telugu word 'అవగాహన'."),
    "పరిశుబ్రత": ("పరిశుభ్రత", "Use aspirated consonant 'భ' (భ్ర) instead of 'బ' (బ్ర) in 'పరిశుభ్రత'."),
    "సమర్పించవలి": ("సమర్పించాలి", "Incorrect verb ending: use 'సమర్పించాలి' (must submit)."),
    "ప్రబుత్వ": ("ప్రభుత్వ", "Use aspirated 'భ' (భు) instead of 'బ' (బు) in 'ప్రభుత్వ'."),
    "ప్రబుత్వం": ("ప్రభుత్వం", "Use aspirated 'భ' (భు) instead of 'బ' (బు) in 'ప్రభుత్వం'."),
    "ప్రబుత్వము": ("ప్రభుత్వము", "Use aspirated 'భ' (భు) in 'ప్రభుత్వము'."),
    "అదికారులు": ("అధికారులు", "Use aspirated 'ధ' (ధి) instead of 'ద' (ది) in 'అధికారులు'."),
    "అదికారి": ("అధికారి", "Use aspirated 'ధ' (ధి) instead of 'ద' (ది) in 'అధికారి'."),
    "అదికారిక": ("అధికారిక", "Use aspirated 'ధ' (ధి) in official term 'అధికారిక'."),
    "అదికార": ("అధికార", "Use aspirated 'ధ' (ధి) in 'అధికార'."),
    "నివేధిక": ("నివేదిక", "Use unaspirated 'ద' (ది) instead of 'ధ' (ధి) in 'నివేదిక'."),
    "విద్యాబ్యాసం": ("విద్యాభ్యాసం", "Use aspirated 'భ' (భ్యా) in 'విద్యాభ్యాసం'."),
    "అబివృద్ధి": ("అభివృద్ధి", "Use aspirated 'భ' (భి) instead of 'బ' (బి) in 'అభివృద్ధి'."),
    "సంక్షేమం": ("సంక్షేమం", "ok"),
    "సంక్షెమం": ("సంక్షేమం", "Long e-kar (క్షే) required in 'సంక్షేమం'."),
    "పథకలు": ("పథకాలు", "Missing long vowel sign (కా) in plural 'పథకాలు'."),
    "పదకాలు": ("పథకాలు", "Use aspirated 'థ' instead of 'ద' in 'పథకాలు'."),
    "పదకం": ("పథకం", "Use aspirated 'థ' instead of 'ద' in 'పథకం'."),
    "ఉత్తర్వుు": ("ఉత్తర్వు", "Duplicate vowel sign in 'ఉత్తర్వు'."),
    "ఉత్తరులు": ("ఉత్తర్వులు", "Incorrect conjunct: use 'ఉత్తర్వులు'."),
    "సూచణలు": ("సూచనలు", "Use dental 'న' instead of retroflex 'ణ' in 'సూచనలు'."),
    "సుచనలు": ("సూచనలు", "Long u-kar (సూ) required in 'సూచనలు'."),
    "సుచన": ("సూచన", "Long u-kar (సూ) required in 'సూచన'."),
    "నిర్ణయము": ("నిర్ణయం", "Modern standard Telugu prefers 'నిర్ణయం'."),
    "విబగం": ("విభాగం", "Use aspirated 'భ' and long vowel (భా) in 'విభాగం'."),
    "విబాగం": ("విభాగం", "Use aspirated 'భ' (భా) instead of 'బ' (బా) in 'విభాగం'."),
    "శాక": ("శాఖ", "Use aspirated 'ఖ' instead of 'క' in 'శాఖ'."),
    "పౌరులందరు": ("పౌరులందరూ", "Long u-kar (రూ) required in emphatic 'పౌరులందరూ'."),
    "అధికారులందరు": ("అధికారులందరూ", "Long u-kar (రూ) required in emphatic 'అధికారులందరూ'."),
    "తప్పనిసరిగ": ("తప్పనిసరిగా", "Long aa-kar (గా) required in adverb 'తప్పనిసరిగా'."),
    "బాగ్యస్వామ్యం": ("భాగస్వామ్యం", "Use aspirated 'భ' (భా) in 'భాగస్వామ్యం'."),
    "బాద్యాత": ("బాధ్యత", "Use aspirated 'ధ' (ధ్య) in 'బాధ్యత'."),
    "బాద్యత": ("బాధ్యత", "Use aspirated 'ధ' (ధ్య) instead of 'ద' in 'బాధ్యత'."),
    "విధ్యా": ("విద్యా", "Use unaspirated 'ద' (ద్యా) instead of 'ధ' in 'విద్యా'."),
    "విధ్య": ("విద్య", "Use unaspirated 'ద' (ద్య) instead of 'ధ' in 'విద్య'."),
    "సహాకారం": ("సహకారం", "Short vowel 'హ' required in 'సహకారం'."),
    "ప్రజారోఘ్యం": ("ప్రజారోగ్యం", "Use unaspirated 'గ' (గ్య) instead of 'ఘ' in 'ప్రజారోగ్యం'."),
    "ఆరోఘ్యం": ("ఆరోగ్యం", "Use unaspirated 'గ' (గ్య) instead of 'ఘ' in 'ఆరోగ్యం'."),
    "ఆరోఘ్య": ("ఆరోగ్య", "Use unaspirated 'గ' (గ్య) in 'ఆరోగ్య'."),
    "శుబ్రత": ("శుభ్రత", "Use aspirated 'భ' (భ్ర) instead of 'బ' (బ్ర) in 'శుభ్రత'."),
    "పరిశీలనగ": ("పరిశీలనగా", "Long aa-kar (గా) required in 'పరిశీలనగా'."),
    "అమలుపర్చాలి": ("అమలు పరచాలి", "Standard spacing/spelling: 'అమలు పరచాలి'."),
    "సంభందించిన": ("సంబంధించిన", "Use unaspirated 'బ' (బం) and aspirated 'ధ' (ధిం) in 'సంబంధించిన'."),
    "సంబందించిన": ("సంబంధించిన", "Use aspirated 'ధ' (ధిం) instead of 'ద' in 'సంబంధించిన'."),
    "సమాచారము": ("సమాచారం", "Modern standard Telugu prefers 'సమాచారం'."),
    "నిరంతరము": ("నిరంతరం", "Modern standard Telugu prefers 'నిరంతరం'."),
    "అవసరము": ("అవసరం", "Modern standard Telugu prefers 'అవసరం'."),
    "జారూగుతుంది": ("జరుగుతుంది", "Incorrect vowel sign (రూ → రు) in 'జరుగుతుంది'."),
    "కార్యాాలయం": ("కార్యాలయం", "Duplicate aa-kar in 'కార్యాలయం'."),
    "కార్యలయం": ("కార్యాలయం", "Missing long vowel sign (ర్యా) in 'కార్యాలయం'."),
    "జిల్ల": ("జిల్లా", "Long aa-kar (ల్లా) required in 'జిల్లా'."),
    "జిల్లాల": ("జిల్లాల", "ok"),
    "నియామకలు": ("నియామకాలు", "Missing long vowel sign (కా) in plural 'నియామకాలు'."),
    "సమావెశం": ("సమావేశం", "Long e-kar (వే) required in 'సమావేశం'."),
    "అమోదం": ("ఆమోదం", "Initial long vowel 'ఆ' required in 'ఆమోదం'."),
    "అదేశాలు": ("ఆదేశాలు", "Initial long vowel 'ఆ' required in 'ఆదేశాలు'."),
    "అదేశం": ("ఆదేశం", "Initial long vowel 'ఆ' required in 'ఆదేశం'."),
    "తారీకు": ("తేదీ", "In official Telugu circulars, prefer 'తేదీ' instead of colloquial 'తారీకు'."),
    "సేవలుு": ("సేవలు", "Stray non-Telugu vowel sign detected."),
    "ప్రజలందరు": ("ప్రజలందరూ", "Long u-kar (రూ) required in emphatic 'ప్రజలందరూ'."),
}

_TE_GRAMMAR_RULES: list[tuple[re.Pattern[str], str, str, str, float]] = [
    (re.compile(r"మరియు\s+మరియు"), "మరియు", "repetition", "Repeated Telugu conjunction 'మరియు'.", 0.95),
    (re.compile(r"చేయవలెను\s+చేయవలెను"), "చేయవలెను", "repetition", "Repeated Telugu verb.", 0.94),
    (re.compile(r"సమర్పించ\s+వలి"), "సమర్పించాలి", "grammar", "Verb suffix error: use 'సమర్పించాలి'.", 0.90),
    (re.compile(r"చేయ\s+బడ్డది"), "చేయబడింది", "grammar", "Prefer standard modern Telugu passive verb 'చేయబడింది'.", 0.85),
    (re.compile(r"యొక్క\s+యొక్క"), "యొక్క", "repetition", "Repeated possessive particle 'యొక్క'.", 0.95),
    (re.compile(r"చాలా\s+చాలా\s+ముఖ్యం"), "చాలా ముఖ్యం", "usage", "Avoid repeating 'చాలా' in formal official Telugu documents.", 0.78),
    (re.compile(r"వివరాలు\s+సమర్పించాలి\s+సమర్పించాలి"), "వివరాలు సమర్పించాలి", "repetition", "Repeated Telugu verb 'సమర్పించాలి'.", 0.95),
    (re.compile(r"ప్రతి\s+ఒక్కరు\s+తప్పనిసరిగ\b"), "ప్రతి ఒక్కరూ తప్పనిసరిగా", "grammar", "Long vowel endings required: 'ప్రతి ఒక్కరూ తప్పనిసరిగా'.", 0.88),
]

# ------------------------------------------------------------------
# 4. BENGALI (bn) — Official orthography, script purity & grammar rules
# ------------------------------------------------------------------
_BN_COMMON_TYPOS: dict[str, tuple[str, str]] = {
    "সংরক্ষন": ("সংরক্ষণ", "Use retroflex 'ণ' instead of dental 'ন' in 'সংরক্ষণ'."),
    "মনোনিত": ("মনোনীত", "Long i-kar (নী) required in Bengali word 'মনোনীত'."),
    "গ্রহন": ("গ্রহণ", "Use retroflex 'ণ' instead of dental 'ন' in 'গ্রহণ'."),
    "চৰকাৰ": ("সরকার", "Bengali document contains Assamese 'ৰ' (U+09F0); use Bengali 'র' (U+09B0) for 'সরকার'."),
    "অধিসুচনা": ("অধিসূচনা", "Long u-kar (সূ) required in 'অধিসূচনা'."),
    "সরকারী": ("সরকারি", "Bangla Academy standard prefers short i-kar in 'সরকারি'."),
    "কার্য্য": ("কার্য", "Modern Bengali spelling prefers 'কার্য' without redundant j-phala."),
    "পুর্ব": ("পূর্ব", "Long u-kar (পূ) required in 'পূর্ব'."),
    "নিম্নলিখীত": ("নিম্নলিখিত", "Short i-kar (খি) required in 'নিম্নলিখিত'."),
    "সকলকো": ("সকলকে", "Unexpected matra in 'সকলকে'."),
    "দপ্তরসমুহ": ("দপ্তরসমূহ", "Long u-kar (মূ) required in 'দপ্তরসমূহ'."),
    "সহযোগীতা": ("সহযোগিতা", "Short i-kar (গি) required in 'সহযোগিতা'."),
    "নিরীক্ষন": ("নিরীক্ষণ", "Use retroflex 'ণ' instead of 'ন' in 'নিরীক্ষণ'."),
    "পরীক্ষন": ("পরীক্ষণ", "Use retroflex 'ণ' instead of 'ন' in 'পরীক্ষণ'."),
    "বিতরন": ("বিতরণ", "Use retroflex 'ণ' instead of 'ন' in 'বিতরণ'."),
    "অনুমোদনপত্র": ("অনুমোদনপত্র", "ok"),
    "প্রমান": ("প্রমাণ", "Use retroflex 'ণ' instead of 'ন' in 'প্রমাণ'."),
    "প্রমানপত্র": ("প্রমাণপত্র", "Use retroflex 'ণ' instead of 'ন' in 'প্রমাণপত্র'."),
    "নির্দেশনা": ("নির্দেশনা", "ok"),
    "নির্দেশিকাা": ("নির্দেশিকা", "Duplicate vowel sign in 'নির্দেশিকা'."),
    "প্রসাশন": ("প্রশাসন", "Swap sibilants: palatal 'শ' then dental 'স' in 'প্রশাসন'."),
    "প্রসাশনিক": ("প্রশাসনিক", "Use palatal 'শ' then dental 'স' in 'প্রশাসনিক'."),
    "জনগন": ("জনগণ", "Use retroflex 'ণ' instead of 'ন' in 'জনগণ'."),
    "কারন": ("কারণ", "Use retroflex 'ণ' instead of 'ন' in 'কারণ'."),
    "পুনরায়": ("পুনরায়", "ok"),
    "পূনরায়": ("পুনরায়", "Short u-kar (পু) required in 'পুনরায়'."),
    "উদ্দেশ্য": ("উদ্দেশ্য", "ok"),
    "উদেশ্য": ("উদ্দেশ্য", "Double 'দ' (দ্দ) required in 'উদ্দেশ্য'."),
    "স্বাক্ষরকারী": ("স্বাক্ষরকারী", "ok"),
    "সাক্ষরকারী": ("স্বাক্ষরকারী", "Missing ba-phala in 'স্বাক্ষরকারী' (signatory)."),
    "অঙ্গীকার": ("অঙ্গীকার", "ok"),
    "অঙ্গিকার": ("অঙ্গীকার", "Long i-kar (গী) required in 'অঙ্গীকার'."),
    "সমিতী": ("সমিতি", "Short i-kar (তি) required in 'সমিতি'."),
    "নিতিমালা": ("নীতিমালা", "Long i-kar (নী) required in 'নীতিমালা'."),
    "জানানও": ("জানানো", "Use o-kar (নো) in 'জানানো'."),
    "কর্তৃপক্ষের": ("কর্তৃপক্ষের", "ok"),
    "কতৃপক্ষ": ("কর্তৃপক্ষ", "Missing reph 'র্' in 'কর্তৃপক্ষ'."),
    "সংশোধন": ("সংশোধন", "ok"),
    "সংসোধন": ("সংশোধন", "Use palatal 'শ' instead of 'স' in 'সংশোধন'."),
    "নিয়োগ": ("নিয়োগ", "ok"),
    "নীয়োগ": ("নিয়োগ", "Short i-kar (নি) required in 'নিয়োগ'."),
    "উপস্থীত": ("উপস্থিত", "Short i-kar (থি) required in 'উপস্থিত'."),
    "সচেতণতা": ("সচেতনতা", "Use dental 'ন' instead of retroflex 'ণ' in 'সচেতনতা'."),
    "পরিবেশন": ("পরিবেশন", "ok"),
    "পরীবেশ": ("পরিবেশ", "Short i-kar (রি) required in 'পরিবেশ'."),
    "পৰিৱেশ": ("পরিবেশ", "Bengali text contains Assamese 'ৰ'/'ৱ'; use Bengali 'পরিবেশ'."),
}

_BN_GRAMMAR_RULES: list[tuple[re.Pattern[str], str, str, str, float]] = [
    (re.compile(r"এবং\s+এবং"), "এবং", "repetition", "Repeated Bengali conjunction 'এবং'.", 0.95),
    (re.compile(r"করা\s+করা\s+হবে"), "করা হবে", "repetition", "Repeated Bengali verb 'করা'.", 0.95),
    (re.compile(r"হবে\s+হবে\b"), "হবে", "repetition", "Repeated Bengali auxiliary verb 'হবে'.", 0.94),
    (re.compile(r"পুনরায়\s+আবার\b"), "পুনরায়", "usage", "Redundant expression: remove 'আবার' after 'পুনরায়'.", 0.85),
    (re.compile(r"সব\s+সকল\b"), "সকল", "usage", "Redundant quantifier: use either 'সব' or 'সকল'.", 0.85),
    (re.compile(r"শুধুমাত্র\s+কেবল\b"), "কেবল", "usage", "Redundant expression in formal Bengali.", 0.84),
]

# ------------------------------------------------------------------
# 5. ASSAMESE (as) — Official orthography, ৰ/ৱ script purity & grammar rules
# ------------------------------------------------------------------
_AS_COMMON_TYPOS: dict[str, tuple[str, str]] = {
    "পৰিবেশ": ("পৰিৱেশ", "Assamese orthography requires Assamese Wa 'ৱ' (U+09F1) instead of 'ব' in 'পৰিৱেশ'."),
    "মনোনিত": ("মনোনীত", "Long i-kar (নী) required in Assamese word 'মনোনীত'."),
    "সহযোগীতা": ("সহযোগিতা", "Short i-kar (গি) required in Assamese word 'সহযোগিতা'."),
    "সরকার": ("চৰকাৰ", "Use Assamese official spelling 'চৰকাৰ' with Assamese 'ৰ' (U+09F0)."),
    "সরকারি": ("চৰকাৰী", "Use Assamese official spelling 'চৰকাৰী' with Assamese 'ৰ' (U+09F0)."),
    "অসমর": ("অসমৰ", "Use Assamese Ra 'ৰ' (U+09F0) instead of Bengali Ra 'র' (U+09B0)."),
    "অধিসুচনা": ("অধিসূচনা", "Long u-kar (সূ) required in 'অধিসূচনা'."),
    "প্রতিবেদন": ("প্ৰতিবেদন", "Use Assamese Ra 'ৰ' (U+09F0) in 'প্ৰতিবেদন'."),
    "মন্ত্রণালয়": ("মন্ত্ৰালয়", "Use Assamese Ra 'ৰ' (U+09F0) in 'মন্ত্ৰালয়'."),
    "তারিখ": ("তাৰিখ", "Use Assamese Ra 'ৰ' (U+09F0) in 'তাৰিখ'."),
    "নির্দেশ": ("নিৰ্দেশ", "Use Assamese Ra 'ৰ' (U+09F0) in 'নিৰ্দেশ'."),
    "কর্মচারী": ("কৰ্মচাৰী", "Use Assamese Ra 'ৰ' (U+09F0) in 'কৰ্মচাৰী'."),
    "করি": ("কৰি", "Use Assamese Ra 'ৰ' (U+09F0) instead of Bengali 'র'."),
    "পরিবেশ": ("পৰিৱেশ", "Use Assamese 'ৰ' and 'ৱ' in 'পৰিৱেশ'."),
    "বিতৰন": ("বিতৰণ", "Use retroflex 'ণ' instead of 'ন' in 'বিতৰণ'."),
    "সংৰক্ষন": ("সংৰক্ষণ", "Use retroflex 'ণ' instead of 'ন' in 'সংৰক্ষণ'."),
    "গ্ৰহন": ("গ্ৰহণ", "Use retroflex 'ণ' instead of 'ন' in 'গ্ৰহণ'."),
    "প্ৰমান": ("প্ৰমাণ", "Use retroflex 'ণ' instead of 'ন' in 'প্ৰমাণ'."),
    "কাৰন": ("কাৰণ", "Use retroflex 'ণ' instead of 'ন' in 'কাৰণ'."),
    "জনগন": ("জনগণ", "Use retroflex 'ণ' instead of 'ন' in 'জনগণ'."),
    "সমিতী": ("সমিতি", "Short i-kar (তি) required in 'সমিতি'."),
    "নিতি": ("নীতি", "Long i-kar (নী) required in 'নীতি'."),
    "উপস্থীত": ("উপস্থিত", "Short i-kar (থি) required in 'উপস্থিত'."),
    "নিম্নলিখীত": ("নিম্নলিখিত", "Short i-kar (খি) required in 'নিম্নলিখিত'."),
    "সেৱা": ("সেৱা", "ok"),
    "সেবা": ("সেৱা", "Assamese orthography uses 'ৱ' (U+09F1) in 'সেৱা'."),
    "বিবাহ": ("বিবাহ", "ok"),
    "সদস্যসকলক": ("সদস্যসকলক", "ok"),
    "অৱসৰ": ("অৱসৰ", "ok"),
    "অবসৰ": ("অৱসৰ", "Use Assamese 'ৱ' (U+09F1) in 'অৱসৰ'."),
    "নব": ("নৱ", "Use Assamese 'ৱ' (U+09F1) in 'নৱ'."),
    "পৱিত্ৰ": ("পৱিত্ৰ", "ok"),
    "বিৱৰণ": ("বিৱৰণ", "ok"),
    "বিবৰণ": ("বিৱৰণ", "Use Assamese 'ৱ' (U+09F1) in 'বিৱৰণ'."),
    "সৰকাৰ": ("চৰকাৰ", "Standard Assamese spelling uses 'চ' in 'চৰকাৰ'."),
    "বিভাগীয়": ("বিভাগীয়", "ok"),
    "কৰা হৈছে।": ("কৰা হৈছে।", "ok"),
    "পুনৰায়": ("পুনৰায়", "ok"),
    "পৰীক্ষন": ("পৰীক্ষণ", "Use retroflex 'ণ' instead of 'ন' in 'পৰীক্ষণ'."),
    "কাৰ্য্যালয়": ("কাৰ্যালয়", "Modern Assamese orthography prefers 'কাৰ্যালয়'."),
    "অনুৰোধ্": ("অনুৰোধ", "Unexpected trailing halant in 'অনুৰোধ'."),
}

_AS_GRAMMAR_RULES: list[tuple[re.Pattern[str], str, str, str, float]] = [
    (re.compile(r"আৰু\s+আৰু"), "আৰু", "repetition", "Repeated Assamese conjunction 'আৰু'.", 0.95),
    (re.compile(r"কৰা\s+হৈছে\s+হৈছে"), "কৰা হৈছে", "repetition", "Repeated Assamese auxiliary 'হৈছে'.", 0.95),
    (re.compile(r"হয়\s+হয়\b"), "হয়", "repetition", "Repeated Assamese verb 'হয়'.", 0.94),
    (re.compile(r"পুনৰ\s+আকৌ\b"), "পুনৰ", "usage", "Redundant expression in Assamese: remove 'আকৌ' after 'পুনৰ'.", 0.85),
    (re.compile(r"সকলো\s+সকল\b"), "সকলো", "usage", "Redundant quantifier in Assamese.", 0.84),
]

_LANG_NAMES = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
    "bn": "Bengali",
    "as": "Assamese",
}


def get_proofreading_capabilities(lang_code: str) -> dict[str, Any]:
    """Honestly report which proofreading checks are active for a language."""
    dicts = get_loaded_dictionary_stats()
    llm_active = bool(settings.EXTERNAL_AI_ENABLED and (settings.GEMINI_API_KEY or settings.OPENAI_API_KEY))
    lt_active = bool(settings.LANGUAGETOOL_URL)

    if lang_code == "en":
        return {
            "language": "en",
            "name": "English",
            "support_level": "full",
            "spelling": "Full (pyspellchecker + official government typos)",
            "grammar": "Full rule-based" + (" + LanguageTool" if lt_active else "") + (" + LLM" if llm_active else ""),
            "punctuation": "Full",
            "notes": "English spelling, grammar, usage, capitalization, and punctuation checks are active.",
        }
    if lang_code == "hi":
        wc = dicts.get("hi", {}).get("word_count", 0)
        return {
            "language": "hi",
            "name": "Hindi",
            "support_level": "full" if llm_active else "partial_grammar",
            "spelling": f"Real dictionary (hi_IN.dic: {wc:,} words) + Hindi orthography rules",
            "grammar": "Contextual LLM + Hindi rules" if llm_active else "Partial (Hindi repetition, postposition, agreement & formal usage rules)",
            "punctuation": "Full (Devanagari danda '।', spacing & repetition)",
            "notes": "Hindi spelling & curated grammar rules active offline." + ("" if llm_active else " Configure GEMINI_API_KEY/OPENAI_API_KEY for full contextual Hindi grammar checking."),
        }
    if lang_code == "te":
        wc = dicts.get("te", {}).get("word_count", 0)
        return {
            "language": "te",
            "name": "Telugu",
            "support_level": "full" if llm_active else "partial_grammar",
            "spelling": f"Real dictionary (te_IN.dic: {wc:,} words) + Telugu gunintam/vattu rules",
            "grammar": "Contextual LLM + Telugu rules" if llm_active else "Partial (Telugu verb-ending, conjunction, repetition & formal usage rules)",
            "punctuation": "Full (spacing, repeated marks & script checks)",
            "notes": "Telugu spelling & curated grammar rules active offline." + ("" if llm_active else " Configure GEMINI_API_KEY/OPENAI_API_KEY for full contextual Telugu grammar checking."),
        }
    if lang_code == "bn":
        wc = dicts.get("bn", {}).get("word_count", 0)
        return {
            "language": "bn",
            "name": "Bengali",
            "support_level": "full" if llm_active else "partial_grammar",
            "spelling": f"Real dictionary (bn_BD.dic: {wc:,} words) + Bengali orthography & script-purity rules",
            "grammar": "Contextual LLM + Bengali rules" if llm_active else "Partial (Bengali repetition, redundancy & formal usage rules)",
            "punctuation": "Full (Bengali danda '।', spacing & repetition)",
            "notes": "Bengali spelling, Assamese 'ৰ'/'ৱ' script-mix detection & curated rules active offline." + ("" if llm_active else " Configure GEMINI_API_KEY/OPENAI_API_KEY for full contextual Bengali grammar checking."),
        }
    if lang_code == "as":
        wc = dicts.get("as", {}).get("word_count", 0)
        return {
            "language": "as",
            "name": "Assamese",
            "support_level": "full" if llm_active else "partial_grammar",
            "spelling": f"Real dictionary (as_IN.dic: {wc:,} words) + Assamese ৰ/ৱ & orthography rules",
            "grammar": "Contextual LLM + Assamese rules" if llm_active else "Partial (Assamese repetition, redundancy & formal usage rules)",
            "punctuation": "Full (Assamese danda '।', spacing & repetition)",
            "notes": "Assamese spelling, Bengali 'র'→'ৰ' and 'ৱ' script-purity checks active offline." + ("" if llm_active else " Configure GEMINI_API_KEY/OPENAI_API_KEY for full contextual Assamese grammar checking."),
        }
    return {
        "language": lang_code,
        "name": LANGUAGE_MAP.get(lang_code, {}).get("name", lang_code.upper()),
        "support_level": "full" if llm_active else "basic",
        "spelling": "LLM" if llm_active else "Basic checks only (no local dictionary for this language)",
        "grammar": "LLM" if llm_active else "Unsupported offline",
        "punctuation": "Spacing & repeated punctuation",
        "notes": "Configure GEMINI_API_KEY or OPENAI_API_KEY for proofreading in this language.",
    }


def _check_protected(text: str, start: int, end: int) -> tuple[bool, str | None]:
    for reason, pat in _PROTECTED_PATTERNS:
        for m in pat.finditer(text):
            if m.start() < end and m.end() > start:
                return True, reason
    return False, None


def _context(text: str, start: int, end: int, radius: int = 45) -> str:
    s = max(0, start - radius)
    e = min(len(text), end + radius)
    prefix = "…" if s > 0 else ""
    suffix = "…" if e < len(text) else ""
    return f"{prefix}{text[s:e]}{suffix}"


def _proofread_block_local(block: dict[str, Any], default_lang: str, doc_script_hint: str | None = None) -> list[dict[str, Any]]:
    text = block.get("text") or ""
    if not text.strip():
        return []

    # Paragraph-level detection when auto!
    if default_lang and default_lang != "auto":
        lang = default_lang
    else:
        lang = block.get("detected_language") or detect_segment_language(text)["code"]
        if lang == "bn" and doc_script_hint == "as" and "র" not in text:
            lang = "as"

    page_num = block.get("page_number", 1)
    p_idx = block.get("index", 0)
    block_id = block["id"]
    findings: list[dict[str, Any]] = []
    seen_spans: set[tuple[int, int]] = set()

    def add_err(start: int, end: int, cat: str, orig: str, sugg: str, expl: str, conf: float, err_lang: str, engine: str = "local_rules"):
        if not orig or not sugg or orig == sugg:
            return
        if (start, end) in seen_spans:
            return
        for ss, se in seen_spans:
            if start < se and end > ss:
                return
        seen_spans.add((start, end))
        is_prot, prot_reason = _check_protected(text, start, end)
        findings.append({
            "block_id": block_id,
            "page_number": page_num,
            "paragraph_index": p_idx,
            "start_offset": start,
            "end_offset": end,
            "language": err_lang,
            "category": cat,
            "original_text": orig,
            "suggested_text": sugg,
            "context_snippet": _context(text, start, end),
            "explanation": expl,
            "confidence": round(conf, 2),
            "engine": engine,
            "is_protected_entity": is_prot,
            "protected_entity_reason": prot_reason,
        })

    # Script presence flags for accurate mixed-language handling
    has_latin = bool(re.search(r"[A-Za-z]{3,}", text))
    has_deva = bool(re.search(r"[\u0900-\u097F]{2,}", text))
    has_telugu = bool(re.search(r"[\u0C00-\u0C7F]{2,}", text))
    has_bn_as = bool(re.search(r"[\u0980-\u09FF]{2,}", text))

    # Determine whether Bengali-Assamese tokens should be treated as Assamese or Bengali
    ba_lang = "as" if (lang == "as" or (lang != "bn" and ("ৰ" in text or "ৱ" in text))) else "bn"

    # 1. Language-agnostic spacing & punctuation checks
    for m in re.finditer(r" {2,}", text):
        add_err(m.start(), m.end(), "punctuation", m.group(0), " ", "Multiple consecutive spaces detected; use a single space.", 0.96, lang)

    for m in re.finditer(r"\s+([,.;:!?।])", text):
        add_err(m.start(), m.end(), "punctuation", m.group(0), m.group(1), "Unnecessary space before punctuation mark.", 0.94, lang)

    for m in re.finditer(r"([,;:])(?=[A-Za-z\u0900-\u09FF\u0C00-\u0C7F])", text):
        if not _check_protected(text, m.start(), m.end())[0]:
            add_err(m.start(), m.end(), "punctuation", m.group(1), f"{m.group(1)} ", "Missing space after punctuation mark.", 0.85, lang)

    for m in re.finditer(r"([!?।\.]{2,})(?<!\.\.\.)", text):
        if m.group(1) == "...":
            continue
        ch = m.group(1)[0]
        if ch == "." and len(m.group(1)) == 3:
            continue
        add_err(m.start(), m.end(), "punctuation", m.group(1), ch, "Repeated punctuation mark; replace with a single mark.", 0.91, lang)

    # 2. Repeated consecutive words (all scripts)
    for m in re.finditer(r"(?<!\S)([^\s,.;:!?।\"'()]+)\s+\1(?!\S)", text, re.I):
        word = m.group(1)
        if len(word) >= 2 and not word.isdigit():
            w_lang = detect_segment_language(word)["code"] if not word.isascii() else "en"
            add_err(m.start(), m.end(), "repetition", m.group(0), word, f"Repeated word '{word}' detected.", 0.92, w_lang)

    # ------------------------------------------------------------------
    # 3. ENGLISH rules — ONLY applied to Latin tokens/sentences!
    #    (Never applies English capitalization/grammar to Indic text.)
    # ------------------------------------------------------------------
    if lang == "en" or (has_latin and default_lang in ("auto", "")):
        for m in re.finditer(r"\b[A-Za-z]+\b", text):
            w = m.group(0)
            wl = w.lower()
            if wl in _EN_COMMON_TYPOS:
                corr, expl = _EN_COMMON_TYPOS[wl]
                if w.isupper():
                    corr = corr.upper()
                elif w[0].isupper():
                    corr = corr[0].upper() + corr[1:]
                add_err(m.start(), m.end(), "spelling", w, corr, expl, 0.95, "en", "en_rules")

        if lang == "en" or not (has_deva or has_telugu or has_bn_as):
            for pat, repl, cat, expl, conf in _EN_GRAMMAR_RULES:
                for m in pat.finditer(text):
                    if repl is None:
                        continue
                    new_val = repl(m) if callable(repl) else repl
                    if not new_val:
                        continue
                    if m.group(0)[0].isupper() and new_val and new_val[0].islower() and cat != "capitalization":
                        new_val = new_val[0].upper() + new_val[1:]
                    add_err(m.start(), m.end(), cat, m.group(0), new_val, expl, conf, "en", "en_rules")

            # English sentence capitalization — ONLY on English sentences!
            for m in re.finditer(r"(?:^|[.!?]\s+)([a-z][a-zA-Z]*)", text):
                word = m.group(1)
                if word in ("e.g.", "i.e.", "etc."):
                    continue
                if not _check_protected(text, m.start(1), m.end(1))[0] and block.get("type") not in ("table_cell",):
                    add_err(m.start(1), m.end(1), "capitalization", word, word[0].upper() + word[1:], "Sentence should begin with a capital letter.", 0.80, "en", "en_rules")

        sc = _get_spellchecker("en")
        if sc:
            for m in re.finditer(r"\b[a-zA-Z]{4,}\b", text):
                w = m.group(0)
                wl = w.lower()
                if wl in _ALLOWLIST_WORDS or wl in _EN_COMMON_TYPOS or w.isupper():
                    continue
                if _check_protected(text, m.start(), m.end())[0]:
                    continue
                if wl in sc:
                    continue
                if w[0].isupper() and m.start() > 0 and text[m.start()-2:m.start()].strip() not in (".", "!", "?", ""):
                    continue
                sugg = sc.correction(wl)
                if sugg and sugg != wl and len(sugg) > 1:
                    if w[0].isupper():
                        sugg = sugg[0].upper() + sugg[1:]
                    add_err(
                        m.start(), m.end(), "spelling", w, sugg,
                        f"Possible English spelling mistake: '{w}' is not found in the standard dictionary.",
                        0.76, "en", "pyspellchecker",
                    )

    # ------------------------------------------------------------------
    # 4. HINDI (hi) — Curated orthography + real hi_IN.dic (207k+ words) + grammar
    # ------------------------------------------------------------------
    if lang == "hi" or has_deva:
        for wrong, (corr, expl) in _HI_COMMON_TYPOS.items():
            for m in re.finditer(re.escape(wrong), text):
                cat = "usage" if "preferred formal" in expl.lower() else "spelling"
                add_err(m.start(), m.end(), cat, m.group(0), corr, expl, 0.92, "hi", "hi_rules")

        for pat, repl, cat, expl, conf in _HI_GRAMMAR_RULES:
            for m in pat.finditer(text):
                if repl is None:
                    continue
                add_err(m.start(), m.end(), cat, m.group(0), repl, expl, conf, "hi", "hi_rules")

        for m in re.finditer(r"([\u093E-\u094C])\1+", text):
            add_err(m.start(), m.end(), "spelling", m.group(0), m.group(1), "Repeated Devanagari vowel matra detected.", 0.94, "hi", "hi_rules")

        if block.get("type") == "paragraph" and re.search(r"[\u0900-\u097F]{2,}\.$", text.strip()):
            pos = text.rfind(".")
            add_err(pos, pos + 1, "punctuation", ".", "।", "Use Devanagari purna viram ('।') instead of ASCII period at sentence end.", 0.87, "hi", "hi_rules")

        # Real LibreOffice hi_IN.dic dictionary check
        hi_dic = get_indic_dictionary("hi")
        if hi_dic:
            for m in re.finditer(r"[\u0900-\u0963\u0970-\u097F]{3,}", text):
                w = m.group(0)
                if w in _HI_COMMON_TYPOS or hi_dic.is_valid(w):
                    continue
                if _check_protected(text, m.start(), m.end())[0]:
                    continue
                suggs = hi_dic.suggest(w, max_results=2)
                if suggs:
                    add_err(
                        m.start(), m.end(), "spelling", w, suggs[0],
                        f"Possible Hindi spelling mistake: '{w}' not found in hi_IN dictionary. Suggested correction in Hindi.",
                        0.74, "hi", "hi_IN.dic",
                    )

    # ------------------------------------------------------------------
    # 5. TELUGU (te) — Curated spelling + real te_IN.dic (125k+ words) + grammar
    # ------------------------------------------------------------------
    if lang == "te" or has_telugu:
        for wrong, (corr, expl) in _TE_COMMON_TYPOS.items():
            if corr == "ok":
                continue
            for m in re.finditer(re.escape(wrong), text):
                cat = "usage" if "prefer" in expl.lower() or "modern standard" in expl.lower() else "spelling"
                add_err(m.start(), m.end(), cat, m.group(0), corr, expl, 0.92, "te", "te_rules")

        for pat, repl, cat, expl, conf in _TE_GRAMMAR_RULES:
            for m in pat.finditer(text):
                add_err(m.start(), m.end(), cat, m.group(0), repl, expl, conf, "te", "te_rules")

        # Duplicate Telugu vowel signs / gunintam
        for m in re.finditer(r"([\u0C3E-\u0C4C])\1+", text):
            add_err(m.start(), m.end(), "spelling", m.group(0), m.group(1), "Repeated Telugu vowel sign (gunintam) detected.", 0.94, "te", "te_rules")

        # Real LibreOffice te_IN.dic dictionary check
        te_dic = get_indic_dictionary("te")
        if te_dic:
            for m in re.finditer(r"[\u0C00-\u0C7F]{3,}", text):
                w = m.group(0)
                if w in _TE_COMMON_TYPOS or te_dic.is_valid(w):
                    continue
                if _check_protected(text, m.start(), m.end())[0]:
                    continue
                suggs = te_dic.suggest(w, max_results=2)
                if suggs:
                    add_err(
                        m.start(), m.end(), "spelling", w, suggs[0],
                        f"Possible Telugu spelling mistake: '{w}' not found in te_IN dictionary. Suggested correction in Telugu.",
                        0.74, "te", "te_IN.dic",
                    )

    # ------------------------------------------------------------------
    # 6. ASSAMESE (as) — Curated orthography + ৰ/ৱ script purity + as_IN.dic (88k+ words)
    # ------------------------------------------------------------------
    if (lang == "as" or (has_bn_as and ba_lang == "as")):
        for wrong, (corr, expl) in _AS_COMMON_TYPOS.items():
            if corr == "ok":
                continue
            for m in re.finditer(re.escape(wrong), text):
                cat = "script" if "U+09F0" in expl or "U+09F1" in expl else "spelling"
                add_err(m.start(), m.end(), cat, m.group(0), corr, expl, 0.92, "as", "as_rules")

        for pat, repl, cat, expl, conf in _AS_GRAMMAR_RULES:
            for m in pat.finditer(text):
                add_err(m.start(), m.end(), cat, m.group(0), repl, expl, conf, "as", "as_rules")

        # Stray Bengali Ra 'র' in Assamese text
        if "র" in text:
            for m in re.finditer(r"[\u0980-\u09FF]*র[\u0980-\u09FF]*", text):
                w = m.group(0)
                add_err(
                    m.start(), m.end(), "script", w, w.replace("র", "ৰ"),
                    "Assamese text contains Bengali Ra 'র' (U+09B0). Replace with Assamese Ra 'ৰ' (U+09F0).",
                    0.93, "as", "as_rules",
                )

        if block.get("type") == "paragraph" and re.search(r"[\u0980-\u09FF]{2,}\.$", text.strip()):
            pos = text.rfind(".")
            add_err(pos, pos + 1, "punctuation", ".", "।", "Use Assamese/Indic purna viram ('।') instead of ASCII period at sentence end.", 0.85, "as", "as_rules")

        for m in re.finditer(r"([\u09BE-\u09CC])\1+", text):
            add_err(m.start(), m.end(), "spelling", m.group(0), m.group(1), "Repeated Assamese vowel sign detected.", 0.94, "as", "as_rules")

        as_dic = get_indic_dictionary("as")
        if as_dic:
            for m in re.finditer(r"[\u0980-\u09FF]{3,}", text):
                w = m.group(0)
                if w in _AS_COMMON_TYPOS or as_dic.is_valid(w):
                    continue
                if _check_protected(text, m.start(), m.end())[0]:
                    continue
                suggs = as_dic.suggest(w, max_results=2)
                if suggs:
                    add_err(
                        m.start(), m.end(), "spelling", w, suggs[0],
                        f"Possible Assamese spelling mistake: '{w}' not found in as_IN dictionary. Suggested correction in Assamese.",
                        0.74, "as", "as_IN.dic",
                    )

    # ------------------------------------------------------------------
    # 7. BENGALI (bn) — Curated orthography + script purity + bn_BD.dic (79k+ words)
    # ------------------------------------------------------------------
    if (lang == "bn" or (has_bn_as and ba_lang == "bn")):
        for wrong, (corr, expl) in _BN_COMMON_TYPOS.items():
            if corr == "ok":
                continue
            for m in re.finditer(re.escape(wrong), text):
                cat = "script" if "U+09F0" in expl or "Assamese" in expl else "spelling"
                add_err(m.start(), m.end(), cat, m.group(0), corr, expl, 0.92, "bn", "bn_rules")

        for pat, repl, cat, expl, conf in _BN_GRAMMAR_RULES:
            for m in pat.finditer(text):
                add_err(m.start(), m.end(), cat, m.group(0), repl, expl, conf, "bn", "bn_rules")

        if "ৰ" in text:
            for m in re.finditer(r"[\u0980-\u09FF]*ৰ[\u0980-\u09FF]*", text):
                w = m.group(0)
                add_err(
                    m.start(), m.end(), "script", w, w.replace("ৰ", "র"),
                    "Bengali text contains Assamese Ra 'ৰ' (U+09F0). Replace with Bengali Ra 'র' (U+09B0).",
                    0.93, "bn", "bn_rules",
                )

        if block.get("type") == "paragraph" and re.search(r"[\u0980-\u09FF]{2,}\.$", text.strip()):
            pos = text.rfind(".")
            add_err(pos, pos + 1, "punctuation", ".", "।", "Use Bengali purna viram ('।') instead of ASCII period at sentence end.", 0.85, "bn", "bn_rules")

        for m in re.finditer(r"([\u09BE-\u09CC])\1+", text):
            add_err(m.start(), m.end(), "spelling", m.group(0), m.group(1), "Repeated Bengali vowel sign detected.", 0.94, "bn", "bn_rules")

        bn_dic = get_indic_dictionary("bn")
        if bn_dic:
            for m in re.finditer(r"[\u0980-\u09FF]{3,}", text):
                w = m.group(0)
                if w in _BN_COMMON_TYPOS or bn_dic.is_valid(w):
                    continue
                if _check_protected(text, m.start(), m.end())[0]:
                    continue
                suggs = bn_dic.suggest(w, max_results=2)
                if suggs:
                    add_err(
                        m.start(), m.end(), "spelling", w, suggs[0],
                        f"Possible Bengali spelling mistake: '{w}' not found in bn_BD dictionary. Suggested correction in Bengali.",
                        0.74, "bn", "bn_BD.dic",
                    )

    # 8. Optional spellchecker for European languages
    if lang in ("es", "fr", "de", "pt", "ru", "ar"):
        sc = _get_spellchecker(lang)
        if sc:
            for m in re.finditer(r"\b[^\W\d_]{4,}\b", text, re.UNICODE):
                w = m.group(0)
                if w.isupper() or _check_protected(text, m.start(), m.end())[0]:
                    continue
                if w.lower() not in sc:
                    sugg = sc.correction(w.lower())
                    if sugg and sugg != w.lower():
                        add_err(m.start(), m.end(), "spelling", w, sugg, f"Possible spelling mistake in {LANGUAGE_MAP.get(lang, {}).get('name', lang)}.", 0.72, lang, "pyspellchecker")

    return findings


def _parse_llm_json(raw_text: str) -> list[dict[str, Any]]:
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.S).strip()
    data = json.loads(cleaned)
    if isinstance(data, dict) and "errors" in data:
        return data["errors"]
    if isinstance(data, list):
        return data
    return []


def _proofread_with_gemini(blocks: list[dict[str, Any]], source_language: str) -> list[dict[str, Any]]:
    lang_name = _LANG_NAMES.get(source_language, LANGUAGE_MAP.get(source_language, {}).get("name", source_language))
    payload_blocks = [
        {"block_id": b["id"], "page_number": b.get("page_number", 1), "text": b["text"]}
        for b in blocks[:60] if (b.get("text") or "").strip()
    ]
    prompt = (
        f"You are an expert official government document proofreader for {lang_name} and multilingual text. "
        "Detect spelling mistakes, grammatical errors, punctuation errors, incorrect word usage, "
        "sentence construction issues, repeated words, and script inconsistencies.\n"
        "STRICT RULES:\n"
        "- EVERY suggested_text MUST be in the EXACT SAME LANGUAGE AND SCRIPT as original_text.\n"
        "- NEVER translate a word into English.\n"
        "- DO NOT alter names, dates, numbers, financial amounts, addresses, reference IDs, or legal citations.\n"
        "- Provide concise explanations in English.\n"
        "Return STRICT JSON: {\"errors\": [{\"block_id\": str, \"language\": str, \"category\": "
        "\"spelling|grammar|punctuation|usage|repetition|capitalization|sentence|script\", "
        "\"original_text\": str, \"suggested_text\": str, \"explanation\": str, \"confidence\": number}]}.\n"
        f"Blocks:\n{json.dumps(payload_blocks, ensure_ascii=False)}"
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.GEMINI_MODEL}:generateContent"
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            url,
            params={"key": settings.GEMINI_API_KEY},
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            },
        )
        resp.raise_for_status()
        raw = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
    return _parse_llm_json(raw)


def _proofread_with_openai(blocks: list[dict[str, Any]], source_language: str) -> list[dict[str, Any]]:
    lang_name = _LANG_NAMES.get(source_language, LANGUAGE_MAP.get(source_language, {}).get("name", source_language))
    payload_blocks = [
        {"block_id": b["id"], "page_number": b.get("page_number", 1), "text": b["text"]}
        for b in blocks[:60] if (b.get("text") or "").strip()
    ]
    url = f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions"
    with httpx.Client(timeout=60.0) as client:
        resp = client.post(
            url,
            headers={"Authorization": f"Bearer {settings.OPENAI_API_KEY}"},
            json={
                "model": settings.OPENAI_MODEL,
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            f"You are a government document proofreader ({lang_name}). Suggest corrections STRICTLY "
                            "in the same language & script as the original text. Never translate into English. Never alter "
                            "official names, dates, amounts, or references. Return JSON: {\"errors\": [{\"block_id\", "
                            "\"language\", \"category\", \"original_text\", \"suggested_text\", \"explanation\", \"confidence\"}]}."
                        ),
                    },
                    {"role": "user", "content": json.dumps(payload_blocks, ensure_ascii=False)},
                ],
            },
        )
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"]
    return _parse_llm_json(raw)


def _proofread_with_languagetool(block: dict[str, Any], lang: str) -> list[dict[str, Any]]:
    # Only query LanguageTool for languages it actually supports
    lt_supported = {"en": "en-US", "hi": "hi-IN", "fr": "fr", "de": "de-DE", "es": "es", "pt": "pt", "ru": "ru-RU"}
    if lang not in lt_supported:
        return []
    url = f"{settings.LANGUAGETOOL_URL.rstrip('/')}/v2/check"
    with httpx.Client(timeout=20.0) as client:
        resp = client.post(url, data={"text": block["text"], "language": lt_supported[lang]})
        resp.raise_for_status()
        matches = resp.json().get("matches", [])
    results = []
    text = block["text"]
    for m in matches:
        reps = m.get("replacements", [])
        if not reps:
            continue
        start = m.get("offset", 0)
        end = start + m.get("length", 0)
        orig = text[start:end]
        sugg = reps[0]["value"]
        issue_type = m.get("rule", {}).get("issueType", "grammar").lower()
        cat = "spelling" if "misspell" in issue_type else ("punctuation" if "punct" in issue_type else "grammar")
        is_prot, prot_reason = _check_protected(text, start, end)
        results.append({
            "block_id": block["id"],
            "page_number": block.get("page_number", 1),
            "paragraph_index": block.get("index", 0),
            "start_offset": start,
            "end_offset": end,
            "language": lang,
            "category": cat,
            "original_text": orig,
            "suggested_text": sugg,
            "context_snippet": _context(text, start, end),
            "explanation": m.get("message", "LanguageTool suggestion."),
            "confidence": 0.85,
            "engine": "languagetool",
            "is_protected_entity": is_prot,
            "protected_entity_reason": prot_reason,
        })
    return results


def run_proofreading(
    blocks: list[dict[str, Any]],
    source_language: str = "auto",
    engine_preference: str = "auto",
) -> dict[str, Any]:
    """Run multilingual proofreading across document blocks with same-language corrections & honest coverage notes."""
    block_map = {b["id"]: b for b in blocks}
    findings: list[dict[str, Any]] = []
    notes: list[str] = []
    used_engines: list[str] = []
    detected_langs: set[str] = set()

    llm_allowed = settings.EXTERNAL_AI_ENABLED
    chosen_llm: str | None = None
    if engine_preference == "gemini" and llm_allowed and settings.GEMINI_API_KEY:
        chosen_llm = "gemini"
    elif engine_preference == "openai" and llm_allowed and settings.OPENAI_API_KEY:
        chosen_llm = "openai"
    elif engine_preference == "auto" and llm_allowed:
        if settings.GEMINI_API_KEY:
            chosen_llm = "gemini"
        elif settings.OPENAI_API_KEY:
            chosen_llm = "openai"

    # 1. Optional contextual LLM layer
    if chosen_llm:
        try:
            raw_errs = (
                _proofread_with_gemini(blocks, source_language)
                if chosen_llm == "gemini"
                else _proofread_with_openai(blocks, source_language)
            )
            used_engines.append(chosen_llm)
            for err in raw_errs:
                bid = err.get("block_id")
                b = block_map.get(bid)
                if not b:
                    continue
                orig = str(err.get("original_text", ""))
                sugg = str(err.get("suggested_text", ""))
                if not orig or not sugg or orig == sugg:
                    continue
                pos = b["text"].find(orig)
                if pos == -1:
                    continue
                end = pos + len(orig)
                is_prot, prot_reason = _check_protected(b["text"], pos, end)
                el = str(err.get("language") or (source_language if source_language != "auto" else (b.get("detected_language") or "en")))
                findings.append({
                    "block_id": bid,
                    "page_number": b.get("page_number", 1),
                    "paragraph_index": b.get("index", 0),
                    "start_offset": pos,
                    "end_offset": end,
                    "language": el,
                    "category": str(err.get("category", "usage")).lower(),
                    "original_text": orig,
                    "suggested_text": sugg,
                    "context_snippet": _context(b["text"], pos, end),
                    "explanation": str(err.get("explanation", "AI contextual suggestion.")),
                    "confidence": float(err.get("confidence", 0.85)),
                    "engine": chosen_llm,
                    "is_protected_entity": is_prot,
                    "protected_entity_reason": prot_reason,
                })
                detected_langs.add(el)
        except Exception as exc:
            notes.append(f"External AI provider ({chosen_llm}) returned an error: {exc}. Ran local dictionaries & rules instead.")

    # 2. Optional LanguageTool (only supported languages)
    if (engine_preference == "languagetool" or engine_preference == "auto") and settings.LANGUAGETOOL_URL:
        try:
            for b in blocks[:80]:
                if (b.get("text") or "").strip():
                    lcode = source_language if source_language != "auto" else (b.get("detected_language") or "en")
                    findings.extend(_proofread_with_languagetool(b, lcode))
            used_engines.append("languagetool")
        except Exception as exc:
            notes.append(f"LanguageTool server error: {exc}")

    # 3. Always run local real dictionaries + language-specific orthography/grammar rules
    existing_spans = [(f["block_id"], f["start_offset"], f["end_offset"]) for f in findings]
    local_engines: set[str] = set()

    all_text_sample = " ".join((b.get("text") or "") for b in blocks)
    doc_script_hint = "as" if ("ৰ" in all_text_sample or "ৱ" in all_text_sample) else ("bn" if "র" in all_text_sample else None)

    for b in blocks:
        if source_language and source_language != "auto":
            detected_langs.add(source_language)
        elif b.get("detected_language"):
            dl = b["detected_language"]
            if dl == "bn" and doc_script_hint == "as" and "র" not in (b.get("text") or ""):
                dl = "as"
            detected_langs.add(dl)
        for f in _proofread_block_local(b, source_language, doc_script_hint=doc_script_hint):
            overlaps = any(
                eb == f["block_id"] and f["start_offset"] < ee and f["end_offset"] > es
                for eb, es, ee in existing_spans
            )
            if not overlaps:
                findings.append(f)
                existing_spans.append((f["block_id"], f["start_offset"], f["end_offset"]))
                local_engines.add(f["engine"])
                detected_langs.add(f["language"])

    for le in sorted(local_engines):
        if le not in used_engines:
            used_engines.append(le)
    if not used_engines:
        used_engines.append("local_multilingual_dictionaries")

    caps = [get_proofreading_capabilities(code) for code in sorted(detected_langs or {"en"})]
    for cap in caps:
        notes.append(f"{cap['name']}: {cap['notes']}")

    findings.sort(key=lambda x: (x["page_number"], x["paragraph_index"], x["start_offset"]))
    return {
        "engine": " + ".join(dict.fromkeys(used_engines)),
        "errors": findings,
        "notes": notes,
        "language_capabilities": caps,
    }
