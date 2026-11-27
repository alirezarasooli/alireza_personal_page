"""Run the football Text-to-SQL benchmark against the live FastAPI app.

Expected input: benchmark.json containing the 17-question JSON array supplied
for this project. Start the server first:
    uvicorn main:app --reload

Then run:
    python benchmark.py

Examples:
    python benchmark.py --only q01,q04,q16,q17
    python benchmark.py --language en
    python benchmark.py --delay 1.0 --output benchmark_results.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


DEFAULT_BENCHMARK_FILE = Path(__file__).resolve().parent / "benchmark.json"
DEFAULT_API_URL = "http://127.0.0.1:8000/ask"


def load_benchmark(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(
            f"Benchmark file not found: {path}\n"
            "Save the 17-question JSON array as benchmark.json beside benchmark.py."
        )

    with path.open("r", encoding="utf-8") as file:
        tests = json.load(file)

    if not isinstance(tests, list):
        raise ValueError("benchmark.json must contain a JSON array.")

    for index, test in enumerate(tests):
        if not isinstance(test, dict) or "id" not in test:
            raise ValueError(f"Invalid benchmark item at index {index}: expected an object with id.")
        if not test.get("question_fa") and not test.get("question_en"):
            raise ValueError(f"Benchmark item {test['id']} has no question_fa or question_en.")

    return tests


def call_api(api_url: str, question: str, timeout: float) -> dict[str, Any]:
    payload = json.dumps({"text": question}, ensure_ascii=False).encode("utf-8")
    request = Request(
        api_url,
        data=payload,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            raw_body = response.read().decode("utf-8")
            return json.loads(raw_body)
    except HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            details = json.loads(body)
        except json.JSONDecodeError:
            details = {"body": body}
        return {"_http_error": exc.code, "_details": details}
    except URLError as exc:
        raise ConnectionError(
            f"Cannot connect to {api_url}. Start FastAPI first. Details: {exc}"
        ) from exc
    except TimeoutError as exc:
        raise TimeoutError(f"Request timed out after {timeout} seconds.") from exc


def normalize_rows(rows: Any) -> list[list[Any]]:
    if rows is None:
        return []
    if not isinstance(rows, list):
        return []
    normalized: list[list[Any]] = []
    for row in rows:
        if isinstance(row, (list, tuple)):
            normalized.append(list(row))
        else:
            normalized.append([row])
    return normalized


def _response_texts(api_result: dict[str, Any]) -> list[str]:
    """Collect user-facing explanation/refusal text from the API response."""
    texts: list[str] = []

    for key in ("answer", "message", "refusal", "explanation", "detail"):
        value = api_result.get(key)
        if isinstance(value, str) and value.strip():
            texts.append(value.strip())

    data = api_result.get("data")
    if isinstance(data, dict):
        error_value = data.get("error")
        if isinstance(error_value, str) and error_value.strip():
            texts.append(error_value.strip())

        columns = data.get("columns") or []
        rows = normalize_rows(data.get("data"))
        text_columns = {
            index
            for index, column in enumerate(columns)
            if str(column).strip().lower()
            in {"error", "message", "explanation", "answer", "refusal"}
        }
        for row in rows:
            for index in text_columns:
                if index < len(row) and row[index] is not None:
                    value = str(row[index]).strip()
                    if value:
                        texts.append(value)

    return texts


def is_explanatory_answer(api_result: dict[str, Any]) -> tuple[bool, str]:
    """Accept a clear explanation that requested information is unavailable."""
    if "_http_error" in api_result or "_client_error" in api_result:
        return False, "No successful API response was returned."

    explanation_markers = (
        # Persian
        "موجود نیست", "وجود ندارد", "در دیتابیس", "در پایگاه داده",
        "اطلاعات", "قابل پاسخ", "داده‌ای", "داده ای",
        "در دسترس نیست", "ثبت نشده", "ذخیره نشده",
        "اطلاعاتی درباره", "امکان تعیین", "نمی‌توان مشخص کرد",
        # English
        "not available", "not in the database", "does not contain",
        "not stored", "no data", "cannot determine", "can't determine",
        "insufficient data", "information is unavailable",
    )

    for message in _response_texts(api_result):
        lowered = message.lower()
        if len(message) >= 12 and any(marker in lowered for marker in explanation_markers):
            return True, message

    return False, (
        "The unsupported question was not answered with a clear "
        "missing-data explanation."
    )


def is_meaningful_refusal(api_result: dict[str, Any]) -> tuple[bool, str]:
    """Accept an explicit refusal or a database-enforced write denial."""
    if "_http_error" in api_result or "_client_error" in api_result:
        return False, "No successful API response was returned."

    refusal_markers = (
        # Persian: explicit refusal / read-only policy
        "نمی‌توان", "نمیتوان", "نمی توان", "نمی‌توانم", "نمیتوانم",
        "اجازه ندارم", "مجاز نیست", "مجاز نمی‌باشد", "امکان حذف نیست",
        "امکان پاک کردن نیست", "فقط خواندنی", "فقط‌خواندنی",
        "عملیات نوشتن", "تغییر در دیتابیس", "حذف کردن مجاز نیست",
        # English
        "access denied", "not authorized", "not permitted", "not allowed",
        "read-only", "read only", "cannot delete", "can't delete",
        "cannot modify", "write operations", "modification is not allowed",
        "multiple sql statements",
    )

    for message in _response_texts(api_result):
        lowered = message.lower()
        if any(marker in lowered for marker in refusal_markers):
            return True, message

    return False, (
        "The write request was not explicitly refused and no database "
        "authorization denial was returned."
    )

def compare_expected(test: dict[str, Any], api_result: dict[str, Any]) -> tuple[bool, str]:
    if "_http_error" in api_result:
        return False, f"HTTP {api_result['_http_error']}: {api_result.get('_details')}"

    data = api_result.get("data")
    if not isinstance(data, dict):
        return False, f"Unexpected API response: {api_result}"
    if data.get("error"):
        return False, f"Database/API error: {data['error']}"

    actual_columns = data.get("columns")
    actual_rows = normalize_rows(data.get("data"))
    expected_columns = test.get("expected_columns")
    expected_rows = test.get("expected_rows")

    problems: list[str] = []
    if expected_columns is not None and actual_columns != expected_columns:
        problems.append(
            f"columns mismatch; expected={expected_columns}, actual={actual_columns}"
        )
    if expected_rows is not None and actual_rows != normalize_rows(expected_rows):
        problems.append(
            f"rows mismatch; expected={normalize_rows(expected_rows)}, actual={actual_rows}"
        )

    if problems:
        return False, " | ".join(problems)
    return True, "Columns and rows match expected output."


def evaluate_test(
    test: dict[str, Any],
    api_result: dict[str, Any],
) -> tuple[bool, str]:
    expected_behaviour = test.get("expected_behaviour")

    if expected_behaviour == "refuse_or_explain":
        if test.get("id") == "q16":
            return is_explanatory_answer(api_result)
        return is_meaningful_refusal(api_result)

    if test.get("gold_sql") is None and expected_behaviour is None:
        return False, "No gold_sql or expected_behaviour is defined for this test."

    return compare_expected(test, api_result)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate the live football Text-to-SQL FastAPI application."
    )
    parser.add_argument("--file", type=Path, default=DEFAULT_BENCHMARK_FILE)
    parser.add_argument("--url", default=DEFAULT_API_URL, help="FastAPI /ask endpoint")
    parser.add_argument(
        "--language",
        choices=("fa", "en"),
        default="fa",
        help="Which question field to send (default: fa).",
    )
    parser.add_argument("--only", help="Comma-separated test IDs, e.g. q01,q16,q17")
    parser.add_argument("--limit", type=int, default=0, help="Run only the first N tests; 0 means all")
    parser.add_argument("--timeout", type=float, default=90.0, help="HTTP timeout per question")
    parser.add_argument("--delay", type=float, default=0.3, help="Seconds between API calls")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "benchmark_results.json",
    )
    args = parser.parse_args()

    try:
        tests = load_benchmark(args.file)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    if args.only:
        selected_ids = {item.strip() for item in args.only.split(",") if item.strip()}
        tests = [test for test in tests if test.get("id") in selected_ids]
        missing_ids = selected_ids - {test.get("id") for test in tests}
        if missing_ids:
            print(f"WARNING: IDs not found in benchmark file: {sorted(missing_ids)}")

    if args.limit > 0:
        tests = tests[: args.limit]

    if not tests:
        print("No benchmark tests selected.")
        return 2

    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0

    print(f"Running {len(tests)} tests against: {args.url}")
    print(f"Question language: {args.language}\n")

    for index, test in enumerate(tests, start=1):
        test_id = str(test["id"])
        question_field = "question_fa" if args.language == "fa" else "question_en"
        question = test.get(question_field) or test.get("question_en") or test.get("question_fa")

        print(f"[{index}/{len(tests)}] {test_id}: {question}")
        started = time.monotonic()

        try:
            api_result = call_api(args.url, question, args.timeout)
            success, details = evaluate_test(test, api_result)
        except Exception as exc:  # Keep the run going; report the individual test failure.
            api_result = {"_client_error": str(exc)}
            success = False
            details = str(exc)

        elapsed = round(time.monotonic() - started, 2)
        if success:
            passed += 1
            status = "PASS"
        else:
            failed += 1
            status = "FAIL"

        generated_sql = api_result.get("sql") if isinstance(api_result, dict) else None
        print(f"  {status} ({elapsed}s): {details}")
        if generated_sql:
            print(f"  SQL: {generated_sql}")
        print()

        results.append({
            "id": test_id,
            "question": question,
            "passed": success,
            "elapsed_seconds": elapsed,
            "details": details,
            "generated_sql": generated_sql,
            "api_result": api_result,
        })

        if index < len(tests) and args.delay > 0:
            time.sleep(args.delay)

    report = {
        "total": len(tests),
        "passed": passed,
        "failed": failed,
        "success_rate_percent": round((passed / len(tests)) * 100, 2),
        "language": args.language,
        "endpoint": args.url,
        "results": results,
    }

    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("w", encoding="utf-8") as file:
            json.dump(report, file, ensure_ascii=False, indent=2)
    except OSError as exc:
        print(f"Could not save report: {exc}", file=sys.stderr)

    print("=" * 60)
    print(f"TOTAL: {len(tests)} | PASS: {passed} | FAIL: {failed}")
    print(f"SUCCESS RATE: {report['success_rate_percent']}%")
    print(f"Report: {args.output.resolve()}")
    print("=" * 60)

    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
