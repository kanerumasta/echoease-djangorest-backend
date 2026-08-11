from rest_framework import serializers

from .models import Dispute, DisputeEvidence
from .v2_serializers import (
    DisputeSerializerV2,
    EvidenceSerializer,
    EvidenceUploadSerializer,
)


class DisputeSerializer(serializers.Serializer):
    booking = serializers.IntegerField(write_only=True)
    reason = serializers.ChoiceField(choices=Dispute.Reason.choices)
    description = serializers.CharField(min_length=10, max_length=5000)


class DisputeEvidenceSerializer(EvidenceUploadSerializer):
    dispute = serializers.IntegerField(write_only=True)


SafeDisputeSerializer = DisputeSerializerV2
SafeEvidenceSerializer = EvidenceSerializer
