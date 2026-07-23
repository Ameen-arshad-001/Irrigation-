from django.urls import path, include
from rest_framework import routers

from .views import (
    ProjectViewSet,
    SensorDataViewSet,
    DeviceViewSet,
    control_valve,
    get_device_config,
    update_temp_threshold,
    last_device,
    soil_calibration,
    spline_calibration,
    sensor_limit_view,
    AutomationRuleViewSet,
    device_status,
)
from . import views

router = routers.DefaultRouter()
router.register(r"projects", ProjectViewSet)
router.register(r"sensor-data", SensorDataViewSet, basename="sensor-data")
router.register(r"devices", DeviceViewSet, basename="devices")
router.register(r"automation-rules", AutomationRuleViewSet, basename="automation-rules")

urlpatterns = [
    path("devices/last/", last_device, name="device-last"),

    # -----------------------------
    # DEVICE-SPECIFIC SCHEDULER API
    # -----------------------------
    path("device/<path:mac>/schedule/list/", views.list_schedules),
    path("device/<path:mac>/schedule/add/", views.add_schedule),
    path("device/<path:mac>/schedule/delete/<int:pk>/", views.delete_schedule),

    # -----------------------------
    path("control/", control_valve),
    path("device-status/", device_status),

    path("device/<path:mac>/config/", get_device_config),
    path("device/<path:mac>/config/update/", update_temp_threshold),

    path("device/<path:mac>/calibration/<str:sensor>/", soil_calibration),
    path("device/<path:mac>/spline/<str:sensor>/", spline_calibration),

    path("device/<path:mac>/limits/<str:sensor>/", sensor_limit_view),

    path("", include(router.urls)),
]
