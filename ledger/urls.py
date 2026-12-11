from django.urls import path

from ledger.views import WalletDetailView, WalletListCreateView

urlpatterns = [
    path("wallets/", WalletListCreateView.as_view(), name="wallet-list-create"),
    path("wallets/<uuid:id>/", WalletDetailView.as_view(), name="wallet-detail"),
]
