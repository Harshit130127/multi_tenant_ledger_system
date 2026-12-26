from rest_framework.pagination import LimitOffsetPagination
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    OpenApiTypes,
    extend_schema,
)

from ledger.services import (
    TransferService,
    InsufficientFundsError,
    WalletNotFoundError,
    IdempotencyConflictError,
)

from ledger.authentication import APIKeyAuthentication, TenantAuthenticated
from ledger.models import LedgerEntry, Wallet
from ledger.serializers import (
    TransferRequestSerializer,
    TransferSerializer,
    WalletSerializer,
    LedgerEntryHistorySerializer,
    LedgerEntryQuerySerializer,
    LedgerEntryPageSerializer,
)


class WalletListCreateView(APIView):
    authentication_classes = [APIKeyAuthentication]
    permission_classes = [TenantAuthenticated]

    @extend_schema(
        request=WalletSerializer,
        responses={201: WalletSerializer},
        tags=["Wallets"],
    )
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
    permission_classes = [TenantAuthenticated]

    @extend_schema(
        responses={
            200: WalletSerializer,
            404: OpenApiResponse(description="Wallet not found."),
        },
        tags=["Wallets"],
    )
    def get(self, request, id):
        wallet = get_object_or_404(
            Wallet,
            id=id,
            tenant=request.user,
        )
        return Response(WalletSerializer(wallet).data)




class LedgerEntryPagination(LimitOffsetPagination):
    default_limit = 20
    max_limit = 100


class LedgerEntryListView(APIView):
    authentication_classes = [APIKeyAuthentication]
    permission_classes = [TenantAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="wallet_id",
                type=OpenApiTypes.UUID,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Filter ledger entries by wallet UUID.",
            ),
            OpenApiParameter(
                name="limit",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Number of entries to return (maximum 100).",
            ),
            OpenApiParameter(
                name="offset",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Number of entries to skip.",
            ),
        ],
        responses={200: LedgerEntryPageSerializer},
        tags=["Ledger"],
    )
    def get(self, request):
        # Validate query parameters.
        query_serializer = LedgerEntryQuerySerializer(
            data=request.query_params
        )
        query_serializer.is_valid(raise_exception=True)

        # Retrieve only this tenant's ledger entries.
        entries = (
            LedgerEntry.objects
            .filter(
                transfer__tenant=request.user,
                wallet__tenant=request.user,
            )
            .select_related("transfer", "wallet")
            .order_by("-created_at", "-id")
        )

        # Apply optional wallet filter.
        wallet_id = query_serializer.validated_data.get("wallet_id")

        if wallet_id:
            entries = entries.filter(wallet_id=wallet_id)

        # Apply pagination.
        paginator = LedgerEntryPagination()
        page = paginator.paginate_queryset(
            entries,
            request,
            view=self,
        )

        serializer = LedgerEntryHistorySerializer(
            page,
            many=True,
        )

        return paginator.get_paginated_response(serializer.data)



        """
TransferCreateView
It does five important things:
1. Identifies who is making the request.
2. Checks whether the request has already been processed (idempotency).
3. Locks the relevant wallets to prevent concurrent balance modifications.
4. Updates wallet balances and creates a transfer record.
5. Creates corresponding debit and credit ledger entries.

        """

class TransferCreateView(APIView):
    authentication_classes = [APIKeyAuthentication]
    permission_classes = [TenantAuthenticated]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.HEADER,
                required=True,
                description="Unique key identifying this transfer request.",
            )
        ],
        request=TransferRequestSerializer,
        responses={
            200: TransferSerializer,
            201: TransferSerializer,
            400: OpenApiResponse(
                description="Invalid request or insufficient funds."
            ),
            404: OpenApiResponse(description="Wallet not found."),
            409: OpenApiResponse(
                description="Idempotency key payload conflict."
            ),
        },
        tags=["Transfers"],
    )
    def post(self, request):

        # Step 1: Read and validate the Idempotency-Key header.
        idempotency_key = request.headers.get("Idempotency-Key")

        if not idempotency_key:
            return Response(
                {"detail": "Idempotency-Key header is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if len(idempotency_key) > 255:
            return Response(
                {
                    "detail": (
                        "Idempotency-Key must be 255 characters or fewer."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Step 2: Validate the incoming request data.
        serializer = TransferRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # Step 3: Extract validated data.
        from_wallet_id = serializer.validated_data["from_wallet_id"]
        to_wallet_id = serializer.validated_data["to_wallet_id"]
        amount = serializer.validated_data["amount"]

        tenant = request.user

        # Step 4: Delegate the transfer operation to the service layer.
        try:
            transfer, created = TransferService.create_transfer(
                tenant=tenant,
                from_wallet_id=from_wallet_id,
                to_wallet_id=to_wallet_id,
                amount=amount,
                idempotency_key=idempotency_key,
            )

        # Step 5: Convert business exceptions into HTTP responses.

        except InsufficientFundsError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except WalletNotFoundError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_404_NOT_FOUND,
            )

        except IdempotencyConflictError as exc:
            return Response(
                {"detail": str(exc)},
                status=status.HTTP_409_CONFLICT,
            )

        # Step 6: Serialize the transfer and return the appropriate status.
        response_status = (
            status.HTTP_201_CREATED
            if created
            else status.HTTP_200_OK
        )

        return Response(
            TransferSerializer(transfer).data,
            status=response_status,
        )
