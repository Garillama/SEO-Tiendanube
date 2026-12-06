from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET


@require_GET
def home(request):
    return render(request, "dashboard/home.html")


@require_GET
def health(request):
    # Liveness only: no credentials, database details or provider requests.
    return JsonResponse({"status": "ok"})
