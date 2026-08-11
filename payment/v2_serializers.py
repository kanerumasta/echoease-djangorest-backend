from decimal import Decimal

from rest_framework import serializers

from transaction.models import Transaction

from .models import Payment, Refund


INVOICE_PAYMENT_TYPE_CHOICES = (
    (Payment.Type.DOWNPAYMENT, "Downpayment"),
    (Payment.Type.FINAL_PAYMENT, "Final payment"),
)


class InvoiceCreateSerializer(serializers.Serializer):
    booking_id = serializers.UUIDField()
    payment_type = serializers.ChoiceField(
        choices=INVOICE_PAYMENT_TYPE_CHOICES
    )
    redirect_url = serializers.URLField(max_length=1000)


class RefundCreateSerializer(serializers.Serializer):
    amount = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.01"),
    )
    reason = serializers.CharField(max_length=1000, allow_blank=False)


class RefundSerializerV2(serializers.ModelSerializer):
    class Meta:
        model = Refund
        fields = ("public_id", "amount", "reason", "status", "created_at", "completed_at")
        read_only_fields = fields


class PaymentSerializerV2(serializers.ModelSerializer):
    refunds = RefundSerializerV2(many=True, read_only=True)

    class Meta:
        model = Payment
        fields = (
            "public_id",
            "payment_reference",
            "payment_type",
            "payment_status",
            "amount",
            "net_amount",
            "processing_fee",
            "echoease_fee",
            "payment_method",
            "payer_channel",
            "payment_date",
            "paid_at",
            "refunds",
        )
        read_only_fields = fields


class InvoicePaymentSerializerV2(PaymentSerializerV2):
    invoice_url = serializers.URLField(
        source="provider_invoice_url",
        read_only=True,
    )

    class Meta(PaymentSerializerV2.Meta):
        fields = PaymentSerializerV2.Meta.fields + ("invoice_url",)
        read_only_fields = fields


class LedgerEntrySerializer(serializers.ModelSerializer):
    booking_id = serializers.UUIDField(source="booking.public_id", read_only=True)
    payment_id = serializers.UUIDField(source="payment.public_id", read_only=True, allow_null=True)
    refund_id = serializers.UUIDField(source="refund.public_id", read_only=True, allow_null=True)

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
