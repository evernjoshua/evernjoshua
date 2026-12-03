#!/usr/bin/env python3
"""
excel_relink.py - change external workbook links in .xlsx / .xlsm / .xltx / .xltm / .xlsb
files without touching formulas and without re-saving the workbook through a library.

Why this approach is safe
-------------------------
In the Open XML format a formula such as
    ='C:\\Reports\\[Sales 2025.xlsx]Q1'!B4
is NOT stored with the path in it. The cell formula is stored as  [1]Q1!B4
where [1] points to xl/externalLinks/externalLink1.xml, and the real file path
lives in one place only:

    xl/externalLinks/_rels/externalLink1.xml.rels   ->  Target="file:///C:\\Reports\\Sales%202025.xlsx"

.xlsb (binary workbook) files use the same zip package: their formulas and link
parts are binary (externalLink1.bin), but the path is still kept only in the
plain-XML relationship file xl/externalLinks/_rels/externalLink1.bin.rels (the
binary part just stores the relationship ID). So .xlsb files are handled the
same way, with no binary records edited. As a safety net, the script also scans
the binary parts and warns if an old path appears in them anyway.

So this script:
  * opens the file as a zip archive (no openpyxl / pandas round-trip, which
    silently drops charts, pivot tables, slicers, images, VBA, etc.),
  * edits ONLY the Target attribute in those externalLink .rels files, as text
    (no XML re-serialisation, so namespaces and formatting are untouched),
  * copies every other part byte-for-byte with its original compression,
  * writes to a temp file, verifies it, keeps a .bak backup, then swaps it in.

Formulas, defined names, cached values and everything else stay exactly as they
were; Excel simply resolves [1] to the new path the next time links update.

Usage
-----
  List links:
      python excel_relink.py list Book.xlsx

  Replace text inside link paths (substring, case-insensitive by default):
      python excel_relink.py replace Book.xlsx "C:\\Old Folder" "D:\\New Folder"

  Several replacements from a CSV (columns: old,new):
      python excel_relink.py replace Book.xlsx --map mapping.csv

  Whole folder of workbooks, preview only:
      python excel_relink.py replace "C:\\Reports\\*.xlsx" "\\\\oldserver\\" "\\\\newserver\\" --dry-run

  Options: --dry-run  --case-sensitive  --no-backup  -o OUTPUT (single file only)

Limitations
-----------
  * .xls (Excel 97-2003) is not a zip package; open and re-save it as .xlsx
    or .xlsb first (or use Excel's Data > Edit Links).
  * Password-protected (encrypted) files must be decrypted first.
  * Hyperlinks (Insert > Link) are a different thing; they are not changed.
"""

from __future__ import annotations

import argparse
import copy
import csv
import glob
import os
import re
import shutil
import sys
import tempfile
import zipfile
from urllib.parse import quote, unquote

EXT_RELS_RE = re.compile(r"^xl/externalLinks/_rels/externalLink\d+\.(?:xml|bin)\.rels$", re.I)
# Matches one <Relationship .../> element and lets us find its Target attribute.
REL_ELEM_RE = re.compile(r"<(?:\w+:)?Relationship\b[^>]*>", re.S)
TARGET_ATTR_RE = re.compile(r'(\bTarget\s*=\s*)(["\'])(.*?)\2', re.S)
TYPE_ATTR_RE = re.compile(r'\bType\s*=\s*(["\'])(.*?)\1', re.S)

XML_ESCAPES = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&apos;": "'"}


def xml_unescape(s: str) -> str:
    return re.sub(r"&(amp|lt|gt|quot|apos);", lambda m: XML_ESCAPES[m.group(0)], s)


def xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def decode_target(raw: str) -> str:
    """Stored target -> human-readable path (XML-unescaped, %20 -> space)."""
    return unquote(xml_unescape(raw))


def encode_target(path: str, like_raw: str) -> str:
    """Human-readable path -> stored form, matching the style of the original."""
    # Excel percent-encodes spaces etc. in targets; keep doing so if the original did,
    # but never encode path separators, drive colons or the file:/// scheme.
    if "%" in like_raw or like_raw.lower().startswith("file:"):
        path = quote(path, safe="/\\:._-~()!$'*+,;=@[]{}#&^`")
    return xml_escape(path)


def is_external_link_rel(elem: str) -> bool:
    m = TYPE_ATTR_RE.search(elem)
    if not m:
        return False
    t = m.group(2).lower()
    return "externallinkpath" in t or "xlpathmissing" in t


