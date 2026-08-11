from django.db.models import Avg
from django.shortcuts import get_object_or_404
from rest_framework import pagination, status
from rest_framework.response import Response
from rest_framework.views import APIView

from artists.models import Artist
from booking.models import Booking

from .models import Review
from .serializers import ReviewsSerializer, SafeReviewSerializer
from .services import ReviewDomainError, create_review


class ReviewsPagination(pagination.PageNumberPagination):
    page_size = 10
    max_page_size = 20
    page_size_query_param = "page_size"


class ReviewsView(APIView):
    def post(self, request, *args, **kwargs):
        serializer = ReviewsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        booking = get_object_or_404(
            Booking,
            pk=serializer.validated_data["booking"],
            client=request.user,
        )
        try:
            review = create_review(
                booking=booking,
                client=request.user,
                rating=serializer.validated_data["rating"],
                feedback=serializer.validated_data.get("feedback", ""),
            )
        except ReviewDomainError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_409_CONFLICT)
        return Response(SafeReviewSerializer(review).data, status=status.HTTP_201_CREATED)


class ArtistReviews(APIView):
    def get(self, request, artist_id, *args, **kwargs):
        artist = get_object_or_404(Artist, pk=artist_id)
        reviews = Review.objects.filter(
            booking__artist=artist,
            is_canonical=True,
        ).aggregate(Avg("rating"))
        return Response(reviews, status=status.HTTP_200_OK)


class ArtistListReview(APIView):
    pagination_class = ReviewsPagination

    def get(self, request, artist_id):
        artist = get_object_or_404(Artist, pk=artist_id)
        reviews = Review.objects.filter(
            booking__artist=artist,
            is_canonical=True,
        ).select_related("client", "booking")
        paginator = self.pagination_class()
        page = paginator.paginate_queryset(reviews, request)
        return paginator.get_paginated_response(SafeReviewSerializer(page, many=True).data)
