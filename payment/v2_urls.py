from django.urls import path

from .v2_views import (
    InvoiceCreateViewV2,
    LedgerDetailView,
    LedgerListView,
    PaymentDetailView,
    PaymentListView,
    RefundCreateView,
)


app_name = "payment_v2"

urlpatterns = [
    path("", PaymentListView.as_view(), name="list"),
    path("invoices/", InvoiceCreateViewV2.as_view(), name="invoice-create"),
    path("ledger/", LedgerListView.as_view(), name="ledger"),
    path("ledger/<uuid:public_id>/", LedgerDetailView.as_view(), name="ledger-detail"),
    path("<uuid:public_id>/", PaymentDetailView.as_view(), name="detail"),
    path("<uuid:public_id>/refunds/", RefundCreateView.as_view(), name="refund-create"),
]
