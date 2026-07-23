import os
from django.core.asgi import get_asgi_application
from channels.routing import ProtocolTypeRouter
from .routing import application as channels_app

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'irrigation.settings')

django_asgi_app = get_asgi_application()

application = ProtocolTypeRouter({
    "http": django_asgi_app,
    "websocket": channels_app["websocket"],
})