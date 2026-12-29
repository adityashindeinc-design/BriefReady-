"""Opt-in live Gemini checks; inputs and secret-free results go under test-evidence/."""
import ast
import http.cookiejar
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path

from pypdf import PdfReader
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "test-evidence"
PDF_DIR = EVIDENCE / "input-pdfs"
LIVE_DIR = EVIDENCE / "live-gemini"
BASE_URL = os.environ.get("BRIEFREADY_LIVE_URL", "").rstrip("/")

DOCUMENTS = [
    {
        "name": "urban-tree-shading.pdf",
        "topic": "Summarize the synthetic urban tree-shading pilot. Keep the reported measurements separate from interpretation.",
        "format": "research_report",
        "facts": ("32", "41"),
        "pages": [
            "Synthetic QA fixture, not a real study. Urban tree shading pilot.\n"
            "Three sidewalk locations were compared at one site on 12 July 2025.\n"
            "The team measured pavement surface temperature at 14:00.",
            "At location A, shaded pavement measured 32 degrees C and unshaded pavement measured 41 degrees C.\n"
            "The recorded difference was 9 degrees C. Locations B and C were not reported.",
            "Limitations: one site and one afternoon only. Air temperature, participant heat exposure,\n"
            "tree species, and long-term effects were not measured. Do not infer city-wide effects.",
        ],
    },
    {
        "name": "small-business-battery-pilot.pdf",
        "topic": "Summarize the synthetic small-business battery pilot, preserving test conditions and limitations.",
        "format": "technical_report",
        "facts": ("12", "8"),
        "pages": [
            "Synthetic QA fixture, not a real study. Small-business battery pilot.\n"
            "A four-hour load test was conducted at Site B using a behind-the-meter battery.",
            "Peak grid draw was 12 kW before discharge and 8 kW during the test.\n"
            "The test did not report battery capacity, energy prices, or total energy use.",
            "Limitations: one four-hour test at one site. Installation cost, battery lifetime,\n"
            "fire safety, and annual savings were not assessed.",
        ],
    },
    {
        "name": "accessible-form-usability.pdf",
        "topic": "Summarize the synthetic accessible online-form usability test and clearly identify its limits.",
        "format": "study_notes",
        "facts": ("18", "24", "12"),
        "pages": [
            "Synthetic QA fixture, not a real study. Online form usability test.\n"
            "Twenty-four participants attempted the same address form using a keyboard.",
            "Eighteen of 24 participants completed the revised form. Twelve of 24 completed\n"
            "the earlier version. No statistical significance test was reported.",
            "Limitations: small convenience sample, keyboard-only task, and no screen-reader\n"
            "evaluation. The results do not establish population-wide accessibility.",
        ],
    },
]

TOPICS = [
    ("urban-heat-topic", "Explain evidence-supported ways urban tree canopy can affect heat exposure; do not invent statistics or citations."),
    ("solar-storage-topic", "Describe benefits, limitations, and decision factors for small-business solar battery storage; label uncertainty and avoid unsupported figures."),
    ("accessible-forms-topic", "Summarize practical, established accessibility considerations for online forms; distinguish standards from general advice and do not invent citations."),
]


def build_pdf(path, title, pages):
    doc = canvas.Canvas(str(path))
    for page_number, text in enumerate(pages, 1):
        doc.setFont("Helvetica", 9)
        doc.drawString(40, 770, "SYNTHETIC QA FIXTURE — NOT REAL RESEARCH")
        doc.setFont("Helvetica-Bold", 14)
        doc.drawString(40, 735, title)
        doc.setFont("Helvetica", 11)
        for line_number, line in enumerate(text.splitlines()):
            doc.drawString(45, 695 - line_number * 20, line)
        doc.drawString(40, 30, f"Fixture page {page_number}")
        doc.showPage()
    doc.save()


def save_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def request_json(opener, path, body, content_type="application/json"):
    request = urllib.request.Request(
        BASE_URL + path, data=body, headers={"Content-Type": content_type}, method="POST",
    )
    try:
        with opener.open(request, timeout=100) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(body)
        except ValueError:
            body = {"error": body[:1000]}
        return error.code, body


