#!/usr/bin/env python3
"""Builds Kubernetes_Resource_Optimization_Project_Documentation.docx (and a PDF).

The explanatory text is written here; every RESULT in the document (versions,
test outputs, performance numbers, charts, recommendations, test-case table,
screenshots) is read from files produced by actually running the project:

  evidence/environment.txt          scripts/check_env.sh
  evidence/docker/docker_test.txt   scripts/docker_test.sh
  evidence/k8s/*.txt                scripts/setup_minikube.sh, deploy_app.sh
  evidence/qos/*.csv                scripts/qos_demo.sh
  evidence/monitoring/*.txt         scripts/deploy_monitoring.sh
  results/experiments.csv           load-testing/run_experiments.sh
  reports/*                         python3 -m optimizer.engine
  evidence/testing_report.csv       scripts/system_test.sh
  evidence/screenshots/*.png        screenshots you take (Grafana, Prometheus, terminal)
  docs/challenges_log.md            problems you hit and fixed (optional)

Anything not yet produced appears as a clearly marked "PENDING" note -
the generator never invents a value.

Usage: python3 docs/build_docs.py [--no-pdf]
"""
import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent.parent
OUT_NAME = "Kubernetes_Resource_Optimization_Project_Documentation"
TITLE = "Kubernetes Resource Optimization Platform – Complete Project Development and Technical Documentation"
FONT = "Times New Roman"
MONO = "Courier New"


# --------------------------------------------------------------------------- helpers
def read(rel, default=None):
    p = ROOT / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.exists() else default


def read_csv(rel):
    p = ROOT / rel
    if not p.exists() or p.stat().st_size == 0:
        return None
    with p.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return rows or None


def fnum(v, nd=1):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "-" if v in (None, "") else str(v)
    return f"{f:.{nd}f}" if not f.is_integer() or nd == 0 else f"{int(f)}"


class Doc:
    def __init__(self):
        self.d = Document()
        self._setup_styles()
        self._setup_page()
        self.fig = 0
        self.tab = 0

    # ---- set-up
    def _setup_styles(self):
        st = self.d.styles
        normal = st["Normal"]
        normal.font.name = FONT
        normal.font.size = Pt(12)
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
        pf = normal.paragraph_format
        pf.line_spacing = 1.5
        pf.space_after = Pt(6)
        for name, size, before, after in (("Heading 1", 16, 18, 10), ("Heading 2", 14, 14, 6),
                                          ("Heading 3", 12, 10, 4), ("Title", 24, 0, 12)):
            s = st[name]
            s.font.name = FONT
            s.font.size = Pt(size)
            s.font.bold = True
            s.font.color.rgb = RGBColor(0, 0, 0)
            rpr = s.element.get_or_add_rPr()
            fonts = rpr.find(qn("w:rFonts"))
            if fonts is None:
                fonts = OxmlElement("w:rFonts")
                rpr.append(fonts)
            for attr in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
                fonts.set(qn(attr), FONT)
            for theme_attr in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
                if fonts.get(qn(theme_attr)) is not None:
                    del fonts.attrib[qn(theme_attr)]
            s.paragraph_format.space_before = Pt(before)
            s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
            s.paragraph_format.line_spacing = 1.15
        for name in ("List Bullet", "List Number"):
            st[name].font.name = FONT
            st[name].font.size = Pt(12)
            st[name].paragraph_format.line_spacing = 1.5
            st[name].paragraph_format.space_after = Pt(2)
        cap = st["Caption"]
        cap.font.name = FONT
        cap.font.size = Pt(10)
        cap.font.italic = True
        cap.font.color.rgb = RGBColor(0x33, 0x33, 0x33)

    def _setup_page(self):
        sec = self.d.sections[0]
        sec.page_height, sec.page_width = Cm(29.7), Cm(21.0)   # A4
        sec.left_margin = Inches(1.25)                        # binding margin
        sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)
        # page number "Page X" centred in the footer
        p = sec.footer.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        self._field(p, "PAGE", "1", size=10)
        # ask Word to refresh fields (TOC, page numbers) when the file is opened
        settings = self.d.settings.element
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        settings.append(upd)

    @staticmethod
    def _field(paragraph, instr, placeholder="", size=None):
        def r():
            run = paragraph.add_run()
            run.font.name = FONT
            if size:
                run.font.size = Pt(size)
            return run
        b = OxmlElement("w:fldChar"); b.set(qn("w:fldCharType"), "begin"); r()._r.append(b)
        i = OxmlElement("w:instrText"); i.set(qn("xml:space"), "preserve"); i.text = f" {instr} "; r()._r.append(i)
        s = OxmlElement("w:fldChar"); s.set(qn("w:fldCharType"), "separate"); r()._r.append(s)
        r().text = placeholder
        e = OxmlElement("w:fldChar"); e.set(qn("w:fldCharType"), "end"); r()._r.append(e)

    # ---- content
    def title_page(self, student_lines):
        for _ in range(4):
            self.d.add_paragraph()
        t = self.d.add_paragraph(TITLE, style="Title")
        t.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = self.d.add_paragraph("MCA Project Report – DevOps / Cloud Infrastructure")
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.size = Pt(14)
        self.d.add_paragraph()
        for line in student_lines:
            p = self.d.add_paragraph(line)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p = self.d.add_paragraph(f"Document generated: {date.today().strftime('%d %B %Y')}")
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.runs[0].font.size = Pt(11)
        self.page_break()

    def toc(self):
        p = self.d.add_paragraph("Table of Contents")
        p.runs[0].bold = True
        p.runs[0].font.size = Pt(16)
        para = self.d.add_paragraph()
        self._field(para, 'TOC \\o "1-2" \\h \\z \\u',
                    "Right-click here and choose “Update Field” to build the table of contents.")
        self.page_break()

    def page_break(self):
        self.d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def h1(self, text, new_page=True):
        if new_page and len(self.d.paragraphs) > 3:
            self.page_break()
        return self.d.add_heading(text, level=1)

    def h2(self, text):
        return self.d.add_heading(text, level=2)

    def h3(self, text):
        return self.d.add_heading(text, level=3)

    def p(self, text, bold_prefix=None, italic=False):
        para = self.d.add_paragraph()
        para.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        if bold_prefix:
            para.add_run(bold_prefix).bold = True
        self._inline(para, text, italic)
        return para

    @staticmethod
    def _inline(para, text, italic=False):
        """`code` spans in monospace, the rest normal."""
        for i, part in enumerate(re.split(r"`([^`]+)`", text)):
            if not part:
                continue
            run = para.add_run(part)
            run.italic = italic
            if i % 2:
                run.font.name = MONO
                run.font.size = Pt(10.5)

    def bullets(self, items, numbered=False):
        for n, it in enumerate(items, 1):
            if numbered:  # explicit numbers so every list restarts at 1
                para = self.d.add_paragraph()
                para.paragraph_format.left_indent = Cm(0.9)
                para.paragraph_format.first_line_indent = Cm(-0.6)
                para.paragraph_format.space_after = Pt(2)
                para.add_run(f"{n}.\t")
                para.paragraph_format.tab_stops.add_tab_stop(Cm(0.9))
            else:
                para = self.d.add_paragraph(style="List Bullet")
            if isinstance(it, tuple):
                para.add_run(it[0]).bold = True
                self._inline(para, " – " + it[1])
            else:
                self._inline(para, it)

    def code(self, text, max_lines=None, caption=None):
        lines = text.rstrip("\n").splitlines()
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines] + [f"... ({len(text.splitlines()) - max_lines} more lines in the source file)"]
        tbl = self.d.add_table(rows=1, cols=1)
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        cell = tbl.rows[0].cells[0]
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear"); shade.set(qn("w:color"), "auto"); shade.set(qn("w:fill"), "F2F2F2")
        cell._tc.get_or_add_tcPr().append(shade)
        borders = OxmlElement("w:tcBorders")
        for side in ("top", "left", "bottom", "right"):
            b = OxmlElement(f"w:{side}")
            b.set(qn("w:val"), "single"); b.set(qn("w:sz"), "4"); b.set(qn("w:color"), "BFBFBF")
            borders.append(b)
        cell._tc.get_or_add_tcPr().append(borders)
        first = True
        for line in lines:
            para = cell.paragraphs[0] if first else cell.add_paragraph()
            first = False
            pf = para.paragraph_format
            pf.line_spacing = 1.0
            pf.space_after = Pt(0)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            run = para.add_run(line.replace("\t", "    ") or " ")
            run.font.name = MONO
            run.font.size = Pt(8.5)
            run._r.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), MONO)
        if caption:
            self.caption(f"Listing: {caption}")
        else:
            self.d.add_paragraph().paragraph_format.space_after = Pt(2)

    def caption(self, text, keep_next=False):
        c = self.d.add_paragraph(text, style="Caption")
        c.alignment = WD_ALIGN_PARAGRAPH.CENTER
        c.paragraph_format.keep_with_next = keep_next

    def table(self, header, rows, caption=None, widths=None, font_size=10):
        self.tab += 1
        if caption:
            self.caption(f"Table {self.tab}: {caption}", keep_next=True)
        tbl = self.d.add_table(rows=1, cols=len(header))
        tbl.style = "Table Grid"
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(header):
            c = tbl.rows[0].cells[i]
            c.text = ""
            run = c.paragraphs[0].add_run(str(h))
            run.bold = True
            run.font.size = Pt(font_size)
            sh = OxmlElement("w:shd"); sh.set(qn("w:val"), "clear"); sh.set(qn("w:color"), "auto"); sh.set(qn("w:fill"), "D9E2F3")
            c._tc.get_or_add_tcPr().append(sh)
        trpr = tbl.rows[0]._tr.get_or_add_trPr()
        th = OxmlElement("w:tblHeader"); th.set(qn("w:val"), "true"); trpr.append(th)
        for r in rows:
            cells = tbl.add_row().cells
            for i, v in enumerate(r):
                cells[i].text = ""
                para = cells[i].paragraphs[0]
                run = para.add_run("" if v is None else str(v))
                run.font.size = Pt(font_size)
                if str(v) in ("PASS", "FAIL", "SKIP", "PENDING"):
                    run.bold = True
                    run.font.color.rgb = {"PASS": RGBColor(0x00, 0x6B, 0x2E), "FAIL": RGBColor(0xC0, 0x00, 0x00)}.get(
                        str(v), RGBColor(0x7F, 0x60, 0x00))
        for row in tbl.rows:
            for c in row.cells:
                for para in c.paragraphs:
                    para.paragraph_format.line_spacing = 1.0
                    para.paragraph_format.space_after = Pt(1)
        for row in tbl.rows[:2]:
            for c in row.cells:
                for para in c.paragraphs:
                    para.paragraph_format.keep_with_next = True
        if not widths:   # default: share the 15.9 cm text width equally
            widths = [15.9 / len(header)] * len(header)
        tbl.autofit = False
        grid = tbl._tbl.tblGrid
        for i, gc in enumerate(grid.findall(qn("w:gridCol"))):
            gc.set(qn("w:w"), str(int(Cm(widths[i]).twips)))
        for row in tbl.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
        self.d.add_paragraph().paragraph_format.space_after = Pt(2)
        return tbl

    def image(self, path, caption, width_in=6.0):
        path = Path(path)
        if not path.exists():
            self.pending(f"Figure not available yet: {path.relative_to(ROOT)}")
            return
        self.fig += 1
        self.d.add_picture(str(path), width=Inches(width_in))
        self.d.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
        self.caption(f"Figure {self.fig}: {caption}")

    def pending(self, text):
        para = self.d.add_paragraph()
        run = para.add_run("PENDING – " + text)
        run.bold = True
        run.font.color.rgb = RGBColor(0x9C, 0x57, 0x00)
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear"); shade.set(qn("w:color"), "auto"); shade.set(qn("w:fill"), "FFF2CC")
        para._p.get_or_add_pPr().append(shade)

    def save(self, path):
        self.d.save(str(path))


