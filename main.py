import argparse
import os
import sys
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from pipeline.currency import RateUnavailable, convert
from pipeline.duplicates import find_duplicates
from pipeline.extractor import ConfigurationError, ExtractionFailed, GeminiExtractor, QuotaExhausted
from pipeline.loader import InputError, load_claims, write_results
from pipeline.models import Claim, Extraction, Result
from pipeline.policy import decide, unprocessed

ROOT = Path(__file__).resolve().parent
DEFAULT_MODEL = "gemini-flash-lite-latest"


def process(claims: list[Claim], extractor, rate=None, log=print) -> list[Result]:
    extractions: dict[str, Extraction] = {}
    failures: dict[str, str] = {}
    quota_error = None
    for n, claim in enumerate(claims, 1):
        log(f"[{n}/{len(claims)}] claim {claim.id}: {claim.document}")
        if quota_error:
            failures[claim.id] = quota_error
            continue
        try:
            extractions[claim.id] = extractor.extract(claim)
        except QuotaExhausted as e:
            quota_error = failures[claim.id] = str(e)
            log(f"    {e}; the remaining documents go to manual review")
        except ExtractionFailed as e:
            failures[claim.id] = str(e)
            log(f"    failed: {e}")

    duplicates = find_duplicates(claims, extractions)
    results = []
    for claim in claims:
        extraction = extractions.get(claim.id)
        if extraction is None:
            results.append(unprocessed(claim, failures[claim.id]))
        elif not extraction.readable:
            results.append(unprocessed(claim, "it could not be read reliably"))
        else:
            try:
                amount = convert(extraction, rate) if rate else convert(extraction)
            except RateUnavailable as e:
                results.append(unprocessed(claim, f"there is {e}"))
                continue
            results.append(decide(claim, extraction, amount, duplicates.get(claim.id, [])))
    return results


def positive(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than 0")
    return number


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Process expense claims with AI.")
    parser.add_argument("--claims", type=Path, default=ROOT / "claims.csv")
    parser.add_argument("--documents", type=Path, default=ROOT / "documents")
    parser.add_argument("--policy", type=Path, default=ROOT / "policy.md")
    parser.add_argument("--output", type=Path, default=ROOT / "results.csv")
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL") or DEFAULT_MODEL)
    parser.add_argument("--rpm", type=positive, default=12, help="maximum requests per minute (default 12)")
    parser.add_argument("--no-cache", action="store_true", help="ask the model again for every document")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        print("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.", file=sys.stderr)
        return 2
    try:
        claims = load_claims(args.claims, args.documents)
        if not args.policy.is_file():
            raise InputError(f"Policy file not found: {args.policy}")
        extractor = GeminiExtractor(api_key, args.model, args.policy.read_text(encoding="utf-8"),
                                    cache_dir=None if args.no_cache else ROOT / ".cache", rpm=args.rpm)
        results = process(claims, extractor)
    except (InputError, ConfigurationError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 2
    write_results(args.output, results)
    counts = Counter(r.decision.value for r in results)
    print(f"Saved {len(results)} results to {args.output}: "
          + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main())
