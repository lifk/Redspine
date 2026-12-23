#!/usr/bin/env python3
"""Generate deterministic fixtures for the A1 mock E2E (results list + single-epub zip)."""
import os
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(ROOT, "fixtures")
os.makedirs(FIX, exist_ok=True)

results = (
    "!bookserver Author One - Dune.epub ::INFO:: 12345\n"
    "!bookserver %hash42% Author Two - The Left Hand of Darkness.pdf ::INFO:: 23456\n"
    "!helper Author Three - Skip Me.exe ::INFO:: 10\n"
)
with open(os.path.join(FIX, "result_list.txt"), "w", encoding="utf-8", newline="\n") as f:
    f.write(results)

epub = (b"REDSPINE MOCK EPUB CONTENT\n"
        b"This is a deterministic fixture for the A1 acquisition spike.\n")
zpath = os.path.join(FIX, "book.zip")
with open(zpath, "wb") as raw:
    with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zi = zipfile.ZipInfo("Dune.epub", date_time=(1980, 1, 1, 0, 0, 0))
        zi.compress_type = zipfile.ZIP_DEFLATED
        zi.external_attr = 0o100644 << 16
        zf.writestr(zi, epub)
with open(os.path.join(FIX, "book_epub.txt"), "wb") as f:
    f.write(epub)
print("fixtures written to", FIX)
