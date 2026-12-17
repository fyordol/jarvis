import json
import time
import urllib.request
from pathlib import Path


def wait_up(timeout: float = 30) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/api/status", timeout=2) as r:
                data = json.loads(r.read().decode())
                if data.get("ok"):
                    print("status", data)
                    return True
        except Exception:
            time.sleep(0.4)
    return False


def cmd(text: str, timeout: int = 180) -> dict | None:
    req = urllib.request.Request(
        "http://127.0.0.1:8765/api/command",
        data=json.dumps({"text": text}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read().decode("utf-8")
            print("---", text[:100])
            print(f"t={time.time() - t0:.1f}s", body[:2200])
            return json.loads(body)
    except Exception as e:
        print("---", text[:100])
        print("ERR", type(e).__name__, e, f"t={time.time() - t0:.1f}s")
        return None


if __name__ == "__main__":
    if not wait_up():
        raise SystemExit("Jarvis не поднялся")
    p = Path.home() / "Documents" / "jarvis-scratch" / "greeter.py"
    p.write_text("print('hello fyordol')\n", encoding="utf-8")
    cmd("скачай страницу https://example.com/", 90)
    cmd("замени в файле greeter.py hello fyordol на Hello, fyordol!", 30)
    cmd("покажи diff greeter.py", 20)
    cmd(
        "напиши скрипт primes.py с кодом:\n"
        "def sieve(n):\n"
        "    a = [True] * (n + 1)\n"
        "    a[0] = a[1] = False\n"
        "    p = 2\n"
        "    while p * p <= n:\n"
        "        if a[p]:\n"
        "            for i in range(p * p, n + 1, p):\n"
        "                a[i] = False\n"
        "        p += 1\n"
        "    return [i for i, ok in enumerate(a) if ok]\n"
        "primes = sieve(50)\n"
        "assert len(primes) == 15\n"
        "print('count=' + str(len(primes)))\n",
        60,
    )
