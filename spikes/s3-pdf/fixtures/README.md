# S3 PDF fixtures

| File | Bytes | Origin | SHA-256 |
|---|---:|---|---|
| `real_dummy.pdf` | 13264 | Real-world PDF from W3C WAI test files: https://www.w3.org/WAI/ER/tests/xhtml/testfiles/resources/pdf/dummy.pdf (A4 595x842 pt, FlateDecode, one line of text using a non-embedded standard font) | `3df79d34abbca99308e79cb94461c1893582604d68329a41fd4bec1885e6adb4` |
| `simple_1page.pdf` | 1412 | Generated classic-xref PDF 1.4: 400x300 pt page, Helvetica text, filled bars/rectangles | `2f6010e77ee5c42b33232e3e9126779d4d2e95dd2fa06b0df1813b965d28083b` |
| `simple_2page.pdf` | 1771 | Generated classic-xref PDF 1.4: two 400x300 pt pages with distinct text and coloured rectangles | `a9013179c6d78f7786b60a40ba911c4a4dc2daec67020677489ed2a1afc935a3` |
| `encrypted_rc4.pdf` | 1725 | Generated PDF with Standard Security Handler R2/V1 (40-bit RC4, user `secret`/owner `owner`), one 400x300 pt page | `1785cfc3e593a9bded7af2f656cc5a4771b95777de082aec64365a4d49a75a92` |
| `corrupt.pdf` | 39 | Generated invalid PDF: header + junk + `%%EOF`, no xref/startxref | `f28968818eea06eac4dc8da33a9177271f829a0240745181b67275a55e79d194` |
| `truncated.pdf` | 47 | Generated truncated PDF: header + partial catalog object | `2ab4f6335c02e6e755401af5246eb07cc5e1927aef8bff889a03904e61fa75be` |

The generated fixtures were produced once with Python 3 (stdlib `hashlib`/`struct`) and are committed as inputs for the Blood tests; tests never regenerate them.