def multipart(fields, upload=None):
    boundary = "BriefReadyLiveE2E8f47f039c"
    chunks = []
    for name, value in fields:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"),
            b"\r\n",
        ])
    if upload:
        filename, content = upload
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="files"; filename="{filename}"\r\n'.encode(),
            b"Content-Type: application/pdf\r\n\r\n", content, b"\r\n",
        ])
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def require_report(response, grounded):
    report = response.get("report")
    if not isinstance(report, dict) or not report.get("title") or not report.get("summary"):
        raise AssertionError("Gemini response lacks a title, summary, or report object.")
    if not isinstance(report.get("sections"), list) or not report["sections"]:
        raise AssertionError("Gemini response has no structured sections.")
    if response.get("grounded") is not grounded:
        raise AssertionError(f"Expected grounded={grounded}, got {response.get('grounded')!r}.")
    return report


def normalized(text):
    return re.sub(r"\s+", " ", text).casefold()


def verify_pdf_sources(report, filename, page_texts):
    checks = []
    for section in report["sections"]:
        for point in section["points"]:
            sources = point.get("sources") or []
            if not sources:
                checks.append({"point": point["text"], "passed": False, "reason": "No source citation."})
                continue
            for source in sources:
                page = source.get("page")
                quote = source.get("quote", "")
                source_file = source.get("file")
                page_valid = isinstance(page, int) and 1 <= page <= len(page_texts)
                quote_valid = page_valid and bool(quote) and normalized(quote) in normalized(page_texts[page - 1])
                checks.append({
                    "point": point["text"], "file": source_file, "page": page,
                    "verified_flag": source.get("verified") is True,
                    "quote_matches_source_page": quote_valid,
                    "passed": source_file == filename and page_valid and quote_valid and source.get("verified") is True,
                })
    return checks


