
import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"
OPENAPI = BASE + "/openapi.json"

def request(method, path, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            result = json.loads(raw)
        except Exception:
            result = {"detail": raw}
        return e.code, result
    except Exception as e:
        return 0, {"error": str(e)}

def main():
    print("\n=== DEN DEN CONNECT AUTH API AUDIT ===")

    status, spec = request("GET", "/openapi.json")
    if status != 200:
        print("FAIL: OpenAPI unavailable", status)
        return

    print("PASS: OpenAPI reachable")

    paths = spec.get("paths", {})
    for p in [
        "/api/v1/auth/register",
        "/api/v1/auth/login",
        "/api/v1/auth/refresh",
        "/api/v1/auth/logout",
        "/api/v1/auth/me",
    ]:
        print(("FOUND " if p in paths else "MISSING ") + p)

    print("\n=== REQUEST/RESPONSE SCHEMAS ===")
    for path in paths:
        if "/auth/" in path:
            print("\n", path)
            for method, operation in paths[path].items():
                if method.lower() not in ("post", "get", "put", "patch", "delete"):
                    continue
                print(" method:", method.upper())
                rb = operation.get("requestBody", {})
                content = rb.get("content", {})
                schema = content.get("application/json", {}).get("schema")
                if schema:
                    print(" request schema:", json.dumps(schema))
                print(" responses:", list(operation.get("responses", {}).keys()))

    print("\n=== HEALTH ===")
    for p in ["/health", "/health/ready"]:
        s, d = request("GET", p)
        print(p, s, d)

    print("\n=== AUTH TESTING ===")
    print("Schema discovery completed.")
    print("Use the printed request schemas to construct register/login payloads.")
    print("Do not print or share access/refresh tokens or passwords.")

if __name__ == "__main__":
    main()
