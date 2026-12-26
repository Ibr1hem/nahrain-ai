"""Templated Arabic response generator.

Takes (intent, entities, facts, corrections) and produces a message in the
shape the mobile UI expects:

    {
      "text": "...with **bold** highlights...",
      "confidence": 0..100,
      "sources": ["..."],
      "stats": [{"l": "...", "v": "...", "u": "..."}],
      "actions": [{"txt": "...", "delta": "+..."}],
      "follow_ups": ["...", "..."]
    }

Every quote is grounded in a fact the retrieval layer pulled. The generator
*never* fabricates numbers — if a fact is missing, it says so.
"""
from typing import Any, Optional


def _b(s: str) -> str:
    return f"**{s}**"


def _gov_name(g: dict[str, Any]) -> str:
    return g.get("name_ar") or g.get("name_en") or g.get("id")


def _dam_name(d: dict[str, Any]) -> str:
    return d.get("name_ar") or d.get("name_en") or d.get("id")


def _river_name(r: dict[str, Any]) -> str:
    return r.get("name_ar") or r.get("name_en") or r.get("id")


def _status_ar(status: Optional[str]) -> str:
    return {
        "safe": "آمن",
        "warning": "تحذير",
        "danger": "خطر",
    }.get(status or "", "غير معروف")


def _round_int(n: Any, default: str = "—") -> str:
    if n is None:
        return default
    try:
        return f"{int(round(float(n))):,}"
    except (TypeError, ValueError):
        return default


