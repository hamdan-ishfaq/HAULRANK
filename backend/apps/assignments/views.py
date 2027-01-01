from django.db import IntegrityError, transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Assignment
from .serializers import AssignmentSerializer, AssignmentStatusSerializer

# Name of the partial unique index in models.py / migrations 0002.
ACTIVE_PER_LOAD_CONSTRAINT = "uniq_active_assignment_per_load"


class AssignmentViewSet(viewsets.ModelViewSet):
    serializer_class = AssignmentSerializer
    http_method_names = ["get", "post", "patch", "head", "options"]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            # Savepoint: a lost race must not leave the request transaction broken.
            with transaction.atomic():
                self.perform_create(serializer)
        except IntegrityError as exc:
            # Only the one-active-offer-per-load race becomes 409; any other
            # integrity error is re-raised and stays a server error.
            diag = getattr(exc.__cause__, "diag", None)
            if getattr(diag, "constraint_name", None) != ACTIVE_PER_LOAD_CONSTRAINT:
                raise
            return Response(
                {"detail": "This load was just taken", "code": "load_already_taken"},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def get_queryset(self):
        return Assignment.objects.filter(
            truck__carrier__owner=self.request.user
        ).select_related("load", "truck", "truck__driver", "truck__carrier__owner")

    def partial_update(self, request, *args, **kwargs):
        ser = AssignmentStatusSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            assignment = self.get_object()
            assignment.transition_to(
                ser.validated_data["status"], by=request.user.username
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(AssignmentSerializer(assignment).data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        assignment = self.get_object()
        return Response({"id": assignment.id, "history": assignment.status_history})
