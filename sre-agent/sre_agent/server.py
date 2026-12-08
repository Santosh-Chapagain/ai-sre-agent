"""The agent's phone and approval desk.

    POST /webhooks/alertmanager    <- Alertmanager sends JSON here (see infra/alertmanager/alertmanager.yml)
                                      a FIRING alert starts a case (the team works in the background)
    GET  /                         <- the approval page: every case, its diagnosis, Approve / Reject buttons
    POST /cases/{id}/approve       <- the Approve button: continue the paused graph with "yes"
    POST /cases/{id}/reject        <- the Reject button: continue it with "no" (nothing is changed)
    GET  /cases                    <- the same cases as JSON

Run it:   uv run sre-agent-server     then open http://localhost:8080
"""

import html
import time

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from sre_agent import cases
from sre_agent.config import SERVER_HOST, SERVER_PORT

app = FastAPI(title="AI SRE agent")


# --- The phone: Alertmanager calls here -------------------------------------------------


def alert_to_text(alert: dict) -> str:
    """Turn one alert from Alertmanager's JSON into the text the team reads,
    e.g. 'HighErrorRate is firing for service=orders (orders: 25% of requests failing)'."""
    labels = alert.get("labels", {})
    name = labels.get("alertname", "UnknownAlert")
    service = labels.get("service", "unknown")
    summary = alert.get("annotations", {}).get("summary", "")
    text = f"{name} is {alert.get('status', 'firing')} for service={service}"
    if summary:
        text += f" ({summary})"
    return text


@app.post("/webhooks/alertmanager")
async def alertmanager_webhook(payload: dict) -> dict:
    """Alertmanager calls this. One call can carry several alerts (it groups them)."""
    now = time.strftime("%H:%M:%S")
    alerts = payload.get("alerts", [])
    print(f"\n[{now}] Alertmanager called: status={payload.get('status')}, {len(alerts)} alert(s)")

    for alert in alerts:
        text = alert_to_text(alert)
        if alert.get("status") != "firing":
            print(f"           ignored (not firing): {text}")
            continue
        case = cases.start(text)
        if case is None:
            print(f"           noted on the open case (one case at a time): {text}")
        else:
            print(f"           NEW CASE {case.id}: {text}")

    # Answer at once: the team works in the background. Alertmanager retries if we are slow or fail.
    return {"received": len(alerts)}


# --- The approval desk: buttons --------------------------------------------------------


def _check_same_site(request: Request) -> None:
    """Block clicks sent from OTHER web sites. A browser adds an 'Origin' header to form posts:
    a bad page on the internet could otherwise press our Approve button through your browser."""
    origin = request.headers.get("origin")
    own = (f"http://localhost:{SERVER_PORT}", f"http://127.0.0.1:{SERVER_PORT}")
    if origin is not None and origin not in own:
        raise HTTPException(status_code=403, detail=f"Clicks from {origin} are not allowed.")


def _paused_case(case_id: str) -> cases.Case:
    case = cases.CASES.get(case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="No such case.")
    if case.status != "waiting_for_approval":
        raise HTTPException(status_code=409, detail=f"This case is '{case.status}', not waiting for approval.")
    return case


@app.post("/cases/{case_id}/approve")
async def approve(case_id: str, request: Request):
    _check_same_site(request)
    case = _paused_case(case_id)
    print(f"[{case.id}] APPROVED by a human: {case.state.get('fix_action')}")
    cases.resume(case, "yes")
    return RedirectResponse(url="/", status_code=303)   # 303 = go back to the page


@app.post("/cases/{case_id}/reject")
async def reject(case_id: str, request: Request):
    _check_same_site(request)
    case = _paused_case(case_id)
    print(f"[{case.id}] REJECTED by a human: {case.state.get('fix_action')}")
    cases.resume(case, "no")
    return RedirectResponse(url="/", status_code=303)


# --- The approval page -------------------------------------------------------------------

STATUS_COLORS = {
    "investigating": "#2563eb", "waiting_for_approval": "#d97706", "fixing": "#7c3aed",
    "closing": "#6b7280", "done": "#16a34a", "failed": "#dc2626",
}

