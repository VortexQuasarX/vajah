"""Password rules for new accounts (length and obvious-guess checks, no arbitrary character-class rules)."""
import re
from typing import Iterable, Optional

MIN_LENGTH = 8
MAX_BYTES = 72  # bcrypt ignores anything past 72 bytes, so longer passwords would be silently truncated

# Common choices plus the words people build passwords from in this app (role names, the product, places).
_COMMON = frozenset(
    """
    password passw0rd pass1234 password1 password12 password123 password1234 admin admin123 administrator
    letmein welcome welcome1 welcome123 qwerty qwertyuiop qwerty123 qwerty12 asdfghjk asdfgh zxcvbnm abc123 abcd1234
    iloveyou monkey dragon football baseball master login princess sunshine shadow superman trustno1 whatever
    changeme changeme123 default guest test test123 testing temp temp123 secret secret123
    user user123 asha asha123 doctor doctor123 doctor1234 nurse health health123 hospital family family123
    vajah vajah123 tamil tamilnadu chennai madurai coimbatore chengalpattu india india123 bharat
    krishna murugan ganesh lakshmi saravanan karthik karthick selvam kumar kumar123 ramesh suresh
    sachin cricket sathya sivaji rajini ajith vijay
    """.split()
)

_KEYBOARD_RUNS = ("qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890", "0987654321", "abcdefghijklmnopqrstuvwxyz")


def _strip_tail(text: str) -> str:
    return text.rstrip("0123456789!@#$%^&*._-+= ")


def _is_run(text: str) -> bool:
    """True for a single repeated character or a straight keyboard/alphabet/digit run (e.g. 11111111, 12345678)."""
    if len(set(text)) == 1:
        return True
    return any(text in run or text[::-1] in run for run in _KEYBOARD_RUNS)


def validate_password(
    password: str,
    username: str = "",
    other_words: Iterable[str] = (),
    email: Optional[str] = None,
) -> Optional[str]:
    """Return a human-readable reason the password is not acceptable, or None if it is fine."""
    if len(password) < MIN_LENGTH:
        return f"Password must be at least {MIN_LENGTH} characters long"
    if len(password.encode("utf-8")) > MAX_BYTES:
        return f"Password is too long (at most {MAX_BYTES} bytes)"
    if password != password.strip():
        return "Password must not start or end with a space"

    low = password.lower()
    if low in _COMMON or _strip_tail(low) in _COMMON:
        return "That password is too common. Please choose something less guessable"
    if _is_run(low):
        return "Password is too simple (a repeated character or a keyboard/number run)"

    uname = username.strip().lower()
    if uname and (low == uname or (len(uname) >= 4 and uname in low) or (len(low) >= 4 and low in uname)):
        return "Password must not contain your username"
    if email:
        local = email.split("@")[0].strip().lower()
        if len(local) >= 4 and local in low:
            return "Password must not contain your email name"
    for word in other_words:
        for part in re.split(r"[^a-z0-9]+", (word or "").lower()):
            if len(part) >= 4 and part in low:
                return "Password must not contain your name"
    return None
