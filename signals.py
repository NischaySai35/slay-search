"""Detectors for each blocker. Filled in by milestone 2 and 3."""
import re


def looks_locked(text, url=""):
    return bool(re.search(r"(?i)<input[^>]+type=[\"']?password", text))
