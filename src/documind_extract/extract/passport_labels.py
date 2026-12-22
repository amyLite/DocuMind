"""Shared caption vocabulary. Layout and country codes never select a template."""

import re

LABELS = {
    "passport_number": (
        r"(?:passport|document) *(?:number|no\.?|#)|pass(?:nummer|-nr\.?)"
        r"|n[°ºo]\.? (?:de |du )?(?:passeport|pasaporte)|n[uú]mero de pasaporte"
        r"|nr\.? (?:ng )?pasaporte|passport n[°º]|رقم (?:جواز السفر|الجواز)"
        r"|پاسپورٹ نمبر|পাসপোর্ট নম্বর"
    ),
    "surname": (
        r"surname|family name|last name|nachname|familienname"
        r"|nom(?: de famille)?|apellidos?|etternavn|apelyido|اسم العائلة|اللقب"
    ),
    "given_names": (
        r"given name(?:\(s\)|s)?|first names?|forenames?|vorname(?:\(n\)|n)?"
        r"|given and middle names|first and middle names|pr[eé]nom(?:\(s\)|s)?"
        r"|nombres?|fornavn|mga pangalan|pangalan"
    ),
    "full_name": r"full name|name in full|^names(?=\s*:|$)|الاسم الكامل",
    "middle_name": r"middle name|(?:gitnang|panggitnang) apelyido",
    "parent_or_spouse_name": r"father\s*/\s*(?:husband|spouse)(?:['’]s)?\s+name",
    "father_name": r"father(?:'s)? name|name of father",
    "nationality": (
        r"nationality|citizenship|nationalit[eé]|staatsangeh[oö]rigkeit"
        r"|nacionalidad|nasjonalitet|pagkamamamayan|الجنسية|قومیت|জাতীয়তা|জাতীয়তা"
    ),
    "sex": r"sex|gender|sexe|sexo|geschlecht|kjønn|kasarian|الجنس",
    "issuing_country": (
        r"issuing (?:country|state)|country of issue|country code|code of issuing state"
        r"|code (?:du )?pays|c[oó]digo (?:de )?pa[ií]s|l[aä]ndercode|landkode"
    ),
    "date_of_birth": (
        r"date *of *birth|birth date|dob|date de naissance|geburts(?:datum|tag)"
        r"|fecha de nacimiento|f[øo]dselsdato|petsa ng kapanganakan|تاريخ الميلاد"
        r"|تاریخ پیدائش|জন্ম তারিখ"
    ),
    "expiry_date": (
        r"date *of *exp(?:iry|iration)|exp(?:iry|iration) date|valid until|date d['’ ]expiration"
        r"|date de fin de validit[eé]|g[uü]ltig bis|fecha de caducidad|utløpsdato|تاريخ الانتهاء"
    ),
    "issue_date": (
        r"date *of *[il]ssue|issue date|issued on|date de d[eé]livrance"
        r"|ausstellungsdatum|fecha de expedici[oó]n|utstedelsesdato|تاريخ الإصدار"
    ),
    "place_of_birth": (
        r"place of birth|birthplace|lieu de naissance"
        r"|geburtsort|lugar de nacimiento|fødested|lugar ng kapanganakan|مكان الميلاد"
    ),
    "place_of_issue": (
        r"place of [il]ssue|[il]ssue place|lieu de d[eé]livrance"
        r"|ausstellungsort|lugar de expedici[oó]n"
    ),
    "issuing_authority": (
        r"(?:issuing )?authority|issued by"
        r"|autorit[eé]|beh[oö]rde|autoridad|utstedt av"
    ),
}
# These columns set a boundary. Their values are not passport identity fields.
BOUNDARY = (
    r"personal (?:number|no\.?)|(?:national |emirates |civil )?id(?:entity)? (?:number|no\.?)"
    r"|(?:tracking|booklet|citizenship|registration) (?:number|no\.?)"
    r"|(?:old|previous|prior) passport(?: (?:number|no\.?))?|(?:holder['’]?s? )?signature"
    r"|profession|height|eyes?|taille|gr[oö]ße|estatura"
    r"|(?:name of )?(?:mother|spouse)(?:'s)?(?: name)?|emergency contact|address"
)
CAPTIONS = re.compile(
    r"(?<!\w)(?:"
    + "|".join(f"(?P<{k}>{v})" for k, v in LABELS.items())
    + r"|(?P<boundary>"
    + BOUNDARY
    + r"))(?!\w)",
    re.I,
)
IDENTITY = {
    "surname",
    "given_names",
    "full_name",
    "date_of_birth",
    "nationality",
    "sex",
    "expiry_date",
}


def identity_signals(text: str) -> set[str]:
    return {m.lastgroup for m in CAPTIONS.finditer(text) if m.lastgroup and m.lastgroup in IDENTITY}
