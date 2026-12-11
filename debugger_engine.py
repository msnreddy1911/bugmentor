"""
AI debugging engine for BugMentor AI.
Supports multimodal analysis (code + terminal error + uploaded screenshot) via Google Gemini API,
plus a deterministic offline analyzer so the project works reliably even without an API key.
"""

import json
import re
from typing import Any, Dict, Optional

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


def _extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Parse a JSON object from an LLM response, stripping markdown fences if present."""
    cleaned = raw_text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            return json.loads(match.group(0))
        raise


def analyze_with_gemini(
    code: str,
    error_message: str,
    language: str,
    api_key: str,
    image_bytes: Optional[bytes] = None,
    image_mime: Optional[str] = None,
) -> Dict[str, Any]:
    """Send code, error text, and optional screenshot image to Gemini for structured debugging."""
    from google import genai
    from google.genai import types

    prompt = f"""You are BugMentor, a patient senior software engineer mentoring a college student.
The student submitted a {language} debugging request. They may have provided code text, an error message, an attached screenshot image (such as a terminal traceback, IDE screen, or broken UI), or all three together.

Inspect ALL provided inputs carefully (both text and image, if attached) and return a strictly valid JSON object matching this exact schema:
{{
  "root_cause": "One clear sentence pinpointing the exact root cause of the bug.",
  "explanation": "2 to 4 concise, plain-English sentences explaining WHY this bug happens so the student genuinely learns the concept.",
  "progressive_hint": "A helpful 1 to 2 sentence hint nudging the student toward the fix WITHOUT directly handing them the full solution line-for-line.",
  "fixed_code": "The complete, clean, corrected code snippet ready to run (or a concise corrected example if only a screenshot was provided).",
  "mistake_tag": "Short standardized bug tag (e.g., 'IndexError / Off-by-One', 'Null / Undefined Access', 'Type Mismatch', 'Syntax Error', 'Infinite Loop', 'SQL Syntax / Binding', 'Scope / Variable Error', 'Async / Promise Handling').",
  "mistake_category": "One of: Boundary, Type Safety, Syntax, Logic, Async, Database, Configuration, Runtime.",
  "prevention_tip": "One practical rule-of-thumb to avoid this mistake in future projects."
}}

Student's language: {language}

Code snippet provided:
```
{code or "(No code pasted — inspect the error text and/or attached image.)"}
```

