"""HTML report.

The markup sticks to the subset Qt's rich-text engine renders (tables, inline styles), so the same
document drives the in-app preview, the PDF export and the standalone .html file.
"""
from __future__ import annotations

from html import escape

from core.models import CATEGORIES, SEVERITY_ORDER, Assessment, Severity, Status
from core.result_normalizer import grade
from core.diagnosis import diagnose
from reporting.json_report import GLOBAL_LIMITATIONS

STATUS_COLOR = {Status.PASSED: "#1a7f4b", Status.FAILED: "#c62f3b", Status.WARNING: "#b26a00",
                Status.NOT_TESTED: "#6b7280", Status.INCONCLUSIVE: "#5b5fc7"}
SEVERITY_COLOR = {Severity.CRITICAL: "#8f1239", Severity.HIGH: "#c62f3b", Severity.MEDIUM: "#b26a00",
                  Severity.LOW: "#2563a8", Severity.INFO: "#6b7280"}
TH = 'style="background-color:#121212; color:#ffc91f; font-weight:bold; text-align:left;"'


def _pill(text: str, color: str) -> str:
    return f'<span style="color:{color}; font-weight:bold;">{escape(text)}</span>'


def _score(score) -> str:
    return "-" if score is None else f"{score:.0f}"


def _score_color(score) -> str:
    if score is None:
        return "#6b7280"
    return "#1a7f4b" if score >= 80 else "#b26a00" if score >= 60 else "#c62f3b"


def _section(w, number: int, title: str) -> None:
    """Section heading with a yellow marker; the anchor lets the in-app viewer jump to it."""
    w(f'<a name="s{number}"></a><br><table width="100%" cellspacing="0" cellpadding="0"><tr>'
      f'<td width="7" style="background-color:#ffc91f;">&nbsp;</td>'
      f'<td style="padding-left:10px;"><span style="font-size:14pt; font-weight:bold; color:#121212;">{escape(title)}</span>'
      f'</td></tr></table><br>')


def _table(headers: list[str], rows: list[list[str]], widths: list[str] | None = None) -> str:
    head = "".join(f'<th {TH}{f" width=\"{widths[i]}\"" if widths else ""}>{h}</th>' for i, h in enumerate(headers))
    body = "".join("<tr>" + "".join(f'<td style="vertical-align:top;">{c}</td>' for c in row) + "</tr>" for row in rows)
    return (f'<table width="100%" cellspacing="0" cellpadding="6" border="1" '
            f'style="border-collapse:collapse; border-color:#ddd6bf;"><tr>{head}</tr>{body}</table>')


