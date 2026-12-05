"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api.v1.admin import router as admin_router
from app.api.v1.alerts import router as alerts_router
from app.api.v1.auth import router as auth_router
from app.api.v1.cases import router as cases_router
from app.api.v1.devices import router as devices_router
from app.api.v1.drivers import router as drivers_router
from app.api.v1.hospitals import router as hospitals_router
from app.api.v1.patients import router as patients_router
from app.api.v1.ws import router as ws_router

api_v1_router = APIRouter()
api_v1_router.include_router(admin_router)
api_v1_router.include_router(auth_router)
api_v1_router.include_router(alerts_router)
api_v1_router.include_router(cases_router)
api_v1_router.include_router(devices_router)
api_v1_router.include_router(drivers_router)
api_v1_router.include_router(hospitals_router)
api_v1_router.include_router(patients_router)
api_v1_router.include_router(ws_router)
