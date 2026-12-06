from django.urls import reverse


class PrivateWorkspaceMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.user.is_authenticated or request.path == "/integrations/google/callback/":
            response["Cache-Control"] = "private, no-store"
        if request.path == "/integrations/google/callback/":
            response["Referrer-Policy"] = "no-referrer"
        # Expired sessions must navigate to login, not swap login into a fragment.
        if request.headers.get("HX-Request") == "true" and response.status_code == 302:
            location = response.get("Location", "")
            if location.startswith(reverse("login") + "?"):
                response.status_code = 200
                response["HX-Redirect"] = location
                del response["Location"]
                response.content = b""
        return response
