"""All the thinking: rule-based analysis of a client request (not an AI model)."""
import re
from datetime import date

from .hindi import gloss

TYPES = [
    ('E-commerce website', '\\b(e-?commerce|online (store|shop))\\b'),
    ('Mobile app', '\\b(mobile app|android app|ios app)\\b'),
    ('Website', '\\b(web ?site|landing page|portfolio site)\\b'),
    ('Application', '\\b(app|application)\\b'),
    ('Dashboard', '\\bdashboard\\b'),
    ('Logo / branding', '\\b(logo|branding)\\b'),
]

FEATURES = [
    ('Contact form', '\\b(contact|enquiry|inquiry) form\\b'),
    ('User login / accounts', '\\b(log ?in|sign ?(in|up)|user accounts?|registration)\\b'),
    ('Online payments', '\\b(payments?|pay online|checkout|upi|razorpay|stripe|paypal)\\b'),
    ('Shopping cart', '\\b(shopping cart|add to cart|cart)\\b'),
    ('Online ordering', '\\b(order online|online order(s|ing)?)\\b'),
    ('Booking / appointments', '\\b(book(ing)?s?|appointments?|reservations?)\\b'),
    ('Search', '\\bsearch\\b'),
    ('Admin panel', '\\badmin (panel|dashboard)\\b'),
    ('Chat', '\\b(live chat|chat ?bot|chat)\\b'),
    ('Notifications', '\\bnotifications?\\b'),
    ('Newsletter signup', '\\bnewsletter\\b'),
    ('WhatsApp link', '\\bwhats ?app\\b'),
    ('Maps / location', '\\b(google maps?|location map)\\b'),
    ('Multiple languages', '\\b(multi-?lingual|multiple languages)\\b'),
]

PAGES = [
    'home',
    'about',
    'contact',
    'services',
    'products',
    'gallery',
    'portfolio',
    'blog',
    'pricing',
    'faq',
    'menu',
    'checkout',
    'profile',
    'login',
]

VAGUE = {
    'modern': 'Which websites or apps look “modern” to you?',
    'simple': 'Does “simple” mean few pages, a plain look, or easy to use?',
    'attractive': 'Can you share designs you find attractive?',
    'beautiful': 'Can you share a design you find beautiful?',
    'nice': 'What would make it look nice to you?',
    'clean': 'Can you share an example of a “clean” design?',
    'professional': 'What should feel professional: look, wording or both?',
    'user[- ]friendly': 'Who are the users, and what must be easy for them?',
    'easy': 'What task must be easy, and for whom?',
    'fast': 'Is “fast” about loading speed or delivery date?',
    'asap': 'What exact date do you need it by?',
    'soon': 'What exact date do you need it by?',
    'urgent(?:ly)?': 'What date makes this urgent?',
    'quickly': 'What exact date do you need it by?',
    'cheap': 'What is the highest amount you can spend?',
    'affordable': 'What budget range is affordable for you?',
    'necessary features': 'Which features must be in the first version?',
    'basic': 'What is included in “basic”, and what is not?',
    'premium': 'What does “premium” mean to you?',
    'etc\\.?': 'Can you list everything covered by “etc.”?',
    'some': 'You wrote “some”. How many, or which ones?',
}

TOPICS = [
    ('type', 'Project type', 1, 'What exactly should we build: a website, a mobile app or something else?'),
    ('features', 'Features', 1, 'Which features must the first version include?'),
    ('timeline', 'Timeline', 1, 'What is the deadline for the final delivery?'),
    ('budget', 'Budget', 1, 'What is your budget or budget range?'),
    ('objective', 'Project goal', 2, 'What is the main result you want from this project?'),
    ('audience', 'Target audience', 2, 'Who will use it?'),
    ('pages', 'Pages / screens', 2, 'Which pages or screens do you need?'),
    ('design', 'Design and branding', 2, 'Do you have a logo, brand colours or designs you like?'),
    ('content', 'Content', 2, 'Who will provide the text and images?'),
    ('tech', 'Technical requirements', 3, 'Do you need a particular platform, technology or connection to another tool?'),
    ('hosting', 'Hosting and support', 3, 'Who will handle domain, hosting and updates after launch?'),
]
FLAGS = re.I | re.A  # re.A keeps \b, \d and \w behaving like the original JavaScript
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8,
}
PAGE_COUNT_PATTERN = r"\b(?P<count>\d{1,6}|one|two|three|four|five|six|seven|eight)[ -](?P<unit>pages?|screens?)\b"
COUNT_CONFLICT_NOTE = "Conflicting counts were stated."


