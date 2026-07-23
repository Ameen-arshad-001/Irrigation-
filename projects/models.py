from django.db import models



# ============================================================
# AUTOMATION RULES (AUTO-CONTROL ENGINE)
# ============================================================
class AutomationRule(models.Model):

    SENSOR_CHOICES = [
        ("soil1", "Soil Moisture 1"),
        ("soil2", "Soil Moisture 2"),
        ("temp_ds", "Temperature DS18B20"),
        ("temp_dht", "Temperature DHT"),
        ("hum_dht", "Humidity DHT"),
    ]

    OUTPUT_CHOICES = [
        ("valve_1", "Valve 1"),
        ("valve_2", "Valve 2"),
        ("motor", "Water Motor"),
    ]

    ACTION_CHOICES = [
        ("ON", "Turn ON"),
        ("OFF", "Turn OFF"),
    ]

    mac = models.CharField(max_length=50)

    # ? Which sensor controls this rule
    sensor = models.CharField(max_length=20, choices=SENSOR_CHOICES)

    # ? Thresholds
    low_limit = models.FloatField()
    high_limit = models.FloatField()

    # ? Which output to control (valve or motor)
    output_device = models.CharField(max_length=20, choices=OUTPUT_CHOICES)

    # ? Actions
    action_on_low = models.CharField(max_length=3, choices=ACTION_CHOICES, default="ON")
    action_on_high = models.CharField(max_length=3, choices=ACTION_CHOICES, default="OFF")

    # ? Rule control
    enabled = models.BooleanField(default=True)
    priority = models.PositiveIntegerField(default=1)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Automation Rule"
        verbose_name_plural = "Automation Rules"
        unique_together = ("mac", "sensor", "output_device")

    def __str__(self):
        return f"{self.mac} | {self.sensor} ? {self.output_device}"


# ============================================================
# SENSOR LIMITS (AUTO-CONTROL FEATURE)
# ============================================================
class SensorLimit(models.Model):
    mac = models.CharField(max_length=50)
    sensor = models.CharField(max_length=50)

    high_limit = models.FloatField(null=True, blank=True)
    low_limit = models.FloatField(null=True, blank=True)

    # ? WHICH OUTPUT THIS LIMIT CONTROLS
    output_device = models.CharField(
        max_length=20,
        choices=[
            ("valve_1", "Valve 1"),
            ("valve_2", "Valve 2"),
            ("motor", "Water Motor"),
        ],
        default="valve_1"
    )

    valve_action = models.CharField(
        max_length=10,
        choices=[("on", "ON"), ("off", "OFF")],
        default="on",
    )

    class Meta:
        unique_together = ("mac", "sensor", "output_device")

    def __str__(self):
        return f"{self.mac} - {self.sensor} ? {self.output_device}"

# ============================================================
# SIMPLE LINEAR CALIBRATION (OLD VERSION)
# ============================================================
class SoilCalibration(models.Model):
    mac = models.CharField(max_length=50)
    sensor = models.CharField(max_length=20)
    input_low = models.FloatField()
    input_high = models.FloatField()
    output_low = models.FloatField()
    output_high = models.FloatField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("mac", "sensor")

    def __str__(self):
        return f"SoilCalibration({self.mac}, {self.sensor})"


# ============================================================
# CUBIC SPLINE CALIBRATION
# ============================================================
class SplineCalibration(models.Model):
    mac = models.CharField(max_length=50)
    sensor = models.CharField(max_length=50)

    # Arrays for raw ? calibrated mapping
    input_points = models.JSONField(default=list)
    output_points = models.JSONField(default=list)

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("mac", "sensor")

    def __str__(self):
        return f"SplineCalibration({self.mac}, {self.sensor})"


# ============================================================
# DEVICE INFORMATION
# ============================================================
class Device(models.Model):
    mac = models.CharField(max_length=50, unique=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    firmware_version = models.CharField(max_length=20, default="1.0.0")
    last_seen = models.DateTimeField(auto_now=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.mac


# ============================================================
# DEVICE CONFIG (TEMP THRESHOLD ETC.)
# ============================================================
class DeviceConfig(models.Model):
    mac_address = models.CharField(max_length=50, unique=True)

    temp_threshold_c = models.FloatField(default=30.0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.mac_address} - Temp:{self.temp_threshold_c}C"


# ============================================================
# SCHEDULES
# ============================================================

class Schedule(models.Model):
    mac = models.CharField(max_length=50, default="default")  # ? NEW — identifies the device

    slot = models.PositiveIntegerField()
    valveName = models.CharField(max_length=50)
    startHour = models.IntegerField()
    startMinute = models.IntegerField()
    endTime = models.CharField(max_length=5)
    valveStatus = models.BooleanField(default=True)
    days = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('mac', 'slot')  # ? each device has its own slot 1–7

    def __str__(self):
        return f"{self.mac} ? Slot {self.slot}: {self.valveName} ({self.startHour:02}:{self.startMinute:02}-{self.endTime})"


# ============================================================
# SENSOR DATA ROWS  (TimescaleDB, matching Worker INSERT)
# ============================================================
class SensorData(models.Model):
    mac = models.CharField(max_length=50, db_index=True)
    sensor = models.CharField(max_length=50)
    value = models.FloatField()

    # IMPORTANT — must match worker inserting `time`
    time = models.DateTimeField(db_index=True)

    class Meta:
        db_table = "sensor_data"
        ordering = ['-time']

    def __str__(self):
        return f"{self.mac} - {self.sensor}: {self.value}"


# ============================================================
# PROJECTS (UI DISPLAY)
# ============================================================
class Project(models.Model):
    PROJECT_TYPES = [
        ("irrigation", "Irrigation"),
        ("solar", "Solar"),
        ("pump", "Pump"),
        ("lighting", "Lighting"),
    ]

    project_name = models.CharField(max_length=100)
    description = models.TextField(blank=True)
    project_type = models.CharField(max_length=50, choices=PROJECT_TYPES)

    soil_moisture_1 = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    soil_moisture_2 = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temperature_ds18b20 = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    temperature_dht = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    humidity_dht = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.project_name} ({self.project_type})"
