# consumers.py
from channels.generic.websocket import AsyncWebsocketConsumer
import json

class SensorConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.mac = self.scope['url_route']['kwargs']['mac']

        self.group_name = f"device_{self.mac}"

        await self.channel_layer.group_add(
            self.group_name,
            self.channel_name
        )

        await self.accept()

    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(
            self.group_name,
            self.channel_name
        )

    async def sensor_update(self, event):
        await self.send(text_data=json.dumps(event["data"]))