def find(pattern, text):
    return re.search(pattern, text, FLAGS)


def real_date(value):
    a, b, c = (int(x) for x in re.split(r"[/-]", value))
    for y, m, d in ([(a, b, c)] if a > 31 else [(c, b, a), (c, a, b)]):
        try:
            date(y, m, d)
            return True
        except ValueError:
            pass
    return False


def split_sentences(text):
    parts = re.findall(r"(?:[^.!?\n।]|[.!?](?=[^\s.!?]))+[.!?।]*", text)
    return [p.strip() for p in parts if p.strip()]


def find_items(text):
    items, vague = [], []
    page_counts = {"page": set(), "screen": set()}

    def add(status, topic, label, quote, note):
        quote = original  # always quote the client's own words, not the English gloss
        if not any(i["topic"] == topic and i["label"] == label for i in items):
            items.append(dict(status=status, topic=topic, label=label, quote=quote, note=note))

    for original in split_sentences(text):
        s, theirs = gloss(original)
        hedged = find(r"\b(maybe|might|perhaps|possibly|probably|if possible|not sure|or something|could)\b", s)
        state = "unclear" if hedged else "confirmed"
        why = "Client sounds unsure." if hedged else "Stated in the request."

        def put(topic, label, pattern):
            m = find(pattern, s)
            # the matched thing is refused, e.g. "no login"
            if m and find(r"\b(no|not|without|don['’]?t (need|want)|do not (need|want))\b[^,;]{0,20}$", s[:m.start()]):
                add(state, topic, "Not required: " + label, s, "Client ruled this out.")
            else:
                add(state, topic, label, s, why)

        kind = next((t for t in TYPES if find(t[1], s)), None)
        if kind and not any(i["topic"] == "type" for i in items):
            put("type", *kind)
        for label, pattern in FEATURES:
            if find(pattern, s):
                put("features", label, pattern)
        if find(r"\b(all (the )?(necessary|needed|required|usual) features|features?.{0,15}(as needed|etc))\b", s):
            add("unclear", "features", "Feature list not defined", s, "No specific features named.")

        if find(r"\b(pages?|screens?)\b", s):
            found = False
            rest = re.sub(r"\b(contact|enquiry|inquiry) form\b|\bcheckout process\b", "", s, flags=FLAGS)
            for p in PAGES:
                pattern = rf"\b{p}\b"
                if find(pattern, rest):
                    found = True
                    put("pages", p.capitalize() + " page", pattern)
            counts = list(re.finditer(PAGE_COUNT_PATTERN, s, FLAGS))
            if counts:
                found = True
                for count in counts:
                    raw_count = count.group("count").lower()
                    number = int(raw_count) if raw_count.isdigit() else NUMBER_WORDS[raw_count]
                    unit = "page" if count.group("unit").lower().startswith("page") else "screen"
                    label = f"{number} {unit}{'' if number == 1 else 's'}"
                    page_counts[unit].add(number)
                    add(state, "pages", label, s, why)
            elif not found and not find(r"landing page", s):
                add("unclear", "pages", "Pages mentioned, not listed", s, "Page names are not given.")

        money = r"(₹|\$|€|£|\brs\.?|\binr\b|\busd\b)\s?\d[\d,.]*\s?(k|lakhs?)?|\b\d[\d,.]*\s?(k\b|lakhs?|rupees|dollars|inr\b|usd\b)"
        amount = find(money, s) or (find(r"\bbudget\b", s) and find(r"\d[\d,]{2,}", s))
        approx = find(r"\b(around|about|roughly|approx)", s)
        # an amount standing alone between commas ("logo, 5k, next friday") is the budget
        alone = find(rf"(?:^|,)\s*(?:{money})\s*(?=,|[.!?]*$)", s)
        if amount and (alone or find(r"\b(budget|cost|pay|spend|price|quote)\b", s)):
            soft = hedged or approx
            add("unclear" if soft else "confirmed", "budget", "Budget: " + amount[0].strip(" .,"), s,
                "Amount is approximate." if soft else why)
        elif find(r"\b(budget|cheap|affordable|low[- ]cost)\b", s):
            add("unclear", "budget", "Budget not fixed", s, "No clear amount.")

        numeric_date = find(r"\b\d{1,2}[/-]\d{1,2}[/-]\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", s)
        due = numeric_date or find(r"\b(\d+|one|two|three|four|five|six)[- ](days?|weeks?|months?)\b|\b\d{1,2}(st|nd|rd|th)? (of )?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(,? \d{4})?|\b(jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d{1,2}(st|nd|rd|th)?\b(,? \d{4})?|\b(by|before|until|in) (january|february|march|april|may|june|july|august|september|october|november|december)\b", s)
        if numeric_date and not real_date(numeric_date[0]):
            add("unclear", "timeline", "Check the date: " + due[0], s, "This date does not exist.")
        elif due:
            soft = hedged or approx
            add("unclear" if soft else "confirmed", "timeline", "Timeline: " + due[0], s,
                "Date is approximate." if soft else why)
        elif find(r"\b(asap|soon|urgent|urgently|quickly|deadline|tomorrow|next (week|month)|(next|this|coming|by|before) (monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b", s):
            add("unclear", "timeline", "No exact deadline", s, "An exact date is needed.")

        audience = find(r"\b(?:target (?:audience|users?)(?: is| are|:)?|aimed at|for|sell(?:ing)? [\w ]{1,30}? to)\s+((?:(?:our|my|the|local|college|school|young|small)\s+)*(?:students|customers|clients|patients|parents|teachers|members|employees|staff|tourists|kids|children|businesses|professionals))\b", s)
        if audience:
            add(state, "audience", "Audience: " + audience[1], s, why)
        goal = find(r"\b(?:so that|in order to|goal is(?: to)?|(?:want|need)(?:s)? to (?=sell|show|get|increase|attract|promote|manage|collect))\s*([^.!?;]*)", s)
        if goal:
            label = re.sub(r"^(want|need)s? to\s*", "", goal[0], flags=FLAGS).strip()
            add(state, "objective", "Goal: " + label, s, why)
        for m in re.finditer(r"\b(wordpress|shopify|react|flutter|firebase|android|ios|php|python|mysql|wix|mobile[- ]friendly|responsive)\b", s, FLAGS):
            put("tech", m[0], rf"\b{m[0]}\b")

        colours = [m[0] for m in re.finditer(r"\b(blue|red|green|black|white|yellow|purple|orange|pink|gold)\b", s, FLAGS)]
        if colours:
            add(state, "design", "Colours: " + ", ".join(colours), s, why)
        elif find(r"\b(modern|simple|attractive|beautiful|nice|clean|professional|premium)\b", s):
            add("unclear", "design", "Design style not defined", s, "Style words mean different things to people.")
        elif find(r"\b(logo|brand (colou?rs?|guidelines?|identity)|design|theme|colou?rs?)\b", s) and not (kind and kind[0] == "Logo / branding"):
            add("unclear", "design", "Design needs detail", s, "Mentioned without details.")
        if find(r"\b(content|photos?|images?|text)\b", s):
            ours = find(r"\b(we|i)(['’]ll| will)? (provide|send|give|share)\b", s)
            add(state if ours else "unclear", "content", "Content / images", s, "Check who supplies what.")
        if find(r"\b(hosting|domain|maintenance|support|updates?)\b", s):
            add("unclear", "hosting", "Hosting / support", s, "Check scope and duration.")

        for word, ask in VAGUE.items():
            m = find(rf"\b(?:{word})(?!\w)", s)
            if m and not any(v["word"] == m[0].lower() for v in vague):
                said = m[0].lower() if m[0].lower() in original.lower() else theirs.get(m[0].lower(), m[0].lower())
                vague.append(dict(word=said, quote=original, ask=ask))

    for unit, counts in page_counts.items():
        if len(counts) > 1:
            labels = {f"{number} {unit}{'' if number == 1 else 's'}" for number in counts}
            for item in items:
                if item["topic"] == "pages" and item["label"] in labels:
                    item["status"] = "unclear"
                    item["note"] = COUNT_CONFLICT_NOTE

    for key, label, _, _ in TOPICS:
        if not any(i["topic"] == key for i in items):
            items.append(dict(status="missing", topic=key, label=label, quote="", note="Not found in the request."))
    return items, vague


