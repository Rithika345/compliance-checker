# Document Compliance Checker

Upload an internal operating procedure (PDF, DOCX, TXT or Markdown) and it gets checked against a library of 30 SANS security policies, 543 requirements in total. You get a verdict for every requirement of the best-matching policy, and every quote shown as evidence has been checked against the text you uploaded.

## The problem

Teams write internal procedures that are supposed to follow security standards, and checking one by hand against dozens of policies is slow and easy to get wrong. Pasting every policy into one LLM prompt doesn't work well either. It runs into context limits, costs a lot, and gives the model more room to invent citations.

## How it works

The app finds the right policy first, then checks the requirements one policy at a time. A Python check sits between the model and the user so unverified quotes never get through.

```mermaid
flowchart LR
    A[Upload file] --> B[Validate type and size]
    B --> C[Extract text and chunk]
    C --> D[Gate 1: embedding match]
    D -->|score below 0.86| E[Return no match]
    D -->|top 3 candidates| F[Gate 2: LLM picks the policy]
    F --> G[Check requirements, 8 per call]
    G --> H[Verify every quote in Python]
    H --> I[Verdicts with evidence]
```

1. **Validation** (`extract.py`). The upload is read in 1 MB pieces, rejected past 10 MB, and never written to disk. The file type comes from the file's bytes, not its name, so a renamed file can't pass as a PDF. Documents with fewer than 200 extracted characters are rejected because they are usually scans.
2. **Matching** (`retrieval.py`). Chunks of about 300 words are embedded with `text-embedding-ada-002` and compared against a prebuilt index of the standards. Gate 1 scores each policy by averaging its three best-matching rows and drops everything below 0.86. Gate 2 shows the top three policies and an excerpt of your document to `gpt-4.1`, which picks the one that is really about the same subject, or none.
3. **Verification** (`verify.py`). Requirements go to the model in batches of 8, and the reply must fit a strict schema. Every verdict has to come with quotes. A Python check then confirms each quote appears in your document, ignoring curly quotes and extra whitespace. If a quote can't be found, the verdict is downgraded to `flagged_for_review`.

The four verdicts:

| Verdict | Meaning |
|---|---|
| `aligned` | The document does what the requirement says, with a quote that shows it |
| `contradicted` | The document says something that conflicts with the requirement |
| `missing` | The document never addresses the requirement |
| `flagged_for_review` | The model was unsure, its output failed validation, or its quote couldn't be verified |

A verified quote proves the model didn't make up the text. It does not prove the model read the text correctly. That is why flagged results exist and why a person should still look at contradicted ones.

For the reasoning behind these choices, see [DESIGN.md](DESIGN.md). [DECISIONS.md](DECISIONS.md) has the decisions and trade-offs as they came up.

## Run it locally

You need Python 3.11 or newer (built and tested on 3.14, macOS) and an OpenAI API key.

```bash
git clone https://github.com/Rithika345/compliance-checker.git
cd compliance-checker
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r backend/requirements.txt
cp .env.example .env
```

Open `.env` and set `OPENAI_API_KEY`. Leave `LLM_BASE_URL` blank to use the standard OpenAI API, or point it at any OpenAI-compatible gateway. Keep `EMBED_MODEL=text-embedding-ada-002`, because the prebuilt index and the 0.86 cutoff were tuned on it.

```bash
cd backend
uvicorn app.main:app --reload
```

Open http://localhost:8000 and upload `test_inputs/compliant_procedure.md`. It should match **Password Protection Policy**, with 16 of 18 requirements aligned and 2 missing.

The standards library is already built and committed in `backend/standards_cache/`. You only need `python backend/ingest.py` to rebuild it from `standards_src/`, which takes 5 to 10 minutes of API calls.

## API

Interactive docs are at http://localhost:8000/docs while the server runs.

| Method and path | What it does |
|---|---|
| `POST /api/evaluate` | Takes a `multipart/form-data` upload in the `file` field and runs the whole pipeline |
| `GET /api/standards` | Lists the 30 standards with their ids, titles and requirement counts |
| `GET /api/health` | Reports that the service is up, how many standards are loaded and which chat model is configured |

