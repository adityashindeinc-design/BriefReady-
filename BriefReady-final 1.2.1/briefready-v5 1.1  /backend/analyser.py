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
MONEY_AMOUNT = (
    r"(?:(?:₹|\$|€|£|rs\.?|inr|usd)\s*)?"
    r"\d+(?:,\d{2,3})*(?:\.\d+)?"
    r"(?:\s*(?:k|lakhs?))?"
    r"(?:\s*(?:rupees?|dollars?|inr|usd|rs\.?))?"
)
MONEY_RANGE = rf"(?P<first>{MONEY_AMOUNT})\s*(?:-|–|—|\bto\b)\s*(?P<second>{MONEY_AMOUNT})"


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


MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
MONTH_PATTERN = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"


def _timeline(s, add, hedged, approx):
    numeric = find(r"\b(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{4})\b", s)
    if numeric:
        raw = numeric[0]
        if raw[4:5] == "-":
            y, m, d = (int(part) for part in raw.split("-"))
            ambiguous = False
        else:
            first, second, y = (int(part) for part in re.split(r"[/-]", raw))
            ambiguous = first <= 12 and second <= 12 and first != second
            d, m = (first, second) if first > 12 else (second, first) if second > 12 else (first, second)
        try:
            date(y, m, d)
        except ValueError:
            add("unclear", "timeline", "Check the date: " + raw, s, "This calendar date does not exist.")
        else:
            if ambiguous:
                add("unclear", "timeline", "Check date format: " + raw, s,
                    "The day/month order is ambiguous; confirm which date format was intended.")
            else:
                add("unclear" if hedged or approx else "confirmed", "timeline", "Timeline: " + raw, s,
                    "Date is approximate or uncertain." if hedged or approx else "Stated in the request.")
        return True

    text_date = find(
        rf"\b(?P<day>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<month>{MONTH_PATTERN})(?:,?\s+(?P<year>\d{{4}}))?\b"
        rf"|\b(?P<month_first>{MONTH_PATTERN})\s+(?P<day_first>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(?P<year_first>\d{{4}}))?\b",
        s,
    )
    if text_date:
        day = int(text_date.group("day") or text_date.group("day_first"))
        month_name = text_date.group("month") or text_date.group("month_first")
        year_value = text_date.group("year") or text_date.group("year_first")
        month = MONTHS[month_name[:3].lower()]
        raw = text_date[0]
        try:
            date(int(year_value) if year_value else 2000, month, day)
        except ValueError:
            add("unclear", "timeline", "Check the date: " + raw, s, "This calendar date does not exist.")
        else:
            start_date = find(r"\b(?:project\s+)?(?:starts?|begins?)\b", s)
            kind = "Start date: " if start_date else ""
            if year_value:
                status = "unclear" if hedged or approx else "confirmed"
                note = "Date is approximate or uncertain." if hedged or approx else "Stated in the request."
                label = f"Timeline: {kind}{raw}"
            else:
                status = "unclear"
                note = "The year is not specified; confirm the intended calendar date."
                label = f"Timeline: {kind}{raw} (year not specified)"
            add(status, "timeline", label, s, note)
        return True

    month_only = find(rf"\b{MONTH_PATTERN}\b", s)
    if month_only and find(r"\b(by|before|until|in|during|starting|starts?)\b", s):
        add("unclear", "timeline", f"Timeline: {month_only[0]} (year/date not specified)", s,
            "Only a month is stated; confirm the year and exact date.")
        return True

    festival = find(r"\b(?:by|before|until|ahead of)\s+(?:the\s+)?(diwali|deepavali|holi|eid|ramadan|navratri|onam|christmas|thanksgiving)\b", s)
    if festival:
        add("unclear", "timeline", f"Timeline: {festival[0]} (festival date/year to clarify)", s,
            "Festival dates depend on the year and, for some festivals, location; confirm the exact date.")
        return True

    relative = find(
        r"\b(?:within|in)\s+(?:a|one|two|three|four|five|six|seven|eight|\d+)\s+(?:business\s+)?(?:days?|weeks?|months?)\b"
        r"|\b(?:by|before|until)\s+(?:the\s+)?(?:next|this|coming)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)\b"
        r"|\b(?:next|this|coming)\s+(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|week|month)\b"
        r"|\btomorrow\b",
        s,
    )
    if relative:
        add("unclear", "timeline", f"Timeline: {relative[0]} (relative; confirm calendar date)", s,
            "Preserve the relative wording; confirm the reference date and exact calendar date.")
        return True

    duration = find(r"\b(?:a|one|two|three|four|five|six|seven|eight|\d+)\s+(?:business\s+)?(?:days?|weeks?|months?)\b", s)
    if duration and find(r"\b(deadline|delivery|complete|finish|need|required|want)\b", s):
        add("unclear", "timeline", "Timeline: " + duration[0], s,
            "This is a relative duration; confirm its start date and exact delivery date.")
        return True

    if find(r"\b(asap|soon|urgent|urgently|quickly|deadline)\b", s):
        add("unclear", "timeline", "No exact deadline", s, "An exact date is needed.")
        return True
    return False


