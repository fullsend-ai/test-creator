"""Utilities for parsing sections from fetched STRAT content (Jira wiki markup).

Extracts structured data from the output of fetch_issue.py, which preserves
Jira wiki markup (h2., h3., *bold*, {{code}}) inside the Description section.
"""

import re

_TESTABILITY_HEADING_RE = re.compile(r"^h3\.\s+Testability(:.*)?\s*$")
_ADDITIONAL_AC_HEADING_RE = re.compile(
    r"^h[23]\.\s+(?:\*Acceptance Criteria\*|Acceptance Criteria)(?:\s*\([^)]*\))?\s*$", re.IGNORECASE
)
_STRATEGY_AC_HEADING_RE = re.compile(r"^h[23]\.\s+Strategy Acceptance Criteria\s*$", re.IGNORECASE)
_BOLD_SECTION_HEADING_RE = re.compile(r"^\*[^*\s][^*]*\*\s*:?[\t ]*$")
_COLOR_SECTION_HEADING_RE = re.compile(r"^\{color:[^}]+\}.+\{color\}\s*$", re.IGNORECASE)


def _trim_section(lines: list[str], keep_indent: bool) -> str:
    """Join section lines; `keep_indent` drops only surrounding blank lines so the first line keeps its indent."""
    body = "\n".join(lines)
    return body.strip("\r\n").rstrip() if keep_indent else body.strip()


def extract_jira_section(content: str, heading_prefix: str, *, keep_indent: bool = False) -> str | None:
    """Extract text after a Jira heading up to its next section boundary.

    Jira h2./h3. headings end every section. Inline bold labels also stop at the next bold,
    color-marked, panel, or h2./h3. section boundary. The result is `.strip()`ed unless `keep_indent`
    is set, in which case only blank lines around the section are removed so list indentation survives.
    """
    lines = content.splitlines()
    start = None
    inline_heading = heading_prefix.startswith("*")
    for i, line in enumerate(lines):
        if start is None and line.startswith(heading_prefix):
            start = i + 1
            continue
        if start is not None:
            stripped = line.strip()
            if re.match(r"^h[23]\.\s", stripped, re.IGNORECASE) or (
                inline_heading
                and (
                    _BOLD_SECTION_HEADING_RE.match(stripped)
                    or _COLOR_SECTION_HEADING_RE.match(stripped)
                    or stripped == "{panel}"
                )
            ):
                return _trim_section(lines[start:i], keep_indent)
    return _trim_section(lines[start:], keep_indent) if start is not None else None


_MARKDOWN_MARKER_RES = {
    "numbered": re.compile(r"^(\s*)\d+\.\s+(.*)$"),
    "dash": re.compile(r"^(\s*)-\s+(.*)$"),
}


def _split_markdown_list(section: str) -> tuple[list[str], str] | None:
    """Split a leading markdown `1.` / `-` list, returning its items and any trailing paragraph text.

    Returns None unless the first non-blank line is a list marker, so paragraphs that merely contain
    example sub-bullets stay in paragraph mode. Items start at a marker of the same kind and indent as
    the first one; deeper nested bullets and continuation lines fold into the current item. After a
    blank line, a non-marker line at or before the list's indent ends the list.
    """
    lines = [line.expandtabs(4) for line in section.splitlines()]
    first = next((line for line in lines if line.strip()), None)
    if first is None:
        return None
    for pattern in _MARKDOWN_MARKER_RES.values():
        if match := pattern.match(first):
            marker, top_indent = pattern, len(match.group(1))
            break
    else:
        return None

    items: list[list[str]] = []
    remainder = ""
    after_blank = False
    for index, line in enumerate(lines):
        match = marker.match(line)
        if match and len(match.group(1)) == top_indent:
            items.append([match.group(2)])
        elif items:
            if (
                after_blank
                and line.strip()
                and len(line) - len(line.lstrip()) <= top_indent
                and not any(pattern.match(line) for pattern in _MARKDOWN_MARKER_RES.values())
            ):
                remainder = "\n".join(lines[index:])
                break
            items[-1].append(line)
        after_blank = not line.strip()
    return [" ".join(" ".join(parts).split()) for parts in items if "".join(parts).strip()], remainder


