"""Arabic + English entity recognition for the expert system.

Builds an alias table from the loaded data plus hand-curated Arabic synonyms,
then exposes `extract_entities(text)` which returns the canonical ids of every
governorate, dam, river, lake, marsh, and source country mentioned.
"""
import re
from typing import Any

from services.data_loader import data_loader


# Hand-curated Arabic aliases — the loaded JSON already gives us `name_ar`,
# but it's good to have extra spellings the user might actually type.
_GOV_ALIASES_AR: dict[str, list[str]] = {
    "duhok": ["دهوك"],
    "nineveh": ["نينوى", "الموصل", "موصل"],
    "erbil": ["أربيل", "اربيل", "هولير", "هەولێر"],
    "sulaymaniyah": ["السليمانية", "سليمانية", "السلیمانیة"],
    "kirkuk": ["كركوك", "كَركوك"],
    "salah_al_din": ["صلاح الدين", "تكريت", "سامراء"],
    "diyala": ["ديالى", "بعقوبة"],
    "anbar": ["الأنبار", "الانبار", "أنبار", "انبار", "الرمادي", "الفلوجة"],
    "baghdad": ["بغداد", "العاصمة"],
    "karbala": ["كربلاء"],
    "babil": ["بابل", "الحلة", "حلة"],
    "najaf": ["النجف", "نجف"],
    "diwaniyah": ["الديوانية", "ديوانية", "القادسية", "قادسية"],
    "muthanna": ["المثنى", "مثنى", "السماوة"],
    "wasit": ["واسط", "الكوت", "كوت"],
    "maysan": ["ميسان", "العمارة", "عمارة"],
    "dhi_qar": ["ذي قار", "ذيقار", "الناصرية", "ناصرية"],
    "basra": ["البصرة", "بصرة", "بصره", "شط العرب"],
}

_DAM_ALIASES_AR: dict[str, list[str]] = {
    "mosul": ["سد الموصل", "الموصل"],
    "haditha": ["سد حديثة", "حديثة"],
    "dokan": ["سد دوكان", "دوكان"],
    "darbandikhan": ["سد دربندخان", "دربندخان"],
    "hamrin": ["سد حمرين", "حمرين"],
    "adhaim": ["سد العظيم", "العظيم"],
    "duhok": ["سد دهوك"],
    "samarra_barrage": ["سدة سامراء", "سامراء"],
    "kut_barrage": ["سدة الكوت", "الكوت"],
    "ramadi_barrage": ["سدة الرمادي", "الرمادي"],
    "hindiya_barrage": ["سدة الهندية", "الهندية"],
}

_RIVER_ALIASES_AR: dict[str, list[str]] = {
    "tigris": ["دجلة", "نهر دجلة"],
    "euphrates": ["الفرات", "نهر الفرات", "فرات"],
    "greater_zab": ["الزاب الكبير", "زاب كبير"],
    "lesser_zab": ["الزاب الصغير", "زاب صغير"],
    "diyala": ["سيروان", "ديالى"],
    "adhaim": ["العظيم", "الأعظم"],
    "khabur_iraq": ["الخابور", "خابور"],
    "shatt_al_arab": ["شط العرب"],
    "shatt_al_gharraf": ["شط الغراف", "الغراف"],
    "shatt_al_hilla": ["شط الحلة", "الحلة"],
}

_COUNTRY_ALIASES: dict[str, list[str]] = {
    "Turkey": ["تركيا", "turkey", "turkish"],
    "Iran": ["إيران", "ايران", "iran", "iranian"],
    "Syria": ["سوريا", "سورية", "syria", "syrian"],
}

# Hot topics — let us match questions like "كيف نحسن جودة المياه" without
# needing a governorate to be mentioned (we infer from session memory).
_TOPIC_KEYWORDS: dict[str, list[str]] = {
    "quality": ["جودة", "تلوث", "ملوحة", "تحلية", "نقاء", "نظافة"],
    "flow": ["تدفق", "جريان", "وارد", "إطلاق", "اطلاق", "كمية", "حصة"],
    "rain": ["مطر", "أمطار", "امطار", "هطول"],
    "storm": ["عاصفة", "عواصف", "غبار", "ترابية"],
    "drought": ["جفاف", "قحط", "شح"],
    "agriculture": ["زراعة", "زراعي", "محصول", "محاصيل", "ري"],
    "drinking_water": ["مياه شرب", "ماء شرب", "شرب", "ماء صالح"],
    "energy": ["كهرباء", "طاقة", "كهرومائية", "ميجاواط"],
    "dam_fill": ["امتلاء", "خزين", "تخزين", "خزن", "مستوى السد"],
    "danger": ["خطر", "خطورة", "أزمة", "ازمة", "كارثة"],
    "future": ["توقع", "مستقبل", "غدا", "غداً", "أسبوع", "شهر"],
    "current_status": ["وضع", "حال", "حالة", "الآن"],
    "recommendation": ["حل", "حلول", "خطة", "إجراء", "اجراء", "كيف", "ماذا نفعل", "نصيحة"],
    "comparison": ["قارن", "مقارنة", "مقابل", "أم", "ام"],
    "general": ["العراق", "الوضع العام", "الكل", "كل المحافظات"],
    "marshes": ["أهوار", "اهوار", "هور", "الجبايش"],
    "external_dependency": ["اعتماد", "خارجي", "واردات", "وارد"],
}


