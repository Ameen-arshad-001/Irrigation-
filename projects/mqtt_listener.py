import json
import threading
import paho.mqtt.client as mqtt
import paho.mqtt.publish as publish
from django.utils import timezone
from django.db import close_old_connections
from .models import Device
from .automation import evaluate_automation_rules

MQTT_BROKER = "46.202.167.106"
MQTT_PORT = 1883

_client = None
_thread_started = False


# -------------------------------------------------------
# SAFE STARTER - uses loop_start() (non-blocking)
# -------------------------------------------------------
def _start_thread_if_needed(client):
    global _thread_started
    if not _thread_started:
        client.loop_start()  # << SAFE, NON-BLOCKING THREAD
        _thread_started = True


# -------------------------------------------------------
# START MQTT LISTENER
# -------------------------------------------------------
def start_mqtt_listener():
    """
    This will be called ONCE from apps.py:ready()
    Never blocks the main Django thread.
    """

    global _client
    if _client:
        return  # already started

    print("[MQTT] Initializing listener...")

    _client = mqtt.Client()

    # ---------------------------------------------------
    # Callbacks
    # ---------------------------------------------------
    def on_connect(client, userdata, flags, rc):
        print(f"[MQTT] Connected with code {rc}")
        client.subscribe("project/irrigation/+/register")
        client.subscribe("project/irrigation/+/sensor")

    def on_register(client, userdata, msg):
        try:
            close_old_connections()  # Prevent DB connection leak in thread

            data = json.loads(msg.payload.decode())
            mac = data.get("mac")
            ip = data.get("ip")
            fw = data.get("fw_version", "1.0.0")

            if not mac:
                return

            Device.objects.update_or_create(
                mac_address=mac,
                defaults={
                    "ip_address": ip,
                    "firmware_version": fw,
                    "last_seen": timezone.now(),
                },
            )
            print(f"[MQTT] Device Registered: {mac} ({ip})")

        except Exception as e:
            print(f"[MQTT][ERROR] register: {e}")

    def on_sensor(client, userdata, msg):
        try:
            close_old_connections()

            data = json.loads(msg.payload.decode())
            mac = data.get("mac")
            sensor = data.get("sensor")
            value = data.get("value")

            if not mac or sensor is None or value is None:
                return
        # ? UPDATE LAST SEEN (THIS IS THE KEY)
            Device.objects.filter(mac_address=mac).update(
                last_seen=timezone.now()
            )

            print(f"[MQTT] Sensor received (ignored by DB): {mac} {sensor} {value}")

            evaluate_automation_rules(mac, sensor, value)

        except Exception as e:
            print(f"[MQTT][ERROR] sensor: {e}")

    # ---------------------------------------------------
    # Setup handlers
    # ---------------------------------------------------
    _client.on_connect = on_connect
    _client.message_callback_add("project/irrigation/+/register", on_register)
    _client.message_callback_add("project/irrigation/+/sensor", on_sensor)

    # ---------------------------------------------------
    # Connect
    # ---------------------------------------------------
    try:
        _client.connect(MQTT_BROKER, MQTT_PORT, keepalive=60)
    except Exception as e:
        print("[MQTT] Connection failed:", e)
        return

    print("[MQTT] Listener running (non-blocking)...")

    # START NON-BLOCKING LOOP
    _start_thread_if_needed(_client)


# -------------------------------------------------------
# Utility: Latest MAC
# -------------------------------------------------------
def get_latest_mac():
    dev = Device.objects.order_by("-last_seen").first()
    return dev.mac if dev else None


# -------------------------------------------------------
# MQTT COMMAND FUNCTIONS (unchanged)
# -------------------------------------------------------
def send_soil_calibration(mac, sensor, input_low, input_high, output_low, output_high):
    topic = f"project/irrigation/{mac}/calibration"
    payload = f"{sensor}/{input_low}/{input_high}/{output_low}/{output_high}"
    publish.single(topic, payload, hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] Calibration sent: {payload}")


def send_temp_threshold(mac, threshold):
    topic = f"project/irrigation/{mac}/config"
    payload = f"TEMP/{threshold:.2f}"
    publish.single(topic, payload, hostname=MQTT_BROKER, port=MQTT_PORT)


def send_add_schedule(mac, valve_name, start_hour, start_minute, end_time, valve_status, days, slot=0):
    payload = f"{slot}/{start_hour:02}:{start_minute:02}/{end_time}/{valve_name}/{valve_status}/{days}"
    topic = f"project/irrigation/{mac}/timer"
    publish.single(topic, payload, hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] ADD SCHEDULE ? {mac} ? {payload}")


def send_delete_schedule(mac, slot):
    topic = f"project/irrigation/{mac}/delete"
    publish.single(topic, str(slot), hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] DELETE SCHEDULE ? {mac} ? Slot {slot}")

def request_schedule_list(mac):
    topic = f"project/irrigation/{mac}/list"
    publish.single(topic, "GET", hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] REQUEST LIST ? {mac}")


def send_valve_command(mac_address, valve_name, valve_status):
    topic = f"project/irrigation/{mac_address}/{valve_name}"
    payload = str(valve_status)
    publish.single(topic, payload, hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] Valve {valve_name}: {payload}")
