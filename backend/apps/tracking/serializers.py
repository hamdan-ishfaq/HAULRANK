from rest_framework import serializers


class PositionItemSerializer(serializers.Serializer):
    truck = serializers.IntegerField(min_value=1)
    latitude = serializers.FloatField(min_value=-90, max_value=90)
    longitude = serializers.FloatField(min_value=-180, max_value=180)
    recorded_at = serializers.DateTimeField()


class PositionBatchSerializer(serializers.Serializer):
    positions = PositionItemSerializer(many=True, allow_empty=False, max_length=500)


class SimulateSerializer(serializers.Serializer):
    assignment = serializers.IntegerField()
    progress = serializers.FloatField(min_value=0, max_value=1)
