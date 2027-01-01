"""Draw the end-to-end workflow. From the repository root:
uv run --no-project --with matplotlib python docs/figures/workflow.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Patch

CODE, LOCAL, LLM, HUMAN, DATA = "#dbeafe", "#dcfce7", "#fed7aa", "#e9d5ff", "#e5e7eb"

fig, ax = plt.subplots(figsize=(14, 20))
ax.set_xlim(0, 140)
ax.set_ylim(0, 200)
ax.axis("off")


def box(x, y, w, h, title, text, colour):
    ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.3,rounding_size=1.5",
                                fc=colour, ec="#374151", lw=1.4))
    ax.text(x, y + (1.7 if text else 0), title, ha="center", va="center", fontsize=12.5, weight="bold")
    if text:
        ax.text(x, y - 1.9, text, ha="center", va="center", fontsize=10)


def arrow(start, end, dashed=False):
    ax.annotate("", xy=end, xytext=start, arrowprops=dict(
        arrowstyle="-|>", lw=1.5, color="#374151", ls="--" if dashed else "-", mutation_scale=16))


def path(points, label, at):
    """A dashed loop or side route with right angles."""
    xs, ys = zip(*points[:-1])
    ax.plot(xs, ys, ls="--", lw=1.5, color="#374151")
    arrow(points[-2], points[-1], dashed=True)
    ax.text(*at, label, ha="center", va="center", fontsize=9.5, style="italic",
            bbox=dict(fc="white", ec="none"))


def stage(y, text):
    ax.text(2, y, text, fontsize=13, weight="bold", color="#6b7280")


ax.text(70, 197, "AuditMind AI: how one problem travels through the system", ha="center",
        fontsize=18, weight="bold")

stage(191, "A. DATA COMES IN")
box(40, 183, 46, 9, "Documents", "PDF, Word, Excel, scanned image", DATA)
box(100, 183, 46, 9, "Records", "orders, invoices, payments\n(forms or CSV / Excel import)", DATA)
box(40, 169, 46, 9, "Document worker", "read text / OCR, classify, split,\nmake search vectors", LOCAL)
box(70, 154, 60, 9, "PostgreSQL database", "records + document text + search index", DATA)
arrow((40, 178.5), (40, 173.8))
arrow((40, 164.5), (55, 158.8))
arrow((100, 178.5), (85, 158.8))

stage(146, "B. FIND SUSPICIOUS THINGS")
box(70, 138, 60, 9, '1. Monitoring: 13 rules', 'runs when you press "Check records"', CODE)
box(70, 124, 40, 8, "CASE is created", "no alert = no case", DATA)
arrow((70, 149.5), (70, 142.8))
arrow((70, 133.5), (70, 128.3))

stage(117, 'C. INVESTIGATION (LangGraph)\nstarts on "Investigate"')
box(70, 109, 60, 9, "2. Supervisor", "fixed table: which specialists does this case need?", CODE)
arrow((70, 120), (70, 113.8))
for x, title, text in ((22, "3a. Invoice", "code: do totals add up?\nLLM: read the bill"),
                       (54, "3b. Contract", "local: find clauses\nLLM: allowed or not?"),
                       (86, "3c. Policy", "code: approval present?\nLLM: judge policy text"),
                       (118, "3d. Vendor", "code + graph: links\nLLM: innocent reasons")):
    box(x, 93, 29, 11, title, text, LLM)
    arrow((70, 104.5), (x, 98.8))
    arrow((x, 87.2), (70, 80.3))
box(70, 76, 60, 8, "4. Evidence", "attach the proof records to each finding", CODE)
box(70, 63, 60, 8, "5. Financial", "calculate the money involved", CODE)
box(70, 49, 60, 9, "6. Verification", "LLM tries to disprove; code has the last word", LLM)
box(70, 35, 60, 9, "7. Report", "LLM writes the words; code fills in every number", LLM)
arrow((70, 71.7), (70, 67.3))
arrow((70, 58.7), (70, 53.8))
arrow((70, 44.5), (70, 39.8))
path([(100.5, 49), (137, 49), (137, 109), (100.5, 109)],
     "needs more info:\nask again\n(max 2 rounds)", (126, 66))

ax.text(7, 28, "D. DECISION", fontsize=13, weight="bold", color="#6b7280")
box(70, 21, 60, 9, "8. Human review (graph pauses here)", "approve / reject / escalate / ask for more", HUMAN)
box(70, 7, 40, 8, "Case closed", "saved in the audit log", DATA)
arrow((70, 30.5), (70, 25.8))
arrow((70, 16.5), (70, 11.3))
ax.text(86, 14, "approve or reject", fontsize=9.5, style="italic")
path([(39.5, 21), (4, 21), (4, 109), (39.5, 109)], '"get more\nevidence"', (10, 66))
path([(100.5, 23), (122, 23), (122, 17), (100.5, 17)], "escalate:\na manager\ndecides", (131, 20))

ax.legend(handles=[Patch(fc=c, ec="#374151", label=t) for c, t in (
    (CODE, "Plain code (script), no AI"), (LOCAL, "Small AI models on your machine (not an LLM)"),
    (LLM, "Code + LLM (Claude). LLM is OFF by default"), (HUMAN, "A person"), (DATA, "Data"))],
    loc="lower left", bbox_to_anchor=(0, -0.035), ncol=3, fontsize=10.5, frameon=False)

out = Path(__file__).with_name("workflow.png")
fig.savefig(out, dpi=150, bbox_inches="tight", facecolor="white")
print(out)
