"""Build the committed 1A printed-word multisets from commit 31e98e2.

Run from fee-benchmark/:
    PYTHONPATH=.:tests python tests/gen_one_a_printed_words.py

The test suite reads the JSON. It does not call git.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

from handwriting_pages import HandwritingPages
from madeup_docs import MadeUpDocs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "one_a_printed_words.json"
COMMIT = "31e98e2"


def fixtures():
    items = {
        "margin.pdf": HandwritingPages.margin_original(),
        "margin4.pdf": HandwritingPages.margin_close(),
        "faint-page-7.pdf": HandwritingPages.faint_page7(),
        "logo.pdf": HandwritingPages.logo(),
        "ffx_amounts.pdf": HandwritingPages.amounts_column(),
        "wide-amounts.pdf": HandwritingPages.wide_amount_schedule(),
        "uneven0.pdf": HandwritingPages.uneven(0),
        "uneven1.pdf": HandwritingPages.uneven(1),
        "uneven2.pdf": HandwritingPages.uneven(2),
        "clean-side.pdf": HandwritingPages.clean_side(),
        "clean-margin-number.pdf": MadeUpDocs.clean_margin_print_pdf("margin-number"),
        "contract-scan.pdf": HandwritingPages.contract_scan(),
        "blurred-scan.pdf": HandwritingPages.blurred_scan(),
        "degraded.pdf": MadeUpDocs.degraded_print_pdf(),
        "smudged.pdf": MadeUpDocs.smudged_print_pdf(),
        "blur.pdf": MadeUpDocs.blurred_print_pdf(1.2),
    }
    items.update(HandwritingPages.other_handwriting())
    items.update(HandwritingPages.other_clean())
    return items


def load_one_a():
    root = Path(tempfile.mkdtemp()) / "one_a"
    package = root / "feebench"
    package.mkdir(parents=True)
    listing = subprocess.check_output(
        ["git", "ls-tree", "--name-only", f"{COMMIT}:fee-benchmark/feebench"],
        cwd=ROOT, text=True,
    )
    for filename in listing.splitlines():
        if filename.endswith(".py"):
            data = subprocess.check_output(
                ["git", "show", f"{COMMIT}:fee-benchmark/feebench/{filename}"],
                cwd=ROOT,
            )
            (package / filename).write_bytes(data)
    return root


def read_pages(package_root, name, pdf):
    path = Path(tempfile.mkdtemp()) / name
    path.write_bytes(pdf)
    script = (
        "import json,sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, sys.argv[1])\n"
        "from feebench.reading import DocumentReader\n"
        "pages = DocumentReader.read(Path(sys.argv[2]), sys.argv[3]).pages\n"
        "print(json.dumps([page.body for page in pages]))\n"
    )
    output = subprocess.check_output(
        [sys.executable, "-c", script, str(package_root), str(path), name],
        cwd=str(package_root),
    )
    return json.loads(output)


def main():
    package_root = load_one_a()
    saved = {"commit": COMMIT, "pages": {}}
    for name, pdf in fixtures().items():
        bodies = read_pages(package_root, name, pdf)
        saved["pages"][name] = [
            dict(Counter(word.casefold() for word in body.split()))
            for body in bodies
        ]
        print(name, [sum(page.values()) for page in saved["pages"][name]], flush=True)
    OUT.write_text(json.dumps(saved, indent=2, sort_keys=True) + "\n")
    print("wrote", OUT)


if __name__ == "__main__":
    main()