# --------------------------------------------------------------------------- evidence loaders
def evidence_text(rel, max_lines=40):
    t = read(rel)
    if t is None:
        return None
    lines = [l for l in t.splitlines() if l.strip()]
    return "\n".join(lines[-max_lines:]) if len(lines) > max_lines else "\n".join(lines)


def show_evidence(doc, rel, caption, how, max_lines=40):
    t = evidence_text(rel, max_lines)
    if t:
        doc.code(t, caption=f"{caption} (actual output, {rel})")
    else:
        doc.pending(f"run `{how}` to record this evidence ({rel}).")


def screenshots(doc, pattern, caption_prefix):
    shots = sorted((ROOT / "evidence" / "screenshots").glob(pattern))
    for s in shots:
        doc.image(s, f"{caption_prefix}: {s.stem.replace('_', ' ')}")
    return bool(shots)


# --------------------------------------------------------------------------- chapters
def ch1(doc):
    doc.h1("Chapter 1: Introduction", new_page=False)
    doc.h2("1.1 Project Introduction")
    doc.p("The Kubernetes Resource Optimization Platform is a complete, locally executable DevOps system that "
          "deploys a containerised Python web application on Kubernetes, monitors how much CPU and memory it really "
          "uses, load-tests it under different configurations, and then analyses the measured data to recommend "
          "better Kubernetes resource settings (CPU/memory requests and limits, and replica counts).")
    doc.p("Every number shown in the results chapters of this document was produced by running the project's "
          "scripts on a real Minikube cluster; the document is generated from those result files.")
    doc.h2("1.2 Background")
    doc.p("Kubernetes runs applications in containers grouped into pods. For every container the operator declares "
          "a resource request (what the scheduler reserves) and a limit (the maximum the container may use). "
          "These values are usually guessed. If they are too low, applications are throttled or killed; if they are "
          "too high, expensive cluster capacity is reserved but never used. Industry surveys of Kubernetes clusters "
          "regularly report that a large share of requested CPU is idle, so right-sizing is a practical and "
          "valuable DevOps skill.")
    doc.h2("1.3 Problem Statement")
    doc.p("Developers have no simple, evidence-based way to decide what CPU and memory requests, limits and "
          "replica counts an application needs. Decisions made without measurement lead to over-provisioning "
          "(wasted resources), under-provisioning (slow responses, throttling, OOM kills) and poor scaling choices. "
          "This project builds a repeatable pipeline that measures an application under controlled load and turns "
          "those measurements into concrete, justified configuration recommendations.")
    doc.h2("1.4 Objectives")
    doc.bullets(["Monitor CPU and memory utilisation of application pods.",
                 "Analyse Kubernetes resource requests and limits against real usage.",
                 "Monitor application response time.",
                 "Compare performance under 1, 2, 3 and 5 replicas.",
                 "Identify resource under-utilisation and over-utilisation.",
                 "Generate data-driven resource optimisation recommendations.",
                 "Automate configuration and deployment with Ansible.",
                 "Visualise monitoring data with Grafana.",
                 "Perform load testing with Apache Benchmark and compare results.",
                 "Generate meaningful performance reports."], numbered=True)
    doc.h2("1.5 Project Scope")
    doc.p("In scope: a single-node local cluster (Minikube), one stateless CPU/memory-configurable Flask service, "
          "monitoring with Metrics Server, Prometheus, kube-state-metrics and Grafana, load testing with "
          "Apache Benchmark, a Pandas recommendation engine, Ansible automation, and full documentation.")
    doc.p("Out of scope: multi-node or cloud-provider clusters, databases and stateful workloads, automatic "
          "application of recommendations to production, and paid services. These are listed as future work.")
    doc.h2("1.6 Expected Outcomes")
    doc.bullets(["A working application reachable through a Kubernetes Service.",
                 "Live Grafana dashboards showing CPU, memory, replicas, pod status, throughput and latency.",
                 "CSV files containing measured load-test results for each configuration.",
                 "A recommendation report that separates measured findings from general best practice.",
                 "Repeatable automation and a test report with evidence for every test case."])


TECH = [
    ("Python 3.12", "General-purpose language used for the application, the optimisation engine, the result "
     "parsers and this document generator. Chosen for readability and its data-analysis ecosystem."),
    ("Flask", "A lightweight Python web framework. It provides routing and request handling with very little "
     "code, which keeps the workload application easy to explain."),
    ("Gunicorn", "A production WSGI server. Flask's built-in server is for development only; Gunicorn handles "
     "concurrent requests (here 1 worker process x 4 threads per pod) and graceful shutdown on SIGTERM."),
    ("Docker", "Packages the application and its dependencies into an image so it runs identically on the "
     "laptop and in Kubernetes. A multi-stage Dockerfile keeps the image small; the container runs as a non-root user."),
    ("Kubernetes", "The container orchestrator. It schedules pods, restarts failed containers, keeps the desired "
     "number of replicas, load-balances traffic through Services and enforces resource requests and limits."),
    ("Minikube", "Runs a complete single-node Kubernetes cluster on a laptop inside Docker. Free, local and "
     "close to a real cluster, which makes it ideal for a student project."),
    ("Metrics Server", "A cluster add-on that collects current CPU and memory usage from each node's kubelet and "
     "serves it to `kubectl top` and to autoscalers."),
    ("Prometheus", "A time-series database that scrapes metrics over HTTP every few seconds and stores history. "
     "It collects the app's own /metrics, container usage from cAdvisor, and object state from kube-state-metrics."),
    ("kube-state-metrics", "Converts Kubernetes object state (desired/available replicas, pod phase, configured "
     "requests/limits, restarts) into Prometheus metrics."),
    ("Grafana", "A visualisation tool that queries Prometheus and draws dashboards. The project's dashboard and "
     "data source are provisioned automatically from code."),
    ("Ansible", "An agentless automation tool. Playbooks written in YAML check the environment, start the cluster, "
     "build the image, deploy everything and verify it; re-running them is safe (idempotent)."),
    ("Apache Benchmark (ab)", "A command-line HTTP load generator. It sends many concurrent requests and reports "
     "requests per second, time per request, latency percentiles and failed requests."),
    ("Pandas", "A Python data-analysis library used by the optimisation engine to load the result CSV files, "
     "derive utilisation ratios and scaling efficiency, and drive the recommendation rules."),
    ("Git and GitHub", "Version control for all code, manifests and playbooks; GitHub hosts the repository so the "
     "project can be reviewed and reproduced."),
]


