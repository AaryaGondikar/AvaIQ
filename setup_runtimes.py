"""Run once, after the container starts, to install C++ and Python in Piston."""
import requests

from piston_client import PISTON_URL

WANTED = ["gcc", "python"]  # the gcc package provides C and C++


def version_key(package):
    return [int(part) for part in package["language_version"].split(".") if part.isdigit()]


def main():
    response = requests.get(f"{PISTON_URL}/api/v2/packages", timeout=60)
    response.raise_for_status()
    available = response.json()

    for name in WANTED:
        matches = [p for p in available if p["language"] == name]
        if not matches:
            raise SystemExit(f"Piston has no package called {name}")
        best = max(matches, key=version_key)
        if best.get("installed"):
            print(f"{name} {best['language_version']} is already installed")
            continue
        print(f"Installing {name} {best['language_version']} (this can take several minutes)...")
        result = requests.post(
            f"{PISTON_URL}/api/v2/packages",
            json={"language": name, "version": best["language_version"]},
            timeout=1800,
        )
        result.raise_for_status()
        print(f"Installed {name}")


if __name__ == "__main__":
    main()
