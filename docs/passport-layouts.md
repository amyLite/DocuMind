# Passport layout study for UAE intake

22 December 2026 · Development examples · [Phase 7 results](phase-7-results.md)

## What changed

DocuMind routed 8 of 10 public images to passport review before this
change and 10 of 10 afterward. The UAE example had been rotated upside down.
The Philippine example had a damaged second machine-readable line starting
with P, which the extractor mistook for a second identity. These are the same
images used to develop the fixes. They cannot measure accuracy on unseen scans.

RapidOCR now requires stronger orientation votes. The passport reader groups
translated captions, separates adjacent columns such as personal and previous
document numbers, and reads localized month names. It keeps a full name or a
combined parent/spouse label intact without guessing how to split it.
It uses no country-specific coordinates, external services or additional models.

If a date label is missing, a unique printed date with a four-digit year can
be linked to a machine-readable zone (MRZ) date after the date and composite
check digits pass. The original printed date remains available. The review
screen flags this link and leaves the comparison unresolved because the
same evidence was used to select the date. An explicit conflicting date
remains a discrepancy.

## Public references

The EU Council's PRADO records describe document versions for the
[UAE](https://www.consilium.europa.eu/prado/en/ARE-AO-03001/index.html),
[Pakistan](https://www.consilium.europa.eu/prado/en/PAK-AO-02005/index.html)
and [Bangladesh](https://www.consilium.europa.eu/prado/en/BGD-AO-04001/index.html).
The images used for local testing came from the linked Wikimedia Commons
file pages. Each page records its own provenance and license. The images
include samples and redacted pages and may represent different editions.
No reference image or holder data is distributed with DocuMind.

Each row describes one automatic scan using the local RapidOCR engine.
The count includes nonempty output fields excluding separate MRZ evidence.
A field can come from the visible area or the MRZ. “Both” means both lines
were observed at 44 characters each. It does not establish that the text
was correct. No verified field-level answer key exists for these images.

| Layout and image source | Source credit | Populated fields | MRZ lines |
| --- | --- | ---: | --- |
| [UAE](https://commons.wikimedia.org/wiki/File:Emirati_Passport_Bio_data_page.png) | SpiresTech04 | 5 | None |
| [Pakistan](https://commons.wikimedia.org/wiki/File:Pakistan_e-passport_-_data_page.png) | DGIP Pakistan and School for Law and Development, Pakistan | 2 | Partial |
| [Bangladesh](https://commons.wikimedia.org/wiki/File:Bangladeshi_Passport_Bio_Page.jpg) | Tusharkb2 | 3 | None |
| [India](https://commons.wikimedia.org/wiki/File:Indian_Passport_Information_page_Blacked_New.jpg) | Cochinspotter | 4 | Partial |
| [Philippines](https://commons.wikimedia.org/wiki/File:Philippine_passport_%282016_edition%29_data_page_%28cropped%29.jpg) | Department of Foreign Affairs | 7 | Both |
| [Egypt](https://commons.wikimedia.org/wiki/File:Egyptian_Passport_Bio_Page.jpg) | AAA | 2 | None |
| [Germany](https://commons.wikimedia.org/wiki/File:Deutscher_Reisepass_%282024%29_-_Passkartendatenseite.jpg) | Federal Republic of Germany | 7 | Both |
| [France](https://commons.wikimedia.org/wiki/File:French_passport_data_page_sample.jpg) | MonicasHouse | 8 | Both |
| [Spain](https://commons.wikimedia.org/wiki/File:Spanish_passport_data_page_sample.jpg) | MonicasHouse | 8 | Both |
| [Norway](https://commons.wikimedia.org/wiki/File:Norwegian_Passport_Specimen.jpg) | Government of Norway | 7 | Both |

Pakistan and Bangladesh in particular need more independently labelled,
legible examples. Redaction, glare, unusual scripts and missing text can
leave entire fields unresolved. This study covers identity pages. A second
address page still requires a matching passport number and supported labels.
Other reverse-page designs and visa pages remain outside this study.

## Repeating the checks

From the checkout with development and OCR dependencies installed, run

```sh
python -m pytest -q tests/integration/test_passport_layouts.py
python -m benchmarks.phase7 --ocr --passes 3
python -m benchmarks.ocr --engines rapidocr
```

The [layout tests](../tests/integration/test_passport_layouts.py) use
fictional data. They cover translated and numbered captions, field
boundaries, multiple name formats, damaged lines, date ambiguity and
source preservation. Arabic, Urdu and Bengali caption tests supply correctly
decoded text. OCR quality for those scripts still needs independent testing.
The Phase 7 benchmark separately measures two generated English-language
identities. Keep private samples and unredacted OCR output out of Git.