def ch2(doc):
    doc.h1("Chapter 2: Technology Stack")
    doc.p("Every tool used is free, open source and runs locally on a student laptop.")
    for i, (name, text) in enumerate(TECH, 1):
        doc.h2(f"2.{i} {name}")
        doc.p(text)
    doc.h2(f"2.{len(TECH) + 1} Technology Selection Summary")
    doc.table(["Need", "Chosen tool", "Why not an alternative"],
              [["Web application", "Flask + Gunicorn", "Django is heavier than needed for four endpoints"],
               ["Local cluster", "Minikube", "kind/k3d also work; Minikube has built-in metrics-server addon"],
               ["Metrics storage", "Prometheus", "Kubernetes-native service discovery; de-facto standard"],
               ["Dashboards", "Grafana", "Native Prometheus support; dashboards as code"],
               ["Load testing", "Apache Benchmark", "Simple, installed with apache2-utils, stable output format"],
               ["Automation", "Ansible", "Agentless; YAML; good for a single control machine"],
               ["Analysis", "Pandas", "Concise tabular analysis; widely taught"]],
              caption="Technology choices", widths=[3.5, 3.5, 8.5])


def ch3(doc):
    doc.h1("Chapter 3: System Architecture")
    doc.h2("3.1 Overall Architecture")
    doc.p("The system has two zones. The developer laptop runs the tools (Git, Docker, kubectl, Ansible, Apache "
          "Benchmark, the Pandas engine and a browser). Minikube runs a single-node Kubernetes cluster containing the "
          "application namespace `kro`, the `monitoring` namespace and a `qos-demo` namespace.")
    doc.image(ROOT / "docs" / "architecture.png", "System architecture", 6.3)
    doc.h2("3.2 Component Descriptions")
    doc.table(["Component", "Location", "Responsibility"],
              [["kro-app Deployment", "namespace kro", "Runs N identical Flask/Gunicorn pods with requests, limits and probes"],
               ["kro-app Service", "namespace kro", "NodePort 30080; load-balances requests to ready pods"],
               ["kro-app-config ConfigMap", "namespace kro", "Non-secret settings injected as environment variables"],
               ["Metrics Server", "kube-system", "Current CPU/memory for kubectl top"],
               ["Prometheus", "namespace monitoring", "Scrapes app, cAdvisor and kube-state-metrics every 5 s"],
               ["kube-state-metrics", "namespace monitoring", "Replica counts, pod phase, requests/limits, restarts"],
               ["Grafana", "namespace monitoring", "Provisioned dashboard on NodePort 30300"],
               ["QoS demo", "namespace qos-demo", "Guaranteed, Burstable, BestEffort and memory-limit pods"],
               ["run_experiments.sh", "laptop", "Scales/configures the app, runs ab, samples usage, writes CSV"],
               ["optimizer package", "laptop", "Pandas analysis and recommendation rules"],
               ["Ansible playbooks", "laptop", "Automated environment check, build, deploy, verify, test, optimise"]],
              caption="System components", widths=[4.2, 3.4, 8.0])
    doc.h2("3.3 Data Flow")
    doc.bullets([("Request path", "ab (laptop) -> minikube IP:30080 -> Service -> kube-proxy -> one ready pod -> Gunicorn thread -> Flask route."),
                 ("Metrics path", "Pod /metrics and kubelet cAdvisor -> Prometheus (every 5 s) -> Grafana panels."),
                 ("Object state", "API server -> kube-state-metrics -> Prometheus."),
                 ("Quick usage", "kubelet -> Metrics Server -> `kubectl top` (sampled every 5 s during tests)."),
                 ("Analysis path", "ab output + kubectl-top samples + Prometheus range queries -> results/experiments.csv -> Pandas engine -> reports/.")])
    doc.h2("3.4 System Workflow")
    doc.bullets(["Check environment (scripts/check_env.sh or Ansible 00).",
                 "Start Minikube and enable Metrics Server.",
                 "Build the Docker image inside Minikube.",
                 "Deploy the application and the monitoring stack.",
                 "Demonstrate QoS classes and the memory limit.",
                 "Run the load-test matrix and record results.",
                 "Run the optimisation engine and review recommendations.",
                 "Run the system test suite and generate this documentation."], numbered=True)
    doc.h2("3.5 Project Folder Structure")
    doc.code(folder_tree(), caption="Project directory structure")


def folder_tree():
    lines = ["DEVOPS_PBL/"]
    skip = {".git", "__pycache__", ".pytest_cache", ".venv", "venv", "raw", "system_tests"}
    def walk(d, prefix, depth):
        if depth > 2:
            return
        entries = sorted([e for e in d.iterdir() if e.name not in skip and not e.name.startswith("~$")],
                         key=lambda e: (e.is_file(), e.name))
        for i, e in enumerate(entries):
            last = i == len(entries) - 1
            lines.append(f"{prefix}{'`-- ' if last else '|-- '}{e.name}{'/' if e.is_dir() else ''}")
            if e.is_dir():
                walk(e, prefix + ("    " if last else "|   "), depth + 1)
    walk(ROOT, "", 0)
    return "\n".join(lines)


def ch4(doc):
    doc.h1("Chapter 4: Environment Setup")
    doc.h2("4.1 Hardware Requirements")
    doc.table(["Resource", "Minimum", "Recommended"],
              [["CPU", "4 cores (Minikube gets 2-4)", "6-8 cores"],
               ["RAM", "8 GB (Minikube gets 4-6 GB)", "16 GB"],
               ["Disk", "20 GB free", "30 GB free"],
               ["OS", "Linux (Ubuntu 22.04/24.04 tested path)", "Linux; macOS/Windows work with port-forward"]],
              caption="Hardware requirements", widths=[3, 6, 6])
    doc.h2("4.2 Software Requirements")
    doc.table(["Software", "Version used in manifests / scripts", "Install command (Ubuntu)"],
              [["Docker Engine", "24+", "sudo apt install docker.io && sudo usermod -aG docker $USER"],
               ["Minikube", "1.33+", "curl -LO https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64 && sudo install minikube-linux-amd64 /usr/local/bin/minikube"],
               ["kubectl", "1.30+", "sudo snap install kubectl --classic"],
               ["Python", "3.10+ (image uses 3.12)", "sudo apt install python3 python3-venv python3-pip"],
               ["Ansible", "ansible-core 2.15+", "sudo apt install ansible (or pip install ansible-core)"],
               ["Apache Benchmark", "2.3", "sudo apt install apache2-utils"],
               ["Git", "2.x", "sudo apt install git"],
               ["Container images", "prom/prometheus:v2.54.1, grafana/grafana:11.2.0, kube-state-metrics v2.13.0, python:3.12-slim", "pulled automatically"]],
              caption="Software requirements", widths=[3, 4.5, 8.2], font_size=9)
    doc.h2("4.3 Environment Configuration and Dependency Installation")
    doc.code("cd ~/DEVOPS_PBL\n"
             "python3 -m venv .venv && source .venv/bin/activate\n"
             "pip install -r requirements-tools.txt      # pandas, matplotlib, python-docx, PyYAML, pytest, Flask\n"
             "./scripts/check_env.sh                     # verifies every tool, saves evidence/environment.txt\n"
             "MINIKUBE_CPUS=4 MINIKUBE_MEMORY=6144 ./scripts/setup_minikube.sh", caption="Environment set-up commands")
    doc.h2("4.4 Verified Environment")
    show_evidence(doc, "evidence/environment.txt", "Tool versions on the project machine", "./scripts/check_env.sh")
    show_evidence(doc, "evidence/k8s/cluster_info.txt", "Cluster information", "./scripts/setup_minikube.sh", 20)


