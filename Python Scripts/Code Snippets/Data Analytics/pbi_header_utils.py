# pbi_header_utils.py
import re
import unicodedata
import pandas as pd
from typing import Dict, Tuple, Literal, Optional

CaseStyle = Literal["as_is", "snake", "lower", "upper", "title"]

def _normalize_name(name: str, style: CaseStyle = "snake") -> str:
    # Strip accents (normalize unicode)
    name = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii")
    name = name.strip()

    if style == "as_is":
        return name

    if style == "snake":
        # Replace non-alnum with underscores; collapse repeats; lowercase
        name = re.sub(r"[^0-9a-zA-Z]+", "_", name)
        name = re.sub(r"_+", "_", name).strip("_").lower()
        return name

    if style == "lower":
        return name.lower()

    if style == "upper":
        return name.upper()

    if style == "title":
        return name.title()

    return name  # fallback

def _dedupe_preserve_order(names):
    seen = {}
    out = []
    for n in names:
        base = n
        if base not in seen:
            seen[base] = 1
            out.append(base)
        else:
            seen[base] += 1
            out.append(f"{base}_{seen[base]}")
    return out

def _apply_custom_replacements(s: str, replacements: Dict[str, str]) -> str:
    """
    Apply literal substring replacements in order of descending key length
    to avoid partial overlaps.
    """
    out = s
    # Longer keys first to avoid chopping substrings
    for old in sorted(replacements.keys(), key=len, reverse=True):
        new = replacements[old]
        out = out.replace(old, new)
    return out

def _collapse_acronym_punct(s: str) -> str:
    """
    Collapse punctuation *inside* ALL-CAPS acronym-like tokens:
      'P&L' -> 'PL', 'R&D' -> 'RD', 'O/S' -> 'OS'
    Leaves normal words alone.
    """
    def fix_token(tok: str) -> str:
        # Treat tokens with >=2 uppercase letters as acronyms
        if re.fullmatch(r"[A-Z][A-Z/&\-.]*[A-Z]", tok):
            return re.sub(r"[&/.\-]+", "", tok)
        return tok

    # Split conservatively on whitespace to preserve spaces/phrases
    parts = re.split(r"(\s+)", s)
    for i, p in enumerate(parts):
        if not p.strip():
            continue
        # Further split tokens by parentheses to preserve them
        inner = re.split(r"([()])", p)
        inner = [fix_token(x) if x not in ("(", ")") else x for x in inner]
        parts[i] = "".join(inner)
    return "".join(parts)

def clean_pbi_headers(
    df: pd.DataFrame,
    *,
    use_bracket_text: bool = True,
    case: CaseStyle = "snake",
    keep_unbracketed: bool = True,
    include_table_as_prefix: bool = False,
    dedupe: bool = True,
    # NEW: post-processing controls
    custom_replacements: Optional[Dict[str, str]] = None,
    collapse_acronym_punct: bool = False,
    # NEW: hard overrides (old header -> new header), applied last
    overrides: Optional[Dict[str, str]] = None,
) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """
    Transform Power BI-style headers.

    NEW:
      - custom_replacements: literal substring replacements (e.g., {'/':'', '&':''})
      - collapse_acronym_punct: if True, 'P&L' -> 'PL', 'R&D' -> 'RD', etc.
      - overrides: exact old->new column name mapping applied at the end.

    Returns: (df_renamed, mapping {old: new})
    """
    original = list(df.columns)
    transformed = []

    for col in original:
        s = str(col)

        table = None
        bracket_text = None

        # Capture Table[Column] whole-string pattern
        m = re.match(r"^\s*([^[]+)\[([^][]+)\]\s*$", s)
        if m:
            table = m.group(1).strip()
            bracket_text = m.group(2).strip()
        else:
            # Fallback: any trailing [Column]
            m2 = re.search(r"\[([^][]+)\]\s*$", s)
            if m2:
                bracket_text = m2.group(1).strip()

        # Base choice
        if use_bracket_text and bracket_text:
            new = f"{table} {bracket_text}" if include_table_as_prefix and table else bracket_text
        else:
            new = s if keep_unbracketed else s

        # --- NEW: custom replacements and acronym cleanup BEFORE case normalization
        if custom_replacements:
            new = _apply_custom_replacements(new, custom_replacements)

        if collapse_acronym_punct:
            new = _collapse_acronym_punct(new)

        # Case normalization (choose 'as_is' to keep spaces/human casing)
        new = _normalize_name(new, style=case)

        transformed.append(new)

    # Dedupe if needed
    if dedupe:
        transformed = _dedupe_preserve_order(transformed)

    # Build mapping
    mapping = dict(zip(original, transformed))

    # --- NEW: apply hard overrides at the end (exact old -> exact new)
    if overrides:
        for old_name, forced_new in overrides.items():
            if old_name in mapping:
                mapping[old_name] = forced_new

    # Apply final mapping
    out = df.copy()
    out.columns = [mapping[c] for c in original]
    return out, mapping