def _extract_bulleted_texts(section: str) -> list[str]:
    """Split a Jira wiki section body into merged, whitespace-normalized bullet-item strings.

    Prefers Jira markers (`#` numbered, then `*` plain) so existing STRAT fixtures stay unchanged.
    Overflow markdown attachments keep `1.` / `-` after heading normalization; those are recognized
    only when the section body starts with the list (see `_split_markdown_list`). Falls back to
    blank-line paragraph splitting otherwise. Pass the section with its indentation intact
    (`extract_jira_section(..., keep_indent=True)`) so indented markdown lists split correctly.
    """
    stripped = section.strip()

    bullet_marker = None
    if re.search(r"(?m)^#\s+", stripped):
        bullet_marker = r"(?m)^#\s+"
    elif re.search(r"(?m)^\*\s+", stripped):
        bullet_marker = r"(?m)^\*\s+"

    if bullet_marker:
        # Split on the bullet marker directly so entries survive with no blank line between them.
        return [" ".join(item.split()) for item in re.split(bullet_marker, stripped)[1:] if item.strip()]

    merged = []
    if (markdown_list := _split_markdown_list(section)) is not None:
        merged, remainder = markdown_list
        stripped = remainder.strip()

    for para in re.split(r"\n\n+", stripped):
        if text := " ".join(para.split()):
            merged.append(text)
    return merged


def parse_acceptance_criteria(content: str) -> dict:
    """Extract acceptance criteria from STRAT content, folding in Testability-section edge cases.

    An optional `h3. Testability` section (exact `h3. Testability` or colon-qualified e.g.
    "h3. Testability: Additional Acceptance Criteria") holds numbered edge cases in the same
    `# *Title*: Given/When/Then` shape as the main list; these continue the numbering so
    downstream consumers (ac_count, ac_json, the `(AC: #N)` gate) treat them identically.
    Headings like `h3. Testability Concerns` or `h3. Testability Notes` (without a colon) are
    ignored. The main section is mandatory — Testability is not a fallback if it's absent. Items
    whose sentence exactly duplicates (case/whitespace-insensitive) one already present are
    skipped; semantic near-duplicates are not detected.
    """
    section = extract_jira_section(content, "h3. Acceptance Criteria", keep_indent=True)
    if section is None:
        heading = next((line for line in content.splitlines() if _STRATEGY_AC_HEADING_RE.match(line)), None)
        if heading is None:
            heading = next((line for line in content.splitlines() if _ADDITIONAL_AC_HEADING_RE.match(line)), None)
        section = extract_jira_section(content, heading, keep_indent=True) if heading is not None else None
    if section is None:
        section = extract_jira_section(content, "*Acceptance Criteria*", keep_indent=True)
    if section is None:
        return {"found": False, "count": 0, "acceptance_criteria": []}

    texts = _extract_bulleted_texts(section)

    testability_heading = None
    for line in content.splitlines():
        if _TESTABILITY_HEADING_RE.match(line):
            testability_heading = line
            break

    testability_section = (
        extract_jira_section(content, testability_heading, keep_indent=True)
        if testability_heading is not None
        else None
    )
    if testability_section:
        seen = {" ".join(_parse_bullet_item(text)["text"].split()).casefold() for text in texts}
        for raw in _extract_bulleted_texts(testability_section):
            item = _parse_bullet_item(raw)
            sentence = item["text"]
            normalized = " ".join(sentence.split()).casefold()
            if normalized in seen:
                continue
            seen.add(normalized)
            texts.append(f"{item['title']}: {sentence}" if item["title"] else sentence)

    criteria = [{"num": i + 1, "text": t} for i, t in enumerate(texts)]
    return {"found": True, "count": len(criteria), "acceptance_criteria": criteria}


