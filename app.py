"""
BugMentor AI - Interactive Code & Screenshot Debugger
Flask REST API and web server entry point.
"""

import os
import uuid
from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_from_directory

from database import (
    UPLOAD_DIR,
    delete_session,
    get_session,
    get_stats,
    init_db,
    list_patterns,
    list_sessions,
    save_session,
    toggle_resolved,
)
from debugger_engine import run_debug_analysis

load_dotenv()

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # 8 MB max upload (for screenshots)

ALLOWED_IMAGE_EXTS = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}

# Initialize SQLite database and upload directory on startup
init_db()

SAMPLE_BUGS = [
    {
        "id": "py-index",
        "label": "Python: Off-by-one IndexError",
        "title": "Calculate average marks from list",
        "language": "Python",
        "code": (
            "marks = [78, 85, 92, 66]\n"
            "total = 0\n"
            "for i in range(len(marks) + 1):\n"
            "    total += marks[i]\n"
            "print('Average:', total / len(marks))"
        ),
        "error_message": "Traceback (most recent call last):\n  File 'grades.py', line 4, in <module>\n    total += marks[i]\nIndexError: list index out of range",
    },
    {
        "id": "py-zero",
        "label": "Python: ZeroDivisionError on empty cart",
        "title": "Checkout average item price crash",
        "language": "Python",
        "code": (
            "def average_price(items):\n"
            "    total = sum(item['price'] for item in items)\n"
            "    return total / len(items)\n\n"
            "print(average_price([]))"
        ),
        "error_message": "ZeroDivisionError: division by zero (line 3 in average_price)",
    },
    {
        "id": "js-undefined",
        "label": "JavaScript: Undefined nested property",
        "title": "Render student profile card",
        "language": "JavaScript",
        "code": (
            "function formatEmail(student) {\n"
            "  return student.contact.email.trim().toLowerCase();\n"
            "}\n\n"
            "console.log(formatEmail({ name: 'Aarav' }));"
        ),
        "error_message": "TypeError: Cannot read properties of undefined (reading 'email')",
    },
    {
        "id": "py-type",
        "label": "Python: String + Integer TypeError",
        "title": "Discount calculator input bug",
        "language": "Python",
        "code": (
            "price = input('Enter price: ')  # user types '500'\n"
            "discount = price * 0.10\n"
            "final_price = price - discount\n"
            "print('Final:', final_price)"
        ),
        "error_message": "TypeError: can't multiply sequence by non-int of type 'float'",
    },
    {
        "id": "sql-column",
        "label": "SQL: Missing column OperationalError",
        "title": "Fetch active students query",
        "language": "SQL",
        "code": (
            "SELECT id, full_name, gpa\n"
            "FROM students\n"
            "WHERE is_enrolled = 1\n"
            "ORDER BY created_date DESC;"
        ),
        "error_message": "sqlite3.OperationalError: no such column: created_date",
    },
]


def _resolve_api_key() -> str:
    """Prefer API key from request header, falling back to server .env variable."""
    header_key = (request.headers.get("X-Gemini-Key") or "").strip()
    if header_key:
        return header_key
    return (os.getenv("GEMINI_API_KEY") or "").strip()


def _auto_title(code: str, error_message: str, language: str, has_image: bool) -> str:
    """Create a clean title when the user leaves the title field blank."""
    if error_message.strip():
        first_line = error_message.strip().splitlines()[-1][:64]
        return first_line
    if code.strip():
        first_line = code.strip().splitlines()[0][:58]
        return f"{language}: {first_line}"
    if has_image:
        return f"{language} Screenshot Debug Session"
    return f"Untitled {language} Debug Session"


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/uploads/<path:filename>")
def serve_upload(filename: str):
    """Serve saved screenshot thumbnails securely from instance/uploads."""
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/api/samples", methods=["GET"])
def api_samples():
    return jsonify({"samples": SAMPLE_BUGS})


@app.route("/api/stats", methods=["GET"])
def api_stats():
    stats = get_stats()
    stats["server_api_configured"] = bool((os.getenv("GEMINI_API_KEY") or "").strip())
    return jsonify(stats)


