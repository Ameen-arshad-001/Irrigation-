from django.http import JsonResponse
from rest_framework import viewsets, status, permissions
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.decorators import action
from threading import Thread
from django.db.models import Max
from scipy.interpolate import CubicSpline
import numpy as np
from django.db import connection

from .models import (
    Project,
    SensorData,
    Schedule,
    DeviceConfig,
    Device,
    SoilCalibration,
    SplineCalibration,
    SensorLimit,
    AutomationRule,
)

from .serializers import (
    ProjectSerializer,
    SensorDataSerializer,
    ScheduleSerializer,
    DeviceConfigSerializer,
    DeviceSerializer,
    SoilCalibrationSerializer,
    AutomationRuleSerializer,

)

from .mqtt_listener import (
    send_add_schedule,
    send_valve_command,
    send_delete_schedule,
    request_schedule_list,
    send_temp_threshold,
    send_soil_calibration,
)

from .automation import evaluate_automation_rules



class AutomationRuleViewSet(viewsets.ModelViewSet):
    queryset = AutomationRule.objects.all().order_by("id")
    serializer_class = AutomationRuleSerializer
    permission_classes = [permissions.AllowAny]

    def get_queryset(self):
        qs = AutomationRule.objects.all().order_by("id")
        mac = self.request.query_params.get("mac")
        if mac:
            qs = qs.filter(mac=mac)
        return qs

    # ? When a rule is CREATED ? sync to SensorLimit
    def perform_create(self, serializer):
        rule = serializer.save()
        self.sync_to_sensor_limit(rule)

    # ? When a rule is UPDATED ? re-sync
    def perform_update(self, serializer):
        rule = serializer.save()
        self.sync_to_sensor_limit(rule)

    # ? When a rule is DELETED ? remove from SensorLimit
    def perform_destroy(self, instance):
        SensorLimit.objects.filter(
            mac=instance.mac,
            sensor=instance.sensor
        ).delete()
        instance.delete()

    # ====================================================
    # ?? CORE BRIDGE: AutomationRule ? SensorLimit
    # ====================================================
    def sync_to_sensor_limit(self, rule):

        # ? If rule is disabled ? remove real control
        if not rule.enabled:
            SensorLimit.objects.filter(
                mac=rule.mac,
                sensor=rule.sensor
            ).delete()
            return

        # ? Map UI action ? real engine action
        # Normal irrigation: ON at low, OFF at high
        valve_action = "on" if rule.action_on_low == "ON" else "off"

        SensorLimit.objects.update_or_create(
            mac=rule.mac,
            sensor=rule.sensor.lower(),
            defaults={
                "low_limit": rule.low_limit,
                "high_limit": rule.high_limit,
                "valve_action": valve_action,
            }
        )

# ============================================================
#   SENSOR LIMIT API (NEW FEATURE)
# ============================================================

@api_view(["GET", "POST"])
def sensor_limit_view(request, mac, sensor):
    """
    GET  -> return current high/low/action
    POST -> save new limits
    """
    sensor = sensor.lower()

    try:
        lim = SensorLimit.objects.get(mac=mac, sensor=sensor)
    except SensorLimit.DoesNotExist:
        lim = None

    # ------------------------------------
    #            GET
    # ------------------------------------
    if request.method == "GET":
        if not lim:
            return Response({
                "mac": mac,
                "sensor": sensor,
                "high_limit": None,
                "low_limit": None,
                "valve_action": "on",
            })
        return Response({
            "mac": lim.mac,
            "sensor": lim.sensor,
            "high_limit": lim.high_limit,
            "low_limit": lim.low_limit,
            "valve_action": lim.valve_action,
        })

    # ------------------------------------
    #            POST
    # ------------------------------------
    data = request.data
    high = data.get("high_limit")
    low = data.get("low_limit")
    action = (data.get("valve_action") or "on").lower()

    # Basic validation
    try:
        high_f = float(high) if high is not None else None
        low_f = float(low) if low is not None else None
    except:
        return Response({"error": "Limits must be numeric"}, status=400)

    if action not in ("on", "off"):
        return Response({"error": "valve_action must be 'on' or 'off'"}, status=400)

    lim, created = SensorLimit.objects.update_or_create(
        mac=mac,
        sensor=sensor,
        defaults={
            "high_limit": high_f,
            "low_limit": low_f,
            "valve_action": action,
        }
    )

    return Response({
        "status": "ok",
        "mac": lim.mac,
        "sensor": lim.sensor,
        "high_limit": lim.high_limit,
        "low_limit": lim.low_limit,
        "valve_action": lim.valve_action,
    })


