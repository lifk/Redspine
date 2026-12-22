#!/usr/bin/env python3
"""Generate fixtures/mini.epub: a tiny valid reflowable EPUB 3 fixture."""
import base64, zipfile, pathlib

root = pathlib.Path(__file__).resolve().parent.parent
out = root / "fixtures" / "mini.epub"
out.parent.mkdir(parents=True, exist_ok=True)

container = '''<?xml version="1.0" encoding="UTF-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
'''

opf = '''<?xml version="1.0" encoding="UTF-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid">
  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
    <dc:identifier id="uid">urn:uuid:11111111-2222-3333-4444-555555555555</dc:identifier>
    <dc:title>The Quiet River</dc:title>
    <dc:language>en</dc:language>
  </metadata>
  <manifest>
    <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch2" href="ch2.xhtml" media-type="application/xhtml+xml"/>
    <item id="plate" href="plate.xhtml" media-type="application/xhtml+xml"/>
    <item id="ch3" href="ch3.xhtml" media-type="application/xhtml+xml"/>
    <item id="css" href="style.css" media-type="text/css"/>
    <item id="img" href="images/plate.png" media-type="image/png"/>
  </manifest>
  <spine>
    <itemref idref="ch1"/>
    <itemref idref="ch2"/>
    <itemref idref="plate"/>
    <itemref idref="ch3"/>
  </spine>
</package>
'''

ch1 = '''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head><title>Chapter One</title></head>
<body>
  <section id="ch1">
    <h1>The Quiet River</h1>
    <p>The quiet river runs past the old mill. <em>Nothing</em> here is hurried, and <strong>every stone</strong> remembers the water.</p>
    <p>It was a bright cold day in April, and the clocks were striking thirteen. The quiet river carried leaves, paper boats and small silver fish toward the sea.</p>
    <p>山海经 是一本古老的书。😀 café café</p>
  </section>
</body>
</html>
'''

ch2 = '''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head><title>Chapter Two</title></head>
<body>
  <h2>Maps and Marks</h2>
  <p>Before the bridge, the path bends <em>left</em> and then <strong>right</strong>. See the <a href="#fn1">note</a> below. <a href="ch3.xhtml">Next chapter</a>.</p>
  <div class="figure"><img src="images/plate.png" alt="A small plate"/></div>
  <p>Repeated phrases: the quiet river is here; later the quiet river returns.</p>
  <aside id="fn1"><p><sup>1</sup> Footnote: the mill stands where the ford used to be.</p></aside>
</body>
</html>
'''

plate = '''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en"><head><title>Plate</title></head><body><div class="plate"><img src="images/plate.png" alt="A plate"/></div></body></html>
'''

ch3 = '''<?xml version="1.0" encoding="UTF-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en">
<head><title>Chapter Three</title></head>
<body>
  <h2>Chapter Three</h2>
  <p>终章：河流入海。The end. 👩‍💻</p>
  <blockquote><p>“The quiet river keeps its own hours.”</p></blockquote>
  <ul><li>First item</li><li>Second <em>item</em></li></ul>
  <pre><code>line one
line two</code></pre>
  <p>Hidden text matches <span style="display: none">not shown</span> but stays canonical.</p>
</body>
</html>
'''

css = '''body { margin: 0; }
h1, h2 { font-weight: bold; }
em { font-style: italic; }
strong { font-weight: bold; }
.figure { text-align: center; }
'''
# 1x1 white PNG
png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC")

with zipfile.ZipFile(out, "w") as z:
    z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
    z.writestr("META-INF/container.xml", container, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/content.opf", opf, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/ch1.xhtml", ch1, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/ch2.xhtml", ch2, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/plate.xhtml", plate, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/ch3.xhtml", ch3, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/style.css", css, compress_type=zipfile.ZIP_DEFLATED)
    z.writestr("OEBPS/images/plate.png", png, compress_type=zipfile.ZIP_DEFLATED)

print(f"wrote {out} ({out.stat().st_size} bytes)")
