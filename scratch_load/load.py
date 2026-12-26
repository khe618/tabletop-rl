"""Test games against tabletoprl.com: people who pause 4-12 s before each move."""
import asyncio
import random
import time

import httpx

B = "http://127.0.0.1:3200"
BOTS = {"azul": ("azul-v2", 2), "carcassonne": ("carcassonne-2p-v1", 2), "catan": ("catan-3p-v1", 3),
        "dominion": ("dominion-v1", 2), "patchwork": ("patchwork-v1", 2), "splendor": ("splendor-2p-v1", 2),
        "ticket_to_ride": ("ttr3-2p", 2), "seven_wonders": ("v2", 3)}
STAGES = (("server", 20), ("server", 60), ("server", 60), ("people", 60))
SECONDS = 75
stop = False


def moves(v):
    if v.get("legal"):
        return v["legal"]
    try:
        me = v["players"][v.get("you") or 0]
        return me.get("legal") or me.get("pay_options") or []
    except Exception:
        return []


async def player(c, i, mode, end, out):
    names, k = list(BOTS), i
    await asyncio.sleep(random.random() * 6)
    while time.time() < end and not stop:
        g = names[k % len(names)]
        k += 1
        run, n = BOTS[g]
        person = {"kind": "human", "name": "load test"}
        other = {"kind": "bot", "bot": f"agent:{run}/latest.npz"} if mode == "server" else person
        try:
            r = await c.post(B + "/api/play/new", json={"game": g, "seats": [person] + [other] * (n - 1)})
            if r.status_code != 200:
                out["err"].append((g, r.status_code))
                await asyncio.sleep(2)
                continue
            d = r.json()
            head, t0, seat = {"X-Play-Token": d["token"]}, None, 0
            while time.time() < end and not stop:
                r = await c.get(f"{B}/api/play/{d['id']}/view?seat={seat}", headers=head)
                if r.status_code != 200:
                    out["err"].append((g, "view", r.status_code))
                    break
                j = r.json()
                w = j["status"]["waiting"]
                if j["status"]["done"]:
                    break
                if seat not in w:
                    if mode != "server" and w:
                        seat = w[0]
                        continue
                    await asyncio.sleep(.4)
                    continue
                if t0:
                    out["wait"].append(time.time() - t0)
                    out["g"].setdefault(g, []).append(time.time() - t0)
                    t0 = None
                m = moves(j["view"])
                if not m:
                    out["err"].append((g, "no moves"))
                    break
                await asyncio.sleep(random.uniform(4, 12))
                t0 = time.time()
                r = await c.post(f"{B}/api/play/{d['id']}/act", headers=head,
                                 json={"seat": seat, "action_index": random.choice(m)["index"]})
                out["acts"] += 1
                if r.status_code != 200:
                    out["err"].append((g, "act", r.status_code))
                    t0 = None
        except httpx.HTTPError as e:
            out["err"].append((g, type(e).__name__))
            await asyncio.sleep(1)


async def watch(c, end, out):
    global stop
    emoji = B + "/play"
    while time.time() < end and not stop:
        for u in (emoji, B + "/robots.txt"):
            t = time.time()
            try:
                await c.get(u)
                x = time.time() - t
            except httpx.HTTPError:
                x = 99
            out.setdefault(u, []).append(x)
        if len(out[emoji]) > 3 and min(out[emoji][-3:]) > 1.5:
            stop = True
            print("STOPPED: slow")
        await asyncio.sleep(1.5)


def q(a, p):
    a = sorted(a)
    return round(a[min(len(a) - 1, int(len(a) * p))], 2) if a else None


async def main():
    for mode, n in STAGES:
        if stop:
            break
        lim = httpx.Limits(max_connections=200, max_keepalive_connections=100)
        async with httpx.AsyncClient(timeout=30, limits=lim) as c, httpx.AsyncClient(timeout=10) as w:
            out, sites = {"wait": [], "err": [], "acts": 0, "g": {}}, {}
            began, end = time.strftime("%H:%M:%S", time.gmtime()), time.time() + SECONDS
            await asyncio.gather(watch(w, end, sites), *(player(c, i, mode, end, out) for i in range(n)))
            think = (await w.get(B + "/api/thinking")).json()
        a = out["wait"]
        print(f"\n{began} {mode} n={n} moves={out['acts']} wait p50={q(a, .5)} p90={q(a, .9)} max={q(a, 1)} "
              f"errors={len(out['err'])} {out['err'][:4]}")
        print("  by game p50/p90", {g: (q(x, .5), q(x, .9)) for g, x in out["g"].items()})
        print("  sites p50/max", {u.split("/")[2]: (q(x, .5), q(x, 1)) for u, x in sites.items()})
        print("  thinking (moves, mean ms, too slow, failed)",
              {k: tuple(v.get(x) for x in ("moves", "mean_ms", "too_slow", "failed")) for k, v in think.items()}, flush=True)


asyncio.run(main())
