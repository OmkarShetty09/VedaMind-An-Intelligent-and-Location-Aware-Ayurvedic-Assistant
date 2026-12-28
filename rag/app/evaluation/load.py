"""How the running app holds up when many people use it at once.

    python -m app.evaluation.load --url http://localhost:8000 --users 1 10 25 50 --seconds 10

Never point it at the live site: it creates accounts (and deletes them afterwards). The backend
must allow it, with THROTTLE_CHAT, THROTTLE_AUTHED and THROTTLE_REGISTER raised. Real answers cost
money: about one per user every few seconds.
"""

import argparse
import asyncio
import json
import random
import secrets
import statistics
import time

import httpx

CONCEPTS = [
    "agni", "ama", "ojas", "vata", "pitta", "kapha", "prakriti", "vikriti", "dhatu", "srotas", "rasayana",
    "panchakarma", "dinacharya", "ritucharya", "nidana", "samprapti", "manas", "tridosha", "vamana", "basti",
]


def question(repeat: bool) -> str:
    """A question asked before is answered from the cache; two concepts at random are nearly always new."""
    first, second = CONCEPTS[:2] if repeat else random.sample(CONCEPTS, 2)
    return f"How does Ayurveda describe {first} and {second}?"


async def make_user(client: httpx.AsyncClient) -> tuple[dict, str]:
    password = secrets.token_urlsafe(20)
    body = {"email": f"load-{secrets.token_hex(6)}@example.com", "password": password, "name": "Load"}
    reply = await client.post("/auth/register", json=body)
    reply.raise_for_status()
    token = reply.json().get("access") or (await client.post("/auth/login", json=body)).json()["access"]
    headers = {"Authorization": f"Bearer {token}"}
    (await client.post("/users/me/consent", json={"disclaimer_version": "1.0"}, headers=headers)).raise_for_status()
    return headers, password


async def ask(client, headers, question) -> dict:
    start, first, outcome = time.perf_counter(), None, "cut off"
    try:
        async with client.stream("POST", "/chat/", json={"message": question}, headers=headers) as response:
            if response.status_code != 200:
                return {"outcome": f"http {response.status_code}", "total": time.perf_counter() - start}
            event = ""
            async for line in response.aiter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                    if event == "token" and first is None:
                        first = time.perf_counter() - start
                elif line.startswith("data:") and event in ("done", "error"):
                    data = json.loads(line[5:])
                    outcome = data.get("reason_code") or "done" if event == "done" else f"error {data.get('code')}"
    except httpx.HTTPError as exc:
        outcome = type(exc).__name__
    return {"outcome": outcome, "first": first, "total": time.perf_counter() - start}


async def get(client, headers, path) -> dict:
    start = time.perf_counter()
    try:
        status = (await client.get(path, headers=headers)).status_code
    except httpx.HTTPError as exc:
        status = type(exc).__name__
    return {"outcome": "done" if status == 200 else f"http {status}", "total": time.perf_counter() - start}


def summary(results: list[dict], elapsed: float) -> dict:
    def spread(key):
        values = sorted(r[key] for r in results if r["outcome"] == "done" and r.get(key) is not None)
        if len(values) < 2:
            return None
        return {"median_s": round(statistics.median(values), 3), "p95_s": round(values[int(len(values) * 0.95) - 1], 3)}

    failures: dict[str, int] = {}
    for result in results:
        if result["outcome"] != "done":
            failures[result["outcome"]] = failures.get(result["outcome"], 0) + 1
    return {
        "requests": len(results),
        "per_second": round(len(results) / elapsed, 1),
        "not_answered": failures,
        "first_words": spread("first"),
        "whole_reply": spread("total"),
    }


async def stage(client, accounts, seconds, call) -> dict:
    results, start = [], time.perf_counter()

    async def person(headers):
        while time.perf_counter() - start < seconds:
            results.append(await call(client, headers))

    await asyncio.gather(*(person(headers) for headers, _ in accounts))
    return summary(results, time.perf_counter() - start)


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--users", type=int, nargs="+", default=[1, 10, 25, 50])
    parser.add_argument("--seconds", type=float, default=10)
    parser.add_argument("--repeat", action="store_true", help="ask the same questions, so the cache answers")
    parser.add_argument("--out")
    args = parser.parse_args()
    report = {}
    limits = httpx.Limits(max_connections=None)
    async with httpx.AsyncClient(base_url=f"{args.url}/api/v1", timeout=60, limits=limits) as client:
        accounts = [await make_user(client) for _ in range(max(args.users))]
        try:
            for users in args.users:
                report[users] = {
                    "chat": await stage(
                        client, accounts[:users], args.seconds,
                        lambda c, h: ask(c, h, question(args.repeat)),
                    ),
                    "history": await stage(
                        client, accounts[:users], args.seconds / 3, lambda c, h: get(c, h, "/chat/sessions")
                    ),
                }
                print(users, "people:", json.dumps(report[users]), flush=True)
        finally:
            for headers, password in accounts:
                await client.request("DELETE", "/users/me", json={"password": password}, headers=headers)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as file:
            json.dump(report, file, indent=2)


if __name__ == "__main__":
    asyncio.run(main())
