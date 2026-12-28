from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import DinacharyaRecommendation
from .serializers import DinacharyaSerializer
from .services import generate_routine, is_stale, local_date


class TodayRoutineView(APIView):
    """GET /api/v1/dinacharya/today - engine output for today (cached per user/date).

    Rebuilt automatically when the dosha assessment or the saved place changed since it was generated.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        rec = DinacharyaRecommendation.objects.filter(user=request.user, date=local_date(request.user)).first()
        if rec is None:
            return Response({"detail": "No routine generated yet. POST /dinacharya/recommend first."}, status=404)
        if is_stale(rec, request.user):
            rec = generate_routine(request.user)
        return Response(DinacharyaSerializer(rec).data)


class RecommendView(APIView):
    """GET /api/v1/dinacharya/recommend - generate + persist today's routine."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(DinacharyaSerializer(generate_routine(request.user)).data)


class SeasonView(APIView):
    """GET /api/v1/dinacharya/season[?lat=..] - today's ritu (public: shown on the home page)."""

    permission_classes = [permissions.AllowAny]

    def get(self, request):
        from datetime import date

        from .ritu import season_for, season_info

        try:
            northern = float(request.query_params.get("lat", 0)) >= 0
        except ValueError:
            northern = True
        return Response(season_info(season_for(date.today(), northern=northern)))
