"""Test Lab routes: controlled multi-type contact form test pages, email notifications, and trigger log."""

from __future__ import annotations

import html
import json
import logging
import os
import shutil
import smtplib
import subprocess
from email.message import EmailMessage
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.database.connection import db_session

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/test-lab", tags=["test-lab"])

TEST_CASES: List[Dict[str, str]] = [
    {
        "id": "standard",
        "name": "Standard Contact Form",
        "description": "Classic contact form with Name, Email, Phone, Subject, and Message fields.",
        "path": "/api/test-lab/pages/standard",
        "expected_outcome": "success",
    },
    {
        "id": "split-extra",
        "name": "Split Name & Extra Fields",
        "description": "First Name + Last Name, Company, Dropdown (select), Radio buttons, and Required 'I agree' checkbox.",
        "path": "/api/test-lab/pages/split-extra",
        "expected_outcome": "success",
    },
    {
        "id": "home-link",
        "name": "Homepage -> Contact Link",
        "description": "Landing page with no form on the page itself, only a 'Contact Us' link to test bot navigation.",
        "path": "/api/test-lab/pages/home-link",
        "expected_outcome": "success",
    },
    {
        "id": "js-delayed",
        "name": "JS-Delayed Dynamic Form",
        "description": "Form is injected into the DOM 1.5 seconds after page load via JavaScript (SPA/React simulation).",
        "path": "/api/test-lab/pages/js-delayed",
        "expected_outcome": "success",
    },
    {
        "id": "iframe",
        "name": "Iframe Embedded Form",
        "description": "Outer page has no form; the contact form is embedded inside an <iframe>.",
        "path": "/api/test-lab/pages/iframe",
        "expected_outcome": "success",
    },
    {
        "id": "captcha",
        "name": "Simulated CAPTCHA (Edge Case)",
        "description": "Contact form protected by a simulated reCAPTCHA widget to verify CAPTCHA detection.",
        "path": "/api/test-lab/pages/captcha",
        "expected_outcome": "captcha",
    },
    {
        "id": "no-form",
        "name": "No-Form Page (Edge Case)",
        "description": "Static company info page with no <form> or inputs to verify no-form detection.",
        "path": "/api/test-lab/pages/no-form",
        "expected_outcome": "no_form",
    },
]

TEST_CASE_MAP = {c["id"]: c for c in TEST_CASES}


class TestLabConfigUpdate(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=255)
    smtp_host: Optional[str] = Field(default=None, max_length=255)
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_user: Optional[str] = Field(default=None, max_length=255)
    smtp_password: Optional[str] = Field(default=None, max_length=255)
    smtp_use_tls: bool = True
    from_email: Optional[str] = Field(default=None, max_length=255)


class TestEmailRequest(BaseModel):
    recipient_email: Optional[str] = Field(default=None, max_length=255)


def _get_config_row() -> Dict[str, Any]:
    with db_session() as (_conn, cur):
        cur.execute(
            """
            SELECT recipient_email, smtp_host, smtp_port, smtp_user,
                   smtp_password, smtp_use_tls, from_email, updated_at
            FROM test_lab_config
            WHERE id = 1
            """
        )
        row = cur.fetchone()
    if not row:
        return {
            "recipient_email": "",
            "smtp_host": "",
            "smtp_port": 587,
            "smtp_user": "",
            "smtp_password": "",
            "smtp_use_tls": True,
            "from_email": "",
            "updated_at": None,
        }
    return {
        "recipient_email": row[0] or "",
        "smtp_host": row[1] or "",
        "smtp_port": int(row[2] or 587),
        "smtp_user": row[3] or "",
        "smtp_password": row[4] or "",
        "smtp_use_tls": bool(row[5]),
        "from_email": row[6] or "",
        "updated_at": row[7].isoformat() if row[7] else None,
    }