def split_sentences(text):
    parts = re.findall(
        r"(?:[^.!?\n।]|[.!?](?=[^\s.!?])|(?<=[Rr][Ss])\.(?=\s*\d))+[.!?।]*", text)
    return [p.strip() for p in parts if p.strip()]


def _strip_redundant_rupee_unit(amount):
    amount = re.sub(r"(?i)(?<=\d)k\s+rupees?$", "k", amount)
    return re.sub(r"(?i)(\blakhs?)\s+rupees?$", r"\1", amount)


def budget_amount(text):
    """Return a stated budget amount or range without dropping its upper bound."""
    currency = r"(?:₹|\$|€|£|rs\.?|inr|usd|\brupees?\b|\bdollars?\b)"
    context = r"\b(budget|cost|pay|spend|price|quote)\b"
    budget_context = find(context, text)

    match = find(MONEY_RANGE, text)
    if match:
        amount = match[0].strip(" .,")
        explicit = find(currency, amount)
        if explicit or budget_context or re.fullmatch(rf"\s*{MONEY_RANGE}\s*[.!?]*\s*", text, FLAGS):
            return _strip_redundant_rupee_unit(amount)
        return None

    match = find(MONEY_AMOUNT, text)
    if not match:
        return None
    amount = match[0].strip(" .,")
    explicit = find(currency, amount)
    standalone = find(rf"(?:^|[,;])\s*{MONEY_AMOUNT}\s*(?=[,;.!?]|$)", text)
    if not (explicit or budget_context or standalone):
        return None

    rupees = re.fullmatch(r"\s*(\d+(?:,\d{2,3})*)\s+rupees?\s*", amount, FLAGS)
    if rupees:
        value = int(rupees[1].replace(",", ""))
        digits = str(value)
        if len(digits) > 3:
            last = digits[-3:]
            leading = digits[:-3]
            groups = []
            while leading:
                groups.insert(0, leading[-2:])
                leading = leading[:-2]
            amount = "₹" + ",".join(groups + [last])
    return _strip_redundant_rupee_unit(amount)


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

        amount = budget_amount(s)
        approx = find(r"\b(around|about|roughly|approx)", s)
        if amount:
            soft = hedged or approx
            add("unclear" if soft else "confirmed", "budget", "Budget: " + amount, s,
                "Amount is approximate." if soft else why)
        elif find(r"\b(budget|cheap|affordable|low[- ]cost)\b", s):
            add("unclear", "budget", "Budget not fixed", s, "No clear amount.")

        _timeline(s, add, hedged, approx)

        order_context = find(r"\b(orders?|packages?|parcels?|shipments?|delivery)\b", s)
        tracking = (
            (find(r"\btrack(?:ing)?\b", s) and order_context)
            or find(r"\b(?:delivery|order|shipment)\s+status\b", s)
            or (order_context and find(r"\b(?:shipped|ships|shipment)\b", s)
                and find(r"\b(?:updates?|notify|notifications?|alert|text|sms)\b", s))
            or (find(r"\b(?:packages?|parcels?|orders?)\b", s) and find(r"\b(?:arrives?|arrived|delivered)\b", s)
                and find(r"\b(?:notify|notification|alert|updates?|text|sms)\b", s))
        )
        reminder_word = find(r"\bremind(?:er|ers)?\b", s)
        message_request = find(
            r"\b(?:send\s+(?:me\s+)?(?:an?\s+)?(?:sms|text(?:\s+message)?)|text\s+me|keep\s+me\s+updated|let\s+me\s+know)\b",
            s,
        )
        reminder = reminder_word or (message_request and not tracking)
        if reminder:
            channel = find(r"\b(?:sms|text(?:\s+message)?|email|whatsapp)\b", s)
            if channel:
                name = "SMS/text message" if find(r"\b(?:sms|text(?:\s+message)?)\b", channel[0]) else channel[0]
                add(state, "reminders", "Reminder channel: " + name + " requested", s,
                    "Requested requirement only; no reminder delivery integration is active.")
            else:
                add("unclear", "reminders", "Reminder channel: not specified", s,
                    "Confirm whether the reminder should use SMS, email, or another channel.")

            timing = find(
                r"\b(?:one|two|three|four|five|six|\d+)\s+(?:days?|weeks?|months?)\s+before\s+(?:the\s+)?(?:deadline|delivery|due date)\b"
                r"|\bbefore\s+(?:the\s+)?(?:deadline|delivery|due date)\b",
                s,
            )
            if timing:
                exact = find(r"\b(?:one|two|three|four|five|six|\d+)\s+(?:days?|weeks?|months?)\b", timing[0])
                add(state if exact else "unclear", "reminders", "Reminder timing: " + timing[0], s,
                    "Timing stated." if exact else "The lead time before the deadline or delivery is not specified.")

            trigger = find(
                r"\b(?:when|once|after|on)\s+(?:the\s+)?(?:project|work|task|delivery)\s+(?:is\s+)?(?:completed|complete|finished|delivered)\b",
                s,
            )
            if trigger:
                add(state, "reminders", "Reminder trigger: project completion", s, why)
            elif find(r"\b(deadline|due date|delivery)\b", s):
                target = find(r"\b(deadline|due date|delivery)\b", s)
                add(state, "reminders", "Reminder trigger: " + target[0].lower(), s, why)
            if not timing and find(r"\b(deadline|due date|delivery)\b", s):
                add("unclear", "reminders", "Reminder timing: not specified", s,
                    "The trigger is known but the lead time is not.")
            elif not timing and not trigger:
                add("unclear", "reminders", "Reminder timing/trigger: not specified", s,
                    "Confirm when the reminder should be sent.")
            add("unclear", "reminders", "Reminder setup: recipient and delivery provider not specified", s,
                "Confirm the recipient and provider before promising delivery.")

        if tracking:
            add(state, "order_tracking", "Order tracking functionality requested", s,
                "Requirement only; no order-tracking integration is active.")
            if find(r"\b(?:delivery|order|shipment)\s+status\b", s):
                add(state, "order_tracking", "Delivery status display requested", s, why)
            if find(r"\b(?:shipped|ships|shipment)\b", s) and find(r"\b(?:updates?|notify|notifications?|alert|text|sms)\b", s):
                add(state, "order_tracking", "Order updates: when the order is shipped", s, why)
                channel = find(r"\b(?:sms|text|email)\b", s)
                add(state if channel else "unclear", "order_tracking",
                    "Order notification channel: " + (channel[0] if channel else "not specified"), s,
                    "Requested channel." if channel else "Confirm how order updates should be sent.")
            if (find(r"\b(?:packages?|parcels?|orders?)\b", s) and find(r"\b(?:arrives?|arrived|delivered)\b", s)
                    and find(r"\b(?:notify|notification|alert|updates?|text|sms)\b", s)):
                add(state, "order_tracking", "Delivery notification: package arrival", s, why)
                channel = find(r"\b(?:sms|text|email|email notification)\b", s)
                add(state if channel else "unclear", "order_tracking",
                    "Order notification channel: " + (channel[0] if channel else "not specified"), s,
                    "Requested channel." if channel else "Confirm how delivery notifications should be sent.")
            add("unclear", "order_tracking", "Tracking setup: carrier, order data source and statuses not specified", s,
                "Confirm the carrier/platform, order data source, supported statuses and notification behavior.")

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
        project_text = find(r"\btext\b", s) and not find(
            r"\b(?:sms|text\s+message|send\s+(?:me\s+)?(?:an?\s+)?text|text\s+me)\b", s)
        if find(r"\b(content|photos?|images?)\b", s) or project_text:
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
    clear = [f"{i['label']}: “{i['quote']}”" if i["topic"] in ("content", "budget") else i["label"]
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
    if any(i["topic"] == "reminders" for i in items):
        confirm.append("SMS/text reminders are requirements only; this app does not send them. Confirm the recipient, provider, channel and exact timing.")
    if any(i["topic"] == "order_tracking" for i in items):
        confirm.append("Order tracking is a requirement only; no tracking integration is active. Confirm the carrier/platform, order data source, statuses and notification channel.")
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
        return "\n".join(
            "• " + i["label"]
            + (f" — stated as: “{i['quote']}”" if topic in ("budget", "reminders", "order_tracking") else "")
            + (" (unclear, to be confirmed)" if i["status"] == "unclear" else "")
                         for i in found) or "To be confirmed"

    kind = next((i for i in items if i["topic"] == "type" and i["status"] == "confirmed" and required(i)), None)
    listed = [i for i in items if i["status"] == "confirmed" and i["topic"] in ("type", "pages", "features") and required(i)]
    fields = [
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
    extras = []
    if any(i["topic"] == "reminders" for i in items):
        extras.append(["Reminder requirements (not integrated)", get("reminders")])
    if any(i["topic"] == "order_tracking" for i in items):
        extras.append(["Order tracking requirements (not integrated)", get("order_tracking")])
    fields[-1:-1] = extras
    return fields


def project_warning(text, items):
    found = {i["topic"] for i in items if i["status"] != "missing"}
    text = " ".join(gloss(s)[0] for s in split_sentences(text))
    wants = find(r"\b(need|want|build|make|create|design|develop|redesign|looking for|require)", text)
    if ("type" in found or found & {"reminders", "order_tracking"}
            or (wants and found - {"content", "hosting", "objective", "audience"})):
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
    if any(i["topic"] == "reminders" for i in items):
        questions.append(dict(
            k="reminders", p=3,
            q="SMS/text delivery is not integrated. Who should receive reminders, which provider/channel should be used, and when should they trigger?",
        ))
    if any(i["topic"] == "order_tracking" for i in items):
        questions.append(dict(
            k="order_tracking", p=3,
            q="Order tracking is not integrated. Which carrier/platform, order data source, statuses and notification channel are required?",
        ))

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
