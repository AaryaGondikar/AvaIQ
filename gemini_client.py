"""The only file that talks to the AI, so you can swap providers later."""
import json
import os
import time

import requests

BASE_URL = os.environ.get("GEMINI_BASE_URL", "https://generativelanguage.googleapis.com")


class AIError(Exception):
    """The AI call failed. The message is safe to show to the user."""


def generate_json(prompt, retries=2, temperature=0.8):
    """Send a prompt, get back parsed JSON."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise AIError("GEMINI_API_KEY is not set. Copy .env.example to .env and add your key.")

    model = os.environ.get("GEMINI_MODEL", "gemini-3.1-flash-lite")
    url = f"{BASE_URL}/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": temperature},
    }

    response = None
    for attempt in range(retries + 1):
        try:
            response = requests.post(url, json=body, headers={"x-goog-api-key": key}, timeout=60)
        except requests.RequestException as exc:
            raise AIError("Could not reach the Gemini API. Check your internet connection.") from exc
        if response.status_code in (429, 500, 503) and attempt < retries:
            time.sleep(2 * (attempt + 1))
            continue
        break

    if response.status_code == 429:
        raise AIError("The free Gemini limit was reached. Wait a minute and try again.")
    if response.status_code in (400, 401, 403):
        raise AIError(f"Gemini rejected the request ({response.status_code}). Check your API key and model name.")
    if response.status_code != 200:
        raise AIError(f"Gemini returned error {response.status_code}. Try again later.")

    try:
        parts = response.json()["candidates"][0]["content"]["parts"]
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return json.loads(_strip_fences(text))
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise AIError("The AI sent a reply that could not be read. Try again.") from exc


def _strip_fences(text):
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    return text.strip()