def _send_notification_email(
    recipient_email: str,
    test_case: str,
    page_url: str,
    payload: Dict[str, Any],
    config: Dict[str, Any],
) -> tuple[str, Optional[str]]:
    """Send notification email via configured SMTP or local sendmail if available."""
    recipient = (recipient_email or "").strip()
    if not recipient:
        return "logged_only", "No recipient email configured"

    case_info = TEST_CASE_MAP.get(test_case, {"name": test_case})
    subject = f"[FormFlow Test Lab] Triggered: {case_info['name']}"
    from_addr = (
        (config.get("from_email") or "").strip()
        or (config.get("smtp_user") or "").strip()
        or "noreply@formflow-testlab.local"
    )

    lines = [
        f"Test Case: {case_info['name']} ({test_case})",
        f"Page URL: {page_url}",
        "",
        "Submitted Fields:",
    ]
    for k, v in payload.items():
        lines.append(f"  - {k}: {v}")
    body_text = "\n".join(lines)

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = recipient
    msg.set_content(body_text)

    smtp_host = (config.get("smtp_host") or "").strip()
    smtp_port = int(config.get("smtp_port") or 587)
    smtp_user = (config.get("smtp_user") or "").strip()
    smtp_password = config.get("smtp_password") or ""
    smtp_use_tls = bool(config.get("smtp_use_tls", True))

    if smtp_host:
        try:
            if smtp_port == 465:
                with smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=10) as server:
                    if smtp_user and smtp_password:
                        server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            else:
                with smtplib.SMTP(smtp_host, smtp_port, timeout=10) as server:
                    server.ehlo()
                    if smtp_use_tls:
                        server.starttls()
                        server.ehlo()
                    if smtp_user and smtp_password:
                        server.login(smtp_user, smtp_password)
                    server.send_message(msg)
            return "sent", None
        except Exception as exc:
            logger.warning(f"Test Lab SMTP send failed: {exc}")
            return "failed", str(exc)

    sendmail_bin = shutil.which("sendmail") or ("/usr/sbin/sendmail" if os.path.exists("/usr/sbin/sendmail") else None)
    if sendmail_bin:
        try:
            proc = subprocess.run(
                [sendmail_bin, "-t", "-oi"],
                input=msg.as_bytes(),
                capture_output=True,
                timeout=8,
            )
            if proc.returncode == 0:
                return "sent", None
            err = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace").strip()
            return "failed", f"sendmail exited {proc.returncode}: {err or 'check SMTP settings'}"
        except Exception as exc:
            return "failed", str(exc)

    return "logged_only", "SMTP not configured; submission saved to Test Lab inbox log"


@router.get("/config")
def get_test_lab_config():
    cfg = _get_config_row()
    return {
        "recipient_email": cfg["recipient_email"],
        "smtp_host": cfg["smtp_host"],
        "smtp_port": cfg["smtp_port"],
        "smtp_user": cfg["smtp_user"],
        "smtp_password_set": bool(cfg["smtp_password"]),
        "smtp_use_tls": cfg["smtp_use_tls"],
        "from_email": cfg["from_email"],
        "updated_at": cfg["updated_at"],
        "cases": TEST_CASES,
    }


@router.put("/config")
def update_test_lab_config(req: TestLabConfigUpdate):
    existing = _get_config_row()
    new_password = req.smtp_password if req.smtp_password else existing["smtp_password"]
    with db_session() as (conn, cur):
        cur.execute(
            """
            INSERT INTO test_lab_config
              (id, recipient_email, smtp_host, smtp_port, smtp_user, smtp_password, smtp_use_tls, from_email)
            VALUES (1, %s, %s, %s, %s, %s, %s, %s)
            ON DUPLICATE KEY UPDATE
              recipient_email = VALUES(recipient_email),
              smtp_host = VALUES(smtp_host),
              smtp_port = VALUES(smtp_port),
              smtp_user = VALUES(smtp_user),
              smtp_password = VALUES(smtp_password),
              smtp_use_tls = VALUES(smtp_use_tls),
              from_email = VALUES(from_email)
            """,
            (
                (req.recipient_email or "").strip(),
                (req.smtp_host or "").strip(),
                req.smtp_port,
                (req.smtp_user or "").strip(),
                new_password,
                1 if req.smtp_use_tls else 0,
                (req.from_email or "").strip(),
            ),
        )
        conn.commit()
    return {"ok": True, "config": get_test_lab_config()}


@router.post("/test-email")
def send_test_lab_email(req: TestEmailRequest):
    cfg = _get_config_row()
    target = (req.recipient_email or cfg["recipient_email"] or "").strip()
    if not target:
        raise HTTPException(status_code=400, detail="Please enter a recipient email address first.")
    status, error = _send_notification_email(
        recipient_email=target,
        test_case="test-ping",
        page_url="Test Lab Configuration Check",
        payload={"note": "This is a test email from FormFlow Test Lab."},
        config=cfg,
    )
    return {"ok": status == "sent", "email_status": status, "detail": error or f"Test email sent to {target}"}


