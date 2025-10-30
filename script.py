import pdfplumber
import re
import pandas as pd
import unicodedata
from pathlib import Path

# --- CONFIG ---
INPUT_FOLDER = Path("orders1")   # folder containing multiple PDF files
OUTPUT_FILE = "worship_schedule.csv"

# Define regex patterns for sections you want to capture
# Update SECTION_PATTERNS to make Prelude always empty
SECTION_PATTERNS = {
    "Reflection": r"Reflection(.*?)(Prelude|Call to Worship)",
    # Remove Prelude pattern as we want it empty
    "Call to Worship": r"Call to Worship(.*?)(Hymn|Prayer of Adoration)",
    "Prayer of Adoration": r"Prayer of Adoration(.*?)(New Testament Reading|Scripture)",
    "Prayer of Confession": r"Prayer of Confession(.*?)(Words of Assurance)",
    "Words of Assurance": r"Words of Assurance(.*?)(Hymn|Affirmation|Doxology)",
    "Affirmation of Faith": r"Affirmation of Faith(.*?)(Doxology|Prayer|Sermon)",
    "Benediction": r"Benediction\s*[—–-]\s*([^\n\r]+)",
}

# Hymn-specific patterns
# Update HYMN_PATTERNS to be simpler and more robust
# Update the Renewal pattern to better capture the full content
# Update HYMN_PATTERNS
HYMN_PATTERNS = {
    "Hymn/Psalm of Praise": r"(?:Hymn|Psalm|Song) of Praise\s*[-—–]?\s*([^\n]+)",
    "Hymn/Psalm of Renewal": r"(?:Hymn|Psalm|Song) of Renewal\s*(?:[—–-]\s*|[\r\n]+)(.*?)(?=(?:Affirmation|Scripture|Prayer|$))",
    "Hymn/Psalm of Response": r"(?:(?:Hymn|Psalm|Song) of Response|Final (?:Hymn|Song|Psalm))\s*[-—–]?\s*([^\n]+)",
    "Hymn/Psalm of Adoration": r"(?:Hymn|Psalm|Song) of Adoration\s*[-—–]?\s*([^\n]+)",
}

def clean_hymn_title(raw: str) -> str:
    """Clean hymn titles: strip junk, stop at delimiters, trim word count."""
    if not raw:
        return ""
    
    # First normalize unicode characters
    raw = unicodedata.normalize('NFKD', raw)
    raw = raw.encode('ascii', 'ignore').decode('ascii')
    
    # Remove common prefixes first
    prefixes = ["In singing we", "Following our", "standing", "Standing"]
    for prefix in prefixes:
        if prefix.lower() in raw.lower():
            parts = re.split(prefix, raw, flags=re.IGNORECASE, maxsplit=1)
            if len(parts) > 1:
                raw = parts[1].strip()
            else:
                raw = parts[0].strip()
    
    # Split at newline
    raw = raw.split('\n')[0].strip()
    
    # If it starts with "Psalm", treat it specially
    if raw.lower().startswith('psalm'):
        psalm_match = re.search(r'(psalm\s+\d+(?::\d+(?:-\d+)?)?(?:[;,]\s*\d+(?:-\d+)?)*)', raw, re.IGNORECASE)
        if psalm_match:
            return re.sub(r'\s+', ' ', psalm_match.group(1)).strip()
    
    # For regular hymns or songs with psalm references, preserve more characters
    raw = re.sub(r'[^\w\s\'-(),;:]', ' ', raw)  # Keep more punctuation
    raw = re.sub(r'\s+', ' ', raw)
    
    return raw.strip() if raw.strip() else raw  # Return original if cleaning results in empty string