def render_html(a: Assessment, max_passed_tests: int = 60) -> str:
    out: list[str] = []
    w = out.append
    duration = f"{(a.finished - a.started).total_seconds():.0f}s" if a.finished else "-"
    w('<html><head><meta charset="utf-8"><title>COOPER QA Report</title></head>'
      '<body style="font-family:Segoe UI, Arial, sans-serif; font-size:10pt; color:#1f2937; background-color:#ffffff;">')
    w('<table width="100%" cellspacing="0" cellpadding="14" style="background-color:#121212;"><tr><td>'
      '<span style="font-size:20pt; font-weight:bold; color:#ffc91f;">COOPER QA</span>'
      '<span style="font-size:12pt; color:#ffffff;"> &nbsp;Quality Assessment Report</span><br>'
      '<span style="color:#d9d2b8;">Universal Backend Testing and Quality Assurance Platform</span></td>'
      f'<td align="right" style="color:#d9d2b8;">{escape(a.project_name)}<br>{a.started:%d %b %Y, %H:%M}</td></tr></table>')
    w('<table width="100%" cellspacing="0" cellpadding="0"><tr><td style="background-color:#ffc91f;" height="5"></td></tr></table>')
    if a.cancelled:
        w('<p style="color:#c62f3b;"><b>This assessment was cancelled before it finished; results are partial.</b></p>')

    _section(w, 1, "Project")
    info = [["Project", escape(a.project_name)], ["Source", escape(a.project_origin)],
            ["Framework", escape(f"{a.framework} ({a.language})")], ["Target URL", escape(a.target_url or "not provided")],
            ["Assessed", f"{a.started:%Y-%m-%d %H:%M} (duration {duration})"]]
    info += [[escape(k), escape(str(v))] for k, v in a.project_stats.items()]
    w(_table(["Property", "Value"], info, ["28%", "72%"]))

    _section(w, 2, "Overall result")
    w('<table cellspacing="0" cellpadding="12" style="background-color:#fff8d6; border-color:#e9a800;" border="1"><tr><td>'
      f'<span style="font-size:30pt; font-weight:bold; color:{_score_color(a.overall_score)};">{_score(a.overall_score)}</span>'
      f'<span style="font-size:12pt; color:#5c574b;"> / 100</span></td><td style="font-size:14pt; font-weight:bold;">'
      f'Grade {grade(a.overall_score)}</td></tr></table><br>')
    rows = []
    for c in CATEGORIES:
        status = a.category_status.get(c, Status.NOT_TESTED)
        score = a.category_scores.get(c)
        rows.append([escape(c), _pill(status.value, STATUS_COLOR[status]),
                     f'<span style="color:{_score_color(score)}; font-weight:bold;">{_score(score)}</span>', grade(score)])
    w(_table(["Category", "Result", "Score", "Grade"], rows, ["46%", "24%", "15%", "15%"]))

    sev, tests = a.severity_counts(), a.test_counts()
    _section(w, 3, "Summary")
    w(_table(["Findings by severity", "Count"], [[_pill(s.value, SEVERITY_COLOR[s]), str(sev[s])] for s in SEVERITY_ORDER],
             ["70%", "30%"]))
    w("<br>")
    w(_table(["Checks by result", "Count"], [[_pill(s.value, STATUS_COLOR[s]), str(tests[s])] for s in Status], ["70%", "30%"]))

    findings = a.all_findings()
    serious = [(r, f) for r, f in findings if f.severity in (Severity.CRITICAL, Severity.HIGH)]
    if serious:
        _section(w, 4, "Vulnerabilities and high-priority findings")
        w(_table(["Severity", "Module", "Finding", "Location"],
                 [[_pill(f.severity.value, SEVERITY_COLOR[f.severity]), escape(r.name), escape(f.title), escape(f.location)]
                  for r, f in serious[:80]], ["12%", "22%", "42%", "24%"]))

    failed = [(r, t) for r in a.results for t in r.tests if t.status == Status.FAILED]
    if failed:
        _section(w, 5, "Failed checks")
        w(_table(["Module", "Check", "Detail"], [[escape(r.name), escape(t.name), escape(t.detail[:300])] for r, t in failed[:120]],
                 ["24%", "36%", "40%"]))
        _section(w, 9, "Failure diagnosis")
        w('<p style="color:#5c574b;">Likely causes and next steps for each failed check, worked out from the status '
          'code, the failed assertion and the response.</p>')
        rows = []
        for r, t in failed[:40]:
            d = diagnose(t.name, t.detail, t.context)
            where = escape(d.endpoint or r.name)
            assertion = escape(d.failed_assertion) + (f"<br>expected {escape(d.expected)}, got {escape(d.actual)}"
                                                       if d.expected or d.actual else "")
            rows.append([f"<b>{escape(t.name[-120:])}</b><br><span style='color:#5c574b;'>{where}</span>",
                         f"<b>{escape(d.title)}</b><br>{assertion}",
                         "<br>".join("&bull; " + escape(c) for c in d.causes[:2]) + "<br><i>Next:</i> " + escape((d.next_steps or [""])[0])])
        w(_table(["Check and endpoint", "Diagnosis", "Possible causes"], rows, ["30%", "28%", "42%"]))

    _section(w, 6, "Module details")
    for r in a.results:
        status = r.status or Status.INCONCLUSIVE
        w(f'<h3 style="color:#121212;">{escape(r.name)} &nbsp; {_pill(status.value, STATUS_COLOR[status])}'
          f' &nbsp; <span style="color:#6b7280; font-weight:normal;">score {_score(r.score)} &middot; {r.duration_s}s</span></h3>')
        if r.summary:
            w(f"<p>{escape(r.summary)}</p>")
        if r.metrics:
            w(_table(["Measurement", "Value"], [[escape(str(k)), escape(str(v))] for k, v in r.metrics.items()], ["60%", "40%"]))
            w("<br>")
        if r.tests:
            ordered = [t for t in r.tests if t.status != Status.PASSED] + [t for t in r.tests if t.status == Status.PASSED][:max_passed_tests]
            w(_table(["Check", "Result", "Detail"],
                     [[escape(t.name[-140:]), _pill(t.status.value, STATUS_COLOR[t.status]), escape(t.detail[:260])] for t in ordered],
                     ["38%", "16%", "46%"]))
            hidden = len(r.tests) - len(ordered)
            if hidden > 0:
                w(f'<p style="color:#6b7280;">{hidden} more passed checks are not listed.</p>')
        for f in sorted(r.findings, key=lambda x: SEVERITY_ORDER.index(x.severity)):
            w(f'<p style="margin-bottom:2px;">{_pill(f.severity.value, SEVERITY_COLOR[f.severity])} &nbsp; <b>{escape(f.title)}</b>'
              + (f' &nbsp; <span style="color:#6b7280;">{escape(f.location)}</span>' if f.location else "") + "</p>")
            w('<table width="100%" cellpadding="6" cellspacing="0" style="background-color:#f6f7fa;"><tr><td>')
            if f.description:
                w(f"{escape(f.description)}<br>")
            if f.evidence:
                w(f'<span style="font-family:Consolas, monospace; color:#374151;">{escape(f.evidence)}</span><br>')
            if f.recommendation:
                w(f'<b>Suggested fix:</b> {escape(f.recommendation)}')
            w("</td></tr></table>")
        if not r.findings and not r.tests and not r.summary:
            w('<p style="color:#6b7280;">No output.</p>')

    recs, seen = [], set()
    for r, f in findings:
        if f.recommendation and f.recommendation not in seen and f.severity != Severity.INFO:
            seen.add(f.recommendation)
            recs.append([_pill(f.severity.value, SEVERITY_COLOR[f.severity]), escape(f.title), escape(f.recommendation)])
    if recs:
        _section(w, 7, "Recommendations")
        w(_table(["Priority", "Issue", "Recommendation"], recs[:40], ["12%", "38%", "50%"]))

    
    _section(w, 8, "Testing limitations")
    w("<ul>")
    for text in GLOBAL_LIMITATIONS:
        w(f"<li>{escape(text)}</li>")
    for r in a.results:
        for text in r.limitations:
            w(f"<li><b>{escape(r.name)}:</b> {escape(text)}</li>")
    w("</ul>")
    w('<p style="color:#6b7280;">Generated by COOPER QA. This report exists only where you chose to save it; '
      'COOPER QA keeps no copy.</p></body></html>')
    return "".join(out)