def parse_nfr(content: str) -> dict:
    """Extract non-functional requirements from STRAT content."""
    section = extract_jira_section(content, "h3. Non-Functional Requirements")
    if section is None:
        return {"found": False, "requirements": []}

    nfr_re = re.compile(r"^\*\s+\*(?:([^*]+):\*|([^*]+)\*:)\s*(.+)")
    requirements = []
    for raw_line in section.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = nfr_re.match(line)
        category = (match.group(1) or match.group(2)).strip() if match else ""
        if category:
            requirements.append({"category": category, "text": match.group(3).strip()})
        elif requirements and not line.startswith("*"):
            # Merge wrapped continuation text, but not a new "*" bullet that failed nfr_re.
            requirements[-1]["text"] = f"{requirements[-1]['text']} {line}"

    return {"found": True, "requirements": requirements}


def gate_inputs(content: str) -> dict:
    """Derive the citation gate's deterministic inputs from STRAT content.

    Returns ``{"ac_count": int, "nfr_categories": [str, ...]}`` where ``ac_count`` is the
    acceptance-criteria count and ``nfr_categories`` is the order-preserving, de-duplicated list of
    NFR category names.  Downstream: ``parse_strat.py`` prints it as JSON; the shell iterates it
    with ``jq -r '.nfr_categories[]'`` and builds repeated ``--nfr-category`` flags for
    ``validate.py ac-citations``.
    """
    ac = parse_acceptance_criteria(content)
    nfr = parse_nfr(content)
    categories = list(dict.fromkeys(r["category"] for r in nfr["requirements"]))
    return {"ac_count": ac["count"], "nfr_categories": categories}


def workflow_inputs(content: str) -> dict:
    """Combine AC/NFR/out-of-scope parsing with gate_inputs for test-plan-create's Step 1.5: one
    call in place of four separate parse_strat.py subcommands plus inline jq/bash validation.

    Returns ``{"status": "no_acceptance_criteria", "ac_json": {...}}`` when the strategy has zero
    parseable acceptance criteria — a content problem the caller must handle explicitly (STOP and
    record a Rework verdict), not conflate with a parsing/execution failure. Otherwise returns
    ``{"status": "ok", "ac_json": ..., "nfr_json": ..., "oos_json": ..., "ac_count": ...,
    "nfr_categories": [...]}`` with ``nfr_json``/``oos_json`` preserving their own ``found`` flag
    (a strategy legitimately lacking either section is not an error).
    """
    ac_json = parse_acceptance_criteria(content)
    if not ac_json["found"] or ac_json["count"] == 0:
        return {"status": "no_acceptance_criteria", "ac_json": ac_json}

    inputs = gate_inputs(content)
    return {
        "status": "ok",
        "ac_json": ac_json,
        "nfr_json": parse_nfr(content),
        "oos_json": parse_out_of_scope(content),
        "ac_count": inputs["ac_count"],
        "nfr_categories": inputs["nfr_categories"],
    }


def _parse_bullet_item(text: str) -> dict:
    """Parse a single bullet item, extracting bold title if present."""
    bold_match = re.match(r"^\*([^*]+)\*\s*(.*)", text)
    if bold_match:
        title = bold_match.group(1).strip()
        rest = bold_match.group(2).strip()
        rest = rest.lstrip(":—–-").strip()
        return {"title": title, "text": rest}
    return {"title": "", "text": text}


def parse_out_of_scope(content: str) -> dict:
    """Extract out-of-scope items from STRAT content."""
    section = extract_jira_section(content, "h3. Out-of-Scope")
    if section is None:
        return {"found": False, "count": 0, "items": []}

    bullet_re = re.compile(r"^\*\s+(.+)")
    items = []
    for line in section.splitlines():
        bullet_match = bullet_re.match(line)
        if bullet_match:
            items.append(_parse_bullet_item(bullet_match.group(1).strip()))

    return {"found": True, "count": len(items), "items": items}
