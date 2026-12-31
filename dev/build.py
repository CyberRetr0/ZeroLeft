"""Builds dist/ZeroLeft.exe and the zip, and stops if the exe holds personal data. Close the app first.
Usage: python dev/build.py [other output folder]"""
import os, re, shutil, subprocess, sys, tempfile, zipfile
os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
out = sys.argv[1] if len(sys.argv) > 1 else "dist"
tmp = tempfile.mkdtemp()
data = [a for f in ("icon.ico", "app.html", "logo.svg", "gabarito.woff2", "figtree.woff2") for a in ("--add-data", os.path.abspath(f) + ";.")]
skip = [a for m in ("PIL", "playwright", "fontTools") for a in ("--exclude-module", m)]
subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile", "--windowed", "--log-level", "ERROR", "--name", "ZeroLeft",
                "--icon", os.path.abspath("icon.ico"), *data, *skip, "--distpath", out, "--workpath", tmp, "--specpath", tmp, "zeroleft.py"], check=True)
from PyInstaller.archive.readers import CArchiveReader
exe = os.path.join(out, "ZeroLeft.exe"); user = os.environ["USERNAME"].encode()
# the user name in a path, the computer name, the folder this was built in, and Xbox IDs
mine = [w for v in (os.environ.get("COMPUTERNAME", ""), os.getcwd(), os.path.dirname(os.getcwd())) if len(v) > 5 for w in (v.encode(), v.encode("utf-16le"))]
bad = re.compile(rb"[\\/]" + re.escape(user) + rb"[\\/]|" + re.escape(user.decode().encode("utf-16le")) + rb"|u_\d{16}_|User_[0-9A-F]{12}" + b"".join(b"|" + re.escape(m) for m in mine), re.I)
a = CArchiveReader(exe); parts = [("exe", open(exe, "rb").read())]
for n in a.toc:
    parts.append((n, a.extract(n) or b""))
    if n.endswith(".pyz"):
        z = a.open_embedded_archive(n); parts += [(q, z.extract(q, raw=True) or b"") for q in z.toc]
hits = [n for n, d in parts if isinstance(d, bytes) and bad.search(d)]
if hits:
    os.remove(exe); sys.exit(f"STOPPED, personal data found in: {hits}")
shutil.copy("README.txt", out); shutil.copy("LICENSE", os.path.join(out, "LICENSE.txt"))
def text(p):
    with open(p, encoding="utf-8", errors="replace") as f: return f.read().strip()
# the full licence text of everything inside the exe; many of them ask for exactly that
from importlib import metadata
own = lambda name: text(os.path.join("licenses", name + ".txt"))
texts = [("Forza Crypto Tool (how to read the save), Copyright (C) 2026 DVS-code", own("forza-crypto-tool")), ("Gabarito, font", own("gabarito")), ("Figtree, font", own("figtree")),
         ("Microsoft Edge WebView2 SDK", own("webview2")), ("proxy_tools", own("proxy_tools")), ("Python, with the libraries it brings along", text(os.path.join(sys.base_prefix, "LICENSE.txt")))]
inside = {n.split(".")[0] for q in (a.open_embedded_archive(n) for n in a.toc if n.endswith(".pyz")) for n in q.toc} - set(sys.stdlib_module_names) - {"core", "items", "frame", "proxy_tools"}
for d in sorted({metadata.packages_distributions()[m][0] for m in inside} | {"pyinstaller"}):
    found = [text(metadata.distribution(d).locate_file(p)) for p in metadata.files(d) if ".dist-info" in str(p) and "_vendor" not in str(p) and "LICENSE" in str(p).upper() and str(p).count(".py") == 0]
    if not found: sys.exit(f"STOPPED, no licence text for {d}")
    texts.append((d, "\n\n".join(found)))
with open(os.path.join(out, "LICENSES.txt"), "w", encoding="utf-8", newline="\r\n") as f:
    f.write("Zero Left is built with the parts below. Each one keeps its own licence.\n\n" + "".join(f"{'=' * 100}\n{n}\n{'=' * 100}\n\n{t}\n\n\n" for n, t in texts))
with zipfile.ZipFile(os.path.join(out, "ZeroLeft.zip"), "w", zipfile.ZIP_DEFLATED) as z:
    for f in ("ZeroLeft.exe", "README.txt", "LICENSE.txt", "LICENSES.txt"):
        with open(os.path.join(out, f), "rb") as data:   # one fixed date: the zip says nothing about when or where it was made
            z.writestr(zipfile.ZipInfo(f, (2027, 1, 1, 0, 0, 0)), data.read(), zipfile.ZIP_DEFLATED)
shutil.rmtree(tmp, ignore_errors=True); print(f"built {out}, scanned {len(parts)} parts, no personal data")