def ch5(doc):
    doc.h1("Chapter 5: Application Development")
    doc.h2("5.1 Flask Application Structure")
    doc.p("The application uses the application-factory pattern: `create_app()` builds and configures the Flask "
          "object, registers the routes blueprint, request hooks (metrics and logging) and error handlers. This keeps "
          "the code modular and lets tests create isolated app instances.")
    doc.table(["File", "Purpose"],
              [["app/__init__.py", "Application factory, request timing/metrics hooks, JSON error handlers"],
               ["app/config.py", "Reads every setting from environment variables with safe defaults and bounds"],
               ["app/routes.py", "The HTTP endpoints"],
               ["app/workload.py", "Synthetic CPU, memory and sleep workloads + input validation"],
               ["app/metrics.py", "Thread-safe Prometheus counter, gauge and histogram + text exposition"],
               ["app/logging_config.py", "JSON log formatter (one JSON object per line)"],
               ["wsgi.py", "Entry point used by Gunicorn"],
               ["gunicorn.conf.py", "Gunicorn settings: 1 worker, 4 threads, graceful shutdown"]],
              caption="Application source files", widths=[4.5, 11])
    doc.h2("5.2 API Endpoints")
    doc.table(["Method & path", "Parameters (validated)", "Response"],
              [["GET /", "-", "Service info: name, version, pod, node, uptime, endpoint list"],
               ["GET /work?type=cpu", "iterations 1..MAX_CPU_ITERATIONS", "Runs SHA-256 N times; JSON with duration_ms and pod"],
               ["GET /work?type=memory", "size_mb 1..MAX_MEMORY_MB, hold_ms", "Allocates and touches N MiB, holds, frees"],
               ["GET /work?type=sleep", "ms 0..MAX_SLEEP_MS", "Waits (I/O-like work, almost no CPU)"],
               ["GET /metrics", "-", "Prometheus text format"],
               ["GET /health", "-", "200 {status: ok} - liveness"],
               ["GET /ready", "-", "200 when ready, 503 while starting - readiness"],
               ["Errors", "-", "400 invalid input, 404 unknown path, 405 wrong method, 500/503 with JSON body"]],
              caption="API endpoints", widths=[4, 5, 6.5])
    doc.h2("5.3 Important Source Code")
    doc.p("The `/work` endpoint validates the work type, reads bounded integer parameters and records both a "
          "counter and a latency histogram for every operation:")
    src = read("app/routes.py", "")
    m = re.search(r'@bp.get\("/work"\).*?(?=\n\n\n)', src, re.S)
    doc.code(m.group(0) if m else src, caption="app/routes.py - /work endpoint")
    doc.p("Metrics are rendered in the Prometheus exposition format by a small registry written for the project. "
          "Because metrics live in process memory, Gunicorn runs one worker process per pod with several threads; "
          "scaling is done with Kubernetes replicas, which is exactly what this project measures.")
    doc.code(read("gunicorn.conf.py", ""), caption="gunicorn.conf.py")
    doc.h2("5.4 Error Handling, Validation and Logging")
    doc.bullets(["Every parameter is parsed by `parse_int()` with explicit minimum and maximum; violations return HTTP 400 with a clear message.",
                 "Unknown URLs are reported in metrics as endpoint=\"other\" so random paths cannot create unlimited time series.",
                 "Unhandled exceptions are logged with a stack trace and return a generic 500 JSON body (no internals leaked).",
                 "Logs are JSON lines containing method, path, status and duration, which `kubectl logs` and log tools can filter."])
    doc.h2("5.5 Application Execution and Unit Tests")
    doc.code("python3 wsgi.py                                   # development server on :8080\n"
             "gunicorn --config gunicorn.conf.py wsgi:app       # production server\n"
             "python3 -m pytest                                 # unit, component and manifest tests", caption="Running the application")
    tr = read_csv("evidence/testing_report.csv")
    t02 = next((r for r in tr or [] if r["tc_id"] == "TC02"), None)
    if t02:
        doc.p(f"Recorded result of the automated test suite on the project machine: {t02['actual']} ({t02['status']}).")
    else:
        doc.pending("run `./scripts/system_test.sh` to record the pytest result on your machine.")


def ch6(doc):
    doc.h1("Chapter 6: Docker Implementation")
    doc.h2("6.1 Dockerfile Explanation")
    doc.code(read("Dockerfile", ""), caption="Dockerfile")
    doc.bullets([("Multi-stage build", "the builder stage installs dependencies into a virtual environment; the runtime stage copies only that venv and the code, so build tools never reach the final image."),
                 ("python:3.12-slim", "a small Debian-based official image; smaller attack surface than the full image."),
                 ("Non-root user", "UID 10001 with no login shell; Kubernetes also enforces runAsNonRoot."),
                 ("PYTHONDONTWRITEBYTECODE / PYTHONUNBUFFERED", "no .pyc writes (works with a read-only root filesystem) and logs appear immediately."),
                 ("EXPOSE 8080 / HEALTHCHECK", "documents the port and lets Docker report container health."),
                 ("Exec-form CMD", "Gunicorn is PID 1 and receives SIGTERM directly for graceful shutdown."),
                 (".dockerignore", "keeps tests, docs, results and secrets out of the build context.")])
    doc.h2("6.2 Image Creation and Container Execution")
    doc.table(["Command", "What it does"],
              [["docker build -t kro-app:1.0.0 .", "Builds the image from the Dockerfile in the current folder and tags it"],
               ["docker image ls kro-app", "Lists the image and its size"],
               ["docker run -d --name kro-app-test -p 18080:8080 --read-only --tmpfs /tmp kro-app:1.0.0", "Starts the container in the background, maps port 18080 on the laptop to 8080, read-only root filesystem"],
               ["curl http://127.0.0.1:18080/health", "Calls the health endpoint"],
               ["docker exec kro-app-test id -u", "Shows the user the process runs as (expected 10001)"],
               ["docker logs kro-app-test", "Shows the JSON application logs"],
               ["docker stats --no-stream kro-app-test", "One-off CPU/memory reading of the container"],
               ["minikube image load kro-app:1.0.0", "Copies the image from the laptop's Docker into Minikube, so the cluster can use it without a registry"]],
              caption="Important Docker commands", widths=[7.5, 8], font_size=9)
    doc.h2("6.3 Verification")
    show_evidence(doc, "evidence/docker/docker_test.txt", "Docker build and container verification", "./scripts/docker_test.sh", 45)


def ch7(doc):
    doc.h1("Chapter 7: Kubernetes Implementation")
    doc.h2("7.1 Kubernetes Architecture")
    doc.p("A Kubernetes cluster consists of a control plane (API server, etcd, scheduler, controller manager) and "
          "worker nodes (kubelet, container runtime, kube-proxy). In Minikube both roles run on one node. Users "
          "declare the desired state in YAML; controllers continuously make the actual state match it - for example "
          "the Deployment controller recreates a deleted pod, which test case TC10 demonstrates.")
    doc.h2("7.2 Minikube Configuration")
    doc.code("minikube start --driver=docker --cpus=4 --memory=6144\nminikube addons enable metrics-server\n"
             "minikube ip                      # node IP used for NodePort access", caption="Minikube set-up")
    doc.h2("7.3 ConfigMap")
    doc.code(read("k8s/app/01-configmap.yaml", ""), caption="k8s/app/01-configmap.yaml")
    doc.h2("7.4 Deployment YAML")
    doc.code(read("k8s/app/02-deployment.yaml", ""), caption="k8s/app/02-deployment.yaml")
    doc.table(["Setting", "Purpose"],
              [["replicas / RollingUpdate maxUnavailable 0", "Number of pods; updates never reduce capacity"],
               ["prometheus.io/* annotations", "Prometheus discovers and scrapes each pod automatically"],
               ["securityContext", "Non-root, no privilege escalation, read-only root filesystem, all capabilities dropped, seccomp"],
               ["envFrom + Downward API env", "ConfigMap settings, plus pod name/namespace/node for logs and metrics"],
               ["resources.requests", "CPU/memory the scheduler reserves for the pod (100m / 64Mi)"],
               ["resources.limits", "Hard ceiling: CPU is throttled above 500m; memory above 256Mi is OOM-killed"],
               ["startupProbe", "Gives the container up to 60 s to start before liveness checks begin"],
               ["livenessProbe (/health)", "Restarts a hung container"],
               ["readinessProbe (/ready)", "Only ready pods receive traffic from the Service"]],
              caption="Deployment configuration explained", widths=[5.5, 10])
    doc.h2("7.5 Service Configuration")
    doc.code(read("k8s/app/03-service.yaml", ""), caption="k8s/app/03-service.yaml")
    doc.p("Note: `kubectl port-forward svc/...` always connects to a single pod and therefore bypasses load "
          "balancing. The load tests deliberately use the NodePort (or an in-cluster ab pod) so that requests are "
          "distributed across all replicas.")
    doc.h2("7.6 Resource Requests and Limits")
    doc.p("CPU is measured in millicores (1000m = one core) and is a compressible resource: a container that wants "
          "more than its limit is throttled by the Linux CFS scheduler and becomes slower but keeps running. Memory "
          "is incompressible: a container that exceeds its memory limit is killed by the kernel (OOMKilled) and "
          "restarted. Requests are used for scheduling decisions and for dividing CPU fairly when the node is busy.")
    doc.h2("7.7 Deployment Verification")
    show_evidence(doc, "evidence/k8s/deploy_app.txt", "Deployment, pods, service and first requests", "./scripts/deploy_app.sh", 45)
    doc.h2("7.8 QoS Classes")
    doc.table(["QoS class", "Rule used by Kubernetes", "Eviction order under node pressure"],
              [["Guaranteed", "Every container has CPU and memory requests equal to limits", "Last"],
               ["Burstable", "At least one request or limit set, but not Guaranteed", "After BestEffort; pods above their request first"],
               ["BestEffort", "No requests and no limits at all", "First"]],
              caption="How Kubernetes assigns QoS classes", widths=[3, 7.5, 5])
    doc.code(read("k8s/qos/qos-demo.yaml", ""), max_lines=60, caption="k8s/qos/qos-demo.yaml (first part)")
    qos = read_csv("evidence/qos/qos_classes.csv")
    if qos:
        doc.table(["Deployment", "QoS class (observed)", "CPU req", "CPU limit", "Mem req", "Mem limit"],
                  [[r["deployment"], r["qos_class"], r["cpu_request"] or "-", r["cpu_limit"] or "-",
                    r["mem_request"] or "-", r["mem_limit"] or "-"] for r in qos],
                  caption="QoS classes assigned by the cluster (evidence/qos/qos_classes.csv)")
    else:
        doc.pending("run `./scripts/qos_demo.sh` to record the QoS classes assigned by your cluster.")
    usage = read_csv("evidence/qos/qos_usage_under_load.csv")
    if usage:
        agg = {}
        for r in usage:
            agg.setdefault(r["pod"].rsplit("-", 2)[0], []).append((float(r["cpu_m"]), float(r["mem_mi"])))
        rows = []
        for name, vals in sorted(agg.items()):
            rows.append([name, f"{max(v[0] for v in vals):.0f}m", f"{sum(v[0] for v in vals) / len(vals):.0f}m",
                         f"{max(v[1] for v in vals):.0f}Mi"])
        doc.table(["Deployment", "Peak CPU", "Average CPU", "Peak memory"], rows,
                  caption="CPU and memory under identical load, by QoS configuration (kubectl top samples)")
        doc.p("Interpretation: under the same load, each pod's CPU stops near its own limit (250m Guaranteed, 500m "
              "Burstable), while the BestEffort pod is bounded only by the node and by its single Gunicorn worker "
              "process. Compare these measured values with the requests and limits in the table above.")
    oom = read_csv("evidence/qos/oom_demo.csv")
    if oom:
        r = oom[0]
        doc.p(f"Memory-limit demonstration: the qos-memlimit pod (limit 96Mi) was asked to allocate 200 MiB. "
              f"Restart count went from {r['restarts_before']} to {r['restarts_after']}; the container's last "
              f"termination reason recorded by Kubernetes was \"{r['last_termination_reason']}\".")
    show_evidence(doc, "evidence/qos/qos_demo.txt", "QoS demonstration log", "./scripts/qos_demo.sh", 35)


