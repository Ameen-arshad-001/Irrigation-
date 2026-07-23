import json
import paho.mqtt.publish as publish

MQTT_BROKER = "46.202.167.106"
MQTT_PORT = 1883

# ==========================================================
# Send valve ON/OFF command
# ==========================================================
def send_valve_command(mac, valve_name, valve_status):
    topic = f"project/irrigation/{mac}/{valve_name}"
    payload = str(valve_status)

    publish.single(topic, payload, hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] Valve command sent ? {topic}: {payload}")


# ==========================================================
# Send automation ALERT (optional)
# ==========================================================
def send_sensor_alert(mac, sensor, value, status, valve_name, valve_status):
    topic = f"project/irrigation/{mac}/alert"
    payload = {
        "sensor": sensor,
        "value": value,
        "status": status,       # "LOW" or "HIGH"
        "valve_name": valve_name,
        "valve_status": valve_status,
    }

    publish.single(topic, json.dumps(payload), hostname=MQTT_BROKER, port=MQTT_PORT)
    print(f"[MQTT] Alert sent ? {topic}: {payload}")
