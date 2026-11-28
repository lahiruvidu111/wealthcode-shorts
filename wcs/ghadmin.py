"""GitHub housekeeping with a small fine-grained token (GH_ADMIN_TOKEN), so nothing sensitive is ever printed.

* save_secret: store a new login token straight into this repo's Actions secrets (encrypted with the repo's
  public key, libsodium sealed box) - the sign-in workflows and token refreshes use this instead of showing
  the token in a (public) run summary.
* private reports: the weekly report goes to a separate PRIVATE repo (REPORTS_REPO, default
  <owner>/wealthcode-reports): saved as reports/<date>.md and posted as an issue there, so it arrives by
  email without being public.

Token: fine-grained, only these two repos; permissions Secrets: read/write, Contents: read/write,
Issues: read/write.
"""
from __future__ import annotations

import base64
import json

from . import youtube

API = "https://api.github.com"


class AdminError(RuntimeError):
    pass


def _h(token):
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json"}


def _call(method, url, token, body=None, _req=None):
    _req = _req or youtube._request
    status, _, raw = _req(method, url, _h(token), json.dumps(body).encode() if body is not None else None)
    return status, youtube._json(raw)


def seal(public_key_b64, value):
    from nacl import encoding, public
    pk = public.PublicKey(public_key_b64.encode(), encoding.Base64Encoder())
    return base64.b64encode(public.SealedBox(pk).encrypt(value.encode())).decode()


def save_secret(repo, name, value, token, _req=None):
    if not token:
        raise AdminError("GH_ADMIN_TOKEN is not set, so the new token can't be saved automatically")
    status, key = _call("GET", f"{API}/repos/{repo}/actions/secrets/public-key", token, _req=_req)
    if status != 200 or not key.get("key"):
        raise AdminError(f"can't read the repo's secret key ({status}) - does GH_ADMIN_TOKEN have Secrets: "
                         f"read/write on {repo}?")
    status, data = _call("PUT", f"{API}/repos/{repo}/actions/secrets/{name}", token,
                         {"encrypted_value": seal(key["key"], value), "key_id": key["key_id"]}, _req=_req)
    if status not in (201, 204):
        raise AdminError(f"saving {name} failed ({status}): {str(data)[:160]}")
    return True


def reports_repo(env):
    repo = env.get("REPORTS_REPO") or ""
    if not repo and env.get("GITHUB_REPOSITORY"):
        repo = env["GITHUB_REPOSITORY"].split("/")[0] + "/wealthcode-reports"
    return repo


def save_report(markdown, path, env, _req=None):
    """Save reports/<date>.md in the private repo and open an issue there (email). Returns the issue URL."""
    token, repo = env.get("GH_ADMIN_TOKEN"), reports_repo(env)
    if not (token and repo):
        return None
    url = f"{API}/repos/{repo}/contents/{path}"
    status, cur = _call("GET", url, token, _req=_req)
    body = {"message": f"Report {path}", "content": base64.b64encode(markdown.encode()).decode()}
    if status == 200 and cur.get("sha"):
        body["sha"] = cur["sha"]
    status, data = _call("PUT", url, token, body, _req=_req)
    if status not in (200, 201):
        raise AdminError(f"saving the report to {repo} failed ({status}): {str(data)[:160]}")
    owner = repo.split("/")[0]
    title = markdown.splitlines()[0].lstrip("# ").strip()
    status, data = _call("POST", f"{API}/repos/{repo}/issues", token,
                         {"title": title, "body": markdown + f"\n\ncc @{owner}"}, _req=_req)
    if status not in (200, 201):
        raise AdminError(f"posting the report issue in {repo} failed ({status}): {str(data)[:160]}")
    return data.get("html_url")