@app.route("/api/debug", methods=["POST"])
def api_debug():
    """
    Accept code text, error message text, AND/OR an uploaded screenshot image simultaneously.
    Supports both multipart/form-data (when uploading an image) and application/json.
    """
    if request.content_type and "multipart/form-data" in request.content_type:
        code = (request.form.get("code") or "").strip()
        error_message = (request.form.get("error_message") or "").strip()
        language = (request.form.get("language") or "Python").strip()
        title = (request.form.get("title") or "").strip()
        uploaded_file = request.files.get("image")
    else:
        data = request.get_json(silent=True) or {}
        code = (data.get("code") or "").strip()
        error_message = (data.get("error_message") or "").strip()
        language = (data.get("language") or "Python").strip()
        title = (data.get("title") or "").strip()
        uploaded_file = None

    image_bytes = None
    image_mime = None
    saved_image_filename = ""

    if uploaded_file and uploaded_file.filename:
        ext = os.path.splitext(uploaded_file.filename)[1].lower()
        if ext not in ALLOWED_IMAGE_EXTS:
            return jsonify({"error": "Unsupported image format. Please attach PNG, JPG, WEBP, or GIF."}), 400
        image_bytes = uploaded_file.read()
        if len(image_bytes) == 0:
            return jsonify({"error": "The attached image file is empty."}), 400
        image_mime = ALLOWED_IMAGE_EXTS[ext]
        saved_image_filename = f"shot_{uuid.uuid4().hex[:12]}{ext}"

    if not code and not error_message and not image_bytes:
        return jsonify({"error": "Please provide code, an error message, or a screenshot image to debug."}), 400

    if len(code) > 20000 or len(error_message) > 12000:
        return jsonify({"error": "Input is too large. Please keep code under 20,000 characters."}), 400

    final_title = title or _auto_title(code, error_message, language, bool(image_bytes))
    api_key = _resolve_api_key()

    try:
        analysis = run_debug_analysis(
            code=code,
            error_message=error_message,
            language=language,
            api_key=api_key,
            image_bytes=image_bytes,
            image_mime=image_mime,
        )
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502

    # Save uploaded image to disk only after analysis succeeds
    if image_bytes and saved_image_filename:
        os.makedirs(UPLOAD_DIR, exist_ok=True)
        with open(os.path.join(UPLOAD_DIR, saved_image_filename), "wb") as f:
            f.write(image_bytes)

    saved = save_session(
        {
            "title": final_title,
            "language": language,
            "code": code,
            "error_message": error_message,
            "image_filename": saved_image_filename,
            "root_cause": analysis["root_cause"],
            "explanation": analysis["explanation"],
            "progressive_hint": analysis["progressive_hint"],
            "fixed_code": analysis["fixed_code"],
            "mistake_tag": analysis["mistake_tag"],
            "mistake_category": analysis["mistake_category"],
            "prevention_tip": analysis["prevention_tip"],
            "engine": analysis["engine"],
        }
    )

    return jsonify({"session": saved}), 201


@app.route("/api/sessions", methods=["GET"])
def api_list_sessions():
    search = request.args.get("q", "")
    language = request.args.get("language", "All")
    tag = request.args.get("tag", "All")
    resolved_only = request.args.get("resolved", "0") == "1"
    sessions = list_sessions(search=search, language=language, tag=tag, resolved_only=resolved_only)
    return jsonify({"sessions": sessions})


@app.route("/api/sessions/<int:session_id>", methods=["GET"])
def api_get_session(session_id: int):
    session = get_session(session_id)
    if not session:
        return jsonify({"error": "Debug session not found."}), 404
    return jsonify({"session": session})


@app.route("/api/sessions/<int:session_id>/resolve", methods=["PATCH"])
def api_toggle_resolve(session_id: int):
    state = toggle_resolved(session_id)
    if state is None:
        return jsonify({"error": "Debug session not found."}), 404
    return jsonify({"id": session_id, "is_resolved": state})


@app.route("/api/sessions/<int:session_id>", methods=["DELETE"])
def api_delete_session(session_id: int):
    image_filename = delete_session(session_id)
    if image_filename is None:
        return jsonify({"error": "Debug session not found."}), 404

    if image_filename:
        img_path = os.path.join(UPLOAD_DIR, image_filename)
        if os.path.exists(img_path):
            try:
                os.remove(img_path)
            except OSError:
                pass

    return jsonify({"deleted": True, "id": session_id})


@app.route("/api/patterns", methods=["GET"])
def api_list_patterns():
    return jsonify({"patterns": list_patterns()})


if __name__ == "__main__":
    port = int(os.getenv("PORT", "5001"))
    debug = os.getenv("FLASK_DEBUG", "true").lower() == "true"
    app.run(host="127.0.0.1", port=port, debug=debug)
