# projects/automation.py
from .models import AutomationRule
from .mqtt_sender import send_valve_command, send_sensor_alert

def evaluate_automation_rules(mac, sensor, value):
    if value is None:
        return

    try:
        value_f = float(value)
    except:
        return

    sensor = (sensor or "").lower()

    rules = AutomationRule.objects.filter(
        mac=mac,
        sensor=sensor,
        enabled=True
    )

    for rule in rules:
        action = None
        status_text = None

        if value_f < rule.low_limit and rule.action_on_low != "NONE":
            action = rule.action_on_low
            status_text = "LOW"

        elif value_f > rule.high_limit and rule.action_on_high != "NONE":
            action = rule.action_on_high
            status_text = "HIGH"

        if not action:
            continue

        valve_status = 1 if action == "ON" else 0

        # Send valve command
        send_valve_command(mac, rule.valve_name, valve_status)

        # Send alert
        send_sensor_alert(
            mac=mac,
            sensor=sensor,
            value=value_f,
            status=status_text,
            valve_name=rule.valve_name,
            valve_status=valve_status,
        )
