"""Create the sample PDF used in examples/handbook (fictional company data)."""

from pathlib import Path

from citewise.testing import make_pdf

PAGES = [
    "Kestrel Analytics - Board update, Q3 2026\n"
    "\n"
    "Highlights\n"
    "Annual recurring revenue reached USD 4.2 million, up 38 percent year over year.\n"
    "Net revenue retention was 112 percent.\n"
    "Gross margin improved to 78 percent after moving batch jobs to spot instances.",

    "Customers and product\n"
    "\n"
    "We signed 46 new Growth customers and 3 Enterprise customers in Q3.\n"
    "The EU region now hosts 41 percent of all customer data.\n"
    "The March database outage cost an estimated USD 60,000 in service credits.\n"
    "Migration linting in CI has blocked 7 unsafe migrations since April.",

    "People and plans\n"
    "\n"
    "Headcount is 58, including 31 engineers. Voluntary attrition was 6 percent.\n"
    "Q4 priorities: launch the search index for large accounts, cut p95 dashboard\n"
    "latency below 1 second, and open a payroll entity in the Netherlands.",
]

if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "examples" / "handbook" / "board-update-q3-2026.pdf"
    out.write_bytes(make_pdf(PAGES))
    print(f"wrote {out} ({out.stat().st_size} bytes, {len(PAGES)} pages)")
