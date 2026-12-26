"""Translate a simulation result into tangible real-world consequences.

The numbers here are deliberately Iraq-specific approximations grounded in
public references (Ministry of Water Resources statements, FAO AQUASTAT, ESCWA
inventories). They are NOT predictions — they're "if this scenario held, here's
what it would look like on the ground" estimates, designed to make abstract
deficit percentages legible.
"""
from typing import Any

# Iraq totals — used as denominators for percentages.
TOTAL_AGRI_HECTARES = 5_000_000          # FAO: ~5 M ha cultivable
TOTAL_HYDROPOWER_MW = 2_400              # Mosul 1050 + Haditha 660 + Dokan 400 + Darbandikhan 249
LIVESTOCK_BUFFALO_BASRA_MAYSAN = 250_000 # marshland buffalo population

# Cost calibration: ~$0.8M per BCM of unmet demand. Anchors to the
# ministry's "$1B+ in losses" figure cited for the 2025 drought.
COST_PER_BCM_DEFICIT_MILLION_USD = 800.0


def compute_consequences(
    sim_result: dict[str, Any],
    govs_by_id: dict[str, dict[str, Any]],
    dams_by_id: dict[str, dict[str, Any]],
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    govs = sim_result["governorates"]
    dams = sim_result["dams"]
    summary = sim_result["summary"]

    # --- HUMAN: drinking water + health ---
    pop_at_risk = 0
    cities_critical: list[dict[str, Any]] = []
    for gid, r in govs.items():
        if r["status"] == "danger":
            gov = govs_by_id.get(gid) or {}
            pop = int(gov.get("population_estimate", 0))
            # severity from deficit% AND quality, capped at 70% effective hit
            sev_def = min(1.0, r["deficit_pct"] / 60.0)
            sev_qual = max(0.0, (50 - r["water_quality_index"]) / 50.0)
            sev = min(0.7, sev_def * 0.6 + sev_qual * 0.4)
            affected = int(pop * sev)
            pop_at_risk += affected
            cities_critical.append(
                {
                    "id": gid,
                    "name_ar": gov.get("name_ar", gid),
                    "affected_persons": affected,
                    "deficit_pct": r["deficit_pct"],
                    "quality_index": r["water_quality_index"],
                }
            )

    cities_critical.sort(key=lambda c: c["affected_persons"], reverse=True)

    # --- AGRICULTURE: failed hectares ---
    # Each MCM of irrigation deficit drops ~80 ha (Iraqi flood irrigation is wasteful).
    failed_hectares = 0.0
    for gid, r in govs.items():
        gov = govs_by_id.get(gid) or {}
        agri_pct = (gov.get("sector_demand_percent") or {}).get("agriculture", 0) / 100.0
        failed_hectares += r["deficit_mcm"] * agri_pct * 80.0
    failed_hectares = int(failed_hectares)
    crop_loss_pct = round(min(100.0, failed_hectares / TOTAL_AGRI_HECTARES * 100.0), 1)

    # --- LIVESTOCK / BUFFALO in the south ---
    delta_status = max(
        (govs.get(g, {}).get("deficit_pct", 0) for g in ("basra", "maysan", "dhi_qar")),
        default=0,
    )
    buffalo_at_risk = int(LIVESTOCK_BUFFALO_BASRA_MAYSAN * min(1.0, delta_status / 50.0))

    # --- ENERGY: hydropower lost ---
    hp_baseline = sum(
        float(d.get("hydropower_mw") or 0) for d in dams_by_id.values()
    )
    hp_current = 0.0
    for did, ds in dams.items():
        base = float((dams_by_id.get(did) or {}).get("hydropower_mw") or 0)
        # Hydropower drops sharply below ~50% fill; near zero below 25%.
        ratio = max(0.0, min(1.0, (ds["fill_pct"] - 25.0) / 50.0))
        hp_current += base * ratio
    hp_lost = max(0.0, hp_baseline - hp_current)

    # --- ECOLOGY: marshes drying ---
    marsh_deficits = [
        govs[g]["deficit_pct"]
        for g in ("basra", "maysan", "dhi_qar")
        if g in govs
    ]
    marsh_drying_pct = (
        round(sum(marsh_deficits) / len(marsh_deficits) * 0.85, 1)
        if marsh_deficits
        else 0.0
    )
    marsh_drying_pct = min(95.0, marsh_drying_pct)
    salinity_critical = [
        gid for gid, r in govs.items() if r["water_quality_index"] < 30
    ]

    # --- ECONOMY ---
    economic_million_usd = round(
        summary["deficit_bcm"] * COST_PER_BCM_DEFICIT_MILLION_USD, 1
    )

    # --- TIMELINE ---
    timeline = _build_timeline(
        summary=summary,
        pop_at_risk=pop_at_risk,
        failed_hectares=failed_hectares,
        hp_lost=hp_lost,
        marsh_drying_pct=marsh_drying_pct,
        cities_critical=cities_critical,
    )

    # --- HEADLINE ARABIC SUMMARY ---
    overflow_score = 0.0
    if params:
        overflow_score = (
            float(params.get("turkey_overflow", 0))
            + float(params.get("iran_overflow", 0))
            + float(params.get("rainfall_overflow", 0))
        ) / 3.0
    spill_dams = sum(1 for ds in dams.values() if ds.get("status") == "spill_risk")

    if overflow_score >= 25 or spill_dams >= 2:
        headline = "خطر فيضان وضغط على السدود — إطلاقات طوارئ مطلوبة"
    elif summary["in_danger"] >= 6:
        headline = "أزمة مائية وطنية — الحاجة لإجراءات طارئة"
    elif summary["in_danger"] >= 3:
        headline = "توتر مائي حاد في عدة محافظات"
    elif summary["in_warning"] >= 6:
        headline = "ضغط ملموس على النظام المائي"
    else:
        headline = "الوضع مستقر بشكل عام"

    return {
        "headline_ar": headline,
        "human": {
            "drinking_water_at_risk_persons": pop_at_risk,
            "drinking_water_at_risk_millions": round(pop_at_risk / 1_000_000, 2),
            "health_alerts_count": summary["in_danger"] * 2 + summary["in_warning"],
            "top_cities": cities_critical[:5],
        },
        "agriculture": {
            "failed_hectares": failed_hectares,
            "crop_loss_pct": crop_loss_pct,
            "buffalo_at_risk": buffalo_at_risk,
        },
        "energy": {
            "hydropower_lost_mw": int(hp_lost),
            "hydropower_baseline_mw": int(hp_baseline),
            "loss_pct": (
                round(hp_lost / hp_baseline * 100.0, 1) if hp_baseline else 0.0
            ),
        },
        "ecology": {
            "marshes_drying_pct": marsh_drying_pct,
            "salinity_critical_governorates": salinity_critical,
            "delta_critical": delta_status >= 30,
        },
        "economy": {
            "estimated_loss_usd_million": economic_million_usd,
        },
        "timeline": timeline,
        "overflow": {
            "score": round(overflow_score, 1),
            "spill_risk_dams": spill_dams,
            "active": overflow_score >= 15 or spill_dams > 0,
        },
    }


def _build_timeline(
    summary: dict[str, Any],
    pop_at_risk: int,
    failed_hectares: int,
    hp_lost: float,
    marsh_drying_pct: float,
    cities_critical: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    in_danger = summary["in_danger"]
    in_warning = summary["in_warning"]
    deficit_bcm = summary["deficit_bcm"]

    out: list[dict[str, Any]] = []

    # 7 days
    if hp_lost > 100 and pop_at_risk > 200_000:
        out.append(
            {
                "days_from_now": 7,
                "severity": "warning",
                "headline_ar": "انقطاع الكهرباء ومياه الشرب يصل لمناطق في الجنوب",
                "detail_ar": f"~{int(hp_lost)} ميجاواط طاقة مائية ضائعة + ضغط على شبكات المياه",
            }
        )
    elif in_warning >= 4 or in_danger >= 1:
        out.append(
            {
                "days_from_now": 7,
                "severity": "warning",
                "headline_ar": "تحذيرات صحية وتقنين متوقع للري في المحافظات المتأثرة",
                "detail_ar": f"{in_danger + in_warning} محافظة في حالة تأهب",
            }
        )
    else:
        out.append(
            {
                "days_from_now": 7,
                "severity": "info",
                "headline_ar": "الوضع تحت السيطرة — مراقبة مستمرة",
                "detail_ar": "لا تأثيرات فورية متوقعة",
            }
        )

    # 30 days
    if failed_hectares > 100_000:
        out.append(
            {
                "days_from_now": 30,
                "severity": "danger",
                "headline_ar": f"خروج {failed_hectares:,} هكتار من الإنتاج الزراعي",
                "detail_ar": "فقدان مواسم الحبوب والخضار + ضغط على أسعار الغذاء",
            }
        )
    elif failed_hectares > 10_000:
        out.append(
            {
                "days_from_now": 30,
                "severity": "warning",
                "headline_ar": f"تدهور إنتاج {failed_hectares:,} هكتار من الأراضي الزراعية",
                "detail_ar": "إعادة جدولة الري + خسائر زراعية محدودة",
            }
        )
    else:
        out.append(
            {
                "days_from_now": 30,
                "severity": "info",
                "headline_ar": "الإنتاج الزراعي مستقر",
                "detail_ar": "لا حاجة لإجراءات استثنائية في القطاع الزراعي",
            }
        )

    # 90 days
    if marsh_drying_pct > 40 or pop_at_risk > 500_000:
        cities_str = "، ".join(c["name_ar"] for c in cities_critical[:3]) or "الجنوب"
        out.append(
            {
                "days_from_now": 90,
                "severity": "danger",
                "headline_ar": f"تصحر متسارع وموجات هجرة من {cities_str}",
                "detail_ar": (
                    f"جفاف ~{marsh_drying_pct}% من الأهوار + "
                    f"~{pop_at_risk:,} شخص بدون مياه شرب موثوقة"
                ),
            }
        )
    elif deficit_bcm > 5:
        out.append(
            {
                "days_from_now": 90,
                "severity": "warning",
                "headline_ar": "ضغط متزايد على النظام المائي وتآكل الخزين الاستراتيجي",
                "detail_ar": f"عجز تراكمي ~{deficit_bcm:.1f} مليار م³",
            }
        )
    else:
        out.append(
            {
                "days_from_now": 90,
                "severity": "info",
                "headline_ar": "النظام يمتص الضغط مع مراقبة دقيقة",
                "detail_ar": "تعديلات تشغيلية للسدود كافية",
            }
        )

    return out
