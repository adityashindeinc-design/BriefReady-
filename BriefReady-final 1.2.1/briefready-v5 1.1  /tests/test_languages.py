"""Run from the project folder: python -m tests.test_languages"""
import json
import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "test.db")

from backend.app import app
from backend.hindi import gloss

c = app.test_client()


def analyse(text, lang="en"):
    return c.post("/api/analyse", json={"text": text, "lang": lang}).get_json()


def labels(result):
    return {i["label"] for i in result["items"] if i["status"] != "missing"}


# English is never rewritten
for text in ("We need a website in two weeks. Do you do logos?", "I do not want a login. The main page is nice."):
    assert gloss(text) == (text, {})

r = analyse("Humein apni bakery ke liye website chahiye. Login nahi chahiye. Do hafte mein chahiye. Budget 60 hazaar rupaye hai.")
got = labels(r)
assert {"Website", "Not required: User login / accounts", "Timeline: 2 weeks", "Budget: 60k"} <= got, got
assert not r["warning"]
assert all(i["quote"] in r["marks"][n][0] or any(i["quote"] == m[0] for m in r["marks"])
           for n, i in enumerate(r["items"][:1]))

r = analyse("हमें एक मोबाइल ऐप चाहिए। शायद ऑनलाइन पेमेंट भी। जल्दी चाहिए।")
got = labels(r)
assert {"Mobile app", "Online payments", "No exact deadline"} <= got, got
payment = next(i for i in r["items"] if i["label"] == "Online payments")
assert payment["status"] == "unclear" and "पेमेंट" in payment["quote"]
assert any(v["word"] == "जल्दी" for v in r["vague"]), r["vague"]

english = analyse("We need a website. Maybe a contact form.")
hindi = analyse("We need a website. Maybe a contact form.", "hi")
hinglish = analyse("We need a website. Maybe a contact form.", "hg")
assert "Thanks," in english["mail"]
assert "धन्यवाद," in hindi["mail"] and "वेबसाइट" in hindi["mail"] and "Maybe a contact form." in hindi["mail"]
assert "JO CLEAR HAI" in hinglish["mail"] and "Should we include" not in hinglish["mail"]
assert analyse("We need a website.", "xx")["mail"] == analyse("We need a website.")["mail"]
mail = c.post("/api/mail", json={"items": hindi["items"], "vague": [], "answers": [], "lang": "hi"}).get_json()
assert "नमस्ते," in mail["mail"]
# every example on the page is read as a project request, with something confirmed
script = open(os.path.join(os.path.dirname(__file__), "..", "frontend", "script.js"), encoding="utf-8").read()
block = script[script.index("const EXAMPLES=[") + len("const EXAMPLES=["):script.index("\n];")]
examples = json.loads("[" + block.strip().rstrip(",") + "]")
assert len(examples) >= 20 and len(set(examples)) == len(examples)
for text in examples:
    found = analyse(text)
    assert not found["warning"] and labels(found), text
print("Language tests good")
