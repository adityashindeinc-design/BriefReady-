"""Lets the rule-based analyser read Hindi and Hinglish.

A sentence gets an English "gloss" that the existing rules can read. The client's own
words are still what gets quoted. This is a word list, not real language understanding.
"""
import re
import unicodedata

EDGE_L, EDGE_R = r"(?<![A-Za-z0-9\u0900-\u097F])", r"(?![A-Za-z0-9\u0900-\u0963\u0971-\u097F])"
MARKER = re.compile(r"[\u0900-\u097F]|\b(chahiye|chahie|hai|hain|nahi|nahin|shayad|jaldi|hafte|hafta|mahine|mahina|"
                    r"rupaye|hazaar|hazar|hajar|banani|banwani|banwana|ke liye|humein|hume|hamein|mujhe|humko|banao|bana do|banwa do|"
                    r"karna|karni|chahta|chahte|chahti|dukaan|dukan|agle|bhi|aur|wala|wali|hoga|hogi|kar sake)\b", re.I)

# (Hindi / Hinglish spellings, English). Longer phrases first.
TERMS = [
    ("संपर्क फॉर्म|कॉन्टैक्ट फॉर्म|sampark form", "contact form"), ("ऑनलाइन दुकान|online dukaan|online dukan", "online store"),
    ("ऑनलाइन पेमेंट|ऑनलाइन भुगतान", "online payments"), ("मोबाइल ऐप|मोबाइल एप", "mobile app"),
    ("होम पेज", "home page"), ("हो सके तो|ho sake toh|ho sake to|ho sake", "if possible"),
    ("वेबसाइट|वेब साइट", "website"), ("ऐप|एप", "app"), ("लोगो", "logo"), ("लॉगिन|लॉग इन", "login"),
    ("पेमेंट|भुगतान", "payment"), ("कार्ट", "cart"), ("बुकिंग", "booking"), ("पेज|पन्ने|panne", "pages"),
    ("मेनू", "menu"), ("बजट", "budget"), ("रुपये|रुपए|रुपया|rupaye|rupaya|rupay", "rupees"), ("लाख|laakh", "lakh"),
    ("शायद|shayad", "maybe"), ("जल्दी|तुरंत|jaldi|turant", "asap"), ("सस्ता|सस्ती|sasta|sasti", "cheap"),
    ("आसान|aasaan|aasan", "easy"), ("सिंपल|साधारण|सादा|saada", "simple"), ("मॉडर्न|आधुनिक", "modern"),
    ("सुंदर|sundar", "beautiful"), ("अच्छा|अच्छी|accha|achha|acchi|achhi", "nice"), ("फोटो|तस्वीरें", "photos"),
    ("हम देंगे|हम भेजेंगे|hum denge|hum bhejenge|hum bhej denge", "we will send"),
    ("अगले हफ्ते|agle hafte|agle week", "next week"), ("अगले महीने|agle mahine|agle month", "next month"),
    ("चाहिए|chahiye|chahie|chahta hai|chahte hain|chahti hoon|chahta hoon", "need"),
    ("बना दो|बनाओ|bana do|bana dijiye|banwa do|banao", "build"),
    ("दुकान|dukaan|dukan", "shop"), ("बेचना|bechna|bechne|bechni", "sell"), ("संपर्क|sampark", "contact"),
    ("तस्वीर|tasveer", "photos"), ("रंग|rang", "colour"), ("laal", "red"), ("neela|neele", "blue"),
    ("hara|hare", "green"), ("kaala|kala|kaale", "black"), ("safed", "white"), ("मरीज|mareez|marij", "patients"),
    ("बच्चों|बच्चे|bachchon|bachche", "children"), ("सदस्य|sadasya", "members"), ("sasta sa", "cheap"), ("बनानी|बनवानी|बनवाना|बनाना|banani|banwani|banwana|banana hai", "build"),
    ("ग्राहकों|ग्राहक|grahak", "customers"), ("छात्रों|छात्र|विद्यार्थियों", "students"), ("होस्टिंग", "hosting"),
    ("डोमेन", "domain"), ("लाल", "red"), ("नीला|नीले", "blue"), ("हरा|हरे", "green"), ("काला|काले", "black"),
    ("सफेद", "white"),
]
NUMBERS = {"एक": 1, "ek": 1, "दो": 2, "do": 2, "तीन": 3, "teen": 3, "चार": 4, "char": 4, "chaar": 4,
           "पांच": 5, "पाँच": 5, "paanch": 5, "panch": 5, "छह": 6, "chhe": 6, "cheh": 6, "सात": 7, "saat": 7,
           "आठ": 8, "aath": 8, "नौ": 9, "nau": 9, "दस": 10, "das": 10, "पंद्रह": 15, "pandrah": 15,
           "बीस": 20, "bees": 20, "पचास": 50, "pachas": 50, "pachaas": 50}
UNITS = [("हफ्ते|हफ्तों|हफ्ता|सप्ताह|hafte|hafton|hafta", "weeks"), ("महीने|महीनों|महीना|mahine|mahino|mahina", "months"),
         ("दिनों|दिन|din", "days"), ("हजार|hazaar|hazar|hajar", "k")]


def plain(text):
    """NFD without the nukta dot, so हफ़्ते and हफ्ते match the same entry."""
    return unicodedata.normalize("NFD", text).replace("\u093c", "")


def word(spellings):
    return EDGE_L + "(?:" + plain(spellings) + ")" + EDGE_R


def gloss(sentence):
    """-> (English-ish sentence, {english word: the client's word}). English text is returned unchanged."""
    if not MARKER.search(sentence):
        return sentence, {}
    out, seen = plain(sentence), {}
    number_words = "|".join(plain(n) for n in NUMBERS)
    values = {plain(k): v for k, v in NUMBERS.items()}
    for spellings, english in UNITS:  # "do hafte" -> "2 weeks", "60 hazaar" -> "60k"
        def unit(m, english=english):
            count = values.get(m[1].lower(), m[1])
            if english == "k":
                return f"{count}k"
            return f"{count} {english[:-1] if str(count) == '1' else english}"
        out = re.sub(EDGE_L + rf"(\d+|{number_words})\s*(?:{plain(spellings)})" + EDGE_R, unit, out, flags=re.I)
    for spellings, english in TERMS:
        def swap(m, english=english):
            seen.setdefault(english, unicodedata.normalize("NFC", m[0]))
            return english
        out = re.sub(word(spellings), swap, out, flags=re.I)
    # "login nahi chahiye" -> "no login"
    out = re.sub(r"((?:contact |home )?[\w-]+(?: form| page)?) (?:" + plain("nahi|nahin|नहीं") + r") need\b",
                 r"no \1", out, flags=re.I)
    out = re.sub(r"([\w-]+) (?:" + plain("ke liye|के लिए") + ")" + EDGE_R, r"for \1", out, flags=re.I)
    return out.replace("।", "."), seen