def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extract all text from a PDF file and normalize it."""
    text = ""
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text += page_text + "\n"

    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u200B\u200C\u200D\uFEFF\u00A0]", " ", text)
    text = re.sub(r"[ ]{2,}", " ", text)
    return text


def extract_reflection_names(reflection_text: str) -> str:
    """
    Extract just the reflection author names (lines that begin with —).
    Example:
      "...text...\n— Benjamin Myers\n...text...\n— Augustine"
      -> "Benjamin Myers; Augustine"
    """
    names = []

    # Look for lines that start with — followed by a name
    for match in re.finditer(r"^\s*[—–-]\s*(.+)$", reflection_text, re.MULTILINE):
        name = match.group(1).strip()
        # Drop any trailing hymn info (composer, years, etc.)
        name = re.sub(r",?\s*\d{3,4}$", "", name)
        names.append(name)

    return "; ".join(names)



def extract_call_to_worship(call_text: str) -> str:
    match = re.search(r"Call to Worship\s*[—–-]\s*(?:from\s*)?(.+)", call_text, re.IGNORECASE)
    return match.group(1).strip() if match else call_text.strip()


def extract_word_assurance(assurance_text: str) -> str:
    match = re.search(r"Words of Assurance\s*[—–-]\s*(.+?)(?:\n|$)", assurance_text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def affirmation(affirmation_text: str) -> str:
    match = re.search(r"Affirmation of Faith\s*[—–-]\s*(.+?)(?:\n|$)", affirmation_text, re.IGNORECASE)
    return match.group(1).strip() if match else ""


def extract_scripture_readings(text: str):
    readings = []
    for m in re.finditer(r"(New Testament Reading|Old Testament Reading)\s*[—–-]?", text, re.IGNORECASE):
        start = m.end()
        snippet = text[start:start + 300].replace("\n", " ").strip()
        ref_match = re.search(
            r"([1-3]?\s?[A-Za-z]+(?:\s+[A-Za-z]+)?\s*\d+(?::\d+(?:-\d+)?)?(?:,\s*\d+)*)",
            snippet,
        )
        if ref_match:
            readings.append(ref_match.group(1).strip())
        else:
            fallback = snippet.split(".")[0].split(",")[0].strip()
            readings.append(fallback)
    return readings


def extract_doxologies(pdf_path: Path, full_text: str):
    """Hybrid: hymn-style (first phrase) + scripture-style (reference only)."""
    dox_list = []

    # --- Part A: hymn-style ---
    found_hymn = False
    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page in pdf.pages:
                words = page.extract_words()
                if not words:
                    continue

                page_width = getattr(page, "width", None) or 1000
                cutoff = page_width * 0.65

                lines_by_y = {}
                for w in words:
                    if float(w.get("x0", 0)) > cutoff:
                        continue
                    y = round(float(w.get("top", 0)))
                    lines_by_y.setdefault(y, []).append(w)

                lines = []
                for y in sorted(lines_by_y.keys()):
                    line_text = " ".join(w["text"] for w in sorted(lines_by_y[y], key=lambda ww: ww["x0"]))
                    lines.append(line_text.strip())

                for i, line in enumerate(lines):
                    if re.fullmatch(r"Doxology", line, re.IGNORECASE):
                        j = i + 1
                        while j < len(lines) and not lines[j].strip():
                            j += 1
                        if j < len(lines):
                            candidate = lines[j].strip()
                            m = re.match(r"(.+?[;:.])", candidate)
                            dox_list.append(m.group(1).strip() if m else " ".join(candidate.split()[:10]))
                            found_hymn = True
                            break
                if found_hymn:
                    break
    except Exception:
        pass

    # --- Part B: scripture-style ---
    for m in re.finditer(r"Doxology\s*[—–-]\s*([^\n\r]+)", full_text, re.IGNORECASE):
        ref = m.group(1).strip()
        ref = re.split(r"Leader:|All:|\n", ref)[0].strip()
        ref = re.sub(r"[.,;:\s]+$", "", ref)
        ref = ref.replace("Â", "").strip()
        if not any(ref.lower() == existing.lower() for existing in dox_list):
            dox_list.append(ref)
        if len(dox_list) >= 2:
            break

    return dox_list


def extract_sections(text: str, patterns: dict, hymn_patterns: dict, pdf_path: Path = None):
    results = {}

    for section, pattern in patterns.items():
        matches = list(re.finditer(pattern, text, re.DOTALL | re.IGNORECASE))
        if matches:
            for idx, match in enumerate(matches, start=1):
                content = match.group(1).strip()
                if section == "Reflection":
                    value = extract_reflection_names(content)
                elif section == "Call to Worship":
                    value = extract_call_to_worship(match.group(0))
                elif section == "Words of Assurance":
                    value = extract_word_assurance(match.group(0))
                elif section == "Affirmation of Faith":
                    value = affirmation(match.group(0))
                else:
                    value = content
                results[f"{section} {idx}"] = value
        else:
            results[f"{section} 1"] = ""

    # Always set Prelude to empty
    results["Prelude 1"] = ""

    results["Prayer of Confession 1"] = ""
    results["Prayer of Adoration 1"] = ""

    scripture_readings = extract_scripture_readings(text)
    for idx, reading in enumerate(scripture_readings, start=1):
        results[f"Scripture Reading {idx}"] = reading

    if pdf_path is not None:
        dox_list = extract_doxologies(pdf_path, text)
    else:
        dox_list = []
    for j, dox in enumerate(dox_list, start=1):
        results[f"Doxology {j}"] = dox

    # Debug hymn extraction
    print("\nProcessing hymns for:", pdf_path)
    for hymn_section, hymn_pattern in hymn_patterns.items():
        match = re.search(hymn_pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            raw_match = match.group(1).strip()
            print(f"\nFound {hymn_section}:")
            print("Raw match:", raw_match)
            cleaned = clean_hymn_title(raw_match)
            print("Cleaned:", cleaned)
            results[hymn_section] = cleaned
        else:
            print(f"\nNo match found for {hymn_section}")
            results[hymn_section] = ""


    benediction_match = re.search(patterns["Benediction"], text, re.IGNORECASE)
    if benediction_match:
        results["Doxology 2"] = benediction_match.group(1).strip()

    return results


def main():
    all_data = []

    for pdf_file in INPUT_FOLDER.glob("*.pdf"):
        text = extract_text_from_pdf(pdf_file)
        data = extract_sections(text, SECTION_PATTERNS, HYMN_PATTERNS, pdf_file)

        # Date from text
        match = re.search(r"(\d{1,2}\s\w+\s\d{4})", text)
        data["Date"] = match.group(1) if match else ""
        data["File"] = pdf_file.name  # track source file

        all_data.append(data)

    # Save combined results with specific column order
    df = pd.DataFrame(all_data)
    
    # Define the desired column order
    column_order = [
        "Date",
        "Reflection 1",
        "Prelude 1",
        "Call to Worship 1",
        "Hymn/Psalm of Praise",
        "Prayer of Adoration 1",
        "Scripture Reading 1",
        "Prayer of Confession 1",
        "Words of Assurance 1",
        "Pastoral Prayer 1",
        "Hymn/Psalm of Renewal",
        "Affirmation of Faith 1",
        "Doxology 1",
        "Scripture Reading 2",
        "Hymn/Psalm of Response",
        "Benediction 1",
        "Doxology 2",
        #"Postlude 1",
        "File"
    ]
    
    # Ensure all columns exist (add empty ones if missing)
    for col in column_order:
        if col not in df.columns:
            df[col] = ""
    
    # Reorder columns
    df = df[column_order]
    
    df.to_csv(OUTPUT_FILE, index=False)
    print(f"✅ Extracted worship order from {len(all_data)} files saved to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
