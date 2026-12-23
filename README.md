# Expense processing pipeline

Command-line app that goes through expense claims and their PDF receipts and writes `results.csv` with the category,
amount in EUR, decision and a short explanation for each claim.

## Running it

You need Python 3.12 and a Gemini API key (free at https://aistudio.google.com/api-keys).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Put your key in `.env` as `GEMINI_API_KEY`, copy the 40 PDFs from the assignment folder into `documents/`, then run:

```bash
python main.py
```

A full run takes about 4 minutes because of the free tier rate limit. `python main.py --help` lists the options, for
example `--rpm` to change the request rate or `--no-cache` to ignore saved responses.

To look through the results in a browser, run `python ui.py` and open http://127.0.0.1:8000. If the port is taken, pick another
one with `--port`. You can filter and search the claims and see each explanation next to its PDF. The page is read-only
and needs no API key.

Tests run with `python -m pytest` and don't need a key. GitHub Actions also runs them on every push to `main`.

I left the PDFs out of the repo on purpose. 40 small files wouldn't be a problem, but receipts are data, not code, and in
a real company they would contain personal and financial information that shouldn't end up in git history.

## Model

I use Gemini (`gemini-flash-lite-latest`). It reads PDFs directly, so I don't need separate OCR for scans, it can return
JSON in a fixed schema, and the free tier is enough for one request per document. For production I would pin an exact
version, because `latest` can change at any time.

The defaults are set for the cheapest option, a Flash-Lite model on the free tier. Almost all of the 4 minutes is spent
waiting for the API: at 12 requests per minute, 40 documents need at least 3 minutes and 15 seconds. With a higher limit
the same run could be much faster, by raising `--rpm` and sending several documents at the same time.

## How it works

The model only reads the documents. The decision is made in normal Python code (`pipeline/policy.py`), because I don't
want a language model comparing numbers with limits, and this way the rules can be tested.

1. Each PDF goes to Gemini together with the claim description. It returns the total, currency, line items with
   categories, number of nights, client name, whether there is alcohol or something personal, and whether the business
   purpose makes sense. I don't send the claimed amount, so the model can't just repeat it.
2. The total is converted to EUR if needed. All 40 documents are in EUR, but other currencies work too: ECB rate for the
   document date, or a fixed 117.2 for RSD, which the ECB doesn't publish.
3. The category is the one with the largest sum of line items.
4. Duplicates are found by file hash, and also by document number, date and total, in case the same receipt was scanned
   twice.
5. The policy rules are applied and the explanation is written.

Requests are limited to 12 per minute, including retries. On 429, 503, timeouts or invalid JSON it waits and tries again,
up to 6 times. If a document still fails, that claim goes to manual review and the rest continue. Responses are cached
in `.cache/`, so a repeated run only asks for what is missing.

## Where the policy wasn't clear

- Breaking a rule means `REJECTED`. That includes claims without a clear purpose, like "misc" or "Expenses".
- One alcoholic or personal item rejects the whole claim. The employee can submit it again without that item.
- All copies of a duplicate go to manual review, since the pipeline can't know which one is valid.
- Duplicates and credit notes are checked first, then violations, then the 200 EUR limit.
- If something is missing, unreadable or suspicious, a person should check it. Claim 33 is an example: a taxi to a
  "business meeting" on a Saturday at 03:10.
- `amount_eur` is the amount from the document, not from the claim. The claimed amount is used only if the document
  couldn't be processed, and the explanation says so.
- In mixed documents the meal and hotel limits apply only to those items. The 200 EUR limit applies to equipment, software
  and services together.

## Results

The committed run has 22 approved, 8 rejected and 10 for manual review. All 40 match the list of expected results that was
prepared from the documents.

The first run got two wrong. It didn't treat a game controller claimed as a "headset" as personal, and it approved the
03:10 taxi. I made the prompt clearer and ran it again. Since the prompt was adjusted on these same documents, I
wouldn't assume the same accuracy on new ones.

## With more time

- test on a separate set of documents the prompt has never seen
- compare the total from the model with the text in the PDF
- move the limits to a config file
- extend the UI so claims can be uploaded and a reviewer can approve or reject the ones in manual review
- process documents in parallel when the API limit allows it

## Catching regressions

I would keep a set of documents with results checked by a person, including the awkward ones: duplicates, credit notes,
mixed receipts, amounts right at the limit, bad scans. Every change to the prompt or model would run on that set without
the cache, and category, amount and decision would have to match.

The worst mistake is approving something that should have been rejected or reviewed, so a single one of those should block
the change. Model output can vary, so I would run the set a few times, and also on a schedule in case the
provider changes something. Any mistake found in real use gets added to the set.

The policy rules are already covered by unit tests, which don't depend on the model.
