# data_utils.py
import csv
from pathlib import Path

def _first_token(line: str) -> str:
    s = line.lstrip("\ufeff").strip()
    if not s:
        return ""
    return s.split(",", 1)[0].strip()

def looks_numeric_first_field(line: str) -> bool:
    first = _first_token(line)
    return first[:1].isdigit()

def find_data_header_index(lines):
    candidates = []
    for idx, line in enumerate(lines):
        first = _first_token(line).lower()
        if first == "id":
            candidates.append(idx)
    if not candidates:
        return None
    for idx in candidates:
        j = idx + 1
        while j < len(lines) and not lines[j].strip():
            j += 1
        if j < len(lines) and looks_numeric_first_field(lines[j]):
            return idx
    return candidates[-1]

def find_titles_header_index_before(lines, data_header_idx):
    if data_header_idx is None:
        return None
    for idx in range(data_header_idx - 1, -1, -1):
        first = _first_token(lines[idx]).lower()
        if first == "id":
            return idx
    return None

def parse_float(x):
    try:
        return float(str(x).strip())
    except Exception:
        return None

def norm_name(s: str) -> str:
    if s is None:
        return ""
    s = s.replace("\ufeff", "").strip().lower()
    s = s.replace(" ", "").replace("\t", "").replace("_", "")
    return s  # conservamos '+' (RF1D+)

def load_steps_from_file(path: Path):
    """
    Devuelve:
      headers_display : list[str]
      rows            : list[list[str]]
    """
    with path.open("r", encoding="utf-8", errors="ignore") as f:
        lines = f.read().splitlines()

    data_hdr_idx = find_data_header_index(lines)
    if data_hdr_idx is None:
        raise ValueError("No se encontró una cabecera de datos válida que inicie con 'id,'.")

    titles_hdr_idx = find_titles_header_index_before(lines, data_hdr_idx)
    if titles_hdr_idx is not None:
        titles_line = lines[titles_hdr_idx].lstrip("\ufeff").strip()
        headers_display = next(csv.reader([titles_line], skipinitialspace=True))
    else:
        titles_line = lines[data_hdr_idx].lstrip("\ufeff").strip()
        headers_display = next(csv.reader([titles_line], skipinitialspace=True))

    data_header_line = lines[data_hdr_idx].lstrip("\ufeff").strip()
    headers_parse = next(csv.reader([data_header_line], skipinitialspace=True))

    rows = []
    reader = csv.reader(lines[data_hdr_idx + 1:], skipinitialspace=True)
    for r in reader:
        if not r:
            continue
        try:
            _ = int(str(r[0]).strip())
        except Exception:
            continue
        if len(r) < len(headers_parse):
            r = r + [""] * (len(headers_parse) - len(r))
        elif len(r) > len(headers_parse):
            r = r[:len(headers_parse)]
        rows.append(r)

    if not rows:
        raise ValueError("No se detectaron filas de datos (steps) tras la cabecera de datos.")

    if len(headers_display) < len(headers_parse):
        headers_display = headers_display + [""] * (len(headers_parse) - len(headers_display))
    elif len(headers_display) > len(headers_parse):
        headers_display = headers_display[:len(headers_parse)]

    return headers_display, rows
