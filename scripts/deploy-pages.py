"""Submit a Pages artifact with its own version through GitHub's deployment API."""

import argparse
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


DEPLOYMENTS = "https://api.github.com/repos/IZRINO/RigPanel-Plugins/pages/deployments"
FAILED = {"deployment_failed", "deployment_content_failed", "deployment_cancelled", "deployment_lost"}


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, bearer, body=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {bearer}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    with build_opener(NoRedirects()).open(Request(url, data, headers), timeout=20) as response:
        return json.load(response)


def deploy(artifact_id, version):
    if os.environ.get("GITHUB_REPOSITORY") != "IZRINO/RigPanel-Plugins":
        raise ValueError("unexpected Pages repository")
    if os.environ.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("Pages deployment requires main")
    token_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    if urlsplit(token_url).scheme != "https":
        raise ValueError("the Actions OIDC endpoint must be HTTPS")
    oidc = request_json(token_url, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"])["value"]
    token = os.environ["GH_TOKEN"]
    deployment = request_json(DEPLOYMENTS, token, {
        "artifact_id": artifact_id,
        "pages_build_version": version,
        "oidc_token": oidc,
        "environment": "github-pages",
    })
    deployment_id = str(deployment.get("id") or version)
    if not re.fullmatch(r"[0-9a-f]{40}|[1-9][0-9]*", deployment_id):
        raise ValueError("GitHub returned an invalid Pages deployment ID")
    print(f"Submitted Pages artifact {artifact_id} as version {version}.", flush=True)
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            status = request_json(f"{DEPLOYMENTS}/{deployment_id}", token)["status"]
        except HTTPError as error:
            if error.code != 404:
                raise
        else:
            if status == "succeed":
                print(f"Pages deployment {deployment_id} succeeded.")
                return
            if status in FAILED:
                raise ValueError(f"GitHub Pages reported {status}")
        time.sleep(7)
    raise ValueError("GitHub Pages did not finish the deployment in ten minutes")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_id", type=int)
    parser.add_argument("version")
    args = parser.parse_args()
    if args.artifact_id < 1 or not re.fullmatch(r"[0-9a-f]{40}", args.version):
        parser.error("a numeric Pages artifact ID and complete archive commit SHA are required")
    try:
        deploy(args.artifact_id, args.version)
    except HTTPError as error:
        parser.exit(1, f"Pages deployment API returned HTTP {error.code}.\n")
    except (OSError, KeyError):
        parser.exit(1, "Pages deployment could not reach GitHub or lacked a required credential or response field.\n")
    except ValueError as error:
        parser.exit(1, f"Pages deployment failed: {error}\n")


if __name__ == "__main__":
    main()
