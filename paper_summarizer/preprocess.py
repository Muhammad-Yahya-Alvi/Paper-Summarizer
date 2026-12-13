"""Step 1: split article into sentences and clean words."""
import re

STOPWORDS = set("""
a about above across after afterwards again against all almost alone along already also although
always am among amongst an and another any anyhow anyone anything anyway anywhere are around as at
back be became because become becomes becoming been before beforehand behind being below beside
besides between beyond both but by can cannot could did do does doing done down due during each
either else elsewhere enough etc even ever every everyone everything everywhere except few first
for former formerly from further get gets getting give given gives go goes going gone got had has
have having he hence her here hereafter hereby herein hers herself him himself his how however i
if in indeed instead into is it its itself just keep last latter least less let like likely made
make makes making many may maybe me meanwhile might mine more moreover most mostly much must my
myself namely neither never nevertheless next no nobody none nor not nothing now nowhere of off
often on once one only onto or other others otherwise our ours ourselves out over own per perhaps
please quite rather really same say says second see seem seemed seems several shall she should
since so some somehow someone something sometimes somewhat somewhere still such take taken takes
than that the their theirs them themselves then thence there thereafter thereby therefore therein
thereupon these they third this those though three through throughout thus to together too toward
towards two under unless until up upon us use used uses using usually very via was we well were
what whatever when whence whenever where whereas whereby wherein whereupon wherever whether which
whichever while whither who whoever whole whom whose why will with within without would yet you
your yours yourself yourselves
don doesn didn isn aren wasn weren won wouldn couldn shouldn hasn haven hadn ll ve re s t d m
et al fig figs figure table eq eqs eg ie vs cf
""".split())

# abbreviations whose full stop is NOT the end of a sentence
_ABBR = ["et al.", "e.g.", "i.e.", "Fig.", "Figs.", "Eq.", "Eqs.", "vs.", "Dr.",
         "Mr.", "Mrs.", "Ms.", "Prof.", "No.", "Sec.", "approx.", "etc.", "cf."]

# Distinctive Roman Urdu words and grammatical markers. Ambiguous words such
# as "is", "to", and "in" are intentionally excluded to protect English text.
_ROMAN_URDU = set("""
aap apka apki apke apnay apne apni apna apko aur agar aik ek acha achi achay
bohat bahut chahiye chahte chahti chahta ka ki ke ko kay kaisay kaise kaisa
kaisi kar karein karna karne karta karti karte karo kiya kia kya kyun kyu
kahan kab kon kaun hain hai hun hoon hua hui huay hue hum humein hamain
hamara hamari hamare isliye iss liye jis jisko jise jaisa jaisi jaise lekin
magar mera meri mere mujhe mujhko mein main mai nahin nahi par pe per
raha rahi rahe rahay sab sari sara sare tamam tha thi thay tum tumhara
tumhari tumhare tumhein unka unki unke unko unhon uska uski uske usko
wala wali wale woh wo ye yeh yahan yaha
""".split())

_STRONG_ROMAN_URDU = set("""
bohat bahut chahiye kyun kyu kahan mujhe humein hamain apka apki apke apko
mera meri mere hamara hamari hamare nahin nahi hain huay rahay
""".split())


def is_english_sentence(sentence):
    """Reject sentences containing clear Roman Urdu markers."""
    words = re.findall(r"[a-z]+", sentence.lower())
    if not words:
        return False
    if any(word in _STRONG_ROMAN_URDU for word in words):
        return False
    return sum(word in _ROMAN_URDU for word in words) < 2


def split_sentences(text, min_words=6, max_words=70):
    text = re.sub(r"\s+", " ", text.strip())
    for a in _ABBR:                       # protect abbreviations
        text = text.replace(a, a.replace(".", "<DOT>"))
    text = re.sub(r"(\d)\.(\d)", r"\1<DOT>\2", text)   # decimals like 3.14
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Za-z0-9\"'(])", text)
    sentences = []
    for p in parts:
        p = p.replace("<DOT>", ".").strip()
        n_words = len(p.split())
        letters = sum(c.isalpha() for c in p)
        if min_words <= n_words <= max_words and letters > 0.6 * len(p):
            sentences.append(p)          # skip tiny // huge / number-heavy junk
    return sentences


def tokenize(sentence):
    """lowercase words only (letters/digits), stopwords removed."""
    words = re.findall(r"[a-z0-9]+", sentence.lower())
    return [w for w in words if w not in STOPWORDS and len(w) > 1 and not w.isdigit()]




def is_english(text):
    """Reject non-Latin text and clear Roman Urdu, while allowing short English input."""
    letters = [c for c in text if c.isalpha()]
    if letters and sum(c.isascii() for c in letters) / len(letters) < 0.7:
        return False
    sentences = split_sentences(text, min_words=1, max_words=10000)
    if sentences and not any(is_english_sentence(sentence) for sentence in sentences):
        return False
    words = re.findall(r"[a-z]+", text.lower())
    if len(words) < 25:
        return True
    return sum(w in STOPWORDS for w in words) / len(words) >= 0.15
