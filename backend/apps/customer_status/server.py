"""HaulRank as a tool server (Model Context Protocol, streamable HTTP), read only.

Written as one Django view: the server keeps no session, answers each request with
plain JSON and offers one tool, so the protocol is four methods. That avoids running
an async server beside the WSGI app on a 512 MB instance. The tests drive it with
the official MCP client.

The bearer token proves who is calling (the support inbox), not which customer wrote
to it. The tracking code is what limits an answer to one load.
"""

import hashlib
import hmac
import json

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from .lookup import carrier_username, load_status

PROTOCOL_VERSIONS = ("2025-03-26", "2025-06-18", "2025-11-25")
PER_MINUTE = 120
BAD_TOKEN_PER_MINUTE = 20
MAX_BODY = 8_000
NOT_FOUND = "No load was found for that tracking code."

TOOL = {
    "name": "lookup_load_status",
    "description": (
        'Where a customer\'s load is ("where is my load?"): status, last known position '
        "and its age, planned pickup and delivery, and whether it looks late. Needs the "
        "tracking code the carrier gave the customer, such as HR-12-ABCDE23456. A load "
        "number alone is not enough."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "tracking_code": {
                "type": "string",
                "maxLength": 40,
                "description": "The tracking code from the customer's message.",
            }
        },
        "required": ["tracking_code"],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": True, "openWorldHint": False},
}


def _within(bucket: str, limit: int) -> bool:
    """Fixed one-minute window. If the cache is down, refuse rather than stop counting."""
    key = f"mcp:{bucket}"
    cache.add(key, 0, 60)
    try:
        count = cache.incr(key)
    except ValueError:  # the window ended between the two calls
        return True
    return count is not None and count <= limit


def _authorised(request) -> bool:
    kind, _, given = request.headers.get("Authorization", "").partition(" ")
    return kind.lower() == "bearer" and hmac.compare_digest(
        hashlib.sha256(given.encode()).digest(),
        hashlib.sha256(settings.HAULRANK_MCP_TOKEN.encode()).digest(),
    )


def _error(message_id, code: int, text: str, status: int = 200) -> JsonResponse:
    body = {"jsonrpc": "2.0", "id": message_id, "error": {"code": code, "message": text}}
    return JsonResponse(body, status=status)


def _call(arguments) -> dict:
    code = arguments.get("tracking_code") if isinstance(arguments, dict) else None
    facts = load_status(code) if isinstance(code, str) and len(code) <= 40 else None
    # A miss is an error result, so a caller does not count it as a confirmed look-up.
    text = NOT_FOUND if facts is None else json.dumps(facts, separators=(",", ":"))
    return {"content": [{"type": "text", "text": text}], "isError": facts is None}


@csrf_exempt
def mcp_endpoint(request):
    if not carrier_username():
        return JsonResponse({"detail": "Not found."}, status=404)
    # Only programs call this. A browser sends Origin, and no web page may use it.
    if "Origin" in request.headers:
        return JsonResponse({"detail": "Not allowed."}, status=403)
    known = _authorised(request)
    # Separate counters: wrong tokens cannot use up the real caller's allowance.
    if not _within("ok" if known else "bad", PER_MINUTE if known else BAD_TOKEN_PER_MINUTE):
        return JsonResponse({"detail": "Too many requests. Wait one minute."}, status=429)
    if not known:
        response = JsonResponse({"detail": "A valid token is required."}, status=401)
        response["WWW-Authenticate"] = "Bearer"
        return response
    if request.method != "POST":  # no stream to open and no session to end
        response = HttpResponse(status=405)
        response["Allow"] = "POST"
        return response

    try:
        length = int(request.headers.get("Content-Length") or 0)
    except ValueError:
        length = MAX_BODY + 1
    if length > MAX_BODY:
        return _error(None, -32600, "Request too large.", status=413)
    try:
        message = json.loads(request.body)
    except (ValueError, RecursionError):
        return _error(None, -32700, "Parse error.", status=400)
    if not isinstance(message, dict) or not isinstance(message.get("method"), str):
        return _error(None, -32600, "Send one JSON-RPC request.", status=400)
    if "id" not in message:  # a notification, such as notifications/initialized
        return HttpResponse(status=202)

    message_id, method = message["id"], message["method"]
    params = message.get("params")
    params = params if isinstance(params, dict) else {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {
            "protocolVersion": asked if asked in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[-1],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "HaulRank", "version": "1.0.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        if params.get("name") != TOOL["name"]:
            return _error(message_id, -32602, "Unknown tool.")
        result = _call(params.get("arguments"))
    else:
        return _error(message_id, -32601, "Method not found.")
    return JsonResponse({"jsonrpc": "2.0", "id": message_id, "result": result})
