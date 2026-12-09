"""
Generate the demo inputs in this folder: three fictional resumes (.txt), the
backend resume also as .docx and .pdf, and two job descriptions (.txt).

Run from the repo root:  python data/samples/make_samples.py

Everyone and everything here is invented: names, employers, schools, phone
numbers (555 range) and e-mail addresses (example.com).

The PDF is written by hand (no PDF library is needed): one font, plain text
operators, so it has a real text layer that pdfplumber extracts.
"""

from pathlib import Path

import docx

HERE = Path(__file__).resolve().parent

BACKEND_RESUME = """\
Jordan Okafor-Reyes
Senior Backend Engineer
Lakeview City | (555) 010-4821 | jordan.reyes@example.com

SUMMARY
Backend engineer with 7 years of experience designing and running REST APIs and
data-heavy services in Python. Comfortable owning a service end to end, from
schema design to deployment and on-call.

SKILLS
Python, Django, FastAPI, Flask, REST APIs, PostgreSQL, Redis, SQL, Docker,
Kubernetes, Amazon Web Services, Terraform, Git, Linux, CI/CD, Microservices,
Celery, RabbitMQ, Unit Testing, Agile

EXPERIENCE
Senior Backend Engineer, Brightwater Logistics (fictional), 2021 - present
- Designed a FastAPI order-tracking service handling 2,000 requests per second.
- Moved 14 services from virtual machines to Docker and Kubernetes on AWS.
- Cut PostgreSQL query latency by 60% with indexing and query rewrites.
- Introduced Terraform modules and a CI/CD pipeline used by four teams.

Backend Engineer, Pinecrest Health Software (fictional), 2017 - 2021
- Built Django REST APIs for appointment scheduling used by 300 clinics.
- Added Redis caching and Celery background jobs for report generation.
- Mentored three junior engineers and led code reviews.

EDUCATION
B.Sc. Computer Science, Northfield Institute of Technology (fictional), 2017
"""

ANALYST_RESUME = """\
Priya Vandermeer
Data Analyst
Harbor Town | (555) 013-7790 | priya.vandermeer@example.com

SUMMARY
Data analyst with 4 years of experience turning sales and operations data into
dashboards and recommendations for business stakeholders.

SKILLS
SQL, Microsoft Excel, Data Analysis, Tableau, Power BI, Python, Pandas, Statistics, A/B Testing,
Data Visualization, Data Cleaning, Reporting, Google Analytics, Stakeholder Management

EXPERIENCE
Data Analyst, Meadowlark Retail Group (fictional), 2022 - present
- Built Tableau dashboards tracking weekly revenue across 120 stores.
- Wrote SQL models that replaced 30 manual Excel reports.
- Ran A/B tests on promotions; one change lifted basket size by 4%.

Junior Analyst, Copperleaf Insurance (fictional), 2020 - 2022
- Cleaned claims data in Python and Pandas for the pricing team.
- Produced monthly Power BI reports for regional managers.

EDUCATION
B.A. Economics, Riverside State College (fictional), 2020
"""

NURSE_RESUME = """\
Samuel Achterberg, RN
Registered Nurse
Maple Falls | (555) 019-2234 | samuel.achterberg@example.com

SUMMARY
Registered nurse with 6 years of experience in medical-surgical and emergency
care. Calm under pressure, careful with documentation, and focused on patient education.

SKILLS
Patient Care, Patient Assessment, Medication Administration, Electronic Health Records,
BLS, ACLS, Triage, Wound Care, IV Therapy, Infection Control, Patient Education,
Care Planning, CPR, Phlebotomy, Emergency Medicine, Post-Surgery Recovery,
Customer Service, Communication, Teamwork

EXPERIENCE
Emergency Department Nurse, St. Fictitia Regional Hospital, 2021 - present
- Triage and treat 25+ patients per shift in a 40-bed emergency department.
- Administer medications and IV therapy; document care in electronic health records.
- Precept new graduate nurses during their first three months.

Medical-Surgical Nurse, Greenhollow Community Hospital (fictional), 2018 - 2021
- Managed care plans for up to six post-operative patients per shift.
- Led a unit infection-control audit that reduced catheter infections.

EDUCATION
B.Sc. Nursing, Westbrook University (fictional), 2018
Licenses: Registered Nurse, BLS, ACLS
"""