# ============================================================
#   CUBIC SPLINE CALIBRATION
# ============================================================

def apply_spline_calibration(mac, sensor, raw_value):
    """Use CubicSpline for calibration. Defensive and never raises."""
    if raw_value is None:
        return None

    sensor = sensor.lower()

    cal = SplineCalibration.objects.filter(mac=mac, sensor=sensor).first()
    if not cal:
        return raw_value

    xs = cal.input_points or []
    ys = cal.output_points or []

    # allow linear interpolation when 2 points available
    if len(xs) < 2 or len(xs) != len(ys):
        return raw_value

    try:
        x = np.array(xs, dtype=float)
        y = np.array(ys, dtype=float)
        spline = CubicSpline(x, y, bc_type="natural")
        return float(spline(float(raw_value)))
    except Exception as e:
        # defensive: log and return raw value if anything fails
        print(f"[SPLINE ERROR] mac={mac} sensor={sensor} err={e}")
        return raw_value


# ============================================================
#   APPLY SENSOR LIMITS -> AUTO VALVE CONTROL
# ============================================================

def apply_sensor_limits(mac, sensor, calibrated_value):
    """
    Auto ON/OFF valve based on limit settings.
    """
    try:
        lim = SensorLimit.objects.get(mac=mac, sensor=sensor)
    except SensorLimit.DoesNotExist:
        return

    if calibrated_value is None:
        return

    # BELOW LOW LIMIT ? turn valve ON
    if lim.low_limit is not None and calibrated_value <= lim.low_limit:
        if lim.valve_action == "on":
            send_valve_command(mac, "valve_1", 1)
        else:
            send_valve_command(mac, "valve_1", 0)

    # ABOVE HIGH LIMIT ? turn valve OFF
    elif lim.high_limit is not None and calibrated_value >= lim.high_limit:
        if lim.valve_action == "on":
            send_valve_command(mac, "valve_1", 0)
        else:
            send_valve_command(mac, "valve_1", 1)


# ============================================================
#   SIMPLE SOIL CALIBRATION (OLD TYPE)
# ============================================================

@api_view(["GET", "POST"])
def soil_calibration(request, mac, sensor):

    if request.method == "GET":
        try:
            cal = SoilCalibration.objects.get(mac=mac, sensor=sensor)
            return Response(SoilCalibrationSerializer(cal).data)
        except SoilCalibration.DoesNotExist:
            return Response({
                "input_low": "",
                "input_high": "",
                "output_low": "",
                "output_high": ""
            })

    data = request.data

    SoilCalibration.objects.update_or_create(
        mac=mac,
        sensor=sensor,
        defaults={
            "input_low": data["input_low"],
            "input_high": data["input_high"],
            "output_low": data["output_low"],
            "output_high": data["output_high"],
        }
    )

    send_soil_calibration(
        mac, sensor,
        data["input_low"],
        data["input_high"],
        data["output_low"],
        data["output_high"]
    )

    return Response({
        "status": "ok",
        "message": f"{sensor} calibration saved & sent"
    })


# ============================================================
#   FULL SPLINE CALIBRATION
# ============================================================