def ch8(doc):
    doc.h1("Chapter 8: Monitoring and Visualization")
    doc.h2("8.1 Metrics Server")
    doc.p("Enabled with `minikube addons enable metrics-server`. It provides the latest CPU and memory reading per "
          "pod and node (`kubectl top pods`, `kubectl top nodes`). It keeps no history, which is why Prometheus is "
          "also used.")
    doc.h2("8.2 Prometheus")
    doc.p("Prometheus runs in the monitoring namespace with a ServiceAccount and a read-only ClusterRole so it can "
          "discover pods and nodes. It scrapes every 5 seconds using four jobs:")
    doc.table(["Job", "Source", "Key metrics"],
              [["kro-app-pods", "Each annotated pod's /metrics", "http_requests_total, http_request_duration_seconds, process_resident_memory_bytes"],
               ["kubernetes-cadvisor", "Kubelet cAdvisor via the API-server proxy", "container_cpu_usage_seconds_total, container_memory_working_set_bytes, container_cpu_cfs_throttled_periods_total"],
               ["kube-state-metrics", "kube-state-metrics Service", "kube_deployment_spec_replicas, ..._replicas_available, kube_pod_status_phase, kube_pod_container_resource_requests/limits"],
               ["prometheus", "Itself", "Scrape health"]],
              caption="Prometheus scrape jobs", widths=[3.5, 4.5, 7.5], font_size=9)
    cm = read("monitoring/prometheus/prometheus.yaml", "")
    m = re.search(r"prometheus\.yml: \|\n(.*?)\n---", cm, re.S)
    doc.code(m.group(1) if m else cm, max_lines=70, caption="Prometheus scrape configuration")
    doc.h2("8.3 Grafana")
    doc.p("Grafana is deployed with Prometheus provisioned as its default data source and the project dashboard "
          "loaded from a ConfigMap generated by `monitoring/grafana/build_dashboard.py`. The admin password is "
          "generated randomly at deployment time and stored only in a Kubernetes Secret.")
    doc.h2("8.4 Dashboard Explanation")
    dash = json.loads(read("monitoring/grafana/kro-dashboard.json", "{}") or "{}")
    rows = []
    for p in dash.get("panels", []):
        if p["type"] == "row":
            continue
        expr = p["targets"][0]["expr"] if p.get("targets") else ""
        rows.append([p["title"], p.get("description") or "-", expr[:110] + ("..." if len(expr) > 110 else "")])
    doc.table(["Panel", "Meaning", "PromQL (first query)"], rows, caption="Grafana dashboard panels",
              widths=[4.2, 4.8, 6.6], font_size=8)
    doc.h2("8.5 Verification and Metrics Interpretation")
    show_evidence(doc, "evidence/monitoring/deploy_monitoring.txt", "Monitoring deployment and Prometheus targets",
                  "./scripts/deploy_monitoring.sh", 40)
    doc.bullets(["CPU above the dashed request line means the pod uses more CPU than the scheduler reserved for it.",
                 "CPU flat at the dashed limit line, together with a high throttling percentage, means the limit is slowing the app.",
                 "Memory close to the limit line means an OOM kill is likely if usage grows.",
                 "Requests per second split evenly between pods shows the Service is load-balancing correctly.",
                 "p95/p99 latency rising while CPU is at the limit indicates CPU saturation; rising while CPU is low indicates queuing elsewhere."])
    if not screenshots(doc, "*grafana*", "Grafana screenshot") | screenshots(doc, "*prometheus*", "Prometheus screenshot"):
        doc.pending("save Grafana/Prometheus screenshots as evidence/screenshots/grafana_*.png and "
                    "prometheus_*.png and re-run `make docs` to include them.")


def ch9(doc, exp):
    doc.h1("Chapter 9: Performance Testing")
    doc.h2("9.1 Apache Benchmark")
    doc.p("Apache Benchmark (ab) opens a fixed number of concurrent connections and sends HTTP requests as fast as "
          "the server answers them. Key outputs: Requests per second (throughput), Time per request (mean latency "
          "seen by one client), the latency percentile table, and Failed requests.")
    doc.h2("9.2 Testing Methodology")
    params = read("results/test_parameters.txt")
    doc.bullets(["Endpoint: `/work?type=cpu&iterations=20000` - CPU-bound, so resource settings have a visible effect.",
                 "Experiment A (replica_scaling): CPU 100m request / 500m limit, memory 64Mi / 256Mi; replicas 1, 2, 3 and 5.",
                 "Experiment B (resource_profile): 2 replicas; CPU request/limit 100m/250m, 250m/500m and 500m/1000m.",
                 "Each configuration: apply settings, wait until exactly N pods are ready, 200-request warm-up, 20 s settle, then a fixed 60 s ab test at concurrency 20.",
                 "During the test kubectl top is sampled every 5 s; afterwards Prometheus is queried for the exact test window (CPU, memory, throttling, server-side p95).",
                 "Raw ab output for every run is kept in results/raw/<run-id>/ so every number can be traced back."])
    if params:
        doc.code(params, caption="Actual test parameters recorded by the run (results/test_parameters.txt)")
    doc.code("./load-testing/run_experiments.sh\n# or with different parameters:\nDURATION=90 CONCURRENCY=30 REPLICAS_LIST=\"1 2 3 5\" ./load-testing/run_experiments.sh",
             caption="Running the experiments")
    doc.h2("9.3 Collected Results")
    if not exp:
        doc.pending("no measured results yet. Run `./load-testing/run_experiments.sh` (about 15 minutes), then "
                    "`make optimize` and `make docs`. Tables and graphs are generated from results/experiments.csv.")
        return
    rs = [r for r in exp if r["experiment"] == "replica_scaling"]
    rs = sorted({int(float(r["replicas"])): r for r in sorted(rs, key=lambda r: float(r["end_epoch"]))}.items())
    if rs:
        doc.table(["Replicas", "Requests", "Concurrency", "Req/s", "Mean time/req (ms)", "Time/req all (ms)", "p95 (ms)", "Failed"],
                  [[k, r["requests_completed"], r["concurrency"], fnum(r["rps"], 2), fnum(r["time_per_request_ms"], 1),
                    fnum(r["time_per_request_all_ms"], 2), fnum(r.get("p95_ms"), 0), r["failed_requests"]] for k, r in rs],
                  caption="Experiment A - throughput and response time by replica count (measured)", font_size=9)
        doc.table(["Replicas", "CPU avg/pod (m)", "CPU peak/pod (m)", "CPU limit (m)", "Mem peak/pod (Mi)", "Throttled %", "Source"],
                  [[k, fnum(r.get("prom_cpu_avg_m_per_pod") or r.get("cpu_avg_m_per_pod")),
                    fnum(r.get("prom_cpu_max_m_per_pod") or r.get("cpu_max_m_per_pod")), fnum(r["cpu_limit_m"], 0),
                    fnum(r.get("prom_mem_max_mi_per_pod") or r.get("mem_max_mi_per_pod")),
                    fnum(r.get("prom_throttled_pct")), "Prometheus" if r.get("prom_cpu_avg_m_per_pod") else "kubectl top"]
                   for k, r in rs],
                  caption="Experiment A - resource usage during each test (measured)", font_size=9)
    prof = [r for r in exp if r["experiment"] == "resource_profile"]
    if prof:
        prof = sorted({r["config_id"]: r for r in sorted(prof, key=lambda r: float(r["end_epoch"]))}.values(),
                      key=lambda r: float(r["cpu_limit_m"]))
        doc.table(["CPU req/limit", "Replicas", "Req/s", "Mean time/req (ms)", "p95 (ms)", "CPU avg/pod (m)", "Failed"],
                  [[f"{fnum(r['cpu_request_m'], 0)}m/{fnum(r['cpu_limit_m'], 0)}m", r["replicas"], fnum(r["rps"], 2),
                    fnum(r["time_per_request_ms"]), fnum(r.get("p95_ms"), 0),
                    fnum(r.get("prom_cpu_avg_m_per_pod") or r.get("cpu_avg_m_per_pod")), r["failed_requests"]] for r in prof],
                  caption="Experiment B - effect of CPU request/limit (measured)", font_size=9)
    doc.h2("9.4 Performance Comparison")
    ra = read_csv("reports/replica_analysis.csv")
    if ra:
        doc.table(["Replicas", "Req/s", "Speed-up", "Ideal", "Efficiency %", "Marginal gain %", "Latency change %"],
                  [[r["replicas"], r["rps"], r["speedup"], r["ideal_speedup"], r["scaling_efficiency_pct"],
                    r["marginal_rps_gain_pct"] or "-", r["latency_change_pct_vs_base"]] for r in ra],
                  caption="Scaling analysis computed by the optimisation engine", font_size=9)
    charts = ROOT / "reports" / "charts"
    for name, cap in (("throughput_vs_replicas.png", "Throughput by replica count"),
                      ("latency_vs_replicas.png", "Response time by replica count"),
                      ("cpu_vs_request_limit.png", "Per-pod CPU compared with request and limit"),
                      ("scaling_efficiency.png", "Measured vs ideal speed-up"),
                      ("throughput_vs_cpu_profile.png", "Throughput by CPU request/limit")):
        if (charts / name).exists():
            doc.image(charts / name, cap + " (generated from measured results)", 5.6)
    doc.h2("9.5 Impact of Replicas and Resource Allocation")
    doc.p("How to read these results: with a CPU-bound endpoint, one pod can use at most its CPU limit, so "
          "throughput grows with replicas while the node still has free CPU. When the total CPU used by all pods "
          "approaches the node's allocatable CPU (or the load generator itself competes for the same laptop CPU), "
          "extra replicas stop helping and the marginal gain falls. Raising the CPU limit has a similar effect per "
          "pod. The specific turning point for this project is stated by the measured recommendations in Chapter 10.")