def topic_state(items, key):
    statuses = {i["status"] for i in items if i["topic"] == key}
    return 0 if "missing" in statuses else 0.5 if "unclear" in statuses else 1


def page_count_conflicts(items):
    conflicts = {}
    for item in items:
        if item["topic"] == "pages" and item["note"] == COUNT_CONFLICT_NOTE:
            unit = "page" if item["label"].endswith(("page", "pages")) else "screen"
            conflicts.setdefault(unit, []).append(item["label"])
    return conflicts


def readiness(items, answers):
    done = {a["key"] for a in answers}
    got = total = 0
    for key, _, priority, _ in TOPICS:
        total += 4 - priority
        got += (4 - priority) * (1 if key in done else topic_state(items, key))
    return int(got / total * 100 + 0.5)


def client_mail(items, vague, answers):
    done = {a["key"] for a in answers}
    count_conflicts = page_count_conflicts(items)
    clear = [f"{i['label']}: “{i['quote']}”" if i["topic"] == "content" else i["label"]
             for i in items if i["status"] == "confirmed" and i["topic"] not in done]
    clear += [f"{a['label']}: {a['answer']}" for a in answers]
    confirm, need = [], []
    for key, _, _, question in TOPICS:
        if key in done:
            continue
        if key == "pages" and count_conflicts:
            for unit, counts in count_conflicts.items():
                confirm.append(
                    f"You mentioned conflicting {unit} counts ({' and '.join(counts)}). "
                    f"Which {unit} count is correct?"
                )
            continue
        for i in (i for i in items if i["topic"] == key):
            if i["status"] == "missing":
                need.append(question)
            elif i["status"] == "unclear":
                if key == "features" and i["label"] != "Feature list not defined":
                    confirm.append(f"Should we include {i['label'].lower()}? You wrote: “{i['quote']}”")
                else:
                    confirm.append(f"You wrote: “{i['quote']}” {question}")
    time_asked = "timeline" in done or any(i["topic"] == "timeline" and i["status"] != "confirmed" for i in items)
    words = [] if "design" in done else [
        f"“{v['word']}”" for v in vague if not (time_asked and find(r"asap|soon|urgent|quickly", v["word"]))]
    if words:
        confirm.append(f"What do these words mean to you: {', '.join(words)}? An example would help.")

    def block(title, lines):
        return title + "\n" + "".join(f"{n}. {x}\n" for n, x in enumerate(lines, 1)) + "\n" if lines else ""

    end = ("Please reply with your answers. Once these are confirmed, should we go ahead and start?"
           if confirm or need else "Please confirm this is correct. Should we go ahead and start?")
    return ("Subject: Please confirm your project details\n\nHi,\n\nThank you for your request. Here is what I understood.\n\n"
            + block("WHAT IS CLEAR", clear) + block("PLEASE CONFIRM", confirm) + block("WHAT IS STILL MISSING", need)
            + end + "\n\nThanks,\n")


