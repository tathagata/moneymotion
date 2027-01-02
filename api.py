import base64
import csv
import hashlib
import io
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pyotp
from argon2 import PasswordHasher
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.concurrency import run_in_threadpool

import instruments
import ledger as l
import lots
import market
from engine import check, project, simulate, solve
from parser import unmasked_count

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
origin = os.environ.get("MM_ORIGIN", "http://127.0.0.1:8741")
demo = os.getenv("MM_MODE") == "demo"
cookie_name = "mm_demo_" + origin.split(":")[-1] if demo else "mm_private"
hasher = PasswordHasher()
attempts = []


def hashkey(x):
    return hashlib.sha256(x.encode()).hexdigest()


def now():
    return int(time.time())


def today():
    return str(datetime.now(ZoneInfo(os.getenv("MM_ZONE", "America/New_York"))).date())


@app.middleware("http")
async def boundary(request, call_next):
    if os.getenv("MM_INSTALLED") and (
        request.method not in ("GET", "POST") or request.url.query
    ):
        return Response(status_code=403)
    if request.url.scheme != origin.split(":")[0]:
        return Response(status_code=403)
    if request.headers.get("host") != origin.split("//")[1]:
        return Response(status_code=403)
    if request.method != "GET" and (
        request.headers.get("origin") != origin
        or request.headers.get("content-type") != "application/json"
    ):
        return Response(status_code=403)
    try:
        r = await call_next(request)
    except Exception:
        r = JSONResponse({"error": "Request declined"}, 400)
    r.headers.update(
        {
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; worker-src 'none'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return r


@app.get("/")
def home():
    return FileResponse("web/index.html", media_type="text/html")


@app.get("/{asset}")
def static(asset: str):
    if asset in ("app.js", "app.css"):
        return FileResponse(
            "dist/" + asset,
            media_type="text/css" if asset.endswith(".css") else "text/javascript",
        )
    return Response(status_code=404)


def verify(s, user, p):
    record = s["members"][user]
    hasher.verify(record["password"], p["password"])
    if record.get("otp"):
        check(
            pyotp.TOTP(record["otp"]).verify(p.get("code", ""))
            and record.get("step") != now() // 30
        )
        record["step"] = now() // 30


def throttle():
    attempts[:] = [t for t in attempts if t > now() - 60]
    check(len(attempts) < 10, "Wait a minute before retrying")
    attempts.append(now())


def auth(run, s, p, rev):
    throttle()
    user = p["user"]
    if demo:
        check(user in ["Alex", "Sam"])
    else:
        check(user in ["Owner", "Partner"])
        if user not in s["members"]:
            key = "bootstrap" if user == "Owner" else "invite"
            token, expiry = s[key]
            check(
                expiry > now()
                and secrets.compare_digest(token, hashkey(p["token"]))
                and 14 <= len(p["password"]) <= 128
                and p["password"].lower() not in ("moneymotiondemo", "passwordpassword")
            )
            s["members"][user] = {"password": hasher.hash(p["password"])}
            del s[key]
        else:
            verify(s, user, p)
        l.save(run, rev, s)
    attempts.pop()
    token = secrets.token_urlsafe()
    csrf = secrets.token_urlsafe()
    run("delete from sessions where expires<=?", now())
    run(
        "insert into sessions values(?,?,?,?)",
        hashkey(token),
        user,
        now() + 28800,
        csrf,
    )
    r = JSONResponse(dict(csrf=csrf))
    r.set_cookie(
        cookie_name,
        token,
        max_age=28800,
        httponly=True,
        secure=origin.startswith("https"),
        samesite="strict",
    )
    return r


def validate(policy, day):
    check(
        set(policy) - {"budget"}
        == {"floor", "room", "held", "events", "target", "asof"}
    )
    check(policy["asof"] == day and len(policy["events"]) <= 100)
    for k in ["floor", "held", "room", "target"]:
        check(type(policy[k]) is int and 0 <= policy[k] < 10**12)
    if "budget" in policy:
        check(type(policy["budget"]) is int and 0 <= policy["budget"] < 10**12)
    check(policy["target"] <= 100)
    for e in policy["events"]:
        check(set(e) == {"day", "amount", "name"})
        check(
            str(date.fromisoformat(e["day"])) == e["day"] > day
            and type(e["amount"]) is int
            and 0 < abs(e["amount"]) < 10**12
            and isinstance(e["name"], str)
            and 0 < len(e["name"]) <= 80
        )


def forecast_base(d):
    return d["family"]["base"]


def projection(base, plan, breakdown=False):
    baseline = {**plan, "extra": 0, "changes": []}
    return dict(
        baseline=project(base, baseline),
        result=project(base, plan, breakdown=breakdown),
    )


def calculate(s, run, plan, preview=False):
    check(
        set(plan)
        == {
            "rate",
            "fees",
            "tax",
            "inflation",
            "extra",
            "goal",
            "floor",
            "vol",
            "name",
            "changes",
        }
    )
    for k in ["rate", "fees", "tax", "inflation", "extra", "goal", "floor", "vol"]:
        check(
            type(plan[k]) is int
            and (-10000 if k == "rate" else 0)
            <= plan[k]
            <= (
                10**12
                if k in ["extra", "goal", "floor"]
                else 100
                if k == "tax"
                else 10000
            )
        )
    check(isinstance(plan["name"], str))
    check(len(plan["changes"]) <= 50 and 0 < len(plan["name"]) <= 50)
    for e in plan["changes"]:
        check(set(e) == {"start", "end", "amount"})
        check(type(e["start"]) is int and type(e["end"]) is int)
        check(
            1 <= e["start"] <= e["end"] <= 240
            and type(e["amount"]) is int
            and abs(e["amount"]) < 10**12
        )
    d = l.dashboard(run, s)
    check("block" not in d["decision"], "Resolve Today first")
    base = forecast_base(d)
    if preview:
        return projection(base, plan, True)
    return dict(
        id=l.uid(),
        plan=plan,
        base=base,
        asof=s["day"],
        engine=4,
        seed=42,
        **projection(base, plan),
        simulation=simulate(base, plan),
        solution=solve(base, plan),
        version=s["version"],
    )


def execute(p, cookie, csrf):
    result = transactional(p, cookie, csrf)
    if p["op"] == "convert" and isinstance(result, tuple):
        # Remote extraction can take minutes. Never hold the writer lock for it.
        return convert(*result[1:])
    if p["op"] == "refreshQuotes" and isinstance(result, list):
        # Authenticated symbols only. Do not hold the writer lock during HTTPS.
        market.refresh(result)
        return transactional(dict(op="state"), cookie, csrf)
    return result


def transactional(p, cookie, csrf):
    op = p["op"]
    with l.transaction() as run:
        rev, s = l.read(run)
        check(s["demo"] == demo)
        if not demo:
            s["day"] = today()
        if op == "login":
            return auth(run, s, p, rev)
        session = run(
            "select member,csrf from sessions where token=? and expires>?",
            cookie,
            now(),
        ).fetchone()
        if not session:
            return JSONResponse(
                dict(demo=demo, unclaimed=not demo and "Owner" not in s["members"]), 401
            )
        user, key = session
        if op == "state":
            public = {
                k: v
                for k, v in s.items()
                if k not in ["bootstrap", "invite", "members"]
            }
            public["batches"] = [
                {k: v for k, v in b.items() if k not in ("previous", "historical")}
                for b in s["batches"]
            ]
            dashboard = l.dashboard(run, s)
            if "block" not in dashboard["decision"]:
                base = forecast_base(dashboard)
                for saved in public["plans"]:
                    if (
                        saved["base"] != base
                        or saved["asof"] != s["day"]
                        or saved["version"] != s["version"]
                    ):
                        saved["live"] = projection(base, saved["plan"])
            return dict(
                **public,
                **dashboard,
                user=user,
                csrf=key,
                rev=rev,
                mfa=bool(s["members"].get(user, {}).get("otp")),
                extractor=extractor_enabled(),
            )
        check(key == csrf, "Session changed. Reload.")
        if op == "logout":
            run("delete from sessions where token=?", cookie)
            r = JSONResponse({})
            r.delete_cookie(cookie_name)
            return r
        check(p.get("rev") == rev, "Another edit was saved. Reload before continuing.")
        if op in ("export", "invite", "mfa") and not demo:
            throttle()
            verify(s, user, p)
            attempts.pop()
        if op == "refreshQuotes":
            return market.targets(s)
        if op == "convert":
            check(extractor_enabled(), "AI extraction is not configured")
            check(isinstance(p.get("file"), str) and len(p["file"]) <= 2_800_000)
            return ("convert", p["file"], statement_options(p))
        if op == "calendar":
            return l.calendar(run, s, p["month"])
        if op == "spendDay":
            day = p["day"]
            check(str(date.fromisoformat(day)) == day <= s["day"])
            return dict(
                rows=run(
                    "select memo,-cash,currency from journal where day=? and kind in ('Spend','Interest') and batch not in (select original from reversals union all select correction from reversals) order by cash limit 100",
                    day,
                ).fetchall()
            )
        if op == "invite":
            check(user == "Owner" and "Partner" not in s["members"])
            t = secrets.token_urlsafe()
            s["invite"] = [hashkey(t), now() + 900]
            l.save(run, rev, s)
            return dict(token=t)
        if op == "mfa":
            check(
                not demo
                and pyotp.TOTP(p["secret"]).verify(p["newcode"])
                and len(p["secret"]) == 32
            )
            s["members"][user]["otp"] = p["secret"]
            run("delete from sessions where member=?", user)
        elif op == "secret":
            return dict(secret=pyotp.random_base32())
        elif op in ("entries", "export"):
            if op == "export" and not demo:
                l.save(run, rev, s)
            rows = run(
                "select day,memo,cash,kind,currency,source,batch,external_id from journal order by day desc,seq "
                + ("limit 100" if op == "entries" else "")
            ).fetchall()
            if op == "entries":
                return dict(rows=rows)
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(
                [
                    "day",
                    "memo",
                    "cents",
                    "kind",
                    "currency",
                    "source",
                    "batch",
                    "external_id",
                ]
            )
            for row in rows:
                w.writerow(
                    [
                        "'" + x
                        if isinstance(x, str)
                        and x.lstrip().startswith(("=", "+", "-", "@"))
                        else x
                        for x in row
                    ]
                )
            return dict(csv=out.getvalue())
        elif op == "sample":
            return dict(file=l.demo_csv().decode())
        elif op == "account":
            l.account(
                s,
                p["name"],
                p["currency"],
                p["opening"],
                p["start"],
                p["owner"],
                p["kind"],
            )
        elif op == "holdingSettings":
            market.settings(
                s, l.get(s["accounts"], p["id"]), p["symbol"], p["quote"], p["rate"]
            )
        elif op == "fx":
            check(type(p["fx"]) is int and 0 < p["fx"] < 10**9)
            s.update(fx=p["fx"], fxDate=s["day"])
        elif op == "stale":
            a = l.get(s["accounts"], p["id"])
            check(not a.get("closed"))
            a["stale"] = True
        elif op in ["discover", "preview", "confirm", "inspect"]:
            check(
                isinstance(p["mapping"], dict)
                and all(
                    k
                    in [
                        "date",
                        "description",
                        "amount",
                        "currency",
                        "category",
                        "id",
                        "debit",
                        "credit",
                    ]
                    and isinstance(v, str)
                    and len(v) <= 100
                    for k, v in p["mapping"].items()
                )
            )
            if op in ("preview", "discover"):
                options = statement_options(p)
                data = parse_file(p["file"], p["mapping"], options)
                if "problem" in data or "sheets" in data:
                    check(op == "discover", "Check statement settings")
                    return data
                rows, info = data["rows"], data["info"]
                institution = info.get("institution", "")
                number = info.pop("account_id", "")
                source = ""
                if (
                    institution
                    and len(number) > 4
                    and not any(ch in number for ch in "*•")
                    and not number.casefold().startswith("xx")
                    and "xxxx" not in number.lower()
                ):
                    source = hashkey(json.dumps([institution.casefold(), number]))
                if op == "discover":
                    currency = data["currency"] if "currency" in data else rows[0][4]
                    check(
                        currency in ("USD", "INR"),
                        "Use one supported currency per file",
                    )
                    match = next(
                        (
                            x
                            for x in s["accounts"]
                            if source and x.get("source") == source
                        ),
                        None,
                    )
                    check(
                        not match or match["currency"] == currency,
                        "Currency differs from the linked account",
                    )
                    check(
                        not match
                        or not info.get("kind")
                        or match["kind"] == info["kind"],
                        "Account type differs from the linked account",
                    )
                    if info.get("holdings"):
                        positions = instruments.holdings(
                            info["holdings"], info.get("closing")
                        )
                        info["closing"] = sum(x["value"] for x in positions)
                    elif info.get("sales"):
                        info.setdefault("closing", 0)

                    return dict(
                        rows=rows,
                        info=info,
                        source=source,
                        match=match["id"] if match else "",
                        currency=currency,
                    )
                a = l.get(s["accounts"], p["id"])
                check(
                    not source or a.get("source") == source,
                    "Use statement discovery to link this account",
                )
                return dict(
                    rows=rows,
                    **l.inspect(run, a, rows, p["start"], p["end"], p["closing"]),
                )
            created = not p["id"]
            if created:
                new = p["new"]
                check(
                    new["owner"]
                    in (
                        ["Shared", "Alex", "Sam"]
                        if demo
                        else ["Shared", "Owner", "Partner"]
                    )
                )
                a = l.account(
                    s,
                    new["name"].strip(),
                    new["currency"],
                    new["opening"],
                    p["start"],
                    new["owner"],
                    new["kind"],
                )
            else:
                a = l.get(s["accounts"], p["id"])
            if p.get("statementOpening") is not None:
                opening = p["statementOpening"]
                check(type(opening) is int and abs(opening) < 10**12)
                if p["end"] < a["start"]:
                    if op == "confirm":
                        check(
                            opening + sum(row[2] for row in p["rows"]) == a["opening"],
                            "Older statement does not reconcile to the next opening balance",
                        )
                elif not a["through"] or p["start"] > a["through"]:
                    check(
                        opening == a["balance"],
                        "Opening balance does not match this account",
                    )
            if op == "inspect":
                report = l.inspect(
                    run, a, p["rows"], p["start"], p["end"], p["closing"]
                )
                detail = instruments.details(
                    a,
                    p["end"],
                    p["closing"],
                    p.get("terms", {}),
                    p.get("holdings"),
                    p.get("installments"),
                )
                realized = lots.disposals(
                    s,
                    a,
                    detail.get("holdings"),
                    p.get("sales", []),
                    p["start"],
                    p["end"],
                )
                return {**report, **detail, "sales": realized}
            for flag in ("opened", "closed", "duplicates"):
                check(type(p.get(flag, False)) is bool)
            l.confirm(
                run,
                s,
                a,
                p["rows"],
                p["start"],
                p["end"],
                p["closing"],
                p["duplicates"],
                p["mapping"],
                created=created,
                terms=p.get("terms"),
                positions=p.get("holdings"),
                installments=p.get("installments"),
                sales=p.get("sales"),
                source=p.get("source", ""),
                opened=p.get("opened", False),
                closed=p.get("closed", False),
            )
            l.save(run, rev, s)
            return dict(id=a["id"])
        elif op == "undo":
            l.undo(run, s, p["id"])
        elif op == "credit":
            for k in ["limit", "owed"]:
                check(type(p[k]) is int and 0 <= p[k] < 10**12)
            s["credit"] = dict(limit=p["limit"], owed=p["owed"], day=s["day"])
        elif op == "model":
            return calculate(s, run, p["plan"], True)
        elif op == "plan":
            check(len(s["plans"]) < 12)
            s["plans"].append(calculate(s, run, p["plan"]))
        elif op == "remove":
            s["plans"].remove(l.get(s["plans"], p["id"]))
        elif op == "comment":
            check(isinstance(p["text"], str) and 0 < len(p["text"]) <= 400)
            s["notes"].append(dict(user=user, text=p["text"], day=s["day"]))
        elif op in ("propose", "trial"):
            validate(p["policy"], s["day"])
            if op == "trial":
                check(demo)
                s["policy"] = p["policy"]
                s["version"] += 1
                s["proposal"] = None
            else:
                s["proposal"] = dict(policy=p["policy"], votes={user: "Accept"})
        elif op == "vote":
            q = s["proposal"]
            check(p["vote"] in ["Accept", "Defer", "Reject"])
            q["votes"][user] = p["vote"]
            if list(q["votes"].values()).count("Accept") == 2:
                validate(q["policy"], s["day"])
                s["policy"] = q["policy"]
                s["version"] += 1
                s["proposal"] = None
                s["notes"].append(
                    dict(
                        user="Both",
                        day=s["day"],
                        text="Approved policy " + str(s["version"]),
                        policy=s["policy"],
                    )
                )
        elif op == "review":
            s["review"][user] = dict(
                day=s["day"],
                batches=len(s["batches"]),
                decision=l.dashboard(run, s)["decision"],
            )
        else:
            raise ValueError()
        l.save(run, rev, s)
        return {}


@app.post("/api")
async def api(request: Request):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 3000000:
            return JSONResponse(dict(error="Maximum request 3 MB"), 413)
    try:
        return await run_in_threadpool(
            execute,
            json.loads(body),
            hashkey(request.cookies.get(cookie_name, "")),
            request.headers.get("x-csrf"),
        )
    except Exception as e:
        msg = str(e) if type(e) is ValueError and e.__traceback__ and safe(e) else ""
        return JSONResponse(
            dict(error=msg or "Request declined. Check inputs or sign in again."), 400
        )


def statement_options(p):
    options = p.get("options", {})
    check(
        isinstance(options, dict)
        and options.keys() <= {"currency", "order", "sheet", "year", "password"}
        and all(isinstance(v, str) and len(v) <= 256 for v in options.values())
        and options.get("currency", "") in ("", "USD", "INR")
        and options.get("order", "") in ("", "MDY", "DMY")
        and (
            not options.get("year")
            or (options["year"].isdigit() and len(options["year"]) == 4)
        ),
        "Check statement settings",
    )
    return options


def parse_file(file, mapping, options, mode=None):
    if os.getenv("MM_INSTALLED"):
        from isolation import parse_isolated

        return parse_isolated(file, mapping, options, mode)
    request = dict(file=file, mapping=mapping, options=options)
    if mode:
        request["mode"] = mode
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [sys.executable, "-I", str(l.ROOT / "parser.py")],
            input=json.dumps(request),
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=tmp,
            env={},
            timeout=7,
        )
    check(
        result.returncode == 0,
        "Unsupported format. Check mapping, ISO dates and decimal amounts.",
    )
    return json.loads(result.stdout)


# Optional AI extraction. Off unless configured: the installed supervisor passes
# MM_EXTRACTOR_FD only when extractor.json exists. Local development sets the child's
# environment directly: MM_EXTRACTOR_URL/MM_EXTRACTOR_REGION/AWS_PROFILE (and
# optionally MM_EXTRACTOR_MODEL) for the Bedrock Lambda, or MM_EXTRACTOR_PROVIDER=local
# with MM_EXTRACTOR_ENDPOINT/MM_EXTRACTOR_MODEL for an OpenAI-compatible server on
# 127.0.0.1. extractor.py re-validates every value.
AI_PROBLEMS = {
    "credentials": "aiLogin",
    "unredacted_numbers": "aiMask",
    "config": "aiConfig",
    "model_not_allowed": "aiConfig",
    "local_unavailable": "aiLocal",
}
AI_ENV = (
    "MM_EXTRACTOR_PROVIDER",
    "MM_EXTRACTOR_URL",
    "MM_EXTRACTOR_REGION",
    "MM_EXTRACTOR_MODEL",
    "AWS_PROFILE",
    "HOME",
)
# The local provider gets no HOME or AWS variables, as under the supervisor.
AI_LOCAL_ENV = ("MM_EXTRACTOR_PROVIDER", "MM_EXTRACTOR_ENDPOINT", "MM_EXTRACTOR_MODEL")


def local_provider():
    return os.getenv("MM_EXTRACTOR_PROVIDER") == "local"


def extractor_enabled():
    if os.getenv("MM_INSTALLED"):
        return bool(os.getenv("MM_EXTRACTOR_FD"))
    if demo:
        return False
    if local_provider():
        return bool(os.getenv("MM_EXTRACTOR_ENDPOINT"))
    return bool(os.getenv("MM_EXTRACTOR_URL"))


def remote_extract(text, hints):
    if os.getenv("MM_INSTALLED"):
        from isolation import extract_isolated

        return extract_isolated(text, hints)
    result = subprocess.run(
        [sys.executable, "-I", str(l.ROOT / "extractor.py")],
        input=json.dumps(dict(text=text, hints=hints)),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={
            k: os.environ[k]
            for k in (AI_LOCAL_ENV if local_provider() else AI_ENV)
            if k in os.environ
        },
        timeout=300,
    )
    return (
        json.loads(result.stdout)
        if result.returncode == 0
        else {"error": "unavailable"}
    )


def convert(file, options):
    """Statement -> masked text (isolated parser) -> AI rows -> CSV for normal review.

    The CSV goes back through discover, preview, reconciliation and confirmation exactly
    like a bank export, so AI output is never posted without the same checks.
    """
    data = parse_file(file, {}, options, mode="text")
    if "problem" in data or "sheets" in data:
        return data
    text = data.get("text")
    check(isinstance(text, str) and text and not unmasked_count(text))
    hints = {k: options[k] for k in ("currency", "year") if options.get(k)}
    result = remote_extract(text, hints)
    if "error" in result:
        return dict(problem=AI_PROBLEMS.get(result["error"], "aiFailed"))
    if result.get("status") == "summary_only":
        return dict(problem="summary")
    rows = result.get("rows")
    if result.get("status") != "ok" or not isinstance(rows, list) or not rows:
        return dict(problem="noRows")
    currency = result.get("currency")
    if currency not in ("USD", "INR"):
        currency = options.get("currency")
    if currency not in ("USD", "INR"):
        return dict(problem="currency")
    balances = {
        k: result[k + "_balance"]
        for k in ("opening", "closing")
        if isinstance(result.get(k + "_balance"), str)
    }
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["date", "description", "amount", "currency", *balances])
    for row in rows:
        check(
            isinstance(row, list)
            and len(row) == 3
            and all(isinstance(x, str) for x in row)
        )
        w.writerow([*row, currency, *balances.values()])
    return dict(
        file=base64.b64encode(out.getvalue().encode()).decode(),
        rows=len(rows),
        reconciled=result.get("reconciled"),
    )


def safe(e):
    tb = e.__traceback__
    while tb.tb_next:
        tb = tb.tb_next
    return tb.tb_frame.f_code is check.__code__
