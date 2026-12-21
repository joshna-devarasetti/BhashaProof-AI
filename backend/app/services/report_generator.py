"""Independent Proofreading Errors Report generator (HTML preview & PDF download).

Uses PyMuPDF Story for clean Unicode table rendering and HarfBuzz shaping.
"""
from __future__ import annotations
import html
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
from app.config import settings


def render_errors_report_html(
    doc_info: dict[str, Any],
    errors: list[dict[str, Any]],
) -> str:
    now_str = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    total = len(errors)
    accepted = sum(1 for e in errors if e["status"] in ("accepted", "edited"))
    rejected = sum(1 for e in errors if e["status"] == "rejected")
    unresolved = sum(1 for e in errors if e["status"] == "pending")
    spelling_cnt = sum(1 for e in errors if e["category"] == "spelling")
    grammar_cnt = sum(1 for e in errors if e["category"] in ("grammar", "sentence"))
    punct_cnt = sum(1 for e in errors if e["category"] in ("punctuation", "capitalization"))
    usage_cnt = total - spelling_cnt - grammar_cnt - punct_cnt

    lang_labels = {
        "en": "English", "hi": "Hindi", "te": "Telugu", "bn": "Bengali", "as": "Assamese",
    }

    cat_counts = Counter(e["category"] for e in errors)
    langs = ", ".join(
        f"{l.get('name', l.get('code'))} ({round(l.get('share', 0)*100)}%)"
        for l in (doc_info.get("detected_languages") or [])
    ) or lang_labels.get(doc_info.get("source_language") or "", doc_info.get("source_language") or "Not detected")

    cat_rows = "".join(
        f"<tr><td>{html.escape(k.title())}</td><td style='text-align:right'>{v}</td></tr>"
        for k, v in cat_counts.most_common()
    ) or "<tr><td colspan='2'>No errors recorded.</td></tr>"

    err_rows_list = []
    for i, e in enumerate(errors, start=1):
        status_label = e["status"].title()
        final_txt = e.get("final_text") if e.get("final_text") is not None else (
            e["suggested_text"] if e["status"] == "accepted" else "—"
        )
        conf_str = f"{round(e['confidence']*100)}%" if e.get("confidence") is not None else "N/A"
        prot = " [Protected Entity]" if e.get("is_protected_entity") else ""
        lang_disp = lang_labels.get(e.get("language", ""), str(e.get("language", "")).upper())
        status_color = "#218653" if e["status"] in ("accepted", "edited") else ("#667085" if e["status"] == "rejected" else "#D99A24")
        err_rows_list.append(
            f"""
            <tr>
              <td>{i}</td>
              <td>p.{e.get('page_number', 1)}</td>
              <td>{html.escape(lang_disp)}</td>
              <td>{html.escape(e['category'].title())}</td>
              <td style="color:#B42318;">{html.escape(e['original_text'])}</td>
              <td style="color:#17365D;">{html.escape(e['suggested_text'])}</td>
              <td style="color:#218653;">{html.escape(str(final_txt))}</td>
              <td style="color:{status_color};font-weight:bold;">{html.escape(status_label)}</td>
              <td>{html.escape(e['explanation'] + prot)}</td>
              <td style="text-align:center;">{conf_str}</td>
            </tr>
            """
        )

    err_rows = "".join(err_rows_list) or "<tr><td colspan='10' style='text-align:center;color:#667085;'>No errors detected in this document.</td></tr>"

    return f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="utf-8"/>
      <title>Errors Report — {html.escape(doc_info['title'])}</title>
      <style>
        body {{ font-family: 'Inter', 'Noto Sans', Arial, sans-serif; color: #252B33; font-size: 9pt; line-height: 1.4; margin: 0; }}
        .header {{ border-bottom: 2pt solid #17365D; padding-bottom: 8pt; margin-bottom: 14pt; }}
        .brand {{ color: #17365D; font-size: 16pt; font-weight: bold; margin: 0; }}
        .sub {{ color: #667085; font-size: 9pt; margin: 2pt 0 0 0; }}
        h2 {{ color: #17365D; font-size: 11.5pt; margin: 14pt 0 6pt 0; border-bottom: 0.75pt solid #E1E5EA; padding-bottom: 3pt; }}
        table {{ border-collapse: collapse; width: 100%; margin: 6pt 0 12pt 0; font-size: 8pt; }}
        th {{ background-color: #17365D; color: #FFFFFF; padding: 5pt 4pt; border: 0.5pt solid #17365D; text-align: left; }}
        td {{ padding: 4pt; border: 0.5pt solid #E1E5EA; vertical-align: top; word-wrap: break-word; }}
        .meta td {{ border: 0.5pt solid #E1E5EA; padding: 4pt 6pt; }}
        .meta .lbl {{ background-color: #F5F6F8; font-weight: bold; width: 22%; color: #17365D; }}
        .stats td {{ text-align: center; padding: 8pt 4pt; background-color: #F5F6F8; border: 0.5pt solid #E1E5EA; width: 25%; }}
        .stats .num {{ font-size: 16pt; font-weight: bold; color: #17365D; display: block; }}
        .stats .lbl {{ font-size: 7.5pt; color: #667085; text-transform: uppercase; }}
      </style>
    </head>
    <body>
      <div class="header">
        <p class="brand">BhashaProof AI — Official Proofreading Errors Report</p>
        <p class="sub">Accurate Documents. Every Language. Every Time. &nbsp;|&nbsp; Generated: {now_str}</p>
      </div>

      <table class="meta">
        <tr>
          <td class="lbl">Document Title</td><td>{html.escape(doc_info['title'])}</td>
          <td class="lbl">Original File</td><td>{html.escape(doc_info['original_filename'])}</td>
        </tr>
        <tr>
          <td class="lbl">Reference No.</td><td>{html.escape(doc_info.get('reference_number') or '—')}</td>
          <td class="lbl">Department</td><td>{html.escape(doc_info.get('department') or '—')}</td>
        </tr>
        <tr>
          <td class="lbl">Detected Languages</td><td>{html.escape(langs)}</td>
          <td class="lbl">Workflow Status</td><td>{html.escape(doc_info.get('status', '').replace('_', ' ').title())}</td>
        </tr>
        <tr>
          <td class="lbl">Proofreading Engine</td><td>{html.escape(doc_info.get('last_proofread_engine') or 'Not run yet')}</td>
          <td class="lbl">Pages</td><td>{doc_info.get('page_count', 1)}</td>
        </tr>
      </table>

      <table class="stats">
        <tr>
          <td><span class="num">{total}</span><span class="lbl">Total Detected</span></td>
          <td><span class="num" style="color:#218653;">{accepted}</span><span class="lbl">Corrected / Approved</span></td>
          <td><span class="num" style="color:#667085;">{rejected}</span><span class="lbl">Rejected Suggestions</span></td>
          <td><span class="num" style="color:#D99A24;">{unresolved}</span><span class="lbl">Remaining Unresolved</span></td>
        </tr>
        <tr>
          <td><span class="num" style="color:#B91C1C;">{spelling_cnt}</span><span class="lbl">Spelling Errors</span></td>
          <td><span class="num" style="color:#C2410C;">{grammar_cnt}</span><span class="lbl">Grammar Errors</span></td>
          <td><span class="num" style="color:#A16207;">{punct_cnt}</span><span class="lbl">Punctuation / Caps</span></td>
          <td><span class="num" style="color:#315B85;">{usage_cnt}</span><span class="lbl">Usage / Script / Repetition</span></td>
        </tr>
      </table>

      <h2>Error Category Breakdown</h2>
      <table style="width: 50%;">
        <tr><th>Category</th><th style="text-align:right;">Count</th></tr>
        {cat_rows}
      </table>

      <h2>Detailed Errors &amp; Corrections Log</h2>
      <table>
        <tr>
          <th style="width:3%;">#</th>
          <th style="width:5%;">Page</th>
          <th style="width:7%;">Language</th>
          <th style="width:8%;">Category</th>
          <th style="width:13%;">Original Incorrect Text</th>
          <th style="width:13%;">Suggested Correction</th>
          <th style="width:13%;">Final Approved Text</th>
          <th style="width:8%;">Status</th>
          <th style="width:24%;">Explanation</th>
          <th style="width:6%;">Conf.</th>
        </tr>
        {err_rows}
      </table>
    </body>
    </html>
    """


def generate_errors_report_pdf(
    doc_id: int,
    doc_info: dict[str, Any],
    errors: list[dict[str, Any]],
) -> dict[str, str]:
    html_content = render_errors_report_html(doc_info, errors)
    fname = f"doc{doc_id}_errors_report_{uuid.uuid4().hex[:8]}.pdf"
    rel_key = f"reports/{fname}"
    out_path = settings.storage_path / rel_key

    # Landscape A4 gives clean readable columns for the detailed errors table
    mediabox = fitz.paper_rect("a4-l")
    where = mediabox + (30, 32, -30, -32)
    story = fitz.Story(html=html_content)
    writer = fitz.DocumentWriter(str(out_path))
    more = 1
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()

    return {"storage_key": rel_key, "filename": fname}
