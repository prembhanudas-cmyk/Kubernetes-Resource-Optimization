#!/usr/bin/env python3
"""Open the .docx in headless LibreOffice, refresh the table of contents and
page numbers, and export a PDF next to it. The .docx itself is not modified
(Word refreshes its own TOC on opening because updateFields is set).

Usage: lo_update_toc.py <file.docx> <path-to-soffice>
Requires LibreOffice's Python-UNO bridge (Ubuntu: sudo apt install python3-uno).
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def main(docx, soffice):
    import uno
    from com.sun.star.beans import PropertyValue

    def prop(name, value):
        p = PropertyValue(); p.Name = name; p.Value = value
        return p

    profile = tempfile.mkdtemp(prefix="kro_lo_")
    port = 2002 + os.getpid() % 1000
    proc = subprocess.Popen([soffice, "--headless", "--invisible", "--nologo", "--norestore",
                             f"-env:UserInstallation=file://{profile}",
                             f"--accept=socket,host=127.0.0.1,port={port};urp;"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        ctx = None
        for _ in range(60):
            try:
                ctx = resolver.resolve(f"uno:socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext")
                break
            except Exception:
                time.sleep(0.5)
        if ctx is None:
            raise RuntimeError("could not connect to LibreOffice")
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        url = uno.systemPathToFileUrl(str(Path(docx).resolve()))
        doc = desktop.loadComponentFromURL(url, "_blank", 0, (prop("Hidden", True),))
        indexes = doc.getDocumentIndexes()
        for i in range(indexes.getCount()):
            indexes.getByIndex(i).update()
        doc.refresh()
        pdf = uno.systemPathToFileUrl(str(Path(docx).resolve().with_suffix(".pdf")))
        doc.storeToURL(pdf, (prop("FilterName", "writer_pdf_Export"),))
        doc.close(True)
        try:
            desktop.terminate()
        except Exception:
            pass
    finally:
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