Error message / terminal output provided:
```
{error_message or "(No error message pasted — inspect the code and/or attached image.)"}
```
"""

    contents = [prompt]
    if image_bytes and image_mime:
        contents.append(types.Part.from_bytes(data=image_bytes, mime_type=image_mime))

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=DEFAULT_GEMINI_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )

    parsed = _extract_json_object(response.text)
    return {
        "root_cause": str(parsed.get("root_cause", "")).strip() or "Unable to isolate root cause.",
        "explanation": str(parsed.get("explanation", "")).strip() or "Review the error message and surrounding lines.",
        "progressive_hint": str(parsed.get("progressive_hint", "")).strip() or "Trace the variables right before the failing line.",
        "fixed_code": str(parsed.get("fixed_code", "")).strip() or code,
        "mistake_tag": str(parsed.get("mistake_tag", "General Logic Bug")).strip(),
        "mistake_category": str(parsed.get("mistake_category", "Runtime")).strip(),
        "prevention_tip": str(parsed.get("prevention_tip", "")).strip(),
        "engine": "gemini",
    }


OFFLINE_RULES = [
    {
        "keywords": ["indexerror", "out of range", "arrayindexoutofbounds", "out of bounds"],
        "tag": "IndexError / Off-by-One",
        "category": "Boundary",
        "root_cause": "Your code tried to access a list or array index that does not exist (usually one past the last element).",
        "explanation": (
            "Arrays and lists are zero-indexed, meaning a collection of length N only has valid positions from 0 to N-1. "
            "Looping with <= length or range(len(items) + 1) steps one position past the end."
        ),
        "hint": "Check your loop upper bound or index expression—compare the maximum index reached against len(collection) - 1.",
        "tip": "Use direct for-each iteration when you do not need numeric indices, and test with empty and 1-element lists.",
    },
    {
        "keywords": ["zerodivisionerror", "division by zero", "divide by zero"],
        "tag": "Division by Zero",
        "category": "Boundary",
        "root_cause": "A mathematical division or modulo operation ran with a denominator equal to 0.",
        "explanation": (
            "Dividing by zero is undefined and immediately terminates execution in most languages. "
            "This typically happens when averaging an empty list or using unvalidated user input."
        ),
        "hint": "Check what value the denominator holds when your input collection is empty, and add an early guard before dividing.",
        "tip": "Always validate that denominators are non-zero before computing ratios or averages.",
    },
    {
        "keywords": ["cannot read properties of undefined", "cannot read property", "nullpointerexception", "nonetype", "is undefined", "is not defined"],
        "tag": "Null / Undefined Access",
        "category": "Type Safety",
        "root_cause": "Your code attempted to access a property or method on a variable that evaluated to null, None, or undefined.",
        "explanation": (
            "When a function returns nothing, an API field is missing, or a DOM selector matches no element, "
            "chaining properties directly on that value causes a runtime crash."
        ),
        "hint": "Print or inspect the parent object right before the failing line, and add a null check or optional chaining.",
        "tip": "Never assume nested objects or function return values are non-null without guarding them first.",
    },
    {
        "keywords": ["keyerror"],
        "tag": "Missing Dictionary Key",
        "category": "Boundary",
        "root_cause": "The dictionary lookup requested a key that is not present in the dictionary.",
        "explanation": (
            "Bracket indexing (data['key']) raises a KeyError if the key is missing or misspelled. "
            "This commonly occurs with optional JSON fields or case-sensitive keys."
        ),
        "hint": "Check the exact spelling of the key and consider using .get('key', default_value) instead of square brackets.",
        "tip": "Use dict.get() with sensible defaults whenever reading external or optional dictionary keys.",
    },
    {
        "keywords": ["typeerror", "cannot concatenate", "unsupported operand", "not callable", "not iterable"],
        "tag": "Type Mismatch",
        "category": "Type Safety",
        "root_cause": "An operation or function received a value of the wrong data type (for example, mixing a string with an integer).",
        "explanation": (
            "Input from forms, files, or prompts often arrives as text (strings). Attempting arithmetic or concatenation "
            "without explicit type conversion triggers a TypeError."
        ),
        "hint": "Check the exact type of every variable involved on the failing line—do you need int(), float(), or str()?",
        "tip": "Convert and validate inputs at the boundary of your function so internal logic operates on predictable types.",
    },
    {
        "keywords": ["syntaxerror", "unexpected token", "expected ';'", "indentationerror", "unterminated string"],
        "tag": "Syntax / Formatting Error",
        "category": "Syntax",
        "root_cause": "The parser encountered invalid syntax such as a missing colon, mismatched bracket, unclosed quote, or inconsistent indentation.",
        "explanation": (
            "Before your program can even run, the compiler or interpreter must parse its structure. "
            "The real typo is often on the line immediately before the line number reported in the error."
        ),
        "hint": "Look closely at the reported line AND the line right above it for missing colons, parentheses, semicolons, or mixed tabs/spaces.",
        "tip": "Enable auto-formatting and bracket-pair highlighting in your editor to catch syntax typos immediately.",
    },
    {
        "keywords": ["sql", "no such table", "no such column", "operationalerror", "integrityerror"],
        "tag": "SQL / Database Error",
        "category": "Database",
        "root_cause": "The SQL query referenced a missing table/column or violated a schema constraint.",
        "explanation": (
            "Database errors happen when table initialization has not run, a column name is misspelled, "
            "or a UNIQUE / FOREIGN KEY constraint prevents the insert."
        ),
        "hint": "Compare the table and column names in your SQL statement directly against your CREATE TABLE schema.",
        "tip": "Use parameterized queries (?) and verify database initialization runs on application startup.",
    },
]


def analyze_offline(
    code: str,
    error_message: str,
    language: str,
    has_image: bool = False,
) -> Dict[str, Any]:
    """Deterministic offline bug analysis fallback so demos work without an API key."""
    combined = f"{error_message}\n{code}".lower()

    matched = None
    for rule in OFFLINE_RULES:
        if any(kw in combined for kw in rule["keywords"]):
            matched = rule
            break

    image_note = (
        " Your screenshot was saved to the session—add a free Gemini API key in API Settings for visual OCR & screenshot debugging."
        if has_image
        else ""
    )

    if matched:
        fixed = _attempt_simple_fix(code, matched["tag"], language)
        return {
            "root_cause": matched["root_cause"],
            "explanation": matched["explanation"] + image_note,
            "progressive_hint": matched["hint"],
            "fixed_code": fixed,
            "mistake_tag": matched["tag"],
            "mistake_category": matched["category"],
            "prevention_tip": matched["tip"],
            "engine": "offline_fallback",
        }

    # Heuristic check for common Python/JS code patterns even if no error text was pasted
    if "range(len(" in code and "+ 1)" in code:
        rule = OFFLINE_RULES[0]
        return {
            "root_cause": rule["root_cause"],
            "explanation": rule["explanation"] + image_note,
            "progressive_hint": rule["hint"],
            "fixed_code": code.replace("+ 1)", ")"),
            "mistake_tag": rule["tag"],
            "mistake_category": rule["category"],
            "prevention_tip": rule["tip"],
            "engine": "offline_fallback",
        }

    return {
        "root_cause": (
            "Potential logic or runtime issue detected in your submission."
            if code or error_message
            else "Screenshot received and archived; visual code inspection requires a live Gemini API key."
        ),
        "explanation": (
            "In Local Fallback Mode, BugMentor matches common error signatures offline. "
            "For deep line-by-line reasoning and screenshot inspection, paste your free Gemini API key in API Settings."
            + image_note
        ),
        "progressive_hint": (
            "Isolate the exact failing line, log the input values right before it executes, "
            "and test with the smallest possible input case."
        ),
        "fixed_code": code or "# Add a Gemini API key in API Settings to generate corrected code from screenshots.",
        "mistake_tag": "General Logic Bug",
        "mistake_category": "Logic",
        "prevention_tip": "Break complex functions into small testable steps and inspect intermediate values when debugging.",
        "engine": "offline_fallback",
    }


def _attempt_simple_fix(code: str, tag: str, language: str) -> str:
    """Apply clean, conservative fixes for common offline demo patterns."""
    if not code.strip():
        return f"// Paste code or enable Gemini API in Settings for a complete {language} fix."

    if tag == "IndexError / Off-by-One" and "+ 1)" in code:
        return code.replace("+ 1)", ")")

    if tag == "Division by Zero" and "def " in code and "/" in code:
        return code + "\n# Guard: ensure the denominator is non-zero before dividing."

    return code


def run_debug_analysis(
    code: str,
    error_message: str,
    language: str = "Python",
    api_key: Optional[str] = None,
    image_bytes: Optional[bytes] = None,
    image_mime: Optional[str] = None,
) -> Dict[str, Any]:
    """Route debugging through Gemini when an API key is available, otherwise use local fallback."""
    cleaned_key = (api_key or "").strip()
    if cleaned_key:
        try:
            return analyze_with_gemini(
                code=code,
                error_message=error_message,
                language=language,
                api_key=cleaned_key,
                image_bytes=image_bytes,
                image_mime=image_mime,
            )
        except Exception as exc:
            raise RuntimeError(f"Gemini API request failed: {exc}") from exc

    return analyze_offline(
        code=code,
        error_message=error_message,
        language=language,
        has_image=bool(image_bytes),
    )