def ch10(doc, recs):
    doc.h1("Chapter 10: Resource Optimization Engine")
    doc.h2("10.1 Pandas Implementation")
    doc.table(["Module", "Responsibility"],
              [["optimizer/analysis.py", "Loads results/experiments.csv, validates columns, derives utilisation ratios, error rate, scaling speed-up and efficiency"],
               ["optimizer/rules.py", "Recommendation rules; every rule quotes the measured values that triggered it"],
               ["optimizer/report.py", "Writes recommendations.json, optimization_report.md, analysis CSVs and charts"],
               ["optimizer/engine.py", "Command-line entry point: python3 -m optimizer.engine [--slo-p95-ms 500]"]],
              caption="Optimisation engine modules", widths=[4.3, 11.2])
    doc.h2("10.2 Data Analysis")
    doc.bullets(["CPU and memory usage per pod come from Prometheus (continuous cAdvisor data) when available, otherwise from kubectl top samples; the source is recorded per row.",
                 "cpu_used_pct_of_request = average CPU / request; cpu_peak_pct_of_limit = peak CPU / limit (same for memory).",
                 "Speed-up = rps(N) / rps(smallest N); scaling efficiency = speed-up / ideal speed-up.",
                 "Node CPU used % = (average CPU per pod x replicas) / node allocatable CPU.",
                 "Error % = (failed + non-2xx) / completed requests."])
    doc.h2("10.3 Optimisation Logic")
    doc.table(["Rule", "Triggered when (default threshold)", "Recommendation"],
              [["REP-01", "Smallest replica count reaching 90% of best throughput, no errors, p95 within SLO", "Run that many replicas"],
               ["REP-02", "Adding replicas gives < 10% more throughput", "Diminishing returns; names the bottleneck (node CPU or other)"],
               ["CPU-01", "Peak CPU >= 90% of limit or > 25% CFS periods throttled", "Limit is binding: raise limit or scale out"],
               ["CPU-02 / 03", "Average CPU > 150% / < 30% of request", "Raise / review the CPU request (measured x 1.2)"],
               ["MEM-01..04", "Peak memory >= 85% of limit, > request, < 30% of limit, < 40% of request", "Raise or review memory request/limit"],
               ["LAT-01 / 02", "p95 > SLO (500 ms) / p99 >= 5 x median", "Investigate high or long-tail latency"],
               ["REL-01 / 02", "Failed or non-2xx requests / container restarts during a test", "Investigate reliability"],
               ["PRF-01", "Two or more CPU profiles measured", "States how much the CPU limit changed throughput"],
               ["GEN-*", "Always", "General Kubernetes best practice (clearly labelled GENERAL)"]],
              caption="Recommendation rules", widths=[2.2, 7.3, 6], font_size=9)
    doc.p("Measured recommendations are emitted only when the data triggers them and they always quote the numbers "
          "involved; when a value is missing the rule emits nothing rather than guessing. General suggestions are "
          "labelled GENERAL so the two kinds can never be confused.")
    doc.h2("10.4 Recommendations Generated from the Measured Data")
    if not recs:
        doc.pending("run the load tests and then `python3 -m optimizer.engine` to generate recommendations.")
        return
    doc.p(f"Generated {recs.get('generated_at', '')} from {recs.get('configurations_analysed', '?')} measured configurations.")
    for basis in ("MEASURED", "GENERAL"):
        group = [r for r in recs["recommendations"] if r["basis"] == basis]
        if not group:
            continue
        doc.h3(f"{basis.title()} recommendations")
        for r in group:
            doc.p(f"{r['detail']} Action: {r['action']}", bold_prefix=f"[{r['severity'].upper()}] {r['id']} – {r['title']}. ")


def ch11(doc):
    doc.h1("Chapter 11: Ansible Automation")
    doc.h2("11.1 Ansible Architecture")
    doc.p("Ansible runs on the control machine and connects to managed hosts (here: localhost with a local "
          "connection, no SSH). Playbooks are ordered lists of tasks that call modules; each module reports whether "
          "it changed anything. Running a playbook twice should report changed=0 the second time (idempotency).")
    doc.h2("11.2 Inventory and Variables")
    doc.code(read("ansible/inventory/hosts.yml", ""), caption="ansible/inventory/hosts.yml")
    doc.code(read("ansible/inventory/group_vars/all.yml", ""), caption="ansible/inventory/group_vars/all.yml")
    doc.h2("11.3 Playbooks")
    doc.table(["Playbook", "What it automates", "Idempotency technique"],
              [["00_check_env.yml", "Tools present, Docker daemon, Python packages, versions, laptop size", "Read-only (changed_when: false)"],
               ["01_cluster.yml", "Start Minikube, enable metrics-server, node Ready", "Acts only if not already running/enabled"],
               ["02_build_image.yml", "Build image inside Minikube", "Source checksum stored as image label; rebuild only on change"],
               ["03_deploy_app.yml", "Server-side dry run, kubectl apply, scale, rollout wait", "changed only if apply output says created/configured"],
               ["04_deploy_monitoring.yml", "Prometheus, kube-state-metrics, Grafana secret + dashboard", "Secret created once; declarative apply"],
               ["05_verify.yml", "Replicas, pods, endpoints, metrics-server, Prometheus targets, Grafana", "Read-only checks with retries"],
               ["06_load_test.yml", "Runs the documented load-test matrix", "Intentionally adds new results each run"],
               ["07_optimize.yml", "Runs the optimisation engine", "Regenerates reports from current data"],
               ["99_teardown.yml / site.yml", "Clean-up / full pipeline 00-05", "--ignore-not-found / imports"]],
              caption="Ansible playbooks", widths=[4, 6.5, 5], font_size=9)
    doc.code(read("ansible/playbooks/03_deploy_app.yml", ""), caption="ansible/playbooks/03_deploy_app.yml")
    doc.h2("11.4 Automation Workflow")
    doc.code("cd ansible\nansible-playbook playbooks/site.yml          # env -> cluster -> image -> app -> monitoring -> verify\n"
             "ansible-playbook playbooks/06_load_test.yml\nansible-playbook playbooks/07_optimize.yml\n"
             "ansible-playbook playbooks/03_deploy_app.yml -e app_replicas=3", caption="Running the playbooks")
    doc.h2("11.5 Execution Results")
    tr = {r["tc_id"]: r for r in read_csv("evidence/testing_report.csv") or []}
    shown = False
    for tid in ("TC18", "TC19", "TC20"):
        if tid in tr:
            r = tr[tid]
            doc.p(f"{r['description']}: {r['actual']} – {r['status']}.", bold_prefix=f"{tid}. ")
            shown = True
    log = evidence_text("evidence/system_tests/TC20.log", 25)
    if log:
        doc.code(log, caption="Idempotency check - second run of 03_deploy_app.yml (evidence/system_tests/TC20.log)")
    if not shown:
        doc.pending("run `./scripts/system_test.sh` (with Ansible installed) to record playbook execution evidence.")


