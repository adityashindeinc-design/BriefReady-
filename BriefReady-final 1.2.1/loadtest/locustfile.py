"""Realistic visitor traffic. See docs/OPERATIONS.md. Never calls the paid AI endpoints."""
import os
import random
import uuid
from urllib.parse import urlsplit

from locust import HttpUser, between, events, task

REQUESTS = [
    "We need a website for our bakery with a home page and a contact form. We need it ASAP.",
    "We need a mobile app for our gym. Members should log in and book classes. Budget around Rs 60,000.",
    "Can you build an online store with a shopping cart and UPI payments by 15 March 2027?",
]


@events.test_start.add_listener
def local_only(environment, **kwargs):
    host = urlsplit(environment.host or "").hostname
    if host not in ("127.0.0.1", "localhost") and os.environ.get("ALLOW_REMOTE") != host:
        raise SystemExit(f"Refusing to load test {host}. For a staging server you own, set ALLOW_REMOTE={host}")


class Visitor(HttpUser):
    wait_time = between(2, 8)  # people read before they click

    def on_start(self):
        self.owner = {"X-Owner": uuid.uuid4().hex}
        self.saved = []
        self.client.get("/")

    @task(4)
    def browse(self):
        self.client.get("/")
        self.client.get("/static/script.js")
        self.client.get("/api/settings")

    @task(6)
    def analyse(self):
        self.client.post("/api/analyse", json={"text": random.choice(REQUESTS)})

    @task(2)
    def save_and_open(self):
        text = f"{random.choice(REQUESTS)} #{uuid.uuid4().hex[:6]}"
        r = self.client.post("/api/briefs", headers=self.owner,
                             json={"request": text, "fields": [["Budget", "To be confirmed"]],
                                   "checks": [["Home page", False, True]], "mail": "Hi"})
        if r.ok:
            self.saved.append(r.json()["id"])

    @task(3)
    def list_and_open(self):
        self.client.get("/api/briefs?sort=newest", headers=self.owner)
        if self.saved:
            self.client.get(f"/api/briefs/{random.choice(self.saved)}", headers=self.owner, name="/api/briefs/[id]")

    @task(1)
    def upload(self):
        self.client.post("/api/read", files={"file": ("request.txt", random.choice(REQUESTS).encode())})

    @task(1)
    def export(self):
        self.client.post("/api/export/pdf", json={"title": "Brief", "sections": [["Scope", "Home page"]]})

    def on_stop(self):
        for brief_id in self.saved:  # leave no test data behind
            self.client.delete(f"/api/briefs/{brief_id}", headers=self.owner, name="/api/briefs/[id]")