`POST /api/evaluate` returns:

```json
{
  "document_name": "compliant_procedure.md",
  "match": {
    "matched": true,
    "standard_id": "password-protection-policy",
    "title": "Password Protection Policy",
    "score": 0.89,
    "candidates": [{ "standard_id": "...", "title": "...", "score": 0.89 }],
    "reason": "..."
  },
  "counts": { "aligned": 16, "contradicted": 0, "missing": 2, "flagged_for_review": 0 },
  "findings": [
    {
      "requirement_id": "password-protection-policy-01",
      "requirement_text": "All user-level and system-level passwords must conform to the Password Construction Guidelines.",
      "section": "4.1.1",
      "obligation": "must",
      "verdict": "aligned",
      "evidence": [{ "quote": "...", "relation": "supports" }],
      "rationale": "...",
      "confidence": 0.9,
      "quotes_verified": true
    }
  ],
  "model": "gpt-4.1"
}
```

The values above are shortened for readability. If no policy matches, `matched` is `false`, `findings` is empty and `reason` explains why.

| Status | When |
|---|---|
| 200 | Evaluated, including the case where nothing matched |
| 400 | Unsupported or corrupt file, an empty or scanned document, or a file over 10 MB |
| 422 | The model's output couldn't be validated |
| 503 | The model service is unavailable or rate limited |
| 500 | Anything unexpected |

## Tests

From `backend/`, with the virtual environment active:

```bash
pytest -q
```

Expected output: `30 passed, 1 xfailed`. The one expected failure is the known issue described below.

The unit tests cover file sniffing, chunking, the quote verifier, result reconciliation and batching, with the model mocked out so no network calls happen. `python tests/run_regression.py` runs every file in `test_inputs/` through the real pipeline and needs a working API key.

| Test input | Expected result |
|---|---|
| `compliant_procedure.md` | Password Protection Policy: 16 of 18 aligned, 2 missing, 0 contradicted |
| `violations_procedure.md` | Password Protection Policy: 3 aligned, 6 contradicted, 9 missing. It has 7 planted violations, and the answer key explains each one |
| `unrelated_document.md` | No match. The app says so instead of forcing a guess |
| `compliant_clean_desk_procedure` (`.md`, `.pdf`, `.docx`) | Clean Desk Policy in all three formats, so the file type doesn't change the result |
| `compliant_procedure` (`.pdf`, `.docx`) | A known failure, described below |

## Known limitations

- **Stripped headings can confuse similar policies.** When the compliant procedure is flattened to PDF or DOCX without its headings, the tie-breaker picks Password Construction Guidelines instead of Password Protection Policy, even though the embedding ranked the right one higher. I kept this as an expected failure in `tests/test_known_issues.py` instead of hiding it.
- **The 0.86 cutoff leaves very little room.** `ada-002` scores most English text between 0.80 and 0.90. On my test files, a real match and an unrelated document are less than 0.01 apart. The threshold comes from three test documents and isn't a number I can defend as general.
- **Quote checking is substring matching.** A short quote like "accept" would pass if the document said "unacceptable". It also checks that the quote exists, not that it supports the verdict.
- **One request does everything.** Extraction, matching and verification all happen while the user waits, usually under 20 seconds. The work runs in a thread pool so it doesn't block other requests, but there is no queue, so heavy traffic would hit rate limits.
- **The library is small.** It has 30 policies from one source, and the 543 requirements were extracted by a model, not written by hand.

## What's next

- Add `/api/v1`, move the pipeline out of `main.py` into a service layer, return structured error codes, and add API tests written before the code they cover.
- Move evaluation off the request: upload to S3, process on SQS and Lambda workers, return `202 Accepted` and let the client poll for the report.
- Replace `ada-002` with an embedding model that spreads scores out more, and keep headings when extracting PDFs.

## Standards source and AI assistance

The policies come from the [SANS Security Policy Templates](https://www.sans.org/information-security-policy/), loaded from a GitHub mirror. `standards_src/` has the source PDFs.

I used Claude to plan the design and Claude Code to write most of the implementation, one stage at a time. I reviewed the output at each stage, made the design decisions, and wrote DESIGN.md myself.
