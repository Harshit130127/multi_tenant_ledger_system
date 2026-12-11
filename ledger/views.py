from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from ledger.authentication import APIKeyAuthentication
from ledger.models import Wallet
from ledger.serializers import WalletSerializer


class WalletListCreateView(APIView):
    authentication_classes = [APIKeyAuthentication]

    def post(self, request):
        serializer = WalletSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        wallet = serializer.save(tenant=request.user)
        return Response(
            WalletSerializer(wallet).data,
            status=status.HTTP_201_CREATED,
        )


class WalletDetailView(APIView):
    authentication_classes = [APIKeyAuthentication]

    def get(self, request, id):
        wallet = get_object_or_404(
            Wallet,
            id=id,
            tenant=request.user,
        )
        return Response(WalletSerializer(wallet).data)
