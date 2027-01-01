"""Optional AI extraction client. Runs only in its own sandbox child.

Input on stdin: {"text": "<masked statement text>", "hints": {"currency", "year"}}.
Output on stdout: the extractor's JSON result, or {"error": "<code>"}.

The child can read only this file, the Python runtime and ~/.aws, and can open only
outbound HTTPS. It never sees the ledger, keys or the original file: the isolated parser
has already reduced the statement to masked text, and this process re-checks that.
Configuration comes from the environment (set by the local supervisor):
MM_EXTRACTOR_URL, MM_EXTRACTOR_REGION, AWS_PROFILE.
"""

import json
import os
import re
import sys
import urllib.error
import urllib.request

URL = re.compile(
    r"^https://[a-z0-9]{20,64}\.lambda-url\.[a-z]{2}(-gov)?-[a-z]+-\d\.on\.aws/?$"
)
REGION = re.compile(r"^[a-z]{2}(-gov)?-[a-z]+-\d$")
PROFILE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
ERROR = re.compile(r"^[a-z_]{1,40}$")


def settings(env):
    url = env.get("MM_EXTRACTOR_URL", "")
    region = env.get("MM_EXTRACTOR_REGION", "")
    profile = env.get("AWS_PROFILE", "")
    if not (
        URL.fullmatch(url) and REGION.fullmatch(region) and PROFILE.fullmatch(profile)
    ):
        raise ValueError("config")
    if f".lambda-url.{region}.on.aws" not in url:
        raise ValueError("config")
    return url.rstrip("/") + "/v1/extract", region, profile


def sign(url, region, profile, body):
    import botocore.session
    from botocore.auth import SigV4Auth
    from botocore.awsrequest import AWSRequest

    credentials = botocore.session.Session(profile=profile).get_credentials()
    if credentials is None:
        raise PermissionError("credentials")
    request = AWSRequest(
        method="POST", url=url, data=body, headers={"content-type": "application/json"}
    )
    SigV4Auth(credentials.get_frozen_credentials(), "lambda", region).add_auth(request)
    return dict(request.headers)


def masking_rules():
    """Load parser.py by exact path: the sandbox may read it but not list its folder."""
    import importlib.util

    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "parser.py")
    spec = importlib.util.spec_from_file_location("mm_parser", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def call(payload, env, opener=urllib.request.urlopen):
    parser = masking_rules()

    text, hints = payload.get("text"), payload.get("hints", {})
    if not isinstance(text, str) or not isinstance(hints, dict):
        return {"error": "invalid_request"}
    if parser.unmasked_count(text):
        return {"error": "unredacted_numbers"}
    try:
        url, region, profile = settings(env)
    except ValueError:
        return {"error": "config"}
    body = json.dumps({"version": 1, "text": text, "hints": hints}).encode()
    try:
        headers = sign(url, region, profile, body)
    except Exception:  # noqa: BLE001 - expired SSO session, missing profile, etc.
        return {"error": "credentials"}
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with opener(request, timeout=290) as response:
            result = json.loads(response.read(8_000_000))
    except urllib.error.HTTPError as exc:
        try:
            code = json.loads(exc.read(4096)).get("error", "")
        except (ValueError, AttributeError):
            code = ""
        if exc.code == 403:
            return {"error": "credentials"}
        return {"error": code if ERROR.fullmatch(str(code)) else "unavailable"}
    except (OSError, ValueError):
        return {"error": "unavailable"}
    if not isinstance(result, dict) or result.get("version") != 1:
        return {"error": "unavailable"}
    return result


if __name__ == "__main__":
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))
    print(json.dumps(call(json.load(sys.stdin), os.environ)))
