"""Live weather endpoints backed by WeatherAPI.com."""
from fastapi import APIRouter, HTTPException, Query

from services.weather import weather_service

router = APIRouter()


@router.get("")
async def all_weather():
    """Current weather for every governorate, plus a national summary."""
    return await weather_service.fetch_all()


@router.get("/{gov_id}")
async def gov_weather(gov_id: str):
    result = await weather_service.fetch_governorate(gov_id)
    if result is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Governorate not found",
                "error_ar": "المحافظة غير موجودة",
                "code": "GOV_NOT_FOUND",
                "details": {"requested_id": gov_id},
            },
        )
    return result


@router.get("/{gov_id}/forecast")
async def gov_forecast(gov_id: str, days: int = Query(3, ge=1, le=7)):
    result = await weather_service.fetch_forecast(gov_id, days=days)
    if result is None:
        raise HTTPException(status_code=404, detail={"error": "Governorate not found"})
    return result
