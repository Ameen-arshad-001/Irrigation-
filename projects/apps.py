from django.apps import AppConfig

class ProjectsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "projects"

    def ready(self):
        try:
            from .mqtt_listener import start_mqtt_listener
            start_mqtt_listener()
        except Exception as e:
            print(f"[MQTT] Listener not started: {e}")