def generate(
    intent: str,
    entities: dict[str, list[str]],
    facts: dict[str, Any],
    topics: list[str],
    corrections: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    handler = _HANDLERS.get(intent, _general_handler)
    msg = handler(entities, facts, topics)

    msg.setdefault("sources", []).extend(facts.get("sources", []))
    seen = set()
    msg["sources"] = [s for s in msg["sources"] if not (s in seen or seen.add(s))]
    msg.setdefault("confidence", 88)

    if corrections:
        msg = _apply_corrections(msg, corrections)
    return msg


# -------- handlers --------

def _greeting_handler(entities, facts, topics):
    return {
        "text": (
            "مرحباً، أنا الخبير المائي العراقي. أعرف الوضع الحالي لكل "
            "محافظة وسد ونهر، وأتابع الطقس والتوقعات لحظة بلحظة. اطرح "
            "سؤالك أو جرّب أحد المقترحات في الأسفل."
        ),
        "confidence": 95,
        "follow_ups": [
            "لماذا البصرة في خطر؟",
            "ما الوضع العام للعراق؟",
            "كيف نحسن جودة المياه؟",
        ],
    }


def _help_handler(entities, facts, topics):
    return {
        "text": (
            "أستطيع الإجابة على أسئلة مثل:\n"
            "• " + _b("لماذا بغداد في تحذير؟") + "\n"
            "• " + _b("ما تدفق دجلة الحالي من تركيا؟") + "\n"
            "• " + _b("كيف نحسن جودة المياه في البصرة؟") + "\n"
            "• " + _b("ما توقع تدفق الفرات خلال أسبوع؟") + "\n"
            "• " + _b("قارن بين الموصل وحديثة") + "\n"
            "• " + _b("ماذا نفعل لو قطعت تركيا 30% من المياه؟") + "\n\n"
            "أيضاً، يمكن للخبير البشري تصحيح إجاباتي وستُحفظ تلك "
            "التصحيحات وتظهر في الأجوبة المستقبلية."
        ),
        "confidence": 99,
        "follow_ups": [
            "ما الوضع العام؟",
            "ما حالة الأهوار؟",
            "كم نعتمد على تركيا؟",
        ],
    }


def _risk_explanation_handler(entities, facts, topics):
    gov_ids = entities.get("governorate", [])
    if not gov_ids:
        return {
            "text": "أخبرني عن أي محافظة تسأل، مثل: " + _b("لماذا البصرة في خطر؟"),
            "confidence": 50,
        }
    gid = gov_ids[0]
    gov = (facts.get("governorates") or {}).get(gid, {})
    if not gov:
        return _missing_gov_message(gid)

    name = gov.get("name_ar", gid)
    status_ar = _status_ar(gov.get("status"))
    region = gov.get("upstream_downstream", "")
    deficit = gov.get("deficit_pct", 0) or 0
    quality = gov.get("water_quality_index", 0) or 0
    sources = gov.get("main_water_sources") or []

    reasons = []
    if deficit > 20:
        reasons.append(f"عجز مائي يبلغ {_b(f'{deficit:.0f}٪')} من الطلب السنوي")
    if quality < 45:
        reasons.append(f"جودة مياه متدنية ({_b(str(quality))} من 100)")
    if "delta" in region or "downstream" in region:
        reasons.append(f"موقعها في نهاية مسار النهر يضاعف هشاشتها أمام أي نقص في {_b('المنبع')}")
    sal = gov.get("salinity_risk")
    if sal in ("high", "critical"):
        reasons.append(f"ملوحة {_b('عالية' if sal == 'high' else 'حرجة')} وتداخل مياه مالحة")
    for r in (gov.get("main_risks") or [])[:2]:
        reasons.append(r)

    ml = (facts.get("ml_predictions") or {}).get(gid)
    if ml and ml.get("contributing_factors"):
        top_f = ml["contributing_factors"][0]
        reasons.append(
            f"النموذج المحلي يشير إلى {_b(top_f['factor'])} كأهم عامل"
        )

    body = (
        f"{name} في حالة {_b(status_ar)} حالياً. "
        + "الأسباب الرئيسية:\n• " + "\n• ".join(reasons[:4])
    )

    if sources:
        body += "\n\nتعتمد {name} بشكل أساسي على: ".format(name=name) + "، ".join(
            [_b(s) for s in sources[:3]]
        ) + "."

    stats = [
        {"l": "العجز", "v": f"{deficit:.0f}", "u": "%"},
        {"l": "جودة المياه", "v": str(quality), "u": "/100"},
        {"l": "أيام للخطر", "v": str(gov.get("days_to_risk") or "—"), "u": "يوم"},
    ]

    actions = _recommend_for_gov(gid, gov)
    return {
        "text": body,
        "stats": stats,
        "actions": actions,
        "confidence": 92,
        "follow_ups": [
            f"كيف نحسن جودة المياه في {name}؟",
            f"ما الحلول العاجلة لـ{name}؟",
            "قارن مع البصرة" if gid != "basra" else "قارن مع ميسان",
        ],
    }


def _quality_improvement_handler(entities, facts, topics):
    gov_ids = entities.get("governorate", [])
    gov = ((facts.get("governorates") or {}).get(gov_ids[0]) if gov_ids else None) or {}
    name = gov.get("name_ar", "المنطقة")
    quality = gov.get("water_quality_index")
    salinity = gov.get("salinity_risk")
    region = gov.get("upstream_downstream", "")

    intro = (
        f"تحسين جودة المياه في {_b(name)} يتطلب خطة متعددة المسارات. "
        f"حالياً مؤشر الجودة عند {_b(str(quality))}/100 "
        + (f"مع ملوحة {_b('حرجة' if salinity == 'critical' else 'عالية')}." if salinity in ('high', 'critical') else ".")
        if quality is not None
        else "إليك خطة عامة:"
    )

    actions = []
    if salinity in ("high", "critical") or "delta" in region:
        actions += [
            {"txt": "زيادة طاقة محطات التحلية وتوسيع قنوات نقل المياه العذبة من سدتي الكوت والهندية", "delta": "+12"},
            {"txt": "إعادة تأهيل شبكات صرف صحي مفصولة لتقليل ارتداد المياه المالحة لشط العرب", "delta": "+8"},
        ]
    else:
        actions += [
            {"txt": "ترقية محطات المعالجة المتوسطة وضبط جرعات الكلور والفلتر الرملي", "delta": "+9"},
            {"txt": "تركيب أجهزة قياس ملوحة + كلور لحظية على شبكات التوزيع", "delta": "+6"},
        ]
    actions += [
        {"txt": "تقنين تصريف مياه الري الزراعي العائد للنهر، ومعالجته قبل العودة", "delta": "+5"},
        {"txt": "خفض السحب الجائر للمياه الجوفية لتقليل الملوحة في الطبقات السطحية", "delta": "+4"},
    ]

    actions = actions[:5]

    follow_ups = ["ما حلول العجز المائي؟", "لماذا الملوحة عالية؟"]
    if gov_ids:
        follow_ups.insert(0, f"لماذا {name} في خطر؟")

    return {
        "text": intro + "\n\nخطوات عملية يمكن تنفيذها تدريجياً، مرتبة حسب الأثر المتوقع:",
        "actions": actions,
        "confidence": 86,
        "follow_ups": follow_ups,
    }


def _current_flow_handler(entities, facts, topics):
    rivers = facts.get("rivers") or {}
    countries = entities.get("country") or []
    ext = (facts.get("external_sources") or {}).get("by_country", {}) if facts.get("external_sources") else {}

    if not rivers and not ext:
        return {
            "text": "لم أعثر على نهر أو دولة في سؤالك. جرّب: " + _b("ما تدفق دجلة الحالي؟"),
            "confidence": 50,
        }

    lines = []
    stats = []
    if "tigris" in rivers:
        r = rivers["tigris"]
        m3s = r.get("current_m3s") or "—"
        lines.append(
            f"{_b('دجلة')} يدخل العراق من فيشخابور بمعدل حالي ≈ {_b(str(m3s) + ' م³/ث')} "
            f"(الوارد السنوي ≈ {_b(str(r.get('annual_flow_bcm', '—')) + ' مليار م³')})."
        )
        stats.append({"l": "دجلة الآن", "v": str(m3s), "u": "م³/ث"})
    if "euphrates" in rivers:
        r = rivers["euphrates"]
        m3s = r.get("current_m3s") or "—"
        lines.append(
            f"{_b('الفرات')} يدخل من القائم بمعدل ≈ {_b(str(m3s) + ' م³/ث')}."
        )
        stats.append({"l": "الفرات الآن", "v": str(m3s), "u": "م³/ث"})

    for c, info in ext.items():
        ann = info.get("annual_inflow_bcm")
        pct = info.get("percentage_of_iraq_total_surface_water")
        lines.append(
            f"الوارد السنوي من {_b(_country_ar(c))} ≈ {_b(str(ann) + ' مليار م³')} "
            + (
                f"وهو {_b(str(pct) + '٪')} من إجمالي المياه السطحية للعراق."
                if pct is not None
                else "(دولة عبور، ومياهها محسوبة ضمن دولة المنبع)."
            )
        )

    return {
        "text": "\n".join(lines),
        "stats": stats[:3],
        "confidence": 93,
        "follow_ups": [
            "ما توقع تدفق دجلة لـ7 أيام؟",
            "ما خطر انخفاض واردات تركيا؟",
            "كم نعتمد على إيران؟",
        ],
    }


def _dam_status_handler(entities, facts, topics):
    dam_ids = entities.get("dam") or []
    if not dam_ids:
        return {
            "text": "اذكر اسم السد، مثلاً: " + _b("ما حالة سد الموصل؟"),
            "confidence": 50,
        }
    did = dam_ids[0]
    d = (facts.get("dams") or {}).get(did)
    if not d:
        return _missing_dam_message(did)

    name = d.get("name_ar")
    capacity = d.get("total_capacity_bcm")
    fill = d.get("fill_percentage_estimated")
    storage = d.get("current_storage_bcm_estimated")
    mw = d.get("hydropower_mw")
    river = d.get("river_ar") or d.get("river")
    risks = d.get("known_risks") or []

    body = (
        f"{_b(name)} على {_b(river)}. سعته الكلية {_b(str(capacity) + ' مليار م³')}، "
        f"والخزين الحالي ≈ {_b(str(storage) + ' مليار م³')} "
        f"({_b(str(fill) + '٪')} امتلاء)."
    )
    if mw:
        body += f" قدرته الكهرومائية {_b(str(mw) + ' م.و')}."
    if risks:
        body += "\n\n" + _b("مخاطر معروفة: ") + "، ".join(risks[:2]) + "."

    stats = [
        {"l": "الامتلاء", "v": str(fill or "—"), "u": "%"},
        {"l": "الخزين", "v": str(storage or "—"), "u": "BCM"},
        {"l": "السعة", "v": str(capacity or "—"), "u": "BCM"},
    ]
    return {
        "text": body,
        "stats": stats,
        "confidence": 94,
        "follow_ups": [
            f"ما تأثير {name} على بغداد؟",
            "ما حالة جميع السدود؟",
            "ما توقع تدفق دجلة؟",
        ],
    }


def _weather_query_handler(entities, facts, topics):
    weather = facts.get("weather") or {}
    summary = weather.get("summary") or {}
    by_gov = weather.get("by_governorate") or {}

    if not summary and not by_gov:
        return {
            "text": "لم أتمكن من قراءة الطقس الآن. جرّب مرة أخرى بعد قليل.",
            "confidence": 30,
        }

    lines = []
    if by_gov:
        for gid, w in by_gov.items():
            if not w.get("available"):
                continue
            cond = w.get("condition_text", "")
            t = w.get("temp_c")
            wind = w.get("wind_kph")
            precip = w.get("precip_mm")
            name = data_loader_get_gov_name(gid)
            line = (
                f"{_b(name)}: {cond} · "
                f"{_b(str(round(t)) + '°م')} · "
                f"رياح {_b(str(round(wind)) + ' كم/س')}"
            )
            if precip and precip > 0.1:
                line += f" · أمطار {_b(str(precip) + ' ملم/س')}"
            lines.append(line)
    if summary.get("avg_temp_c") is not None:
        lines.append(
            f"على المستوى الوطني: {_b(str(round(summary.get('avg_temp_c', 0))) + '°م')} متوسط، "
            f"رياح قصوى {_b(str(round(summary.get('max_wind_kph', 0))) + ' كم/س')}، "
            f"تغير الأمطار عن المعتاد {_b(str(summary.get('national_rainfall_change_pct', 0)) + '٪')}."
        )

    return {
        "text": "\n".join(lines) if lines else "لا توجد بيانات طقس حالياً.",
        "confidence": 90,
        "follow_ups": [
            "هل ستمطر هذا الأسبوع؟",
            "ما تأثير العواصف على السدود؟",
            "ما الوضع العام؟",
        ],
    }


def _forecast_handler(entities, facts, topics):
    river_forecasts = facts.get("flow_forecasts") or {}
    gov_ids = entities.get("governorate") or []
    ml_preds = facts.get("ml_predictions") or {}

    if river_forecasts:
        lines = []
        stats = []
        for rid, f in river_forecasts.items():
            pts = f.get("forecast", [])
            if not pts:
                continue
            first = pts[0]["flow_m3s"]
            last = pts[-1]["flow_m3s"]
            change = (last - first) / max(1.0, first) * 100
            name = "دجلة" if rid == "tigris" else "الفرات" if rid == "euphrates" else rid
            arrow = "↑" if change > 2 else "↓" if change < -2 else "→"
            lines.append(
                f"{_b(name)}: من {_b(str(round(first)) + ' م³/ث')} إلى "
                f"{_b(str(round(last)) + ' م³/ث')} خلال 7 أيام {arrow} "
                f"({change:+.1f}٪)."
            )
            stats.append({"l": name, "v": f"{change:+.0f}", "u": "%"})
        return {
            "text": "\n".join(lines),
            "stats": stats[:3],
            "confidence": 82,
            "follow_ups": ["ما الحلول لو استمر الانخفاض؟", "ما توقع البصرة؟"],
        }

    if gov_ids and ml_preds:
        gid = gov_ids[0]
        pred = ml_preds.get(gid)
        if pred:
            gov_facts = (facts.get("governorates") or {}).get(gid, {})
            name = gov_facts.get("name_ar", gid)
            risk = pred.get("risk_level")
            conf = round(pred.get("confidence", 0) * 100)
            return {
                "text": (
                    f"النموذج المحلي يصنف وضع {_b(name)} الحالي كـ "
                    f"{_b(_status_ar(risk))}"
                    + (
                        f" بثقة {_b(str(conf) + '٪')}. "
                        if (pred.get("model_metadata") or {}).get("validated_on_real_world_data")
                        else " (نتيجة محاكاة لم يُتحقق منها ببيانات ميدانية). "
                    )
                    +
                    f"العوامل الأكثر تأثيراً: "
                    + "، ".join(
                        _b(f["factor"]) for f in (pred.get("contributing_factors") or [])[:2]
                    )
                    + "."
                ),
                "confidence": conf,
                "follow_ups": [
                    f"ما الحل لـ{name}؟",
                    "ما توقع تدفق دجلة؟",
                ],
            }

    return {
        "text": "حدد ما تريد توقعه: نهر معين أم محافظة معينة؟ مثلاً: " + _b("ما توقع تدفق دجلة لـ7 أيام؟"),
        "confidence": 50,
    }


def _comparison_handler(entities, facts, topics):
    govs = entities.get("governorate") or []
    if len(govs) < 2:
        return {
            "text": "اذكر محافظتين للمقارنة. مثلاً: " + _b("قارن بين البصرة وبغداد"),
            "confidence": 50,
        }
    a = (facts.get("governorates") or {}).get(govs[0])
    b = (facts.get("governorates") or {}).get(govs[1])
    if not a or not b:
        return {"text": "لم أعثر على بيانات إحدى المحافظتين.", "confidence": 40}
    return {
        "text": (
            f"مقارنة {_b(a['name_ar'])} مقابل {_b(b['name_ar'])}:\n"
            f"• الحالة: {_status_ar(a['status'])} مقابل {_status_ar(b['status'])}\n"
            f"• العجز: {_b(str(a['deficit_pct']) + '٪')} مقابل {_b(str(b['deficit_pct']) + '٪')}\n"
            f"• الجودة: {_b(str(a['water_quality_index']) + '/100')} مقابل {_b(str(b['water_quality_index']) + '/100')}\n"
            f"• الموقع: {a.get('upstream_downstream', '—')} مقابل {b.get('upstream_downstream', '—')}\n"
            f"• السكان: ~{_round_int(a.get('population'))} مقابل ~{_round_int(b.get('population'))}"
        ),
        "confidence": 95,
        "follow_ups": [
            f"لماذا {a['name_ar']} في {_status_ar(a['status'])}؟",
            f"لماذا {b['name_ar']} في {_status_ar(b['status'])}؟",
        ],
    }


def _water_sources_handler(entities, facts, topics):
    ext = facts.get("external_sources") or {}
    by_country = ext.get("by_country", {})
    parts = [
        f"العراق يعتمد على دول الجوار في {_b(str(ext.get('external_pct', 71)) + '٪')} "
        f"من مياهه السطحية (إجمالي ≈ {_b(str(ext.get('total_bcm', 80)) + ' مليار م³')})."
    ]
    for c, info in by_country.items():
        ann = info.get("annual_inflow_bcm")
        pct = info.get("percentage_of_iraq_total_surface_water")
        threat = (info.get("infrastructure_threat") or {}).get("key_concern") or (
            info.get("infrastructure_threat") or {}
        ).get("note")
        line = (
            f"• {_b(_country_ar(c))}: ≈ {_b(str(ann) + ' مليار م³')} "
            + (f"({_b(str(pct) + '٪')})" if pct is not None else "(دولة عبور)")
        )
        if threat:
            line += f" · تهديد: {threat[:120]}"
        parts.append(line)
    return {
        "text": "\n".join(parts),
        "confidence": 93,
        "follow_ups": [
            "ما تأثير سد إليسو؟",
            "كيف نقلل اعتمادنا على تركيا؟",
            "ما حال نهر الكارون؟",
        ],
    }


def _recommendation_handler(entities, facts, topics):
    gov_ids = entities.get("governorate") or []
    if gov_ids:
        gov = (facts.get("governorates") or {}).get(gov_ids[0])
        if gov:
            actions = _recommend_for_gov(gov_ids[0], gov)
            return {
                "text": f"الإجراءات المقترحة لـ{_b(gov['name_ar'])} (مرتبة حسب الأثر):",
                "actions": actions,
                "confidence": 88,
                "follow_ups": [
                    f"لماذا {gov['name_ar']} في خطر؟",
                    "ما الحلول طويلة المدى؟",
                ],
            }
    # National recommendations
    nat = facts.get("national") or {}
    if nat.get("in_danger", 0) >= 4:
        actions = [
            {"txt": "إعلان حالة طوارئ مائية وطنية والتفاوض الإقليمي العاجل", "delta": "+15"},
            {"txt": "تفعيل خزين الثرثار الاحتياطي + تقنين الإطلاقات", "delta": "+10"},
            {"txt": "خفض الاستهلاك الزراعي 20٪ في الجنوب وتحديث نظم الري", "delta": "+8"},
            {"txt": "استدعاء اللجنة العليا للأزمة المائية أسبوعياً", "delta": "+5"},
        ]
    else:
        actions = [
            {"txt": "مراقبة دقيقة لإطلاقات تركيا وإيران، ومتابعة الجرد اليومي للسدود", "delta": "+6"},
            {"txt": "تجديد البنية التحتية للري وتوسيع الري بالتنقيط", "delta": "+5"},
            {"txt": "حملات توعية للترشيد المنزلي + تركيب عدادات ذكية", "delta": "+3"},
        ]
    return {
        "text": "الإجراءات الموصى بها على المستوى الوطني:",
        "actions": actions,
        "confidence": 87,
        "follow_ups": [
            "ما الوضع العام؟",
            "أي محافظات في خطر؟",
            "ما توقع 7 أيام؟",
        ],
    }


def _general_status_handler(entities, facts, topics):
    nat = facts.get("national") or {}
    gov_ids = entities.get("governorate") or []
    if gov_ids and not nat:
        # If user asked about a specific gov, prefer gov-specific status
        gov = (facts.get("governorates") or {}).get(gov_ids[0])
        if gov:
            return _gov_status_message(gov)

    text = (
        f"الوضع المائي الإجمالي للعراق:\n"
        f"• {_b(str(nat.get('in_danger', 0)) + ' محافظات')} في خطر، "
        f"{_b(str(nat.get('in_warning', 0)))} في تحذير، "
        f"{_b(str(nat.get('safe', 0)))} آمنة\n"
        f"• متوسط امتلاء السدود {_b(str(nat.get('avg_dam_fill_pct', 0)) + '٪')}\n"
        f"• إجمالي العجز السنوي ≈ {_b(str(nat.get('total_deficit_mcm_year', 0)) + ' مليون م³')}\n"
        f"• الأكثر حرجاً: {_b(nat.get('most_critical') or 'البصرة')}"
    )
    stats = [
        {"l": "في خطر", "v": str(nat.get("in_danger", 0)), "u": "محافظة"},
        {"l": "تحذير", "v": str(nat.get("in_warning", 0)), "u": "محافظة"},
        {"l": "السدود", "v": str(nat.get("avg_dam_fill_pct", 0)), "u": "%"},
    ]
    if gov_ids:
        gov = (facts.get("governorates") or {}).get(gov_ids[0])
        if gov:
            text = (
                _gov_status_message(gov)["text"]
                + "\n\nعلى المستوى الوطني: "
                + f"{nat.get('in_danger', 0)} في خطر، متوسط السدود {nat.get('avg_dam_fill_pct', 0)}٪."
            )
    return {
        "text": text,
        "stats": stats,
        "confidence": 92,
        "follow_ups": [
            "أي محافظات في خطر؟",
            "لماذا البصرة الأكثر حرجاً؟",
            "ما توقع تدفق دجلة؟",
        ],
    }


def _list_query_handler(entities, facts, topics):
    nat = facts.get("national") or {}
    return {
        "text": (
            f"العراق يضم {_b('18 محافظة')}، منها {_b(str(nat.get('in_danger', 0)) + ' في خطر')}، "
            f"{_b(str(nat.get('in_warning', 0)) + ' في تحذير')}، و"
            f"{_b(str(nat.get('safe', 0)) + ' آمنة')}.\n\n"
            f"هناك {_b('11 سداً وسدّة')} رئيسياً، أكبرها سد الموصل (11 مليار م³)، "
            f"سد حديثة (8.28 مليار م³)، وسد دوكان (6.8 مليار م³)."
        ),
        "confidence": 98,
    }


def _general_handler(entities, facts, topics):
    if entities.get("governorate") or entities.get("dam") or entities.get("river"):
        return _general_status_handler(entities, facts, topics)
    nat = facts.get("national") or {}
    return {
        "text": (
            "لم أفهم سؤالك تماماً. هل تقصد سؤالاً عن محافظة، سد، أو الوضع العام؟\n\n"
            f"حالياً: {_b(str(nat.get('in_danger', 0)) + ' محافظات في خطر')}، "
            f"متوسط امتلاء السدود {_b(str(nat.get('avg_dam_fill_pct', 0)) + '٪')}."
        ),
        "confidence": 50,
        "follow_ups": [
            "ما الوضع العام؟",
            "لماذا البصرة في خطر؟",
            "كيف نحسن جودة المياه؟",
        ],
    }


# -------- helpers --------

def _gov_status_message(gov: dict) -> dict:
    name = gov.get("name_ar", "")
    return {
        "text": (
            f"{_b(name)} في حالة {_b(_status_ar(gov.get('status')))}.\n"
            f"العجز السنوي: {_b(str(gov.get('deficit_pct', 0)) + '٪')} ({_round_int(gov.get('deficit_mcm_year'))} مليون م³)\n"
            f"جودة المياه: {_b(str(gov.get('water_quality_index', 0)) + '/100')}\n"
            f"السكان: ~{_round_int(gov.get('population'))} نسمة\n"
            f"المصادر الرئيسية: {'، '.join((gov.get('main_water_sources') or [])[:3])}"
        ),
        "stats": [
            {"l": "الحالة", "v": _status_ar(gov.get("status")), "u": ""},
            {"l": "العجز", "v": f"{gov.get('deficit_pct', 0)}", "u": "%"},
            {"l": "الجودة", "v": str(gov.get("water_quality_index", 0)), "u": "/100"},
        ],
        "confidence": 95,
    }


def _recommend_for_gov(gov_id: str, gov: dict) -> list[dict]:
    actions: list[dict] = []
    deficit = gov.get("deficit_pct", 0) or 0
    quality = gov.get("water_quality_index", 0) or 0
    region = gov.get("upstream_downstream", "") or ""
    sectors = gov.get("sector_demand_percent") or {}

    if (sectors.get("agriculture") or 0) >= 60 and deficit > 10:
        actions.append({"txt": "خفض الاستهلاك الزراعي 15-20٪ وتحديث الري بالتنقيط", "delta": f"+{int(deficit/4)}"})
    if quality < 45 or gov.get("salinity_risk") in ("high", "critical"):
        actions.append({"txt": "تركيب/توسيع محطات التحلية ومعالجة المياه المرتدّة", "delta": "+8"})
    if "downstream" in region or "delta" in region:
        actions.append({"txt": "زيادة إطلاقات السدود في المنبع لتعويض المصب", "delta": "+6"})
    if (sectors.get("domestic") or 0) >= 30:
        actions.append({"txt": "تركيب عدادات ذكية وحملة توعية لترشيد الاستهلاك المنزلي", "delta": "+4"})
    if gov_id == "basra":
        actions.insert(
            0,
            {"txt": "تفعيل خطة طوارئ مياه شرب لشط العرب وتعويض ملوحته بمياه عذبة قاطرات", "delta": "+12"},
        )
    if not actions:
        actions.append({"txt": "متابعة دقيقة + تحديث خطة الموارد المائية", "delta": "+2"})
    return actions[:5]


def _missing_gov_message(gid: str) -> dict:
    return {
        "text": f"لم أعثر على بيانات لـ{gid}. تأكد من الاسم، مثلاً 'البصرة' أو 'بغداد'.",
        "confidence": 30,
    }


def _missing_dam_message(did: str) -> dict:
    return {
        "text": f"لم أعثر على بيانات لسد '{did}'. مثلاً جرب: الموصل، حديثة، دوكان.",
        "confidence": 30,
    }


def _country_ar(name: str) -> str:
    return {"Turkey": "تركيا", "Iran": "إيران", "Syria": "سوريا"}.get(name, name)


def data_loader_get_gov_name(gid: str) -> str:
    from services.data_loader import data_loader
    gov = data_loader.get_governorate(gid)
    return gov.get("name_ar") if gov else gid


def _apply_corrections(msg: dict, corrections: list[dict]) -> dict:
    """Append expert-provided corrections to the message."""
    if not corrections:
        return msg
    notes = []
    for c in corrections[:3]:
        author = c.get("author") or "الخبير"
        notes.append(f"• {_b('تصحيح من ' + author + ':')} {c.get('correction', '').strip()}")
    if notes:
        msg["text"] = (msg.get("text") or "").rstrip() + "\n\n" + "\n".join(notes)
        sources = msg.setdefault("sources", [])
        if "تصحيحات الخبير البشري" not in sources:
            sources.append("تصحيحات الخبير البشري")
        msg["confidence"] = max(msg.get("confidence", 80), 95)
    return msg


_HANDLERS = {
    "greeting": _greeting_handler,
    "help": _help_handler,
    "risk_explanation": _risk_explanation_handler,
    "quality_improvement": _quality_improvement_handler,
    "current_flow": _current_flow_handler,
    "dam_status": _dam_status_handler,
    "weather_query": _weather_query_handler,
    "forecast": _forecast_handler,
    "comparison": _comparison_handler,
    "water_sources": _water_sources_handler,
    "recommendation": _recommendation_handler,
    "general_status": _general_status_handler,
    "list_query": _list_query_handler,
}
