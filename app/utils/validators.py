import re

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,30}$")


def validate_registration(username, email, password, confirm_password):
    """Return a list of error messages. An empty list means the input is valid."""
    errors = []

    if not USERNAME_PATTERN.match(username or ""):
        errors.append("Username must be 3-30 characters: letters, numbers, underscore.")

    if not EMAIL_PATTERN.match(email or ""):
        errors.append("Please enter a valid email address.")

    if len(password or "") < 8:
        errors.append("Password must be at least 8 characters.")
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors.append("Password must contain at least one letter and one number.")

    if password != confirm_password:
        errors.append("Passwords do not match.")

    return errors
def validate_code_submission(code, language, supported_languages, max_length):
    """Return a list of error messages for a code review request."""
    errors = []

    if language not in supported_languages:
        errors.append("Please choose a supported language.")

    if not code or not code.strip():
        errors.append("Please paste some code to review.")
    elif len(code) > max_length:
        errors.append(f"Code is too long (maximum {max_length} characters).")
    elif "\x00" in code:
        errors.append("The code contains invalid characters.")

    return errors
MAGIC_BYTES = {"pdf": b"%PDF", "docx": b"PK"}  # DOCX files are ZIP archives


def validate_upload(file_storage, allowed_extensions, label="file"):
    """Check an uploaded file. Returns (errors, extension)."""
    if file_storage is None or not file_storage.filename:
        return [f"Please choose a {label} file."], None

    name = file_storage.filename
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in allowed_extensions:
        allowed = ", ".join(sorted(e.upper() for e in allowed_extensions))
        return [f"The {label} must be one of these types: {allowed}."], None

    head = file_storage.stream.read(8)
    file_storage.stream.seek(0)
    if not head:
        return [f"The {label} file is empty."], None
    if ext in MAGIC_BYTES and not head.startswith(MAGIC_BYTES[ext]):
        return [f"The {label} does not look like a real {ext.upper()} file."], None

    return [], ext


def validate_job_description(text, min_words=8, max_length=15000):
    errors = []
    if not text or len(text.split()) < min_words:
        errors.append("The job description is too short. Paste or upload the full description.")
    elif len(text) > max_length:
        errors.append(f"The job description is too long (maximum {max_length} characters).")
    return errors
def validate_new_password(password, confirm_password):
    """Same password rules as registration, with messages for the settings page."""
    errors = []
    if len(password or "") < 8:
        errors.append("The new password must be at least 8 characters.")
    elif not (re.search(r"[A-Za-z]", password) and re.search(r"\d", password)):
        errors.append("The new password must contain at least one letter and one number.")
    if password != confirm_password:
        errors.append("The new passwords do not match.")
    return errors