JOB_BACKEND = """\
Backend Software Engineer (Python)
Acme Example Corp (fictional) - Remote

We are looking for a backend engineer to build and operate the APIs behind our
scheduling platform.

What you will do
- Design and build REST APIs in Python (FastAPI or Django).
- Model data in PostgreSQL and use Redis for caching and queues.
- Ship services in Docker containers to Kubernetes on Amazon Web Services.
- Write unit tests and keep the CI/CD pipeline healthy.

What we are looking for
- 4+ years of experience with Python backend development.
- Strong SQL and PostgreSQL skills.
- Experience with Docker, Kubernetes and AWS.
- Nice to have: Terraform, Kafka, GraphQL, Go.
"""

JOB_ANALYST = """\
Data Analyst, Commercial Insights
Example Outdoor Supplies (fictional) - Harbor Town

Join a small analytics team that helps merchandising and marketing make decisions.

Responsibilities
- Write SQL to answer questions about sales, pricing and inventory.
- Build and maintain Tableau or Power BI dashboards.
- Design and analyse A/B tests for promotions.
- Present findings to non-technical stakeholders.

Requirements
- 2+ years of experience as a data analyst.
- Advanced SQL and Microsoft Excel; strong data analysis skills; Python with Pandas is a plus.
- Solid statistics and data visualization skills.
- Nice to have: dbt, Snowflake, Looker.
"""

TEXTS = {
    "resume_backend_engineer.txt": BACKEND_RESUME,
    "resume_data_analyst.txt": ANALYST_RESUME,
    "resume_registered_nurse.txt": NURSE_RESUME,
    "job_backend_engineer.txt": JOB_BACKEND,
    "job_data_analyst.txt": JOB_ANALYST,
}


def write_docx(text: str, path: Path) -> None:
    document = docx.Document()
    lines = text.splitlines()
    document.add_heading(lines[0], level=0)
    for line in lines[1:]:
        if line.isupper() and line.strip():
            document.add_heading(line.title(), level=1)
        elif line.startswith("- "):
            document.add_paragraph(line[2:], style="List Bullet")
        elif line.strip():
            document.add_paragraph(line)
    document.core_properties.author = "Sample generator"
    document.save(str(path))


def _pdf_escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(text: str, path: Path, lines_per_page: int = 52) -> None:
    """Minimal PDF 1.4: Helvetica (a standard font, so nothing is embedded), one Tj per line."""
    lines = text.splitlines()
    pages = [lines[i:i + lines_per_page] for i in range(0, len(lines), lines_per_page)] or [[]]
    # Object numbers: 1 catalog, 2 pages, 3 font, then (page, content) pairs.
    objects = {}
    kids = []
    for n, page_lines in enumerate(pages):
        page_id, content_id = 4 + 2 * n, 5 + 2 * n
        kids.append(f"{page_id} 0 R")
        ops = ["BT", "/F1 10 Tf", "13 TL", "56 790 Td"]
        for line in page_lines:
            ops.append(f"({_pdf_escape(line)}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops).encode("cp1252")
        objects[content_id] = b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"
        objects[page_id] = (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>").encode()
    objects[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[2] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode()
    objects[3] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"

    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = {}
    for obj_id in sorted(objects):
        offsets[obj_id] = len(out)
        out += b"%d 0 obj\n" % obj_id + objects[obj_id] + b"\nendobj\n"
    xref_at = len(out)
    count = max(objects) + 1
    out += b"xref\n0 %d\n0000000000 65535 f \n" % count
    for obj_id in range(1, count):
        out += b"%010d 00000 n \n" % offsets[obj_id]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%EOF\n" % (count, xref_at)
    path.write_bytes(bytes(out))


def main() -> None:
    for name, text in TEXTS.items():
        (HERE / name).write_text(text, encoding="utf-8", newline="\n")
    write_docx(BACKEND_RESUME, HERE / "resume_backend_engineer.docx")
    write_pdf(BACKEND_RESUME, HERE / "resume_backend_engineer.pdf")
    print(f"Wrote {len(TEXTS) + 2} files to {HERE}")


if __name__ == "__main__":
    main()
