#!/usr/bin/env python3
# -*- coding: utf-8 -*-

import argparse
import os
import re
import shutil
from pathlib import Path
from typing import Callable, Optional, Tuple

from astropy.io import fits

# --------- macOS / system junk filters ----------
IGNORE_NAMES = {".DS_Store"}
IGNORE_PREFIXES = ("._",)  # AppleDouble sidecar files


def should_ignore(p: Path) -> bool:
    n = p.name
    if n in IGNORE_NAMES:
        return True
    return any(n.startswith(pref) for pref in IGNORE_PREFIXES)


# --------- FITS extensions (including compressed) ----------
FITS_EXTS = (
    ".fits", ".fit", ".fts",
    ".fits.gz", ".fit.gz", ".fts.gz",
    ".fits.fz", ".fit.fz", ".fts.fz",
)


def is_fits_file(p: Path) -> bool:
    name = p.name.lower()
    return any(name.endswith(ext) for ext in FITS_EXTS)


def to_halfwidth(s: str) -> str:
    """
    Convert full-width forms to half-width (ASCII-like):
    - U+3000 IDEOGRAPHIC SPACE -> ' '
    - U+FF01..U+FF5E -> subtract 0xFEE0
      e.g. '＿'(U+FF3F) -> '_'(U+005F)
    """
    out = []
    for ch in s:
        code = ord(ch)
        if code == 0x3000:
            out.append(" ")
        elif 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def remove_controls(s: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", s)


def remove_all_whitespace(s: str) -> str:
    # robust for NBSP/zero-width/etc.
    s = "".join(ch for ch in s if not ch.isspace())
    s = s.replace("\u200b", "").replace("\ufeff", "")
    return s


def remove_illegal_path_chars(s: str) -> str:
    # delete forbidden path chars: <>:"/\|?*
    return re.sub(r'[<>:"/\\|?*]+', "", s)


def safe_unicode_folder_name(raw: str | None, max_len: int = 120) -> str:
    """
    Keep Unicode; fullwidth->halfwidth; remove all whitespace; remove control chars;
    delete illegal path chars; keep '_' as-is; avoid trailing dot/space; length limit.
    """
    if raw is None:
        return "UNKNOWN"

    s = to_halfwidth(str(raw)).strip()
    if not s:
        return "UNKNOWN"

    s = remove_controls(s)
    s = remove_all_whitespace(s)
    s = remove_illegal_path_chars(s)
    s = s.rstrip(" .")
    if not s:
        return "UNKNOWN"

    if len(s) > max_len:
        s = s[:max_len].rstrip(" .")

    return s or "UNKNOWN"


def parse_object_mosaic(raw_object: str | None) -> Tuple[str, Optional[int], str]:
    """
    Return (base_object, tile_index, normalized_for_parse)

    Supports mosaic separators:
      - __<digits>  (two or more underscores)
      - ??<digits>  (two or more question marks)  <-- your case

    IMPORTANT: Do NOT remove illegal path chars before parsing,
    because '?' may be used as mosaic separator.
    """
    if raw_object is None:
        return ("UNKNOWN", None, "UNKNOWN")

    s = to_halfwidth(str(raw_object)).strip()
    if not s:
        return ("UNKNOWN", None, "")

    s = remove_controls(s)

    # Keep separators, normalize whitespace for parsing
    s = re.sub(r"\s+", " ", s).strip()
    normalized_for_parse = s

    patterns = [
        r"^(?P<base>.*?)(?:\s*_{2,}\s*)(?P<tile>\d+)\s*$",   # __4
        r"^(?P<base>.*?)(?:\s*\?{2,}\s*)(?P<tile>\d+)\s*$",  # ??4
    ]

    for pat in patterns:
        m = re.match(pat, s)
        if m:
            base = (m.group("base") or "").strip()
            tile = int(m.group("tile"))
            if not base:
                base = "UNKNOWN"
            return (base, tile, normalized_for_parse)

    return (normalized_for_parse, None, normalized_for_parse)


def read_target_from_header(fits_path: Path, preferred_key: str | None) -> str:
    fallback_keys = ["OBJECT", "OBJNAME", "TARGNAME", "TARGET", "FIELD", "NAME"]
    keys: list[str] = []
    if preferred_key:
        keys.append(preferred_key.upper())
    keys.extend([k for k in fallback_keys if k not in keys])

    try:
        with fits.open(fits_path, memmap=False) as hdul:
            hdr = hdul[0].header

        for k in keys:
            if k in hdr:
                v = hdr.get(k)
                if v is None:
                    continue
                v = str(v).strip()
                if v and v.upper() not in {"UNKNOWN", "N/A", "NONE", "NULL"}:
                    return v

        return "UNKNOWN"
    except Exception:
        return "UNREADABLE"


def is_relative_to_path(path: Path, base: Path) -> bool:
    try:
        path.relative_to(base)
        return True
    except ValueError:
        return False


def collect_fits_files(src: Path, recursive: bool, exclude_dir: Path | None = None) -> list[Path]:
    out: list[Path] = []

    if recursive:
        for root, dirnames, filenames in os.walk(src):
            root_path = Path(root)
            dirnames[:] = [
                d for d in dirnames
                if not should_ignore(root_path / d)
                and not (exclude_dir is not None and is_relative_to_path(root_path / d, exclude_dir))
            ]
            for name in filenames:
                p = root_path / name
                if should_ignore(p):
                    continue
                if not is_fits_file(p):
                    continue
                out.append(p)
        return out

    for p in src.iterdir():
        if not p.is_file():
            continue
        if should_ignore(p):
            continue
        if not is_fits_file(p):
            continue
        out.append(p)
    return out


def resolve_dest_path_keep_name(
    dest_dir: Path,
    filename: str,
    on_conflict: str,
    planned_paths: set[Path] | None = None,
) -> Path:
    """
    Always keep filename unchanged.
    Conflict policy:
      - subdir: put into dest_dir/dup/001/filename, dest_dir/dup/002/filename, ...
      - skip:   return the original path (caller will skip if exists)
      - overwrite: return the original path (caller will overwrite)
      - error:  raise
    """
    dest_path = dest_dir / filename
    if planned_paths is None:
        planned_paths = set()

    if not dest_path.exists() and dest_path not in planned_paths:
        return dest_path

    if on_conflict == "skip":
        return dest_path

    if on_conflict == "overwrite":
        return dest_path

    if on_conflict == "error":
        raise FileExistsError(f"Destination exists: {dest_path}")

    if on_conflict == "subdir":
        dup_root = dest_dir / "dup"
        # Find first non-existing slot
        for i in range(1, 10000):
            sub = dup_root / f"{i:03d}"
            candidate = sub / filename
            if not candidate.exists() and candidate not in planned_paths:
                return candidate
        raise RuntimeError(f"Too many duplicates for {filename} under {dup_root}")

    raise ValueError(f"Unknown on_conflict: {on_conflict}")


def organize(
    src: Path,
    dst: Path,
    recursive: bool,
    mode: str,
    keyword: str | None,
    dry_run: bool,
    keep_structure: bool,
    debug_object: bool,
    on_conflict: str,
    log: Callable[[str], None] | None = None,
    progress: Callable[[int, int], None] | None = None,
    stop_requested: Callable[[], bool] | None = None,
) -> dict[str, int | bool]:
    if log is None:
        log = print
    if progress is None:
        progress = lambda _done, _total: None
    if stop_requested is None:
        stop_requested = lambda: False

    src = src.resolve()
    dst = dst.resolve()

    if not src.exists() or not src.is_dir():
        raise SystemExit(f"Source folder not found: {src}")

    exclude_dir = dst if recursive and dst != src and is_relative_to_path(dst, src) else None
    if not dry_run:
        dst.mkdir(parents=True, exist_ok=True)

    files = collect_fits_files(src, recursive, exclude_dir=exclude_dir)
    total = len(files)

    log(f"Found {total} FITS files under: {src}")
    log(f"Output root: {dst}")
    log(f"Mode: {mode} | Recursive: {recursive} | Keyword: {keyword or 'AUTO'} | Dry-run: {dry_run} | on-conflict: {on_conflict}")
    if exclude_dir is not None:
        log(f"Excluded output folder from recursive scan: {exclude_dir}")
    if keep_structure:
        log("Keep-structure: ON (preserve relative folders under each target folder)")
    if debug_object:
        log("Debug-object: ON (print raw OBJECT + parse details)")

    processed = 0
    skipped = 0
    cancelled = False
    planned_paths: set[Path] = set()
    progress(0, total)

    for f in files:
        if stop_requested():
            cancelled = True
            log("Cancelled by user.")
            break

        raw_obj = read_target_from_header(f, keyword)
        base_obj, tile, normalized = parse_object_mosaic(raw_obj)
        target_name = safe_unicode_folder_name(base_obj)

        target_dir = dst / target_name
        if tile is not None:
            target_dir = target_dir / "mosaic" / f"tile_{tile}"

        if keep_structure:
            rel_parent = f.parent.relative_to(src)
            target_dir = target_dir / rel_parent

        # Resolve destination path WITHOUT changing filename
        dest_path = resolve_dest_path_keep_name(target_dir, f.name, on_conflict, planned_paths)

        rel_dir = target_dir.relative_to(dst)
        rel_final_dir = dest_path.parent.relative_to(dst)
        destination_taken = dest_path.exists() or dest_path in planned_paths

        if debug_object:
            log("----")
            log(f"FILE: {f}")
            log(f"OBJECT_RAW: {raw_obj!r}")
            log(f"OBJECT_HALF: {to_halfwidth(str(raw_obj))!r}")
            log(f"OBJECT_NORM_FOR_PARSE: {normalized!r}")
            log(f"PARSED: base_obj={base_obj!r}, tile={tile!r}")
            log(f"TARGET_DIRNAME: {target_name!r}")
            log(f"OUTPUT_REL_DIR: {str(rel_dir)}")
            if destination_taken:
                log(f"CONFLICT: destination taken -> on_conflict={on_conflict} -> final_dir={rel_final_dir}")

        # Conflict behavior handling
        if destination_taken:
            if on_conflict == "skip":
                skipped += 1
                progress(processed + skipped, total)
                continue
            if on_conflict == "error":
                raise FileExistsError(f"Destination exists: {dest_path}")
            # overwrite/subdir: proceed

        log(f"[{rel_final_dir}] {f} -> {dest_path}")

        if dry_run:
            planned_paths.add(dest_path)
            processed += 1
            progress(processed + skipped, total)
            continue

        # Ensure destination directory exists
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        if mode == "move":
            if on_conflict == "overwrite" and dest_path.exists():
                dest_path.unlink()
            shutil.move(str(f), str(dest_path))
        elif mode == "copy":
            if on_conflict == "overwrite" and dest_path.exists():
                dest_path.unlink()
            shutil.copy2(str(f), str(dest_path))
        else:
            raise SystemExit(f"Unknown mode: {mode}")

        planned_paths.add(dest_path)
        processed += 1
        progress(processed + skipped, total)

    log(f"Done. Processed: {processed}, Skipped: {skipped}")
    return {
        "total": total,
        "processed": processed,
        "skipped": skipped,
        "cancelled": cancelled,
    }


def main():
    ap = argparse.ArgumentParser(
        description="Organize FITS by OBJECT; mosaic pattern '__<n>' or '??<n>' goes into <target>/mosaic/tile_<n>/; filenames never change."
    )
    ap.add_argument("src", help="Source folder containing FITS files")
    ap.add_argument("--dst", default=None, help="Destination root folder (default: <src>/organized)")
    ap.add_argument("--recursive", action="store_true", help="Scan subfolders recursively")
    ap.add_argument("--mode", choices=["move", "copy"], default="move", help="Move or copy files (default: move)")
    ap.add_argument("--keyword", default="OBJECT",
                    help="Header keyword to group by (default: OBJECT). Use AUTO to try common keys.")
    ap.add_argument("--dry-run", action="store_true", help="Only print actions, do not move/copy")
    ap.add_argument("--keep-structure", action="store_true", help="Preserve original relative folder structure")
    ap.add_argument("--debug-object", action="store_true", help="Print raw OBJECT and mosaic parsing details")
    ap.add_argument("--on-conflict", choices=["subdir", "skip", "overwrite", "error"],
                    default="subdir",
                    help="When dest filename exists: subdir keeps name and moves into dup/###/; skip/overwrite/error. Default: subdir")

    args = ap.parse_args()

    src = Path(args.src)
    dst = Path(args.dst) if args.dst else (src / "organized")
    keyword = None if (args.keyword or "").upper() == "AUTO" else args.keyword

    organize(
        src=src,
        dst=dst,
        recursive=args.recursive,
        mode=args.mode,
        keyword=keyword,
        dry_run=args.dry_run,
        keep_structure=args.keep_structure,
        debug_object=args.debug_object,
        on_conflict=args.on_conflict,
    )


if __name__ == "__main__":
    main()