@api_view(["GET", "POST"])
def spline_calibration(request, mac, sensor):
    sensor = sensor.lower()
    cal = SplineCalibration.objects.filter(mac=mac, sensor=sensor).first()

    # ------------ GET ------------
    if request.method == "GET":
        if not cal:
            return Response({
                "mac": mac,
                "sensor": sensor,
                "input_points": [],
                "output_points": [],
            }, status=status.HTTP_200_OK)

        return Response({
            "mac": cal.mac,
            "sensor": cal.sensor,
            "input_points": cal.input_points or [],
            "output_points": cal.output_points or [],
        }, status=status.HTTP_200_OK)

    # ------------ POST ------------
    data = request.data or {}
    xs = data.get("input_points")
    ys = data.get("output_points")

    if xs is None or ys is None:
        return Response({"error": "input_points and output_points are required"}, status=400)

    if not isinstance(xs, list) or not isinstance(ys, list):
        return Response({"error": "input_points and output_points must be arrays"}, status=400)

    if len(xs) < 2 or len(xs) != len(ys):
        return Response({"error": "Invalid calibration arrays; need at least 2 points and lengths must match"}, status=400)

    try:
        xs_f = [float(v) for v in xs]
        ys_f = [float(v) for v in ys]
    except Exception:
        return Response({"error": "Points must be numeric"}, status=400)

    cal, _ = SplineCalibration.objects.update_or_create(
        mac=mac,
        sensor=sensor,
        defaults={"input_points": xs_f, "output_points": ys_f}
    )

    return Response({
        "status": "ok",
        "mac": cal.mac,
        "sensor": cal.sensor,
        "input_points": cal.input_points,
        "output_points": cal.output_points,
    }, status=200)


# ============================================================
#   DEVICES
# ============================================================

class DeviceViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Device.objects.all().order_by("-last_seen")
    serializer_class = DeviceSerializer


@api_view(["GET"])
def last_device(request):
    dev = Device.objects.order_by("-last_seen").first()
    return Response(DeviceSerializer(dev).data if dev else {"mac": None})


@api_view(["GET"])
def get_device_config(request, mac):
    cfg, _ = DeviceConfig.objects.get_or_create(mac_address=mac)
    return Response(DeviceConfigSerializer(cfg).data)


# ============================================================
#   TEMP THRESHOLD
# ============================================================

@api_view(["POST"])
def update_temp_threshold(request, mac):

    value = request.data.get("temp_threshold_c")
    if value is None:
        return Response({"error": "temp_threshold_c required"}, status=400)

    try:
        value = float(value)
    except:
        return Response({"error": "Invalid number"}, status=400)

    if not (0 <= value <= 100):
        return Response({"error": "Invalid range"}, status=400)

    cfg, _ = DeviceConfig.objects.get_or_create(mac_address=mac)
    cfg.temp_threshold_c = value
    cfg.save()

    send_temp_threshold(mac, value)
    return Response(DeviceConfigSerializer(cfg).data)


# ============================================================
#   MANUAL VALVE CONTROL
# ============================================================

@api_view(["POST"])
def control_valve(request):
    mac = request.data.get("macAddress")
    valve_status = request.data.get("valveStatus")
    valve_name = request.data.get("valveName")

    if not mac or valve_status is None or not valve_name:
        return Response({"error": "Missing fields"}, status=400)

    Thread(
        target=send_valve_command,
        args=(mac, valve_name, valve_status),
        daemon=True
    ).start()

    return Response({"status": f"{valve_name} turned {'ON' if valve_status == 1 else 'OFF'}"})


# ============================================================
#   SCHEDULES
# ============================================================

