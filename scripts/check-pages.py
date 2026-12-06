"""Check Pages served state around the two whole-site deployments."""

import argparse
import json
from pathlib import Path
import ssl
import sys
import time

from publication import INDEX_LIMIT, fetch, fetch_artifact


PROPAGATION_ATTEMPTS = 61


def check(mode, publication, signed):
    tls = ssl.create_default_context()
    previous_path = publication / "site" / "index.json"
    previous = previous_path.read_bytes() if previous_path.is_file() else None
    expected = signed.read_bytes() if signed is not None else None
    if mode == "pre-index":
        if fetch(tls, "index.json", INDEX_LIMIT, allow_missing=True) not in (previous, expected):
            raise ValueError("the live index is neither the archived predecessor nor this release")
        return

    if mode == "pre-sign":
        payload = json.loads((publication / "candidate" / "index.json").read_bytes())["payload"]
        for attempt in range(PROPAGATION_ATTEMPTS):
            if fetch(tls, "index.json", INDEX_LIMIT, allow_missing=True) != previous:
                raise ValueError("the artifacts deployment changed the previous index")
            if all(fetch_artifact(tls, entry, allow_missing=True) is not None
                   for entry in payload["plugins"]):
                print("The previous index is unchanged and the candidate artifacts are served.")
                return
            if attempt + 1 < PROPAGATION_ATTEMPTS:
                time.sleep(10)
        raise ValueError("Pages did not serve all immutable artifacts within the propagation window")

    for attempt in range(PROPAGATION_ATTEMPTS):
        if fetch(tls, "index.json", INDEX_LIMIT, allow_missing=True) == expected:
            print("The public index matches the exact signed archive bytes.")
            return
        if attempt + 1 < PROPAGATION_ATTEMPTS:
            time.sleep(10)
    raise ValueError("Pages did not serve the exact signed index within the propagation window")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("pre-sign", "pre-index", "final"))
    parser.add_argument("publication", type=Path)
    parser.add_argument("--signed", type=Path)
    args = parser.parse_args()
    if (args.mode == "pre-sign") != (args.signed is None):
        parser.error("pre-index and final require --signed; pre-sign does not")
    try:
        check(args.mode, args.publication, args.signed)
    except (ValueError, OSError) as error:
        print(f"Pages: {error}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
