"""Send authenticated requests only to the official project API."""
from __future__ import annotations

import http.client
import hashlib
import json

from ledger import PluginError

HOST = "api.openai.com"
MAX_RESPONSE = 96 * 1024 * 1024
TIERS = ("default", "priority", "fast", "ultrafast", "flex", "scale")
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra")
ERROR_CODES = {
    "api_key_spend_limit_exceeded": "This API key reached its monthly spending limit. Check the key in API Keys.",
    "project_spend_limit_exceeded": "This project reached its monthly spending limit.",
    "organization_spend_limit_exceeded": "Your organization reached its monthly spending limit.",
    "organization_usage_limit_exceeded": "Your organization reached its approved monthly usage limit.",
    "credit_balance_exhausted": "API credits are exhausted. Check your billing balance.",
    "insufficient_quota": "Insufficient API quota. Check your balance and spending limits.",
    "billing_hard_limit_reached": "Your billing limit was reached. Review your account limits.",
    "rate_limit_exceeded": "Request or token rate limit reached. Wait before submitting another request.",
    "rate_limit_error": "Requests are temporarily limited. Wait before submitting another request.",
    "server_error": "OpenAI returned a server error. Check the usage dashboard before trying again.",
    "context_length_exceeded": "Input exceeds the context limit. Compact the chat.",
    "image_generation_user_error": "Check your image generation request.",
    "content_policy_violation": "The request was stopped by the content policy.",
}
ERROR_STATUS = {
    400: "Check the request format and the selected model’s tool support.",
    401: "Check your project API key.",
    403: "Check model, tool and file permissions for this project key.",
    404: "Model or file unavailable. The file may have expired.",
    413: "The request exceeds the size limit.",
    422: "Check the input format.",
    429: "The request was limited. No specific cause was provided. Check rate and spending limits.",
}


def explain(status, error):
    # Never echo raw messages, request data or unknown error fields.
    error = error if isinstance(error, dict) else {}
    code = next((v for v in (error.get("code"), error.get("type"))
                 if isinstance(v, str) and v in ERROR_CODES), None)
    cause = ERROR_CODES.get(code) or ERROR_STATUS.get(status, "Could not process the API response.")
    label = f"HTTP {status}" if status else "error"
    return f"OpenAI {label} · {cause}" + (f" ({code})" if code else "")


def token_usage(usage):
    """Keep only token counts reported by the API. Subtotals are already included."""
    if not isinstance(usage, dict):
        return {}
    counts = {}
    for total, subset in (("input_tokens", "cached_tokens"), ("output_tokens", "reasoning_tokens")):
        value = usage.get(total)
        if type(value) is not int or value < 0:
            continue
        counts[total] = value
        details = usage.get(total + "_details")
        part = details.get(subset) if isinstance(details, dict) else None
        if type(part) is int and 0 <= part <= value:
            counts[total + "_details"] = {subset: part}
    return counts


class ResponseInfo:
    """Read whitelisted metadata from a terminal Responses event, never the answer."""
    LIMIT=2*1024*1024

    def __init__(self):
        self.line=bytearray()
        self.data=bytearray()
        self.skip=False
        self.fields={}

    def _event(self):
        if not self.skip and b"response.completed" in self.data:
            try:
                event=json.loads(self.data)
                if event.get("type")=="response.completed":
                    response=event["response"]
                    tier=response.get("service_tier")
                    effort=(response.get("reasoning") or {}).get("effort")
                    if tier in TIERS:
                        self.fields["serviceTier"]=tier
                    if effort in EFFORTS:
                        self.fields["effort"]=effort
                    usage=token_usage(response.get("usage"))
                    if usage:
                        self.fields["usage"]=usage
            except (ValueError,AttributeError,KeyError,RecursionError,TypeError):
                pass
        self.data.clear()
        self.skip=False

    def feed(self,part):
        # HTTP chunks can split a UTF-8 sequence, a CRLF or an SSE field.
        chunks=part.split(b"\n")
        for i,chunk in enumerate(chunks):
            if len(self.line)+len(self.data)+len(chunk)>self.LIMIT:
                self.skip=True
                self.data.clear()
            if not self.skip:
                self.line.extend(chunk)
            elif chunk and self.line!=b"x":
                self.line[:]=b"\r" if not self.line and chunk==b"\r" else b"x"
            if i==len(chunks)-1:
                break
            if self.line in (b"",b"\r"):
                self._event()
            elif not self.skip and self.line.startswith(b"data:"):
                self.data.extend(self.line[5:])
                self.data.extend(b"\n")
            self.line.clear()


class Client:
    def __init__(self, key):
        self._key = key
        self.receipt = None

    def desktop_response(self, compact, body, begin, write):
        """Stream one native Codex request to the project API. Never forward client headers."""
        conn = http.client.HTTPSConnection(HOST, timeout=420)
        try:
            path = "/v1/responses/compact" if compact else "/v1/responses"
            conn.request("POST",path,body=body,headers={
                "Authorization":"Bearer "+self._key, "Content-Type":"application/json",
                "Accept":"application/json" if compact else "text/event-stream",
                "User-Agent":"APIinCodex/0.17.0"})
            res=conn.getresponse()
            if res.status!=200:
                try:
                    error=json.loads(res.read(65536)).get("error")
                except (ValueError,AttributeError):
                    error=None
                raise PluginError(explain(res.status,error))
            begin("application/json" if compact else "text/event-stream")
            total=0
            info=ResponseInfo() if not compact else None
            while True:
                part=res.read1(65536)
                if not part:
                    break
                total+=len(part)
                if total>MAX_RESPONSE:
                    raise PluginError("Response limit reached.")
                write(part)
                if info:
                    info.feed(part)
            request_id=res.getheader("x-request-id") or ""
            self.receipt={"http":200,"requestRef":hashlib.sha256(request_id.encode()).hexdigest()[:12]
                          if request_id else None}
            if info:
                info.feed(b"\n\n")
                self.receipt.update(info.fields)
        finally:
            conn.close()