# -------------------------
# ADD SCHEDULE
# -------------------------
@api_view(["POST"])
def add_schedule(request, mac):

    payload = request.data.get("payload")

    if not payload:
        return Response({"error": "Missing payload"}, status=400)

    try:
        parts = payload.split("/")
        if len(parts) != 6:
            return Response({"error": "Invalid payload format"}, status=400)

        slot_str, start_time, end_time, valve_name, valve_status, days = parts

        slot = int(slot_str)
        start_hour, start_minute = map(int, start_time.split(":"))

        # ? FIX: Convert "MON,TUE" ? "Mon,Tue"
        days_fixed = ",".join(
            d.strip().capitalize() for d in days.split(",")
        )

        # ? Delete old slot for THIS DEVICE ONLY
        existing = Schedule.objects.filter(mac=mac, slot=slot).first()
        if existing:
            send_delete_schedule(mac, slot)
            existing.delete()

        schedule = Schedule.objects.create(
            mac=mac,
            slot=slot,
            valveName=valve_name,
            startHour=start_hour,
            startMinute=start_minute,
            endTime=end_time,
            valveStatus=(valve_status == "1"),
            days=days_fixed,   # ? FIXED HERE
        )

        send_add_schedule(
            mac,
            valve_name,
            start_hour,
            start_minute,
            end_time,
            valve_status,
            days_fixed,  # ? FIXED HERE
            slot=slot,
        )

        return Response({
            "status": f"{mac}: Schedule {slot} saved",
            "data": ScheduleSerializer(schedule).data,
        })

    except Exception as e:
        return Response({"error": str(e)}, status=400)


# -------------------------
# LIST SCHEDULES
# -------------------------
@api_view(["GET"])
def list_schedules(request, mac):

    schedules = Schedule.objects.filter(mac=mac).order_by("slot")[:7]

    try:
        request_schedule_list(mac)
    except:
        pass

    return Response(ScheduleSerializer(schedules, many=True).data)


# -------------------------
# DELETE SCHEDULE
# -------------------------
@api_view(["DELETE"])
def delete_schedule(request, mac, pk):

    schedule = Schedule.objects.filter(mac=mac, slot=pk).first()

    if not schedule:
        return Response(
            {"error": f"No schedule for mac={mac}, slot={pk}"},
            status=404
        )

    send_delete_schedule(mac, pk)
    schedule.delete()

    return Response({"status": f"{mac}: Deleted slot {pk}"})






# ============================================================
#   SENSOR DATA VIEWSET (MAIN SENSOR PIPELINE)
# ============================================================
class SensorDataViewSet(viewsets.ReadOnlyModelViewSet):
    """
    Fast endpoint returning latest row per sensor for a MAC.
    Defensive: catches exceptions and returns readable JSON.
    """
    # don't rely on a serializer here; we return a plain JSON list
    serializer_class = None

    def list(self, request, *args, **kwargs):
        mac = request.query_params.get("mac")
        if not mac:
            return Response([], status=status.HTTP_200_OK)

        sql = """
            SELECT DISTINCT ON (sensor)
                id, mac, sensor, value, time
            FROM sensor_data
            WHERE mac = %s
            ORDER BY sensor, time DESC;
        """

        try:
            with connection.cursor() as cursor:
                cursor.execute(sql, [mac])
                rows = cursor.fetchall()
                cols = [col[0] for col in cursor.description]  # defensive

            out = []
            for row in rows:
                # map by column name to avoid ordering assumptions
                row_map = dict(zip(cols, row))
                tid = row_map.get("id")
                tmac = row_map.get("mac")
                sensor = row_map.get("sensor")
                value = row_map.get("value")
                time = row_map.get("time")

                out.append({
                    "id": tid,
                    "mac": tmac,
                    "sensor": sensor,
                    "value": value,
                    "time": time,
                })

            return Response(out, status=status.HTTP_200_OK)

        except Exception as exc:
            # return JSON error so curl shows useful message
            msg = str(exc)
            return Response(
                {"error": "sensor-data failed", "detail": msg},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

class ProjectViewSet(viewsets.ModelViewSet):
    queryset = Project.objects.all()
    serializer_class = ProjectSerializer

@api_view(["GET"])
def device_status(request):
    mac = request.GET.get("mac")

    if not mac:
        return Response({"error": "MAC required"}, status=400)

    # TEMP STATIC RESPONSE (we will upgrade later)
    return Response({
        "valve_1": False,
        "valve_2": False,
        "motor_1": False,
    })
