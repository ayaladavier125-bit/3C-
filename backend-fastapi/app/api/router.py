from fastapi import APIRouter

from app.api.routes import alerts, competitors, copilot, dashboard, forecasts, ingest, ml, skus, tickets

api_router = APIRouter()
api_router.include_router(dashboard.router)
api_router.include_router(skus.router)
api_router.include_router(alerts.router)
api_router.include_router(forecasts.router)
api_router.include_router(tickets.router)
api_router.include_router(copilot.router)
api_router.include_router(competitors.router)
api_router.include_router(ml.router)
api_router.include_router(ingest.router)