def ch12(doc):
    doc.h1("Chapter 12: Testing and Results")
    doc.h2("12.1 Testing Strategy")
    doc.bullets([("Unit / component tests", "pytest: application endpoints and validation, metrics format, thread safety, ab parser, result recorder, optimisation rules, manifest structure and QoS rules."),
                 ("Functional tests", "real HTTP calls to every endpoint through Docker and through the Kubernetes Service."),
                 ("Integration tests", "Kubernetes rollout, endpoints, load-balancing, self-healing, Metrics Server, Prometheus targets and series, Grafana API, Ansible."),
                 ("Performance tests", "Chapter 9 load-test matrix.")])
    doc.h2("12.2 Test Cases and Actual Results")
    tr = read_csv("evidence/testing_report.csv")
    if tr:
        n = {s: sum(r["status"] == s for r in tr) for s in ("PASS", "FAIL", "SKIP")}
        doc.p(f"Test run of {tr[0]['timestamp'][:19].replace('T', ' ')}: {n['PASS']} passed, {n['FAIL']} failed, "
              f"{n['SKIP']} skipped (out of {len(tr)}). Full output of every case is in evidence/system_tests/<ID>.log.")
        doc.table(["ID", "Description", "Expected", "Actual", "Status", "Evidence"],
                  [[r["tc_id"], r["description"], r["expected"], r["actual"], r["status"], r["evidence"].split("/")[-1]] for r in tr],
                  caption="System test report (evidence/testing_report.csv)", widths=[1.2, 3.4, 3.2, 5.0, 1.3, 1.6], font_size=8)
    else:
        doc.pending("run `./scripts/system_test.sh`; it executes 20 test cases and writes evidence/testing_report.csv.")
    doc.h2("12.3 Screenshots and Evidence")
    if not screenshots(doc, "*.png", "Screenshot"):
        doc.pending("place screenshots (Grafana dashboard, Prometheus targets, kubectl output, ab run) in "
                    "evidence/screenshots/ as PNG files and re-run `make docs`.")


BUILD_CHALLENGES = [
    ("Load test reported thousands of failed requests",
     "Apache Benchmark counts a response as 'failed' when its length differs from the first one; the app's JSON "
     "includes the pod name and duration, so lengths vary although all responses were HTTP 200. In the 1-replica run "
     "ab's internal exception counter also looped (22,834,144) after one receive error.",
     "Parser now records ab's breakdown and counts only Connect/Receive failures (5xx counted as non-2xx); existing "
     "raw outputs re-parsed with load-testing/reparse_results.py; future runs use ab -l (variable length)."),
    ("Load balancing hidden by port-forward",
     "`kubectl port-forward svc/kro-app` connects to one pod only, so adding replicas would show no benefit.",
     "Load tests use the NodePort (minikube IP:30080) or an in-cluster ab pod; TC09 verifies requests reach >= 2 pods."),
    ("Prometheus metrics with several Gunicorn workers",
     "Each Gunicorn worker process has its own memory, so in-process counters would be split and inconsistent.",
     "One worker with 4 threads per pod; scale with replicas. Documented in gunicorn.conf.py."),
    ("pandas AttributeError on optional CSV column",
     "`df.get('non_2xx', 0)` returns a plain int when the column is missing, and `.fillna()` failed (found by unit tests).",
     "Added a `col()` helper that always returns a numeric Series; covered by tests."),
    ("QoS class of the memory-limit demo pod",
     "The demo pod had memory request == limit but CPU request (100m) != limit (250m); it was first assumed Guaranteed.",
     "The test that re-implements Kubernetes QoS rules showed it is Burstable; expectation corrected."),
    ("Docker read-only container",
     "`--tmpfs /dev/shm` duplicated Docker's default /dev/shm mount.",
     "Only /tmp is mounted as tmpfs; Gunicorn's worker_tmp_dir uses the default /dev/shm."),
    ("Read-only root filesystem in Kubernetes",
     "Python and Gunicorn need writable temporary space.",
     "PYTHONDONTWRITEBYTECODE=1 plus emptyDir volumes for /tmp and an in-memory /dev/shm."),
]


def ch13(doc):
    doc.h1("Chapter 13: Challenges and Troubleshooting")
    doc.h2("13.1 Errors Encountered During Development")
    doc.table(["Problem", "Root cause", "Solution implemented"], [list(c) for c in BUILD_CHALLENGES],
              caption="Issues found and fixed while building the project", widths=[3.6, 6, 6], font_size=9)
    own = re.sub(r"<!--.*?-->", "", read("docs/challenges_log.md", "") or "", flags=re.S)
    if own and own.strip():
        doc.h2("13.2 Issues Encountered While Running the Project")
        for line in own.splitlines():
            line = line.strip()
            if line.startswith("#"):
                doc.h3(line.lstrip("# "))
            elif line.startswith(("- ", "* ")):
                doc.bullets([line[2:]])
            elif line:
                doc.p(line)
    doc.h2("13.3 Common Problems and Fixes")
    doc.table(["Symptom", "Likely cause", "Fix"],
              [["ErrImageNeverPull / ImagePullBackOff for kro-app", "Image not loaded into Minikube", "make image (docker build + minikube image load)"],
               ["kubectl top: metrics not available yet", "metrics-server needs ~60 s after start", "Wait, then retry; check kubectl -n kube-system get pods"],
               ["Cannot reach 192.168.49.2:30080", "macOS/Windows docker driver", "Use minikube service kro-app -n kro --url, or AB_MODE=cluster"],
               ["Prometheus cadvisor target down (403)", "ClusterRole not applied", "kubectl apply -f monitoring/prometheus/prometheus.yaml"],
               ["Pod OOMKilled", "Memory above limit", "kubectl describe pod; raise memory limit"],
               ["ab: apr_socket_recv: Connection reset", "Too much concurrency for a small pod", "Lower CONCURRENCY or raise CPU limit"],
               ["permission denied on /var/run/docker.sock", "User not in docker group", "sudo usermod -aG docker $USER and log in again"]],
              caption="Troubleshooting guide", widths=[4.5, 4.5, 6.5], font_size=9)
    doc.h2("13.4 Lessons Learned")
    doc.bullets(["Resource settings must be based on measurement; defaults are almost always wrong in one direction.",
                 "CPU limits throttle; memory limits kill - they need different safety margins.",
                 "Test the measurement method itself (e.g. port-forward bypassing load balancing) before trusting results.",
                 "Automated tests catch wrong assumptions early, including assumptions about Kubernetes behaviour.",
                 "Keeping configuration as code (YAML, dashboard generator, playbooks) makes the whole platform reproducible."])


def ch14(doc, recs, exp, tr):
    doc.h1("Chapter 14: Conclusion and Future Enhancements")
    doc.h2("14.1 Project Achievements")
    doc.p("The project delivers a reproducible pipeline from source code to data-driven resource recommendations: a "
          "secure containerised Flask service, Kubernetes deployment with requests, limits and probes, a QoS "
          "demonstration, Prometheus/Grafana monitoring, an automated load-test matrix, a Pandas optimisation engine "
          "and Ansible automation.")
    status = []
    status.append(f"Measured configurations: {len(exp)}" if exp else "Load tests: not yet run")
    if recs:
        status.append(f"Measured recommendations: {sum(r['basis'] == 'MEASURED' for r in recs['recommendations'])}")
    if tr:
        status.append(f"System tests: {sum(r['status'] == 'PASS' for r in tr)}/{len(tr)} passed")
    doc.bullets(status)
    doc.h2("14.2 Limitations")
    doc.bullets(["Single-node Minikube: replicas share one machine's CPU, and the load generator runs on the same laptop, so absolute numbers are lower than on a real cluster.",
                 "Synthetic workload: CPU hashing, memory allocation and sleep, not a real business application with a database.",
                 "Recommendations are advisory; they are not applied automatically.",
                 "kubectl top has ~15 s resolution; short tests rely on Prometheus for accuracy."])
    doc.h2("14.3 Future Improvements")
    doc.bullets(["HorizontalPodAutoscaler driven by the recommended CPU target, and comparison with fixed replicas.",
                 "Vertical Pod Autoscaler in recommendation mode as an external baseline for the engine.",
                 "Multi-node cluster (kind or a cloud free tier) to separate load generator and workload.",
                 "CI pipeline (GitHub Actions) running pytest, image build and manifest validation on every push.",
                 "Alertmanager rules for throttling, OOM kills and SLO breaches.",
                 "A small web UI for the recommendation report."])


