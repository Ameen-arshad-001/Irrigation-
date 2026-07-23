from rest_framework import serializers
from .models import Project, SensorData
from .models import Schedule
from .models import DeviceConfig
from .models import Device, SoilCalibration
from .models import SensorLimit
from .models import AutomationRule

class AutomationRuleSerializer(serializers.ModelSerializer):

    class Meta:
        model = AutomationRule
        fields = "__all__"

    def validate(self, data):
        low = data.get("low_limit")
        high = data.get("high_limit")

        # ? Basic numeric safety
        if low is not None and high is not None:
            if low >= high:
                raise serializers.ValidationError(
                    "low_limit must be LESS than high_limit"
                )

        # ? Normalize sensor input (important for MQTT + DB matching)
        if "sensor" in data:
            data["sensor"] = data["sensor"].lower()

        # ? Normalize output device (if you upgraded model)
        if "output_device" in data:
            data["output_device"] = data["output_device"].lower()

        return data

class SensorLimitSerializer(serializers.ModelSerializer):
    class Meta:
        model = SensorLimit
        fields = "__all__"

    def validate(self, data):
        high = data.get("high_limit")
        low = data.get("low_limit")
        action = data.get("valve_action")

        # Validate limits only if both values exist
        if high is not None and low is not None:
            if low >= high:
                raise serializers.ValidationError("low_limit must be less than high_limit")

        # Validate valve action
        if action not in ("on", "off"):
            raise serializers.ValidationError("valve_action must be 'on' or 'off'")

        return data

class SoilCalibrationSerializer(serializers.ModelSerializer):
    class Meta:
        model = SoilCalibration
        fields = "__all__"

    def validate(self, data):
        if data["input_low"] >= data["input_high"]:
            raise serializers.ValidationError("input_low must be less than input_high")
        return data

class DeviceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Device
        fields = "__all__"

class DeviceConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceConfig
        fields = "__all__"


class ScheduleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Schedule
        fields = "__all__"

class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = "__all__"

class SensorDataSerializer(serializers.ModelSerializer):
    class Meta:
        model = SensorData
        fields = '__all__'