from rest_framework.response import Response
from rest_framework.views import APIView

from apps.fleet.models import Truck
from apps.fleet_opt.engine import run_optimize
from apps.fleet_opt.locks import locked_pairs_for_carrier
from apps.scoring.candidates import fleet_candidates
from apps.scoring.engine import TruckInput
from integrations.eia import get_diesel_usd_per_gal


class FleetOptimizeView(APIView):
    def post(self, request):
        solver = (
            request.query_params.get("solver")
            or (request.data.get("solver") if isinstance(request.data, dict) else None)
            or "mip"
        )
        qs = (
            Truck.objects.filter(carrier__owner=request.user)
            .select_related("driver", "carrier")
            .order_by("id")
        )
        trucks_in: list[TruckInput] = []
        for t in qs:
            if not hasattr(t, "driver"):
                continue
            d = t.driver
            trucks_in.append(
                TruckInput(
                    id=t.id,
                    equipment_type=t.equipment_type,
                    lat=t.current_lat,
                    lon=t.current_lon,
                    mpg=t.mpg,
                    hos_hours_remaining=d.hos_hours_remaining,
                    preferred_markets=list(d.preferred_markets or []),
                    no_go_markets=list(d.no_go_markets or []),
                )
            )
        locked = locked_pairs_for_carrier(request.user)
        loads = fleet_candidates(trucks_in, [load_id for _, load_id in locked])
        diesel = get_diesel_usd_per_gal()
        result = run_optimize(
            trucks_in,
            loads,
            diesel,
            solver=str(solver),
            locked_pairs=locked,
        )
        return Response(
            {
                "diesel_usd_per_gal": diesel,
                "solver": result.solver,
                "objective_value": result.objective_value,
                "assignments": [
                    {
                        "truck_id": p.truck_id,
                        "load_id": p.load_id,
                        "score": p.score,
                    }
                    for p in result.assignments
                ],
                "constraints_summary": result.constraints_summary,
                "baseline_comparison": result.baseline_comparison,
                "locked_assignments": result.locked_assignments,
            }
        )