def required(i):
    return not i["label"].startswith("Not required")


def brief_fields(items, questions):
    def get(topic):
        found = [i for i in items if i["topic"] == topic and i["status"] != "missing"]
        return "\n".join("• " + i["label"] + (" (unclear, to be confirmed)" if i["status"] == "unclear" else "")
                         for i in found) or "To be confirmed"

    kind = next((i for i in items if i["topic"] == "type" and i["status"] == "confirmed" and required(i)), None)
    listed = [i for i in items if i["status"] == "confirmed" and i["topic"] in ("type", "pages", "features") and required(i)]
    return [
        ["Project overview", f"The client has asked for: {kind['label']}." if kind else "To be confirmed"],
        ["Project objectives", get("objective")],
        ["Target audience", get("audience")],
        ["Required features", get("features")],
        ["Required pages", get("pages")],
        ["Deliverables", "\n".join("• " + i["label"] for i in listed) or "To be confirmed"],
        ["Timeline", get("timeline")],
        ["Budget", get("budget")],
        ["Technical requirements", get("tech")],
        ["Unresolved questions", "\n".join("• " + q["q"] for q in questions)
         or "None found. Still confirm the scope with the client."],
    ]


def project_warning(text, items):
    found = {i["topic"] for i in items if i["status"] != "missing"}
    text = " ".join(gloss(s)[0] for s in split_sentences(text))
    wants = find(r"\b(need|want|build|make|create|design|develop|redesign|looking for|require)", text)
    if "type" in found or (wants and found - {"content", "hosting", "objective", "audience"}):
        return ""
    if find(r"traceback|\b\w*(error|exception):|\b(error|status)( code)? \d{3}\b", text):
        return "This looks like an error message, not a project request."
    return "This does not look like a project request. Say what you want built."