def apply_replacements(path: str, mapping: list[tuple[str, str]], case_sensitive: bool) -> str:
    for old, new in mapping:
        flags = 0 if case_sensitive else re.I
        path = re.sub(re.escape(old), lambda _m, n=new: n, path, flags=flags)
    return path


def rewrite_rels(xml: str, mapping, case_sensitive) -> tuple[str, list[tuple[str, str]]]:
    """Return (new_xml, [(old_path, new_path), ...]) changing only Target attributes."""
    changes = []

    def fix_elem(m: re.Match) -> str:
        elem = m.group(0)
        if not is_external_link_rel(elem):
            return elem
        tm = TARGET_ATTR_RE.search(elem)
        if not tm:
            return elem
        raw = tm.group(3)
        old_path = decode_target(raw)
        new_path = apply_replacements(old_path, mapping, case_sensitive)
        if new_path == old_path:
            return elem
        changes.append((old_path, new_path))
        new_raw = encode_target(new_path, raw)
        return elem[: tm.start(3)] + new_raw + elem[tm.end(3):]

    return REL_ELEM_RE.sub(fix_elem, xml), changes


def list_links(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    out = []
    for name in zf.namelist():
        if EXT_RELS_RE.match(name):
            xml = zf.read(name).decode("utf-8")
            for elem in REL_ELEM_RE.findall(xml):
                if is_external_link_rel(elem):
                    tm = TARGET_ATTR_RE.search(elem)
                    if tm:
                        out.append((name, decode_target(tm.group(3))))
    return out


def check_is_ooxml(path: str) -> None:
    if not zipfile.is_zipfile(path):
        raise ValueError(
            "not a zip-based Excel file (.xls or an encrypted workbook?). "
            "Re-save it as .xlsx/.xlsm/.xlsb first."
        )


def find_paths_in_binary_parts(zf: zipfile.ZipFile, mapping, case_sensitive) -> list[str]:
    """Report binary parts (.bin) that contain an old path as text.

    Excel normally keeps external paths only in the .rels files, so this should find
    nothing; if it does, those copies are left untouched and the user is warned.
    Strings in .xlsb records are UTF-16LE, so the search decodes with that.
    """
    hits = []
    for name in zf.namelist():
        if not name.lower().endswith(".bin") or name.lower().endswith("vbaproject.bin"):
            continue
        data = zf.read(name)
        texts = [data[i:].decode("utf-16-le", errors="ignore") for i in (0, 1)]
        for old, _new in mapping:
            needle = old if case_sensitive else old.lower()
            if any(needle in (t if case_sensitive else t.lower()) for t in texts):
                hits.append(f"{name} contains '{old}' inside binary data (not changed)")
    return hits


def relink_file(src: str, mapping, case_sensitive=False, dry_run=False,
                backup=True, output: str | None = None) -> list[tuple[str, str, str]]:
    check_is_ooxml(src)
    all_changes = []
    new_parts: dict[str, bytes] = {}

    with zipfile.ZipFile(src) as zin:
        bad = zin.testzip()
        if bad:
            raise ValueError(f"source archive is already damaged (bad member: {bad})")
        for name in zin.namelist():
            if not EXT_RELS_RE.match(name):
                continue
            data = zin.read(name)
            # Keep a BOM if present; rels files are UTF-8 per the spec.
            bom = b"\xef\xbb\xbf" if data.startswith(b"\xef\xbb\xbf") else b""
            text = data[len(bom):].decode("utf-8")
            new_text, changes = rewrite_rels(text, mapping, case_sensitive)
            if changes:
                new_parts[name] = bom + new_text.encode("utf-8")
                all_changes += [(name, o, n) for o, n in changes]

        if src.lower().endswith(".xlsb"):
            for warning in find_paths_in_binary_parts(zin, mapping, case_sensitive):
                print(f"  WARNING: {warning}", file=sys.stderr)

        if dry_run or not new_parts:
            return all_changes

        dest = output or src
        dest_dir = os.path.dirname(os.path.abspath(dest)) or "."
        fd, tmp = tempfile.mkstemp(suffix=os.path.splitext(dest)[1], dir=dest_dir)
        os.close(fd)
        try:
            with zipfile.ZipFile(tmp, "w") as zout:
                # Same order, same per-entry metadata and compression as the original.
                for orig in zin.infolist():
                    # Copy the ZipInfo: zipfile mutates offsets/sizes on the object it writes.
                    info = copy.copy(orig)
                    if info.filename in new_parts:
                        zout.writestr(info, new_parts[info.filename],
                                      compress_type=info.compress_type)
                    else:
                        # Byte-for-byte copy of the decompressed content with identical ZipInfo.
                        with zin.open(orig) as fsrc, zout.open(info, "w") as fdst:
                            shutil.copyfileobj(fsrc, fdst, 1024 * 1024)
            verify(tmp, zin, new_parts)
        except Exception:
            os.remove(tmp)
            raise

    if backup and dest == src:
        shutil.copy2(src, src + ".bak")
    shutil.copystat(src, tmp)
    os.replace(tmp, dest)  # atomic on the same filesystem
    return all_changes


def verify(new_path: str, original: zipfile.ZipFile, new_parts: dict[str, bytes]) -> None:
    """Make sure the new archive is intact and differs only where intended."""
    with zipfile.ZipFile(new_path) as znew:
        if znew.testzip() is not None:
            raise RuntimeError("verification failed: output archive has a bad CRC")
        if znew.namelist() != original.namelist():
            raise RuntimeError("verification failed: part list changed")
        for name in original.namelist():
            expected = new_parts.get(name)
            got = znew.read(name)
            if expected is None:
                if got != original.read(name):
                    raise RuntimeError(f"verification failed: {name} changed unexpectedly")
            elif got != expected:
                raise RuntimeError(f"verification failed: {name} not written correctly")
        # Edited parts must still be well-formed XML.
        import xml.dom.minidom
        for name in new_parts:
            xml.dom.minidom.parseString(znew.read(name))


def load_mapping(args) -> list[tuple[str, str]]:
    mapping = []
    if args.map:
        with open(args.map, newline="", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if len(row) >= 2 and row[0] and row[0].strip().lower() != "old":
                    mapping.append((row[0], row[1]))
    if args.old is not None:
        if args.new is None:
            sys.exit("error: give both OLD and NEW, or use --map")
        mapping.append((args.old, args.new))
    if not mapping:
        sys.exit("error: nothing to replace (give OLD NEW or --map)")
    return mapping


def expand(patterns: list[str]) -> list[str]:
    files = []
    for p in patterns:
        hits = glob.glob(p)
        files += hits if hits else [p]
    # Skip Excel lock files (~$Book.xlsx) and our own backups.
    return [f for f in files if not os.path.basename(f).startswith("~$") and not f.endswith(".bak")]


def main() -> int:
    ap = argparse.ArgumentParser(description="Change external links in Excel files safely.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="show external links")
    p_list.add_argument("files", nargs="+")

    p_rep = sub.add_parser("replace", help="replace text in external link paths")
    p_rep.add_argument("file", help="workbook path or glob pattern")
    p_rep.add_argument("old", nargs="?")
    p_rep.add_argument("new", nargs="?")
    p_rep.add_argument("--map", help="CSV file with old,new rows")
    p_rep.add_argument("--dry-run", action="store_true", help="show changes, write nothing")
    p_rep.add_argument("--case-sensitive", action="store_true")
    p_rep.add_argument("--no-backup", action="store_true", help="don't write FILE.bak")
    p_rep.add_argument("-o", "--output", help="write to this file instead of in place")

    args = ap.parse_args()
    rc = 0

    if args.cmd == "list":
        for f in expand(args.files):
            try:
                check_is_ooxml(f)
                with zipfile.ZipFile(f) as zf:
                    links = list_links(zf)
                print(f"{f}: {len(links)} external link(s)")
                for part, target in links:
                    print(f"  [{re.search(r'(\d+)', os.path.basename(part)).group(1)}] {target}")
            except Exception as e:
                print(f"{f}: ERROR {e}", file=sys.stderr)
                rc = 1
        return rc

    mapping = load_mapping(args)
    files = expand([args.file])
    if args.output and len(files) != 1:
        sys.exit("error: -o/--output only works with a single input file")

    for f in files:
        try:
            changes = relink_file(f, mapping, args.case_sensitive, args.dry_run,
                                  not args.no_backup, args.output)
            tag = "would change" if args.dry_run else "changed"
            print(f"{f}: {tag} {len(changes)} link(s)")
            for _part, old, new in changes:
                print(f"    {old}\n --> {new}")
        except PermissionError:
            print(f"{f}: ERROR file is in use - close it in Excel and retry", file=sys.stderr)
            rc = 1
        except Exception as e:
            print(f"{f}: ERROR {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