def main():
    if os.environ.get("RUN_LIVE_GEMINI_TESTS") != "YES":
        raise SystemExit("Live Gemini calls are opt-in. Set RUN_LIVE_GEMINI_TESTS=YES to proceed.")
    if not BASE_URL.startswith("https://"):
        raise SystemExit("Set BRIEFREADY_LIVE_URL to the deployed HTTPS origin.")

    PDF_DIR.mkdir(parents=True, exist_ok=True)
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    pdf_paths = {}
    for document in DOCUMENTS:
        path = PDF_DIR / document["name"]
        build_pdf(path, document["name"], document["pages"])
        pdf_paths[document["name"]] = path

    client_test = ast.parse((ROOT / "tests" / "test_client_requirements.py").read_text(encoding="utf-8"))
    client_cases = next(
        ast.literal_eval(node.value) for node in client_test.body
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "CASES" for target in node.targets)
    )
    save_json(EVIDENCE / "client-message-cases.json", [
        {"id": case[0], "input": case[1], "expected_topic": case[2],
         "expected_label": case[3], "expected_status": case[4]}
        for case in client_cases
    ])
    save_json(EVIDENCE / "case-descriptions.json", {
        "topic_only_tests": [{"id": test_id, "prompt": prompt} for test_id, prompt in TOPICS],
        "pdf_workflows": [
            {"pdf": document["name"], "pages": len(document["pages"]),
             "research_topic": document["topic"], "custom_format": "bullets",
             "custom_detail": "detailed", "custom_focus": "all"}
            for document in DOCUMENTS
        ],
        "external_requests": 9,
        "all_input_documents_are_synthetic": True,
    })

    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    results = []
    save_json(EVIDENCE / "summary.json", {
        "started": True, "base_url": BASE_URL, "secret_values_saved": False,
        "inputs_are_synthetic": True, "tests": results,
    })

    def run_live(test_id, path, body, content_type, validate):
        status, response = request_json(opener, path, body, content_type)
        result = {"id": test_id, "http_status": status, "passed": False, "response_file": f"{test_id}.json"}
        try:
            validate(status, response)
            result["passed"] = True
        except AssertionError as error:
            result["failure"] = str(error)
        save_json(LIVE_DIR / result["response_file"], response)
        results.append(result)
        save_json(EVIDENCE / "summary.json", {
            "started": True, "base_url": BASE_URL, "secret_values_saved": False,
            "inputs_are_synthetic": True, "tests": results,
            "passed": sum(test["passed"] for test in results),
            "failed": sum(not test["passed"] for test in results),
            "manual_fact_review_required": True,
        })
        if not result["passed"]:
            raise RuntimeError(f"{test_id} failed; evidence saved.")
        return response

    for test_id, topic in TOPICS:
        body, content_type = multipart([
            ("topic", topic), ("format", "research_report"), ("detail", "balanced"),
            ("focus", "key_findings"), ("focus", "facts_statistics"),
        ])
        run_live(test_id, "/api/research", body, content_type,
                 lambda status, data: require_report(data, grounded=False)
                 if status == 200 else (_ for _ in ()).throw(AssertionError(data)))

    for document in DOCUMENTS:
        pdf_path = pdf_paths[document["name"]]
        content = pdf_path.read_bytes()
        reader = PdfReader(str(pdf_path))
        page_texts = [page.extract_text() or "" for page in reader.pages]
        research_id = document["name"].removesuffix(".pdf") + "-research"
        body, content_type = multipart([
            ("topic", document["topic"]), ("format", document["format"]),
            ("detail", "comprehensive"), ("focus", "key_findings"),
            ("focus", "facts_statistics"), ("focus", "research_insights"),
        ], (document["name"], content))

        def verify_research(status, data):
            if status != 200:
                raise AssertionError(data)
            report = require_report(data, grounded=True)
            text = json.dumps(report, ensure_ascii=False)
            for fact in document["facts"]:
                if fact not in text:
                    raise AssertionError(f"Expected source fact {fact!r} absent from structured response.")
            checks = verify_pdf_sources(report, document["name"], page_texts)
            if not checks or any(not check["passed"] for check in checks):
                raise AssertionError({"source_checks": checks})
            save_json(LIVE_DIR / f"{research_id}-source-checks.json", checks)

        report_response = run_live(research_id, "/api/research", body, content_type, verify_research)

        read_body, read_type = multipart([], ("client-source.pdf", content))
        read_status, read_response = request_json(opener, "/api/read", read_body, read_type)
        if read_status != 200 or not read_response.get("text"):
            raise RuntimeError(f"Read workflow for {document['name']} failed; response: {read_response!r}")
        save_json(LIVE_DIR / (document["name"].removesuffix(".pdf") + "-read.json"), read_response)

        analysis_body = json.dumps({"text": read_response["text"]}, ensure_ascii=False).encode("utf-8")
        analysis_status, analysis = request_json(opener, "/api/analyse", analysis_body)
        if analysis_status != 200 or not isinstance(analysis.get("fields"), list):
            raise RuntimeError(f"Analysis workflow for {document['name']} failed; response: {analysis!r}")
        custom_body = json.dumps({
            "fields": analysis["fields"], "format": "bullets", "detail": "detailed",
            "focus": "all", "request": read_response["text"][:5000],
        }, ensure_ascii=False).encode("utf-8")
        custom_id = document["name"].removesuffix(".pdf") + "-make-my-version"

        def verify_custom(status, data):
            if status != 200 or data.get("engine") != "gemini" or not data.get("content", "").strip():
                raise AssertionError({"status": status, "response": data})

        run_live(custom_id, "/api/brief", custom_body, "application/json", verify_custom)

    save_json(EVIDENCE / "summary.json", {
        "completed": True, "base_url": BASE_URL, "secret_values_saved": False,
        "inputs_are_synthetic": True, "tests": results,
        "passed": sum(test["passed"] for test in results),
        "failed": sum(not test["passed"] for test in results),
        "manual_fact_review_required": True,
    })
    print(f"Live Gemini test results saved: {EVIDENCE}")
    print(f"Passed {sum(test['passed'] for test in results)}/{len(results)} API checks.")


if __name__ == "__main__":
    main()
