"""Regression cases for dates, notifications, and order-tracking requirements."""
import os
import tempfile

os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "client-requirements.db")
os.environ.pop("GEMINI_API_KEY", None)

from backend.analyser import analyse
from backend.brief import compose


CASES = [
    ("invalid-february", "The deadline is 31 February.", "timeline", "Check the date", "unclear", "31 February"),
    ("invalid-ordinal", "Finish by 31st February 2027.", "timeline", "Check the date", "unclear", "31st February"),
    ("invalid-leap-year", "The deadline is 29 February 2027.", "timeline", "Check the date", "unclear", "29 February"),
    ("valid-leap-year", "The deadline is 29 February 2028.", "timeline", "Timeline: 29 February 2028", "confirmed", "29 February"),
    ("invalid-numeric-date", "The deadline is 31/02/2027.", "timeline", "Check the date", "unclear", "31/02/2027"),
    ("valid-numeric-date", "Use 15/01/2027 as the deadline.", "timeline", "Timeline: 15/01/2027", "confirmed", "15/01/2027"),
    ("ambiguous-numeric-date", "We need it by 02/03/2027.", "timeline", "Check date format", "unclear", "02/03/2027"),
    ("month-no-year", "Launch the website by March.", "timeline", "year/date not specified", "unclear", "March"),
    ("start-date-no-year", "Project starts on 15 January.", "timeline", "year not specified", "unclear", "15 January"),
    ("start-date-with-year", "Project starts on 15 January 2027.", "timeline", "Start date: 15 January 2027", "confirmed", "15 January 2027"),
    ("relative-weekday", "Complete it before next Monday.", "timeline", "relative; confirm calendar date", "unclear", "before next Monday"),
    ("relative-next-monday", "The deadline is next Monday.", "timeline", "relative; confirm calendar date", "unclear", "next Monday"),
    ("relative-duration", "Delivery is required within two weeks.", "timeline", "within two weeks", "unclear", "within two weeks"),
    ("relative-numeric-duration", "Finish in 2 weeks.", "timeline", "in 2 weeks", "unclear", "in 2 weeks"),
    ("festival-diwali", "We need this before Diwali.", "timeline", "festival date/year to clarify", "unclear", "before Diwali"),
    ("festival-eid", "Please deliver by Eid.", "timeline", "festival date/year to clarify", "unclear", "by Eid"),
    ("sms-before-deadline", "Send me an SMS reminder before the deadline.", "reminders", "Reminder channel: SMS/text", "confirmed", "SMS"),
    ("reminder-one-day", "Remind me one day before delivery.", "reminders", "Reminder timing: one day before delivery", "confirmed", "one day before"),
    ("text-on-completion", "Send a text when the project is completed.", "reminders", "Reminder trigger: project completion", "confirmed", "project is completed"),
    ("ambiguous-updates", "Keep me updated.", "reminders", "Reminder channel: not specified", "unclear", "Keep me updated"),
    ("missing-reminder-trigger", "Please remind me.", "reminders", "Reminder timing/trigger: not specified", "unclear", "remind me"),
    ("track-order", "I want to track my order.", "order_tracking", "Order tracking functionality requested", "confirmed", "track my order"),
    ("shipped-updates", "Send updates when the order is shipped.", "order_tracking", "Order updates: when the order is shipped", "confirmed", "order is shipped"),
    ("delivery-status", "Show the delivery status.", "order_tracking", "Delivery status display requested", "confirmed", "delivery status"),
    ("arrival-notification", "Notify me when my package arrives.", "order_tracking", "Delivery notification: package arrival", "confirmed", "package arrives"),
    ("combined-order-sms", "Track orders and text me when shipped.", "order_tracking", "Order updates: when the order is shipped", "confirmed", "text me when shipped"),
    ("combined-date-and-tracking", "Build a shop. Deadline 31 February 2027; track orders and text me when shipped.", "timeline", "Check the date", "unclear", "31 February 2027"),
    ("combined-date-and-tracking-feature", "Build a shop. Deadline 31 February 2027; track orders and text me when shipped.", "order_tracking", "Order updates: when the order is shipped", "confirmed", "text me when shipped"),
    ("combined-reminder-and-tracking", "Send an SMS reminder one day before delivery; track the order and text updates when shipped.", "reminders", "Reminder timing: one day before delivery", "confirmed", "one day before delivery"),
]

assert len(CASES) >= 20
for case_id, request, topic, label_part, status, quote_part in CASES:
    result = analyse(request)
    items = result["items"]
    match = next(
        (item for item in items if item["topic"] == topic and label_part.lower() in item["label"].lower()),
        None,
    )
    assert match is not None, (case_id, request, items)
    assert match["status"] == status, (case_id, match)
    assert quote_part.lower() in match["quote"].lower(), (case_id, match["quote"])
    assert match["note"], (case_id, match)
    output, engine, _ = compose(result["fields"], "bullets", "short", "all", request, use_ai=False)
    assert engine == "rules" and label_part.lower() in output.lower(), (case_id, output)

reminder = analyse("Send me an SMS reminder before the deadline.")
reminder_fields = dict(reminder["fields"])
assert "Reminder requirements (not integrated)" in reminder_fields
assert "Reminder channel" in reminder_fields["Reminder requirements (not integrated)"]
assert "Reminder trigger: deadline" in reminder_fields["Reminder requirements (not integrated)"]
assert "does not send them" in reminder["mail"]
assert any(question["k"] == "reminders" for question in reminder["questions"])

tracking = analyse("I want to track my order.")
tracking_fields = dict(tracking["fields"])
assert "Order tracking requirements (not integrated)" in tracking_fields
assert "carrier" in tracking_fields["Order tracking requirements (not integrated)"]
assert "no tracking integration is active" in tracking["mail"]
assert any(question["k"] == "order_tracking" for question in tracking["questions"])

custom, engine, _ = compose(
    reminder["fields"], "bullets", "short", "all", "Send me an SMS reminder before the deadline.",
    use_ai=False,
)
assert engine == "rules" and "Reminder requirements (not integrated)" in custom
assert "Reminder trigger: deadline" in custom

baseline = analyse("Build a website for a bakery.")
assert not any(item["topic"] in ("reminders", "order_tracking") for item in baseline["items"])
with_extras = analyse("Build a website for a bakery. Send a text when the project is completed. Track my orders.")
assert baseline["score"] == with_extras["score"]
assert baseline["gaps"] == with_extras["gaps"]
print(f"Client requirement tests good ({len(CASES)} cases)")
