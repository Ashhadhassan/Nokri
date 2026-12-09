# Sample inputs

Demo resumes and job descriptions for trying the API and UI, and for the smoke check
(`python -m backend.scripts.smoke_test`). Every person, employer, school, phone number
(555 range) and e-mail address (example.com) is invented.

| File | What it is |
|---|---|
| `resume_backend_engineer.txt` / `.docx` / `.pdf` | Senior backend engineer (Python, Django, FastAPI, AWS). Same content in three formats, to test every parser path |
| `resume_data_analyst.txt` | Data analyst (SQL, Tableau, Excel, Python) |
| `resume_registered_nurse.txt` | Registered nurse (emergency and med-surg care), a non-tech profile |
| `job_backend_engineer.txt` | Backend engineer job description; pairs with the backend resume |
| `job_data_analyst.txt` | Data analyst job description; pairs with the analyst resume |
| `make_samples.py` | Regenerates all of the above: `python data/samples/make_samples.py` |

The PDF is written by hand (Helvetica, real text layer, no PDF library needed), so it parses
with `pdfplumber` and is not rejected as a scan. Edit the texts in `make_samples.py`, not the
generated files.