def _build_canonical_index() -> dict[str, dict[str, str]]:
    """Map every alias → (kind, canonical_id)."""
    index: dict[str, dict[str, str]] = {}

    def add(alias: str, kind: str, canonical: str):
        if not alias:
            return
        key = _normalise(alias)
        if not key:
            return
        index[key] = {"kind": kind, "id": canonical}

    govs = data_loader.governorates_by_id
    for gid, gov in govs.items():
        add(gid, "governorate", gid)
        add(gov.get("name_en", ""), "governorate", gid)
        add(gov.get("name_ar", ""), "governorate", gid)
    for gid, names in _GOV_ALIASES_AR.items():
        for n in names:
            add(n, "governorate", gid)

    for did, dam in data_loader.dams_by_id.items():
        add(did, "dam", did)
        add(dam.get("name_en", ""), "dam", did)
        add(dam.get("name_ar", ""), "dam", did)
    for did, names in _DAM_ALIASES_AR.items():
        for n in names:
            add(n, "dam", did)

    for rid, river in data_loader.rivers_by_id.items():
        add(rid, "river", rid)
        add(river.get("name_en", ""), "river", rid)
        add(river.get("name_ar", ""), "river", rid)
    for rid, names in _RIVER_ALIASES_AR.items():
        for n in names:
            add(n, "river", rid)

    for country, names in _COUNTRY_ALIASES.items():
        for n in names:
            add(n, "country", country)

    for lid, lake in data_loader.lakes_by_id.items():
        add(lake.get("name_ar", ""), "lake", lid)
        add(lake.get("name_en", ""), "lake", lid)
        add(lid, "lake", lid)

    for mid, marsh in data_loader.marshes_by_id.items():
        add(marsh.get("name_ar", ""), "marsh", mid)
        add(marsh.get("name_en", ""), "marsh", mid)
        add(mid, "marsh", mid)

    return index


def _normalise(s: str) -> str:
    """Strip diacritics, unify alif variants, lowercase Latin."""
    if not s:
        return ""
    s = s.strip()
    s = re.sub(r"[ًٌٍَُِّْـ]", "", s)  # tashkeel + tatweel
    s = s.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    s = s.replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
    s = s.replace("ـ", "")
    return s.lower()


_INDEX: dict[str, dict[str, str]] | None = None


def _get_index() -> dict[str, dict[str, str]]:
    global _INDEX
    if _INDEX is None:
        _INDEX = _build_canonical_index()
    return _INDEX


def refresh_index() -> None:
    """Re-run after data_loader.load_all() in tests."""
    global _INDEX
    _INDEX = _build_canonical_index()


def extract_entities(text: str) -> dict[str, list[str]]:
    """Return canonical ids grouped by kind found in `text`.

    Example: { "governorate": ["basra"], "river": ["tigris"], "country": ["Turkey"] }
    """
    norm = _normalise(text)
    index = _get_index()
    out: dict[str, list[str]] = {}
    # Sort aliases longest-first so "شط العرب" wins over "العرب"-substrings,
    # and to keep multi-word matches deterministic.
    for alias in sorted(index.keys(), key=len, reverse=True):
        if alias and alias in norm:
            kind = index[alias]["kind"]
            canonical = index[alias]["id"]
            bucket = out.setdefault(kind, [])
            if canonical not in bucket:
                bucket.append(canonical)
            # Don't blank the matched span — short aliases (e.g. "ديالى" which
            # is both river and governorate) should still be detectable in both
            # buckets if disambiguated by context elsewhere in the sentence.
    return out


def extract_topics(text: str) -> list[str]:
    """Return topic keywords found in the text."""
    norm = _normalise(text)
    found = []
    for topic, keywords in _TOPIC_KEYWORDS.items():
        for kw in keywords:
            if _normalise(kw) in norm:
                found.append(topic)
                break
    return found
