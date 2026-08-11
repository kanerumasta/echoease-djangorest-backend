from rest_framework import serializers

from dispute.v2_serializers import ReviewPublicSerializer


class ReviewsSerializer(serializers.Serializer):
    booking = serializers.IntegerField(write_only=True)
    rating = serializers.IntegerField(min_value=1, max_value=5)
    feedback = serializers.CharField(required=False, allow_blank=True, max_length=2000)


SafeReviewSerializer = ReviewPublicSerializer
