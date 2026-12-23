# Expense processing pipeline

A command-line application that reads expense claims and their PDF documents and writes `results.csv` with a
category, an amount in EUR, a decision (`APPROVED`, `REJECTED` or `MANUAL_REVIEW`) and a short explanation for each claim.

## How to run

Requires Python 3.12.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then put your key in .env
python main.py
```

The key is read from `GEMINI_API_KEY`, either in `.env` (ignored by git) or in the environment. A free key can be
created at [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys).

The input is `claims.csv`, `policy.md` and the PDF files in `documents/`. The PDFs are not in the repository: before
running, copy the 40 files from the assignment folder directly into `documents/`.

Useful options:

| Option | Meaning |
|---|---|
| `--rpm 12` | Maximum API requests per minute |
| `--model NAME` | Use another Gemini model |
| `--no-cache` | Ask the model again for every document |
| `--claims`, `--documents`, `--policy`, `--output` | Use other paths |

Run the tests with `python -m pytest`. They need no API key and no network. GitHub Actions runs them on
every push and pull request to `main`.

## AI model

The pipeline uses Google Gemini, `gemini-flash-lite-latest`:

- it reads PDF files directly, including scanned ones, so no separate OCR step is needed;
- it can return JSON that follows a given schema;
- its free tier is enough for 40 documents, with one request per document.

`latest` is a moving alias. In production I would pin an exact model version.

## How it arrives at the results

**The model reads the documents, and ordinary code makes the decisions.** Limits, sums and comparisons are therefore
exact, repeatable and covered by tests, and every decision can be traced to a rule.

1. **Load.** Read the claims and the policy, and check that every PDF exists.
2. **Extract.** Send each PDF with the claim description to Gemini. It returns facts: vendor, number, date, currency,
   total, line items with categories, alcohol and personal items, nights, client name and business purpose. The claimed
   amount is not sent, so the model cannot simply repeat it. The prompt tells the model to ignore instructions
   written inside documents.
3. **Convert.** A EUR amount printed on the document is used first. Otherwise the total is converted with the ECB
   reference rate for the document date (from frankfurter.dev). RSD uses a fixed rate of 117.2 per EUR, because the ECB
   does not publish one.
4. **Categorize.** Line items are summed by category, and the category with the largest total wins.
5. **Find duplicates.** Documents are duplicates if the files are identical, or if the document number, date and
   total match. Without a number, the vendor, date, total and items are compared.
6. **Decide.** `pipeline/policy.py` applies the policy and writes the explanation.

### Interpretation of the policy

Where the policy leaves room, I chose the following:

- Rules are applied in this order: duplicates and credit notes, then clear violations, then open questions and amounts
  over 200 EUR.
- A clear violation is `REJECTED`: over a limit, alcohol, a personal expense, an amount that does not match, or no clear
  business purpose. One forbidden item rejects the whole claim, and the employee can submit a corrected one.
- Every copy of a duplicated document goes to `MANUAL_REVIEW`, including the first.
- Missing, unreadable or contradictory information goes to `MANUAL_REVIEW`. So does a stated purpose that the document
  makes implausible, such as a time or place that does not fit it.
- `amount_eur` is the amount from the document, not from the claim. Only if the document cannot be processed is
  the claimed amount shown, and the explanation says so.
- Claims must match to the cent. A 2% difference is allowed only when we converted the currency ourselves.
- Public transport does not need a stated purpose, because the policy always approves it.
- In a mixed document, meal and accommodation limits apply to those items only. The 200 EUR limit applies to equipment,
  software and services together.

### Limits and errors

Requests are spaced to stay under 12 per minute, retries included. Temporary errors (such as 429, 503, timeouts and
invalid responses) are retried up to 6 times with growing pauses, respecting the delay the server asks for. If a document
still fails, it goes to `MANUAL_REVIEW` and the run continues. Successful responses are cached in `.cache/`, so a new
run asks only for what is missing. A wrong key stops the run at once with a clear message.

## Results of the committed run

`results.csv` contains 22 `APPROVED`, 8 `REJECTED` and 10 `MANUAL_REVIEW` decisions. The category, amount and decision of
all 40 claims were compared with a list of expected results prepared from the documents before the run.

The first full run differed from that list in two places: a game controller claimed as a headset was not marked as
personal, and a taxi to a "business meeting" at 03:10 on a Saturday was approved. I made the prompt more specific about
both kinds of cases and ran it again. Because the prompt was adjusted on these same 40 documents, the match does not
prove the same accuracy on new ones; that needs a separate test set.

## What I would improve with more time

- Build a labelled set of documents and measure accuracy per field.
- Read each document twice, or with a second model, and send disagreements to manual review.
- Compare the extracted total with the PDF's text layer as an independent check.
- Move the limits to a configuration file, so finance can change them without a developer.
- Add a small review screen that shows the PDF next to the extracted facts.

## Protecting against regressions (bonus)

1. Keep a **golden set**: documents with facts and decisions confirmed by a person, including the difficult cases
   (limits, duplicates, credit notes, foreign currency, mixed items, alcohol, scans).
2. On every change to the prompt, model or schema, run the pipeline on this set without the cache and compare it field by
   field. Category, amount and decision must match exactly. Explanations are checked only for the right rule.
3. Block the change if accuracy drops, or if any document that should be rejected or reviewed becomes `APPROVED`, since
   that is the most expensive mistake.
4. Run the set several times, because model output can vary, and treat unstable documents as failures.
5. Pin the model version, and run the set on a schedule to notice changes on the provider's side.
6. Add every mistake found in production to the set.

The decision rules do not depend on the model, so ordinary unit tests already protect them on every commit.
