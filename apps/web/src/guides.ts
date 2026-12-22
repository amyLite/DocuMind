import {
  BookOpen, BookUser, Braces, Bug, ClipboardCheck, FileJson, Gauge, Globe,
  Landmark, Monitor, Package, ReceiptText, ScanText, Terminal, Workflow, type LucideIcon,
} from 'lucide-react'

export const repository = 'https://github.com/amyLite/DocuMind'
export const resources = [
  ['Project README', repository + '#readme'],
  ['Python package', 'https://pypi.org/project/documind-extract/'],
  ['OpenAPI schema', '/openapi.json'],
]

export type Snippet = { language: 'Terminal' | 'Python' | 'Output'; code: string }
export type Section = {
  id: string
  title: string
  text: string
  snippets?: Snippet[]
  rows?: [string, string][]
  note?: string
  comparison?: boolean
  sample?: 'binding' | 'statement' | 'conflict' | 'paid'
  links?: string[][]
}
export type Guide = {
  id: string
  title: string
  group: 'Getting started' | 'Examples' | 'Reference' | 'Development'
  icon: LucideIcon
  summary: string
  platform?: boolean
  sections: Section[]
}

const shell = (code: string): Snippet => ({ language: 'Terminal', code })
const python = (code: string): Snippet => ({ language: 'Python', code })
const output = (code: string): Snippet => ({ language: 'Output', code })
const version = '0.1.0a4'
const install = 'python -m pip install documind-extract==' + version
const ocrInstall = 'python -m pip install "documind-extract[ocr]==' + version + '"'
const clone = 'git clone ' + repository + '.git\ncd DocuMind'
const origin = window.location.origin