PAGE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>AI SRE – cases</title>
<meta http-equiv="refresh" content="5">
<style>
  body {{ font-family: Segoe UI, sans-serif; background: #f4f5f7; margin: 0; padding: 24px; color: #1f2937; }}
  h1 {{ margin: 0 0 4px; font-size: 22px; }}
  .sub {{ color: #6b7280; margin-bottom: 20px; font-size: 14px; }}
  .case {{ background: white; border-radius: 10px; padding: 18px 20px; margin-bottom: 16px;
           box-shadow: 0 1px 3px rgba(0,0,0,.08); max-width: 900px; }}
  .top {{ display: flex; justify-content: space-between; align-items: center; gap: 12px; }}
  .badge {{ color: white; border-radius: 12px; padding: 3px 10px; font-size: 13px; white-space: nowrap; }}
  .alert {{ font-weight: 600; }}
  .muted {{ color: #6b7280; font-size: 13px; }}
  pre {{ background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 6px; padding: 10px;
         white-space: pre-wrap; font-size: 13px; }}
  .ask {{ background: #fffbeb; border: 1px solid #f59e0b; border-radius: 8px; padding: 12px; margin-top: 10px; }}
  button {{ border: 0; border-radius: 6px; padding: 8px 18px; font-size: 14px; cursor: pointer; color: white; }}
  .yes {{ background: #16a34a; }}  .no {{ background: #dc2626; }}
  form {{ display: inline; }}
</style></head>
<body>
<h1>AI SRE – cases</h1>
<div class="sub">Alerts from Alertmanager start a case automatically. Nothing changes in ShopLite until you click Approve. This page refreshes every 5 s.</div>
{cases}
</body></html>"""


def _case_html(case: cases.Case) -> str:
    """One case as an HTML card. html.escape(): text from the AI or the alerts is shown as text,
    never run as HTML (a log line could contain <script>)."""
    e = html.escape
    color = STATUS_COLORS.get(case.status, "#6b7280")
    started = time.strftime("%H:%M:%S", time.localtime(case.started_at))
    parts = [
        f'<div class="case"><div class="top"><span class="alert">{e(case.alert)}</span>'
        f'<span class="badge" style="background:{color}">{e(case.status.replace("_", " "))}</span></div>',
        f'<div class="muted">{e(case.id)} · started {started}</div>',
    ]
    if case.other_alerts:
        parts.append(f'<div class="muted">Also rang during this case: {e("; ".join(case.other_alerts))}</div>')
    if case.state.get("diagnosis"):
        parts.append(f"<pre>{e(case.state['diagnosis'])}</pre>")
    if case.status == "waiting_for_approval":
        parts.append(
            f'<div class="ask"><b>{e(case.question)}</b><br><br>'
            f'<form method="post" action="/cases/{e(case.id)}/approve"><button class="yes">Approve</button></form> '
            f'<form method="post" action="/cases/{e(case.id)}/reject"><button class="no">Reject</button></form></div>'
        )
    if case.state.get("action_result"):
        parts.append(f"<pre>{e(case.state['action_result'])}</pre>")
    if case.status == "done":
        parts.append(f"<div><b>Result:</b> {e(cases.summary(case))}</div>")
    parts.append("</div>")
    return "".join(parts)


@app.get("/", response_class=HTMLResponse)
async def approval_page() -> str:
    all_cases = list(reversed(list(cases.CASES.values())))    # newest first
    body = "".join(_case_html(case) for case in all_cases) or '<div class="case">No cases yet. All quiet.</div>'
    return PAGE.format(cases=body)


@app.get("/cases")
async def list_cases() -> list[dict]:
    """All cases since the server started, newest first, as JSON."""
    result = []
    for case in reversed(list(cases.CASES.values())):
        result.append({
            "id": case.id,
            "status": case.status,
            "alert": case.alert,
            "question": case.question,
            "fix_action": case.state.get("fix_action"),
            "other_alerts": case.other_alerts,
            "diagnosis": case.state.get("diagnosis"),
            "action_result": case.state.get("action_result"),
        })
    return result


def main() -> None:
    print(f"AI SRE agent listening on http://{SERVER_HOST}:{SERVER_PORT}  (Ctrl+C to stop)")
    uvicorn.run(app, host=SERVER_HOST, port=SERVER_PORT, log_level="warning")


if __name__ == "__main__":
    main()