@router.get("/submissions")
def list_test_lab_submissions(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    with db_session() as (_conn, cur):
        cur.execute(
            """
            SELECT id, test_case, page_url, recipient_email, payload_json, email_status, email_error, created_at
            FROM test_lab_submissions
            ORDER BY id DESC
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        )
        rows = cur.fetchall()

        cur.execute("SELECT COUNT(*) FROM test_lab_submissions")
        total = int((cur.fetchone() or [0])[0])

        cur.execute(
            """
            SELECT test_case, COUNT(*), MAX(created_at)
            FROM test_lab_submissions
            GROUP BY test_case
            """
        )
        summary_rows = cur.fetchall()

    items = []
    for r in rows:
        try:
            payload = json.loads(r[4]) if r[4] else {}
        except Exception:
            payload = {"raw": r[4]}
        items.append(
            {
                "id": r[0],
                "test_case": r[1],
                "page_url": r[2] or "",
                "recipient_email": r[3] or "",
                "payload": payload,
                "email_status": r[5],
                "email_error": r[6] or "",
                "created_at": r[7].strftime("%Y-%m-%d %H:%M:%S") if r[7] else "",
            }
        )

    case_counts = {
        r[0]: {
            "count": int(r[1]),
            "last_triggered_at": r[2].strftime("%Y-%m-%d %H:%M:%S") if r[2] else None,
        }
        for r in summary_rows
    }

    return {"total": total, "items": items, "case_counts": case_counts}


@router.delete("/submissions")
def clear_test_lab_submissions():
    with db_session() as (conn, cur):
        cur.execute("DELETE FROM test_lab_submissions")
        conn.commit()
    return {"ok": True}


@router.post("/submit/{case_id}")
async def submit_test_lab_form(case_id: str, request: Request, email: Optional[str] = Query(default=None)):
    content_type = (request.headers.get("content-type") or "").lower()
    payload: Dict[str, Any] = {}
    if "application/json" in content_type:
        try:
            raw = await request.json()
            if isinstance(raw, dict):
                payload = raw
        except Exception:
            payload = {}
    else:
        try:
            form_data = await request.form()
            for k, v in form_data.multi_items():
                payload[k] = str(v)
        except Exception:
            payload = {}

    cfg = _get_config_row()
    override_email = (email or payload.pop("_recipient_email", "") or "").strip()
    recipient = override_email or cfg["recipient_email"]
    page_url = str(request.headers.get("referer") or f"/api/test-lab/pages/{case_id}")

    email_status, email_error = _send_notification_email(
        recipient_email=recipient,
        test_case=case_id,
        page_url=page_url,
        payload=payload,
        config=cfg,
    )

    with db_session() as (conn, cur):
        cur.execute(
            """
            INSERT INTO test_lab_submissions
              (test_case, page_url, recipient_email, payload_json, email_status, email_error)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                case_id,
                page_url[:1024],
                recipient[:255] if recipient else None,
                json.dumps(payload, ensure_ascii=False),
                email_status,
                email_error,
            ),
        )
        sub_id = cur.lastrowid
        conn.commit()

    return {
        "ok": True,
        "id": sub_id,
        "test_case": case_id,
        "recipient_email": recipient,
        "email_status": email_status,
        "email_error": email_error,
        "message": "Thank you! Your message has been sent successfully.",
    }