export function guides(windows: boolean): Guide[] {
  const activate = windows ? '.\\.venv\\Scripts\\Activate.ps1' : 'source .venv/bin/activate'
  const create = (windows ? 'py -3' : 'python3') + ' -m venv .venv\n' + activate
  const curl = windows ? 'curl.exe' : 'curl'
  const start = 'python -m apps.api'
  return [
    {
      id: 'quickstart', title: 'Quickstart', icon: BookOpen, group: 'Getting started', platform: true,
      summary: 'Install the Python SDK and extract two line items and a total from a sample invoice.',
      sections: [
        {
          id: 'install', title: 'Install DocuMind',
          text: 'Start in an empty folder with Python 3.11 or newer. These commands create a virtual environment and install the SDK and command-line tool from PyPI.',
          snippets: [shell(create + '\n' + install)],
        },
        {
          id: 'sample', title: 'Scan a sample invoice',
          text: 'Save the synthetic invoice in your working folder. Run the command below to print the scan as JSON. This PDF has selectable text, so you can skip OCR and AI.',
          sample: 'binding',
          snippets: [shell('documind scan binding.pdf --type invoice')],
        },
        {
          id: 'python', title: 'Read the result in Python',
          text: 'Save this as `scan.py` beside `binding.pdf` and run `python scan.py` in the same environment.',
          snippets: [python(`from documind_extract import DocumentScanner

scan = DocumentScanner().scan("binding.pdf")
for row in scan.line_items:
    print(row["description"].value, row["amount"].value)

total = scan.fields["total"]
print(total.currency, total.value, "on page", total.page)`),
            output('Hard cover 25.00\nSpine 5.00\nGBP 36.00 on page 1')],
          note: 'The items add up to GBP 30 before tax. A completed scan still needs review. Check for missing fields and unresolved values before using your own data.',
          links: [['Handle missing values', '#developer/invoices'], ['Understand checks', '#developer/results']],
        },
      ],
    },
    {
      id: 'installation', title: 'Installation', icon: Package, group: 'Getting started', platform: true,
      summary: 'Install the SDK and CLI from PyPI for invoices, statements and passports. Use the checkout to run the web app.',
      sections: [
        {
          id: 'environment', title: 'Create an environment',
          text: 'Check for Python 3.11 or newer. Run these commands once in your project directory. In a new terminal, repeat just the activation command.',
          snippets: [shell((windows ? 'py -3' : 'python3') + ' --version\n' + create)],
        },
        {
          id: 'pypi', title: 'Install from PyPI',
          text: 'Choose one command. The first reads digital PDFs. The second includes RapidOCR and its models for scanned PDFs, PNG and JPEG files. Both install the CLI without a Git clone.',
          snippets: [shell(install), shell(ocrInstall)],
          note: 'The package is `documind-extract`, the Python import is `documind_extract` and the terminal command is `documind`. The package named `documind` is a different project.',
        },
        {
          id: 'checkout', title: 'Install the working tree',
          text: 'For features under development, start in the DocuMind repository that contains this app. To obtain a separate copy, clone the repository first and check that your branch includes the features you need.',
          snippets: [shell(clone), shell(create + '\npython -m pip install -e ".[dev,server,ocr]"')],
          note: 'For a minimal editable SDK use `python -m pip install -e .`. The developer extras add testing, the local service and OCR. Build the browser client separately.',
          links: [['Build the review app', '#developer/local-app'], ['Install Qwen', '#developer/ocr-ai/qwen']],
        },
        {
          id: 'verify', title: 'Verify the installation',
          text: 'Run the checks in the active environment. The module command works even when your shell cannot find the CLI.',
          snippets: [shell('python -m pip show documind-extract\npython -m documind_extract --version\npython -m documind_extract scan --help')],
        },
      ],
    },
    {
      id: 'local-app', title: 'Local review app', icon: Monitor, group: 'Getting started', platform: true,
      summary: 'Build the React client and run it with the Python API on one local address.',
      sections: [
        {
          id: 'build', title: 'Build and start',
          text: 'From the repository root, use Python 3.11+ and Node.js 22.19+ with npm. Installation needs internet access. Omit `,ocr` for native PDFs only.',
          snippets: [shell(create + '\npython -m pip install -e ".[server,ocr]"\npython -m apps.api.schema\nnpm --prefix apps/web ci\nnpm --prefix apps/web run build\n' + start)],
          note: 'Open the URL printed in the terminal. The launcher tries ports 8000 through 8010 on 127.0.0.1. This tab is using `' + origin + '`.',
        },
        {
          id: 'restart', title: 'Restart an existing build',
          text: 'Press Ctrl+C to stop the server. To restart from the checkout, activate its environment and launch the app. Use `--port 8765` to require a particular free port.',
          snippets: [shell(activate + '\n' + start)],
          note: 'After API contract changes, regenerate the schema and rebuild the web client. Restart after installing OCR.',
        },
        {
          id: 'restrict', title: 'Restrict document types',
          text: 'Set `DOCUMIND_DOCUMENT_TYPES` to a comma-separated list of allowed types before starting the server. The selector, API and workers use this list. Start again without it to restore all types.',
          snippets: [shell(windows
            ? '$env:DOCUMIND_DOCUMENT_TYPES = "invoice,bank_statement"\npython -m apps.api\nRemove-Item Env:DOCUMIND_DOCUMENT_TYPES'
            : 'DOCUMIND_DOCUMENT_TYPES=invoice,bank_statement python -m apps.api')],
        },
        {
          id: 'review', title: 'Review and export',
          text: 'Use Scanner to choose a file or a sample. Select a field to highlight its source. Apply a correction to rerun the checks, or Reset to restore the original. Arrow keys move between financial fields. Enter opens an editor and Escape closes it.',
          note: 'Export a draft or confirm your review before downloading. Clear removes the working session from this tab. Downloads remain on disk. Keep this unauthenticated service on loopback.',
          links: [['Open scanner', '#scanner'], ['Use the HTTP API', '#developer/api']],
        },
        {
          id: 'docker', title: 'Run with Docker Compose',
          text: 'The default container reads native PDFs and binds to 127.0.0.1:8000. Set `DOCUMIND_EXTRAS=server,ocr` in the shell before building to include OCR. Run the second command to stop the service.',
          snippets: [shell('docker compose -f deploy/compose.yaml up --build'), shell('docker compose -f deploy/compose.yaml down')],
        },
      ],
    },
    {
      id: 'ocr-ai', title: 'OCR & local AI', icon: ScanText, group: 'Getting started', platform: true,
      summary: 'RapidOCR reads images. Optional Qwen helps interpret unclear invoice headings and billing terms. They can run independently.',
      sections: [
        {
          id: 'rapidocr', title: 'Enable RapidOCR',
          text: 'In the checkout environment, install the OCR extra. For the published package use the PyPI OCR option under Installation. Text pages can still use native extraction.',
          snippets: [shell('python -m pip install -e ".[ocr]"\ndocumind scan tests/fixtures/synthetic/rotated.png --ocr rapidocr'),
            python(`from documind_extract import DocumentScanner, rapidocr_ready

print("OCR ready", rapidocr_ready())
scan = DocumentScanner(ocr="rapidocr").scan("scan.png")
for page in scan.pages:
    print(page.number, page.method)`)],
          note: 'Replace `scan.png` with your file. Page methods are `native`, `ocr` and `mixed`. To override automatic orientation, pass clockwise `rotation=90` to scan.',
        },
        {
          id: 'qwen', title: 'Install Qwen',
          text: 'For a standalone environment, install uv and run the installer below. It creates a separate SDK environment in your home folder, installs llama-cpp-python, verifies the 1.12 GB Qwen2.5-1.5B-Instruct Q4_K_M download and tests inference. OCR is a separate extra.',
          snippets: [shell('uvx --from documind-extract==' + version + ' documind-install\n' + (windows
            ? '& "$HOME\\.documind\\venv\\Scripts\\documind.exe" --version'
            : '~/.documind/venv/bin/documind --version'))],
          rows: [['Apple Silicon macOS', 'Metal'], ['Windows x64', 'CPU'], ['Linux x64 or ARM64', 'CPU']],
          note: 'The installer excludes Intel Macs and native Windows ARM64. Run `documind scan invoice.pdf --ai auto` in the installed environment to enable Qwen for a digital invoice. Scanning never downloads weights.',
          links: [['Install uv', 'https://docs.astral.sh/uv/getting-started/installation/']],
        },
        {
          id: 'enable', title: 'Use Qwen in the checkout',
          text: 'Run the project installer from the repository root. Activate its environment and add the server and OCR extras if needed. Restart the built app and enable Use local Qwen in Scan settings, or opt in from Python.',
          snippets: [shell((windows ? 'py -3' : 'python3') + ' install.py\n' + activate + '\npython -m pip install -e ".[server,ocr]"'),
            python(`from documind_extract import DocumentScanner

scanner = DocumentScanner(ocr="rapidocr", ai="auto")
scan = scanner.scan("invoice.pdf", document_type="invoice")
print(scan.timings_ms.get("local_ai"), scan.warnings)`)],
          note: 'AI is off by default. A missing local_ai timing can mean no fallback was needed. The app allows five seconds after a preliminary result. Editing cancels the optional check. Bank statements and passports skip invoice AI.',
        },
        {
          id: 'engines', title: 'Compare OCR engines',
          text: 'For the alternative backends, install the Tesseract 5 executable first. These checkout commands download and verify the required assets before comparing the engines on synthetic inputs.',
          snippets: [shell('tesseract --version\npython -m pip install -e ".[dev,ocr,paddle]"\npython -m documind_extract.ocr.install tesseract\npython -m documind_extract.ocr.install paddle\npython -m benchmarks.ocr')],
        },
      ],
    },
    {
      id: 'invoices', title: 'Invoices', icon: ReceiptText, group: 'Examples',
      summary: 'Read printed fields, inspect line items and trace a payment across pages.',
      sections: [
        {
          id: 'fields', title: 'Read fields and evidence', sample: 'binding',
          text: 'Use one invoice per file. A missing field can be None. A field with conflicting readings can retain its original text while its normalized value is None.',
          snippets: [python(`from documind_extract import DocumentScanner

scan = DocumentScanner().scan("binding.pdf", document_type="invoice")
for key in ("invoice_id", "supplier", "issue_date", "currency", "total"):
    field = scan.fields.get(key)
    if field is None or field.value is None:
        print(key, "needs review")
    else:
        print(key, field.value, field.page, field.bbox)`)],
        },
        {
          id: 'rows', title: 'Inspect items and tables',
          text: 'Continue with the scan above. Line items contain normalized charges. Tables retain printed columns, empty cells and reference data. Links connect matching identifiers across tables.',
          snippets: [python(`for item in scan.line_items:
    print({k: v.value if v else None for k, v in item.items()})

for table in scan.tables:
    print(table.page, table.role, [h.raw for h in table.headers])
    for row in table.rows:
        print([cell.raw if cell else None for cell in row])

if scan.coverage:
    print(scan.coverage.checked_rows, "of", scan.coverage.charge_rows)
    print(scan.coverage.gaps)`)],
          note: 'A row counts as checked when at least one calculation was conclusive. A subtotal can pass even when the document omits the quantity or rate needed to verify each charge.',
        },
        {
          id: 'payment', title: 'Trace a payment', sample: 'paid',
          text: 'Total is the gross invoice amount. Amount paid is a payment. Balance due is the amount outstanding. If only a payment and balance are printed, the gross total can remain empty.',
          snippets: [python(`from documind_extract import DocumentScanner

scan = DocumentScanner().scan("paid.pdf")
for key in ("total", "amount_paid", "balance_due"):
    field = scan.fields.get(key)
    if field:
        print(key, field.raw, field.value, "page", field.page)`)],
          links: [['Correct a mismatch', '#developer/corrections']],
        },
      ],
    },
    {
      id: 'statements', title: 'Bank statements', icon: Landmark, group: 'Examples',
      summary: 'Reconcile an English statement for one deposit account in one currency.',
      sections: [
        {
          id: 'transactions', title: 'Read transactions', sample: 'statement',
          text: 'Use a file with a labeled period, opening and closing balances and a transaction table. This example keeps the printed order and uses negative amounts for debits.',
          snippets: [python(`from documind_extract import DocumentScanner

scan = DocumentScanner().scan("statement.pdf", document_type="bank_statement")
for row in scan.transactions:
    print(row["posting_date"].value, row["description"].value,
          row["amount"].value, row["balance"].value)`)],
          note: 'The sample has two separate AED 62.75 purchases. Both count. The account reference is masked, but the original preview and transaction text may still contain sensitive data.',
        },
        {
          id: 'balances', title: 'Check a running balance',
          text: 'Continue with the sample. This deliberate change to the second transaction should raise a balance discrepancy. The original scan stays intact.',
          snippets: [python(`from documind_extract import Edit, review_document

review = review_document(scan, [Edit(field="amount", row=1, value="-60.00")])
print(review.review_reasons)
for check in review.checks:
    if check.outcome == "fail":
        print(check.id, check.calculation)`)],
        },
        {
          id: 'fixtures', title: 'Run the checkout examples',
          text: 'Try the standard, reverse-order and missing-balance examples from the repository root.',
          snippets: [shell('python examples/statement.py\npython examples/statement.py tests/fixtures/synthetic/statement_reverse.pdf\npython examples/statement.py tests/fixtures/synthetic/statement_gap.pdf')],
        },
      ],
    },
    {
      id: 'passports', title: 'Passports', icon: BookUser, group: 'Examples',
      summary: 'Use the OCR extra for scanned TD3 identity pages and an optional matching address page.',
      sections: [
        {
          id: 'input', title: 'Prepare a passport',
          text: 'Keep both machine-readable lines visible. For front and back, put the identity page first and the address page second in one PDF. The repeated passport number must match the verified identity page. If the pages cannot be linked, submit the identity page alone.',
          note: 'The SDK, CLI and API return personal data. Use private files only on a trusted machine. Avoid logging the result. Browser exports are redacted by default.',
          links: [['Install from PyPI', '#developer/installation/pypi'], ['Set up OCR', '#developer/ocr-ai/rapidocr']],
        },
        {
          id: 'scan', title: 'Limit intake to passports',
          text: 'Replace `passport.pdf` with your local file. Print only the check names and outcomes. The scanner compares the visual fields with the machine-readable zone (MRZ) where possible.',
          snippets: [python(`from documind_extract import DocumentScanner

scanner = DocumentScanner(ocr="rapidocr", allowed_document_types=["passport"])
scan = scanner.scan("passport.pdf", document_type="passport")
print(scan.document_type, scan.status, len(scan.pages))
for check in scan.checks:
    print(check.id, check.outcome)`)],
        },
        {
          id: 'review', title: 'Review identity details',
          text: 'Select Front or Back to inspect the source. Check the name, date of birth, expiry, document number and nationality against the print and MRZ. Transliteration, glare or an ambiguous century can require manual confirmation.',
          note: 'Consistency checks cannot authenticate a passport, read a chip or verify identity.',
          links: [['Passport layout study', repository + '/blob/main/docs/passport-layouts.md']],
        },
      ],
    },
    {
      id: 'corrections', title: 'Review & corrections', icon: ClipboardCheck, group: 'Examples',
      summary: 'Compare a printed amount with the calculation and keep corrections separate from the source.',
      sections: [
        {
          id: 'inspect', title: 'Find a mismatch', sample: 'conflict',
          text: 'This invoice prints AED 1,850.00. The subtotal and tax add up to AED 1,050.00. The difference is expected minus observed, so a negative difference means the calculation is lower.',
          snippets: [python(`from documind_extract import DocumentScanner

scan = DocumentScanner().scan("conflict.pdf")
for check in scan.checks:
    if check.outcome == "fail" and check.calculation:
        calc = check.calculation
        print(check.id, calc.basis, calc.expected, calc.difference)`),
            output('invoice_sum Subtotal + tax 1050.00 -800.00')],
        },
        {
          id: 'apply', title: 'Apply an edit',
          text: 'Continue with the sample. Verify the supporting amounts first. A failed check can indicate a mistake in any operand. In the current checkout, review_document accepts all supported document types.',
          snippets: [python(`from documind_extract import Edit, review_document

edits = [Edit(field="total", value="1050.00")]
review = review_document(scan, edits)
print("Original", scan.fields["total"].value)
print("Reviewed", review.fields["total"])
print(review.review_reasons)`)],
          note: 'Send values as strings. Use ISO dates and decimal amounts. Supply a zero-based row for a line item or transaction. To reset, call `review_document(scan, [])`.',
        },
        {
          id: 'export', title: 'Export a draft',
          text: 'For the synthetic example above, save the original and reviewed results together. A browser draft JSON also keeps the evidence and edits. CSV exports only the charge or transaction rows.',
          snippets: [python(`import json
from pathlib import Path

draft = {"result": scan.model_dump(mode="json"), "review": review.model_dump(mode="json")}
Path("draft.json").write_text(json.dumps(draft, indent=2), encoding="utf-8")`)],
        },
      ],
    },
    {
      id: 'sdk', title: 'Python SDK', icon: Braces, group: 'Reference',
      summary: 'Import DocumentScanner from documind_extract. The following signatures describe this checkout.',
      sections: [
        {
          id: 'scanner', title: 'DocumentScanner',
          text: 'Reuse one instance for sequential calls. The OCR adapter loads on demand. Optional restrictions apply to explicit and automatically detected document types.',
          snippets: [python(`from documind_extract import DocumentScanner

scanner = DocumentScanner(allowed_document_types=["invoice", "bank_statement"])
scan = scanner.scan("binding.pdf")
print(scan.document_type, scan.status)`)],
          rows: [
            ['allowed_document_types', 'A nonempty collection of invoice, bank_statement or passport. Omit to allow all supported types.'],
            ['ocr', 'An installed OCR engine or adapter. Defaults to None.'],
            ['model_dir', 'Optional local directory for verified OCR assets.'],
            ['ai', 'off by default. auto permits an eligible local invoice fallback.'],
            ['max_pages', 'An integer from 1 through 10. Defaults to 10.'],
            ['max_bytes', 'A positive byte limit. Defaults to 15,000,000.'],
            ['offline', 'Must be True. Processing stays local.'],
          ],
        },
        {
          id: 'scan', title: 'scanner.scan',
          text: 'Returns a ScanResult. Check the detected type before reading type-specific fields. An uncertain automatic result can have type `unknown` with empty fields.',
          rows: [
            ['source', 'File path, path-like object or document bytes. PDF, PNG and JPEG are supported.'],
            ['document_type', 'auto by default. Choose invoice, bank_statement or passport to enforce a type.'],
            ['locale', 'en-GB for day first or en-US for month first. Unresolved dates remain available for review.'],
            ['rotation', 'Optional clockwise OCR override of 0, 90, 180 or 270 degrees.'],
          ],
        },
        {
          id: 'errors', title: 'Handle errors',
          text: 'Catch specific errors before the shared DocuMindError base class. Supply one readable, unencrypted document per call.',
          snippets: [python(`from documind_extract import DocumentScanner, DocuMindError, EngineUnavailableError

try:
    result = DocumentScanner().scan("binding.pdf")
except EngineUnavailableError:
    print("Enable a local OCR engine.")
except DocuMindError as error:
    print(type(error).__name__)
else:
    print(result.status, result.review_reasons)`)],
          links: [['Scan errors', '#developer/troubleshooting'], ['ScanResult fields', '#developer/results']],
        },
      ],
    },
    {
      id: 'cli', title: 'Command line', icon: Terminal, group: 'Reference',
      summary: 'The CLI prints a JSON result to standard output. Run commands inside your active environment.',
      sections: [
        {
          id: 'usage', title: 'Scan a file',
          text: 'From the checkout root, use a bundled PDF or replace the path with your file. Paths starting with a slash refer to the filesystem root on macOS and Linux.',
          snippets: [shell('documind --version\ndocumind scan --help\ndocumind scan tests/fixtures/synthetic/clean.pdf --type invoice\ndocumind scan tests/fixtures/synthetic/statement.pdf --type bank_statement')],
        },
        {
          id: 'flags', title: 'Choose scan options',
          text: 'These options describe the current checkout. For an image, install the OCR extra and run the example below.',
          snippets: [shell('documind scan tests/fixtures/synthetic/rotated.png --ocr rapidocr')],
          rows: [
            ['--type', 'auto, invoice, bank_statement or passport'],
            ['--locale', 'en-US or en-GB'],
            ['--ocr', 'rapidocr, tesseract or paddle'],
            ['--model-dir', 'Verified OCR assets directory. Requires --ocr.'],
            ['--rotation', '0, 90, 180 or 270. Requires --ocr.'],
            ['--ai', 'off or auto. Qwen applies only to eligible invoices.'],
          ],
        },
        {
          id: 'output', title: 'Save JSON',
          text: 'Exit code 0 means a scan completed, including results needing review. Code 1 indicates a scan error and 2 indicates invalid arguments. Errors go to standard error.',
          snippets: [shell('python -m documind_extract scan tests/fixtures/synthetic/clean.pdf > scan.json')],
          note: 'CLI output is unredacted. Keep saved files private.',
        },
      ],
    },
    {
      id: 'api', title: 'HTTP API', icon: Globe, group: 'Reference', platform: true,
      summary: 'The browser and API share a loopback origin. Commands below use the address serving this page.',
      sections: [
        {
          id: 'health', title: 'Check the server',
          text: 'GET /health/live confirms the service is running. GET /health/ready reports enabled types, OCR readiness and upload limits.',
          snippets: [shell(curl + ' -fsS ' + origin + '/health/live\n' + curl + ' -fsS ' + origin + '/health/ready')],
          links: [['OpenAPI schema', '/openapi.json'], ['Server readiness', '/health/ready']],
        },
        {
          id: 'scan', title: 'POST /v1/scan', sample: 'conflict',
          text: 'Send one multipart file. Download the sample into your working directory first. This command saves the response for the next step.',
          snippets: [shell(curl + ' -fsS -F file=@conflict.pdf -F document_type=invoice -o scan.json ' + origin + '/v1/scan')],
          rows: [
            ['file', 'Required. One PDF, PNG or JPEG. Up to 15 MB, 10 pages and 16 megapixels per raster image.'],
            ['document_type', 'auto (default), invoice, bank_statement or passport. The server can restrict this list.'],
            ['locale', 'Optional en-US or en-GB date convention.'],
            ['ai', 'off (default) or auto. With auto, Accept: application/x-ndjson requests progressive results.'],
          ],
          note: 'The default response is one JSON object. A stream can deliver a pending scan before done. Keep preliminary data for review if a timeout or error follows.',
        },
        {
          id: 'validate', title: 'POST /v1/validate',
          text: 'Send JSON with the original scan under `result` and the complete list of active edits under `edits`. This example uses the Python standard library. It changes the sample total without re-uploading the PDF.',
          snippets: [python(`import json
from pathlib import Path
from urllib.request import Request, urlopen

scan = json.loads(Path("scan.json").read_bytes())
payload = {"result": scan, "edits": [{"field": "total", "value": "1050.00"}]}
request = Request(
    "${origin}/v1/validate",
    data=json.dumps(payload).encode(),
    headers={"Content-Type": "application/json"},
)
with urlopen(request, timeout=10) as response:
    print(json.load(response)["fields"]["total"])`)],
          note: 'Up to 256 edits and 3 MB per review request. Send an empty list to restore the original. Client-provided results are untrusted. Rescan the original before automated posting.',
        },
        {
          id: 'limits', title: 'Service limits',
          text: 'One scan runs at a time in a separate process with a 60-second deadline. The service rejects cross-origin browser calls. It has no authentication. Keep it on your own machine and use trusted files.',
          links: [['HTTP error codes', '#developer/troubleshooting/http']],
        },
      ],
    },
    {
      id: 'results', title: 'Results & checks', icon: FileJson, group: 'Reference',
      summary: 'Preserve source evidence and distinguish missing data from a failed calculation.',
      sections: [
        {
          id: 'schema', title: 'ScanResult',
          text: 'Financial results use schema 1.0. Passport and unknown results in this checkout use 1.1. Use `scan.model_dump_json(indent=2)` for JSON and `ScanResult.model_validate_json(data)` to read a saved scan.',
          rows: [
            ['document_type', 'invoice, bank_statement, passport or unknown.'],
            ['status, review_reasons', 'The preview defaults to review, including uncalibrated_policy. Passing arithmetic alone does not approve a document.'],
            ['pages', 'One-based page number and extraction method.'],
            ['fields', 'Map of names to Field objects or null. A null normalized value can still have raw evidence.'],
            ['line_items, transactions', 'Ordered sets of fields for charges or bank movements.'],
            ['tables, links', 'Printed cells and cross-table references. Table, row and column indices start at zero.'],
            ['checks, coverage', 'Check outcomes and invoice coverage gaps. Coverage can be null.'],
            ['warnings, storage_proposal', 'Processing limitations and optional evidence for a storage rule.'],
            ['timings_ms, engine_versions', 'Per-stage timings in milliseconds and engine versions.'],
          ],
        },
        {
          id: 'evidence', title: 'Field evidence',
          text: 'Use `raw` for printed text, `value` for normalized data and `currency` for monetary fields. Python uses Decimal for money and date for calendar dates. JSON represents both as strings.',
          note: 'Each source span identifies a one-based page, native or OCR source and a normalized bounding box in left, top, right, bottom order. Check `additional_spans` for continuations and `candidates` for conflicting readings.',
        },
        {
          id: 'checks', title: 'Interpret check outcomes',
          text: 'A check can pass, fail or remain unknown when evidence is insufficient. A calculation can include the expected value, its basis and the difference from the printed amount.',
          rows: [
            ['invoice_sum', 'Reconcile the gross total with the base amount, tax and applicable adjustments.'],
            ['items_sum', 'Compare item amounts with the printed subtotal.'],
            ['payment_balance', 'Compare the printed balance with the gross total less payments.'],
            ['Bank balances', 'Reconcile each movement and compare opening balance plus signed movements with the closing balance.'],
            ['Passport checks', 'Compare printed fields, MRZ check digits, dates and linked page numbers where supported.'],
          ],
          links: [['Review a failure', '#developer/corrections']],
        },
      ],
    },
    {
      id: 'workflow', title: 'How scanning works', icon: Workflow, group: 'Reference',
      summary: 'Follow a document from its original pages to the values a reviewer sees.',
      sections: [
        {
          id: 'read', title: 'Read each page',
          text: 'DocuMind tries embedded PDF text first. With a configured engine it can run local OCR on images, unreadable pages and selected regions. A single document can contain native, OCR and mixed pages.',
        },
        {
          id: 'classify', title: 'Identify the document',
          text: 'Auto-detection uses document evidence. Explicit type selection and allowed types limit processing. Invoices use tables and labels, bank statements use transactions and balances, and passports use the printed identity page and MRZ.',
        },
        {
          id: 'check', title: 'Verify and review',
          text: 'Python runs the calculations. Optional local AI can suggest a mapping or interpret a supported invoice condition. Results retain printed evidence for review. No model can establish a missing contractual rate from the invoice alone.',
          note: 'Unfamiliar layouts, handwriting and unsupported terms can leave gaps. A passing check only covers the relationship it evaluated.',
          links: [['Architecture diagram', repository + '#architecture'], ['Development plan', repository + '/blob/main/docs/plan.md']],
        },
      ],
    },
    {
      id: 'testing', title: 'Tests & benchmarks', icon: Gauge, group: 'Development',
      summary: 'Compare processing time and API fees, then run the test suites on your own hardware.',
      sections: [
        {
          id: 'comparison', title: 'DocuMind vs Azure Document Intelligence',
          text: 'Compare a digital invoice and a scanned passport. Estimate time saved and cost savings for 1,000 single-page documents.',
          comparison: true,
          links: [
            ['Invoice benchmark', 'https://www.businesswaretech.com/blog/research-best-ai-services-for-automatic-invoice-processing'],
            ['Azure pricing', 'https://azure.microsoft.com/en-us/pricing/details/document-intelligence/'],
            ['Prebuilt model fees', 'https://learn.microsoft.com/en-us/answers/a/12439288'],
            ['Azure latency', 'https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/concept/troubleshoot-latency'],
          ],
        },
        {
          id: 'tests', title: 'Check the SDK and API',
          text: 'Run from the repository root with the project environment active. Install the development dependencies, run the Python suites and check packaging. Use the example scripts to inspect JSON from bundled invoices and statements.',
          snippets: [shell('python -m pip install -e ".[dev,server,ocr]"\npython -m pytest -q tests apps/api/tests\npython -m ruff check .\npython -m ruff format --check .\npython -m mypy src/documind_extract benchmarks\npython -m build'),
            shell('python examples/invoice.py\npython examples/invoice.py tests/fixtures/synthetic/rotated.png --ocr rapidocr\npython examples/statement.py')],
        },
        {
          id: 'browser', title: 'Run browser tests',
          text: 'Build the review app first. Playwright starts a temporary loopback server and uses synthetic fixtures.',
          snippets: [shell('cd apps/web\nnpx playwright install chromium\nnpm test\ncd ../..')],
          links: [['Build instructions', '#developer/local-app']],
        },
        {
          id: 'benchmark', title: 'Measure accuracy and speed',
          text: 'The digital benchmark prints field accuracy, row matches and warm p95 latency per page. Inspect its JSON report locally. Compare runs on the same hardware.',
          snippets: [shell('python -m benchmarks.run\npython -m json.tool benchmarks/reports/latest.json')],
          note: 'A synthetic benchmark measures these fixtures. It cannot predict accuracy across every new invoice or passport.',
        },
        {
          id: 'suites', title: 'Run focused evaluations',
          text: 'Choose a suite for layout discovery, OCR, unfamiliar invoices, timing, passports or release verification. OCR commands require the OCR extra.',
          snippets: [shell('python -m benchmarks.layouts\npython -m benchmarks.ocr --engines rapidocr --output benchmarks/reports/rapidocr.json\npython -m benchmarks.phase5 --ocr\npython -m benchmarks.phase6 --passes 20\npython -m benchmarks.phase7 --ocr'),
            shell('python -m benchmarks.frozen\npython -m benchmarks.release --ocr')],
          links: [['Release checks', repository + '/blob/main/docs/release.md'], ['Contributing', repository + '/blob/main/CONTRIBUTING.md']],
        },
      ],
    },
    {
      id: 'troubleshooting', title: 'Troubleshooting', icon: Bug, group: 'Development',
      summary: 'Check the environment, input file and local service before changing extraction settings.',
      sections: [
        {
          id: 'setup', title: 'Setup issues',
          text: 'Activate the environment that contains DocuMind and make sure the browser is using the URL printed by that server.',
          rows: [
            ['Import failed', 'Run python -m pip show documind-extract with the same interpreter. Import documind_extract.'],
            ['Address already in use', 'Omit --port to pick a free local port, or run python -m apps.api --port 8765.'],
            ['Passport unavailable', 'Use the checkout with passport support. Check /health/ready, the configured type list and the web build.'],
            ['No local AI timing', 'The model is optional. Check Scan settings, installation and eligibility. A gap does not always trigger Qwen.'],
          ],
        },
        {
          id: 'sdk', title: 'Scanner errors',
          text: 'Start with the synthetic quickstart PDF to separate environment problems from document-specific issues.',
          rows: [
            ['InvalidDocumentError', 'Check the path and permissions. Supply a readable, unencrypted PDF, PNG or JPEG.'],
            ['DocumentLimitError', 'Reduce file size, pages or image resolution.'],
            ['EngineUnavailableError', 'Install the OCR runtime and verified assets in the active environment. Restart the app.'],
            ['DocumentTypeMismatchError', 'The selected type conflicts with the document. Choose the correct type or Auto-detect.'],
            ['DocumentTypeDisabledError', 'Check the configured allowlist.'],
            ['MultipleDocumentsError', 'Submit one passport identity page with an optional matching back page.'],
          ],
        },
        {
          id: 'http', title: 'HTTP error codes',
          text: 'Inspect the response detail locally. Avoid logging document contents or sending sensitive files in bug reports.',
          rows: [
            ['403', 'Use the same local origin as the app.'],
            ['413', 'File, image, page, review or memory limit exceeded.'],
            ['415', 'Check the format and multipart upload.'],
            ['422', 'Check the input, document type and edit values.'],
            ['429', 'Wait for the current scan to finish.'],
            ['503', 'Check the local OCR engine and installed assets.'],
            ['504', 'Scan timed out. Try a smaller document.'],
          ],
          links: [['Report a bug', repository + '/issues'], ['Security policy', repository + '/blob/main/SECURITY.md']],
        },
      ],
    },
  ]
}
