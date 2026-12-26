"""Recommendation engine for simulation outputs."""
from typing import Any


def _mk(
    title_ar: str,
    title_en: str,
    detail_ar: str,
    detail_en: str,
    impact_score: float,
    evidence: list[str],
) -> dict[str, Any]:
    return {
        "title_ar": title_ar,
        "title_en": title_en,
        "detail_ar": detail_ar,
        "detail_en": detail_en,
        "impact_score": round(float(impact_score), 1),
        "evidence": evidence,
    }


def generate_recommendations(
    gov_results: dict[str, dict[str, Any]],
    params: dict[str, Any],
    dams: dict[str, dict[str, Any]] | None = None,
    summary: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Return ranked, data-grounded recommendations from current simulation state."""
    recs: list[dict[str, Any]] = []
    dams = dams or {}
    summary = summary or {}

    in_danger = int(summary.get("in_danger", 0))
    in_warning = int(summary.get("in_warning", 0))
    top_danger = sorted(
        [(gid, r) for gid, r in gov_results.items() if r.get("status") == "danger"],
        key=lambda x: x[1].get("deficit_pct", 0),
        reverse=True,
    )
    avg_quality = sum(r.get("water_quality_index", 0) for r in gov_results.values()) / max(1, len(gov_results))
    spill_risk_dams = sum(1 for d in dams.values() if d.get("status") == "spill_risk")

    # Deficit pressure
    if in_danger >= 3:
        critical_names = ", ".join(gid for gid, _ in top_danger[:3]) or "multiple governorates"
        recs.append(
            _mk(
                "تقنين فوري للطلب الزراعي والمائي",
                "Immediate demand rationing",
                f"المؤشرات تُظهر ضغط عجز مرتفع في {critical_names}. خفّض الطلب الزراعي 10-20% وامنح أولوية لمياه الشرب خلال 14 يوماً.",
                f"Indicators show elevated deficit pressure in {critical_names}. Cut agricultural demand by 10-20% and prioritize drinking water over the next 14 days.",
                9.2,
                [f"in_danger={in_danger}", f"in_warning={in_warning}"],
            )
        )

    # Upstream cuts
    if params.get("turkey_reduction", 0) >= 20 or params.get("iran_reduction", 0) >= 20:
        recs.append(
            _mk(
                "تعويض الواردات بخطة خزين تشغيلية",
                "Compensate inflow cuts with storage operation plan",
                "خفض الواردات يضغط التدفقات؛ فعّل سحباً مرحلياً من الخزين مع جدولة إطلاقات أسبوعية لتثبيت الإمداد.",
                "Inflow cuts are depressing river flows; activate phased reservoir drawdown with weekly release scheduling.",
                8.6,
                [
                    f"turkey_reduction={params.get('turkey_reduction', 0)}",
                    f"iran_reduction={params.get('iran_reduction', 0)}",
                ],
            )
        )

    # Overflow / flood hazard
    overflow_score = (
        float(params.get("turkey_overflow", 0))
        + float(params.get("iran_overflow", 0))
        + float(params.get("rainfall_overflow", 0))
    ) / 3.0
    if overflow_score >= 15 or spill_risk_dams > 0:
        recs.append(
            _mk(
                "خطة طوارئ فيضانية متعددة المصادر",
                "Multi-source flood emergency plan",
                "الواردات/الأمطار المرتفعة قد تولّد ضغط فيضاني. فعّل الإنذار المبكر، أولوية حماية البنية التحتية، وتنسيق إطلاقات السدود.",
                "Elevated inflow/rainfall can create flood pressure. Activate early warning, infrastructure protection priority, and coordinated dam releases.",
                8.9,
                [f"overflow_score={overflow_score:.1f}", f"spill_risk_dams={spill_risk_dams}"],
            )
        )

    # Water quality deterioration
    if avg_quality < 45 or params.get("quality_change", 0) <= -15:
        recs.append(
            _mk(
                "رفع جاهزية المعالجة ومراقبة الملوحة",
                "Increase treatment readiness and salinity monitoring",
                "انخفاض جودة المياه يستدعي تشغيل خطوط معالجة إضافية ومراقبة نوعية يومية في المحافظات downstream.",
                "Water-quality deterioration requires additional treatment capacity and daily quality monitoring in downstream governorates.",
                7.8,
                [f"avg_quality={avg_quality:.1f}", f"quality_change={params.get('quality_change', 0)}"],
            )
        )

    # Structural resilience
    if in_danger + in_warning >= 8:
        recs.append(
            _mk(
                "غرفة عمليات وطنية موحدة للمياه",
                "Unified national water operations room",
                "الضغط الواسع يتطلب قيادة مركزية يومية لقرارات الإطلاق، التقنين، وإدارة المخاطر.",
                "Widespread stress requires centralized daily command for releases, rationing, and risk management.",
                7.2,
                [f"alert_governorates={in_danger + in_warning}"],
            )
        )

    if not recs:
        recs.append(
            _mk(
                "استمرار التشغيل المراقب",
                "Continue monitored operations",
                "المؤشرات ضمن نطاق مقبول. حافظ على التشغيل الحالي مع مراقبة أسبوعية للمخاطر.",
                "Indicators remain within acceptable range. Keep current operations with weekly risk monitoring.",
                5.0,
                ["stable"],
            )
        )

    recs.sort(key=lambda r: r["impact_score"], reverse=True)
    return recs[:6]