def _page_shell(title: str, subtitle: str, body_html: str) -> HTMLResponse:
    safe_title = html.escape(title)
    safe_sub = html.escape(subtitle)
    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{safe_title} — FormFlow Test Lab</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: #f8fafc;
      color: #0f172a;
      margin: 0;
      padding: 36px 16px;
    }}
    .card {{
      max-width: 620px;
      margin: 0 auto;
      background: #ffffff;
      border: 1px solid #e2e8f0;
      border-radius: 14px;
      padding: 28px;
      box-shadow: 0 8px 24px rgba(15, 23, 42, 0.06);
    }}
    .badge {{
      display: inline-block;
      font-size: 12px;
      font-weight: 600;
      color: #4338ca;
      background: #eef2ff;
      padding: 4px 10px;
      border-radius: 999px;
      margin-bottom: 10px;
    }}
    h1 {{ margin: 0 0 6px; font-size: 22px; }}
    .sub {{ margin: 0 0 22px; color: #475569; font-size: 14px; }}
    .field {{ margin-bottom: 16px; }}
    label {{ display: block; font-size: 13px; font-weight: 600; margin-bottom: 6px; color: #334155; }}
    input[type="text"], input[type="email"], input[type="tel"], select, textarea {{
      width: 100%;
      padding: 10px 12px;
      border: 1px solid #cbd5e1;
      border-radius: 8px;
      font-size: 14px;
      font-family: inherit;
    }}
    textarea {{ min-height: 110px; resize: vertical; }}
    .row {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }}
    .inline-opts {{ display: flex; gap: 16px; align-items: center; padding: 6px 0; }}
    .inline-opts label {{ display: flex; align-items: center; gap: 6px; font-weight: 500; margin: 0; cursor: pointer; }}
    button[type="submit"], .btn {{
      display: inline-block;
      background: #4f46e5;
      color: #ffffff;
      border: none;
      border-radius: 8px;
      padding: 11px 20px;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      text-decoration: none;
    }}
    button[type="submit"]:hover, .btn:hover {{ background: #4338ca; }}
    .success {{
      display: none;
      margin-top: 18px;
      padding: 14px;
      border-radius: 8px;
      background: #ecfdf5;
      border: 1px solid #6ee7b7;
      color: #065f46;
      font-weight: 600;
    }}
    .error-msg {{
      display: none;
      margin-top: 14px;
      padding: 12px;
      border-radius: 8px;
      background: #fef2f2;
      border: 1px solid #fecaca;
      color: #991b1b;
      font-size: 14px;
    }}
    .captcha-box {{
      border: 1px solid #cbd5e1;
      background: #f8fafc;
      border-radius: 8px;
      padding: 14px 16px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      margin-bottom: 16px;
    }}
  </style>
</head>
<body>
  <div class="card">
    <span class="badge">FormFlow Test Lab</span>
    <h1>{safe_title}</h1>
    <p class="sub">{safe_sub}</p>
    {body_html}
  </div>
</body>
</html>"""
    return HTMLResponse(content=doc)


def _submit_script(case_id: str, email_override: Optional[str] = None) -> str:
    qs = f"?email={html.escape(email_override, quote=True)}" if email_override else ""
    return f"""
<div id="successMsg" class="success"></div>
<div id="errorMsg" class="error-msg"></div>
<script>
(function() {{
  function wireForm() {{
    const form = document.getElementById("testContactForm");
    if (!form || form.dataset.wired) return;
    form.dataset.wired = "1";
    form.addEventListener("submit", async function(e) {{
      e.preventDefault();
      const errEl = document.getElementById("errorMsg");
      const okEl = document.getElementById("successMsg");
      errEl.style.display = "none";
      okEl.style.display = "none";
      if (!form.checkValidity()) {{
        form.reportValidity();
        return;
      }}
      const fd = new FormData(form);
      const payload = {{}};
      for (const [k, v] of fd.entries()) {{
        payload[k] = v;
      }}
      try {{
        const resp = await fetch("/api/test-lab/submit/{case_id}{qs}", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json" }},
          body: JSON.stringify(payload)
        }});
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.detail || "Submission failed");
        okEl.textContent = "✓ " + (data.message || "Thank you! Your message has been sent successfully.");
        okEl.style.display = "block";
        form.reset();
      }} catch (err) {{
        errEl.textContent = err.message || "Error submitting form";
        errEl.style.display = "block";
      }}
    }});
  }}
  window.__wireTestForm = wireForm;
  wireForm();
}})();
</script>"""


def _standard_form_html(case_id: str, email_override: Optional[str]) -> str:
    return f"""
<form id="testContactForm" method="post" action="/api/test-lab/submit/{case_id}">
  <div class="field">
    <label for="fullname">Full Name *</label>
    <input type="text" id="fullname" name="name" placeholder="Jane Doe" required />
  </div>
  <div class="field">
    <label for="email">Email Address *</label>
    <input type="email" id="email" name="email" placeholder="jane@company.com" required />
  </div>
  <div class="field">
    <label for="phone">Phone Number</label>
    <input type="tel" id="phone" name="phone" placeholder="+1 555 0100" />
  </div>
  <div class="field">
    <label for="subject">Subject *</label>
    <input type="text" id="subject" name="subject" placeholder="How can we help?" required />
  </div>
  <div class="field">
    <label for="message">Message *</label>
    <textarea id="message" name="message" placeholder="Write your message here..." required></textarea>
  </div>
  <button type="submit" id="submitBtn">Send Message</button>
</form>
{_submit_script(case_id, email_override)}"""


@router.get("/pages/standard", response_class=HTMLResponse)
def page_standard(email: Optional[str] = Query(default=None)):
    return _page_shell(
        "Standard Contact Form",
        "Test Case 1: Name, Email, Phone, Subject, and Message.",
        _standard_form_html("standard", email),
    )


@router.get("/pages/split-extra", response_class=HTMLResponse)
def page_split_extra(email: Optional[str] = Query(default=None)):
    body = f"""
<form id="testContactForm" method="post" action="/api/test-lab/submit/split-extra">
  <div class="row">
    <div class="field">
      <label for="first_name">First Name *</label>
      <input type="text" id="first_name" name="first_name" placeholder="Jane" required />
    </div>
    <div class="field">
      <label for="last_name">Last Name *</label>
      <input type="text" id="last_name" name="last_name" placeholder="Doe" required />
    </div>
  </div>
  <div class="row">
    <div class="field">
      <label for="company">Company</label>
      <input type="text" id="company" name="company" placeholder="Acme Corp" />
    </div>
    <div class="field">
      <label for="phone">Phone</label>
      <input type="tel" id="phone" name="phone" placeholder="+1 555 0123" />
    </div>
  </div>
  <div class="field">
    <label for="email">Work Email *</label>
    <input type="email" id="email" name="email" placeholder="jane@acme.com" required />
  </div>
  <div class="field">
    <label for="inquiry_type">Inquiry Type *</label>
    <select id="inquiry_type" name="inquiry_type" required>
      <option value="">Select a topic...</option>
      <option value="sales">Sales &amp; Pricing</option>
      <option value="partnership">Partnership</option>
      <option value="support">Technical Support</option>
    </select>
  </div>
  <div class="field">
    <label>Preferred Contact Method</label>
    <div class="inline-opts">
      <label><input type="radio" name="contact_preference" value="email" checked /> Email</label>
      <label><input type="radio" name="contact_preference" value="phone" /> Phone</label>
    </div>
  </div>
  <div class="field">
    <label for="message">Project Details *</label>
    <textarea id="message" name="message" placeholder="Tell us about your needs..." required></textarea>
  </div>
  <div class="field">
    <label style="display:flex;align-items:center;gap:8px;font-weight:500;cursor:pointer;">
      <input type="checkbox" id="agree_terms" name="agree_terms" value="yes" required />
      I agree to the Privacy Policy and Terms of Service *
    </label>
  </div>
  <button type="submit" id="submitBtn">Submit Inquiry</button>
</form>
{_submit_script("split-extra", email)}"""
    return _page_shell(
        "Split Name & Extra Fields Form",
        "Test Case 2: First/Last Name, Company, Dropdown, Radio Buttons, and Required Checkbox.",
        body,
    )


@router.get("/pages/home-link", response_class=HTMLResponse)
def page_home_link(email: Optional[str] = Query(default=None)):
    qs = f"?email={html.escape(email, quote=True)}" if email else ""
    body = f"""
<p style="line-height:1.6;color:#334155;">
  Welcome to <strong>Acme Demo Solutions</strong>. This landing page intentionally has
  <strong>no contact form</strong>. Instead, it tests whether the bot discovers and clicks
  the navigation link below to reach the actual contact page.
</p>
<div style="margin-top:22px;display:flex;gap:12px;flex-wrap:wrap;">
  <a class="btn" href="/api/test-lab/pages/home-link/contact{qs}">Contact Us</a>
  <a href="/api/test-lab/pages/no-form" style="padding:11px 16px;color:#475569;text-decoration:none;">About Company</a>
</div>"""
    return _page_shell(
        "Acme Demo Solutions — Homepage",
        "Test Case 3: Homepage with a Contact Us link (no form on this page).",
        body,
    )


@router.get("/pages/home-link/contact", response_class=HTMLResponse)
def page_home_link_contact(email: Optional[str] = Query(default=None)):
    return _page_shell(
        "Contact Us — Acme Demo Solutions",
        "Test Case 3 Target: Reached via the Homepage 'Contact Us' link.",
        _standard_form_html("home-link", email),
    )


@router.get("/pages/js-delayed", response_class=HTMLResponse)
def page_js_delayed(email: Optional[str] = Query(default=None)):
    qs = f"?email={html.escape(email, quote=True)}" if email else ""
    body = f"""
<div id="dynamicRoot">
  <p style="color:#64748b;font-style:italic;">Loading dynamic contact form (1.5s)...</p>
</div>
{_submit_script("js-delayed", email)}
<script>
setTimeout(function() {{
  const root = document.getElementById("dynamicRoot");
  root.innerHTML = `
    <form id="testContactForm" method="post" action="/api/test-lab/submit/js-delayed{qs}">
      <div class="field">
        <label for="dyn_name">Your Name *</label>
        <input type="text" id="dyn_name" name="name" placeholder="Jane Doe" required />
      </div>
      <div class="field">
        <label for="dyn_email">Email *</label>
        <input type="email" id="dyn_email" name="email" placeholder="jane@example.com" required />
      </div>
      <div class="field">
        <label for="dyn_subject">Subject *</label>
        <input type="text" id="dyn_subject" name="subject" placeholder="Dynamic inquiry" required />
      </div>
      <div class="field">
        <label for="dyn_message">Message *</label>
        <textarea id="dyn_message" name="message" placeholder="Rendered after 1.5s JS delay..." required></textarea>
      </div>
      <button type="submit">Send Dynamic Message</button>
    </form>
  `;
  if (window.__wireTestForm) window.__wireTestForm();
}}, 1500);
</script>"""
    return _page_shell(
        "JS-Delayed Dynamic Contact Form",
        "Test Case 4: Form is rendered dynamically 1.5 seconds after page load.",
        body,
    )


@router.get("/pages/iframe", response_class=HTMLResponse)
def page_iframe(email: Optional[str] = Query(default=None)):
    qs = f"?email={html.escape(email, quote=True)}" if email else ""
    body = f"""
<p style="color:#475569;font-size:14px;margin-bottom:14px;">
  The form below is embedded inside an <code>&lt;iframe&gt;</code>.
</p>
<iframe
  src="/api/test-lab/pages/iframe-inner{qs}"
  title="Embedded Contact Form"
  style="width:100%;height:560px;border:1px solid #cbd5e1;border-radius:10px;background:#fff;"
></iframe>"""
    return _page_shell(
        "Iframe Embedded Contact Form",
        "Test Case 5: Contact form lives inside an embedded iframe.",
        body,
    )


@router.get("/pages/iframe-inner", response_class=HTMLResponse)
def page_iframe_inner(email: Optional[str] = Query(default=None)):
    return _page_shell(
        "Embedded Form Frame",
        "Inside iframe — submits as test case 'iframe'.",
        _standard_form_html("iframe", email),
    )


@router.get("/pages/captcha", response_class=HTMLResponse)
def page_captcha(email: Optional[str] = Query(default=None)):
    body = f"""
<form id="testContactForm" method="post" action="/api/test-lab/submit/captcha">
  <div class="field">
    <label for="name">Name *</label>
    <input type="text" id="name" name="name" required />
  </div>
  <div class="field">
    <label for="email">Email *</label>
    <input type="email" id="email" name="email" required />
  </div>
  <div class="field">
    <label for="message">Message *</label>
    <textarea id="message" name="message" required></textarea>
  </div>
  <div class="captcha-box g-recaptcha" data-sitekey="demo-test-sitekey">
    <label style="display:flex;align-items:center;gap:10px;margin:0;cursor:pointer;">
      <input type="checkbox" id="captchaCheck" required />
      <span>I'm not a robot (Simulated reCAPTCHA)</span>
    </label>
    <span style="font-size:11px;color:#64748b;">reCAPTCHA</span>
  </div>
  <button type="submit">Send Message</button>
</form>
{_submit_script("captcha", email)}"""
    return _page_shell(
        "Simulated CAPTCHA Form (Edge Case)",
        "Test Case 6: Contains a simulated reCAPTCHA widget; bot should classify this as CAPTCHA.",
        body,
    )


@router.get("/pages/no-form", response_class=HTMLResponse)
def page_no_form():
    body = """
<div style="line-height:1.7;color:#334155;">
  <p>This page intentionally contains <strong>no HTML &lt;form&gt;</strong> and no input fields.</p>
  <p>You can reach our team directly at <a href="mailto:support@example.com">support@example.com</a>.</p>
  <p>Expected bot outcome: <code>no_form</code>.</p>
</div>"""
    return _page_shell(
        "About Us — No Contact Form (Edge Case)",
        "Test Case 7: Static informational page with no form elements.",
        body,
    )