def ch15(doc):
    doc.h1("Chapter 15: Complete Execution Guide")
    steps = [
        ("Start the project from scratch",
         "git clone <your-repo-url> DEVOPS_PBL && cd DEVOPS_PBL\npython3 -m venv .venv && source .venv/bin/activate\n"
         "pip install -r requirements-tools.txt\n./scripts/check_env.sh\npython3 -m pytest"),
        ("Start each service",
         "./scripts/setup_minikube.sh          # Kubernetes + Metrics Server\n./scripts/build_image.sh             # image inside minikube\n"
         "./scripts/deploy_monitoring.sh       # Prometheus, kube-state-metrics, Grafana"),
        ("Deploy the application", "./scripts/deploy_app.sh\nkubectl -n kro get pods -o wide\ncurl http://$(minikube ip):30080/"),
        ("Access Grafana", "./scripts/access_info.sh             # prints URL, user and password\n"
         "# open http://<minikube-ip>:30300 -> dashboard 'Kubernetes Resource Optimization - Overview'"),
        ("Demonstrate QoS", "./scripts/qos_demo.sh"),
        ("Execute performance tests", "./load-testing/run_experiments.sh   # ~15 minutes; watch Grafana while it runs"),
        ("Generate optimisation recommendations", "python3 -m optimizer.engine\ncat reports/optimization_report.md"),
        ("Run the system tests and build the documentation", "./scripts/system_test.sh\npython3 docs/build_docs.py"),
        ("Do everything with Ansible instead", "cd ansible && ansible-playbook playbooks/site.yml\n"
         "ansible-playbook playbooks/06_load_test.yml && ansible-playbook playbooks/07_optimize.yml"),
        ("Stop the environment", "minikube stop                        # keeps everything for next time"),
        ("Clean up resources", "./scripts/teardown.sh                # delete project namespaces\n./scripts/teardown.sh --delete       # also delete the minikube cluster"),
    ]
    for i, (title, cmd) in enumerate(steps, 1):
        doc.h2(f"15.{i} {title}")
        doc.code(cmd)


def appendix(doc):
    doc.h1("Appendix")
    doc.h2("A. Complete Project Directory Structure")
    doc.code(folder_tree())
    doc.h2("B. Important Terminal Commands")
    doc.table(["Command", "Purpose"],
              [["kubectl -n kro get deploy,pods,svc,endpoints -o wide", "Overall application state"],
               ["kubectl -n kro scale deployment/kro-app --replicas=3", "Change replica count"],
               ["kubectl -n kro set resources deployment/kro-app -c app --requests=cpu=200m --limits=cpu=1", "Change resources"],
               ["kubectl -n kro top pods", "Current CPU/memory per pod"],
               ["kubectl -n kro describe pod <pod>", "Events, QoS class, last termination reason"],
               ["kubectl -n kro logs deploy/kro-app --tail=20", "Application logs"],
               ["kubectl -n kro rollout status deployment/kro-app", "Wait for a rollout"],
               ["ab -t 60 -n 10000000 -c 20 http://<ip>:30080/work?type=cpu&iterations=20000", "One manual load test"],
               ["python3 -m optimizer.engine --slo-p95-ms 300", "Re-run analysis with a stricter latency target"],
               ["make help", "List all project shortcuts"]],
              caption="Important commands", widths=[9, 6.5], font_size=9)
    doc.h2("C. Important YAML Configurations")
    doc.p("The full Deployment, Service and ConfigMap are reproduced in Chapter 7, the Prometheus configuration in "
          "Chapter 8 and the Ansible inventory and deploy playbook in Chapter 11. The Grafana Deployment:")
    doc.code(read("monitoring/grafana/grafana.yaml", ""), max_lines=45, caption="monitoring/grafana/grafana.yaml (excerpt)")
    doc.h2("D. API Endpoint List")
    doc.table(["Endpoint", "Example"],
              [["GET /", "curl http://<ip>:30080/"],
               ["GET /work?type=cpu&iterations=N", "curl 'http://<ip>:30080/work?type=cpu&iterations=50000'"],
               ["GET /work?type=memory&size_mb=N&hold_ms=N", "curl 'http://<ip>:30080/work?type=memory&size_mb=50'"],
               ["GET /work?type=sleep&ms=N", "curl 'http://<ip>:30080/work?type=sleep&ms=200'"],
               ["GET /metrics", "curl http://<ip>:30080/metrics"],
               ["GET /health, GET /ready", "curl http://<ip>:30080/health"]], caption="API endpoints", widths=[6.5, 9])
    doc.h2("E. GitHub Repository")
    remote = None
    try:
        remote = subprocess.run(["git", "-C", str(ROOT), "remote", "get-url", "origin"], capture_output=True,
                                text=True, timeout=5).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    if remote:
        doc.p(f"Repository: {remote}")
    else:
        doc.pending("push the project to GitHub (see README 'Publishing to GitHub'); the URL is read from "
                    "`git remote get-url origin` when this document is generated.")
    doc.h2("F. References")
    doc.bullets(["Kubernetes documentation - Resource Management for Pods and Containers; Configure Quality of Service for Pods; Liveness, Readiness and Startup Probes (kubernetes.io/docs).",
                 "Minikube documentation - Drivers and Addons (minikube.sigs.k8s.io/docs).",
                 "Kubernetes Metrics Server (github.com/kubernetes-sigs/metrics-server).",
                 "Prometheus documentation - Configuration, kubernetes_sd_config, Exposition formats (prometheus.io/docs).",
                 "kube-state-metrics documentation (github.com/kubernetes/kube-state-metrics).",
                 "Grafana documentation - Provisioning (grafana.com/docs).",
                 "Ansible documentation - ansible.builtin collection (docs.ansible.com).",
                 "Apache HTTP Server - ab, Apache HTTP server benchmarking tool (httpd.apache.org/docs).",
                 "Flask documentation - Application Factories (flask.palletsprojects.com).",
                 "Gunicorn documentation - Settings (docs.gunicorn.org).",
                 "pandas documentation (pandas.pydata.org/docs).",
                 "Docker documentation - Dockerfile best practices (docs.docker.com)."])


# --------------------------------------------------------------------------- PDF + TOC
def make_pdf(docx_path: Path) -> Path | None:
    """Uses LibreOffice (if installed) to refresh the TOC and export a PDF."""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        print("LibreOffice not found - skipping PDF (open the .docx in Word and use File > Save As > PDF).")
        return None
    script = Path(__file__).with_name("lo_update_toc.py")
    py = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else shutil.which("python3")  # system python has LibreOffice's uno module
    try:
        r = subprocess.run([py, str(script), str(docx_path), soffice], capture_output=True, text=True, timeout=240)
        if r.returncode == 0 and docx_path.with_suffix(".pdf").exists():
            return docx_path.with_suffix(".pdf")
        print(f"UNO export failed ({r.stderr.strip()[-300:]}); trying plain conversion")
    except (OSError, subprocess.SubprocessError) as e:
        print(f"UNO export not possible ({e}); trying plain conversion")
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(docx_path.parent), str(docx_path)],
                   capture_output=True, timeout=240)
    pdf = docx_path.with_suffix(".pdf")
    return pdf if pdf.exists() else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-pdf", action="store_true")
    ap.add_argument("--student", default="", help='e.g. "Name: Prem | USN: 1XX24MCA00 | College"')
    a = ap.parse_args()

    exp = read_csv("results/experiments.csv") or []
    recs = json.loads(read("reports/recommendations.json", "null") or "null")
    tr = read_csv("evidence/testing_report.csv")
    if exp and not recs:
        print("NOTE: results exist but reports/ is missing - run `python3 -m optimizer.engine` first for Chapter 10.")

    doc = Doc()
    student = [s.strip() for s in a.student.split("|") if s.strip()] or [
        "Submitted by: ______________________", "Register No.: ______________________",
        "Department of Computer Applications (MCA)"]
    doc.title_page(student)
    doc.toc()
    ch1(doc); ch2(doc); ch3(doc); ch4(doc); ch5(doc); ch6(doc); ch7(doc); ch8(doc)
    ch9(doc, exp); ch10(doc, recs); ch11(doc); ch12(doc); ch13(doc); ch14(doc, recs, exp, tr); ch15(doc)
    appendix(doc)

    out = ROOT / f"{OUT_NAME}.docx"
    doc.save(out)
    pending = sum(1 for p in doc.d.paragraphs if p.text.startswith("PENDING"))
    print(f"wrote {out}  ({doc.fig} figures, {doc.tab} tables, {pending} pending items)")
    if not a.no_pdf:
        pdf = make_pdf(out)
        if pdf:
            print(f"wrote {pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
