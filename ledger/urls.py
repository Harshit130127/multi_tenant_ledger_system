from django.urls import path

from ledger.views import (
    TransferCreateView,
    WalletDetailView,
    WalletListCreateView,
    LedgerEntryListView,
)

urlpatterns = [
    path("wallets/", WalletListCreateView.as_view(), name="wallet-list-create"),
    path("wallets/<uuid:id>/", WalletDetailView.as_view(), name="wallet-detail"),
    path("transfers/", TransferCreateView.as_view(), name="transfer-create"),
    path("ledger-entries/", LedgerEntryListView.as_view(), name="ledger-entry-list"),

]
