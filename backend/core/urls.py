from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView

from . import views

router = DefaultRouter()
router.register("outlets", views.OutletViewSet, basename="outlet")
router.register("products", views.ProductViewSet, basename="product")
router.register("quests", views.QuestViewSet, basename="quest")
router.register("audits", views.AuditViewSet, basename="audit")
router.register("rewards", views.RewardViewSet, basename="reward")
router.register("hq/transactions", views.TransactionViewSet, basename="hq-transaction")

urlpatterns = [
    path("health/", views.HealthView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/refresh/", TokenRefreshView.as_view()),
    path("auth/me/", views.MeView.as_view()),
    path("leaderboard/", views.LeaderboardView.as_view()),
    path("hq/summary/", views.HQSummaryView.as_view()),
    path("hq/alerts/", views.HQAlertsView.as_view()),
    path("hq/coverage/", views.HQCoverageView.as_view()),
    path("hq/activity/", views.HQActivityView.as_view()),
    path("hq/topup/", views.TopUpView.as_view()),
    path("mpesa/callback/<str:token>/", views.MpesaCallbackView.as_view()),
    path("", include(router.urls)),
]