def analyse(text):
    items, vague = find_items(text)

    count_conflicts = page_count_conflicts(items)

    questions = []
    for key, label, priority, question in TOPICS:
        state = topic_state(items, key)
        if key == "pages" and count_conflicts:
            for unit, counts in count_conflicts.items():
                questions.append(dict(
                    k=key, p=priority,
                    q=f"You mentioned conflicting {unit} counts ({' and '.join(counts)}). Which {unit} count is correct?",
                ))
        elif state == 0:
            questions.append(dict(k=key, p=priority, q=question))
        elif state < 1:
            first = next(i for i in items if i["topic"] == key and i["status"] == "unclear")
            quote, name = first["quote"], first["label"]
            questions.append(dict(p=priority, q=f"Should we include {name.lower()}?" if key == "features" and name != "Feature list not defined"
                                  else f"You wrote “{quote}” {question}", k=key))
    questions += [dict(p=2, q=v["ask"]) for v in vague
                  if not (topic_state(items, "timeline") < 1 and find(r"asap|soon|urgent|quickly", v["word"]))]

    real = [i for i in items if i["topic"] in ("type", "pages", "features") and i["status"] != "missing" and required(i)]
    checks = [[i["label"], i["status"] == "confirmed"] for i in real]
    checks += [[x, False] for x in ("Design mock-ups", "Testing on mobile and desktop", "Deployment and handover")
               if not any(i["label"] == x for i in real)]

    marks = []
    for s in split_sentences(text):
        statuses = [i["status"] for i in items if i["quote"] == s]
        marks.append([s, "unclear" if "unclear" in statuses else "confirmed" if statuses else ""])

    gaps = sorted((list(t) for t in TOPICS if topic_state(items, t[0]) < 1), key=lambda t: t[2])
    return dict(items=items, vague=vague, questions=questions, gaps=gaps, checks=checks, marks=marks,
                fields=brief_fields(items, questions), mail=client_mail(items, vague, []),
                score=readiness(items, []), warning=project_warning(text, items))
