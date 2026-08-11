from django.utils.timezone import localtime
from rest_framework import serializers

from .models import Transaction


class TransactionSerializer(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True)
    payment_id = serializers.UUIDField(
        source="payment.public_id",
        read_only=True,
        allow_null=True,
    )
    refund_id = serializers.UUIDField(
        source="refund.public_id",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = Transaction
        fields = (
            "public_id",
            "transaction_reference",
            "transaction_type",
            "direction",
            "amount",
            "title",
            "booking_id",
            "payment_id",
            "refund_id",
            "created_at",
        )
        read_only_fields = fields

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation["formatted_created_at"] = localtime(instance.created_at).strftime(
            "%b %d, %Y %I:%M %p"
        )
        return representation
