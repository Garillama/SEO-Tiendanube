import uuid

from django.conf import settings
from django.db import models


ACTIVE = ("queued", "running")


class QueueState(models.Model):
    """Singleton row serializes admission limits across web processes."""
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)


class AuditJob(models.Model):
    class Kind(models.TextChoices):
        CATALOG = "catalog", "Lectura del catálogo"
        CRAWL = "crawl", "Rastreo del sitio"

    class Status(models.TextChoices):
        QUEUED = "queued", "En cola"
        RUNNING = "running", "En ejecución"
        SUCCEEDED = "succeeded", "Lectura completada"
        LIMITED = "limited", "Límite de páginas alcanzado"
        FAILED = "failed", "No se pudo completar"
        CANCELLED = "cancelled", "Cancelado"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey("workspace.Project", on_delete=models.CASCADE, related_name="audit_jobs")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)
    # No token is copied into a job. Reconnection invalidates the captured identity.
    source_connection = models.ForeignKey("tiendanube.StoreConnection", null=True, on_delete=models.SET_NULL)
    source_connected_at = models.DateTimeField()
    domain = models.CharField(max_length=253)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CATALOG)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.QUEUED)
    max_pages = models.PositiveSmallIntegerField(default=4)
    pages_processed = models.PositiveSmallIntegerField(default=0)
    items_processed = models.PositiveIntegerField(default=0)
    cancel_requested = models.BooleanField(default=False)
    summary = models.JSONField(default=dict)
    message = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True)
    heartbeat_at = models.DateTimeField(null=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "id"]
        constraints = [
            models.UniqueConstraint(fields=["project"], condition=models.Q(status__in=ACTIVE), name="one_active_audit_per_project"),
            models.CheckConstraint(condition=models.Q(max_pages__gte=2, max_pages__lte=20), name="audit_page_budget_range"),
            models.CheckConstraint(condition=models.Q(pages_processed__lte=models.F("max_pages")), name="audit_page_budget_not_exceeded"),
        ]
        indexes = [models.Index(fields=["status", "created_at"], name="audit_queue_order")]

    @property
    def active(self):
        return self.status in ACTIVE

    @property
    def status_label(self):
        if self.kind == self.Kind.CRAWL and self.status == self.Status.SUCCEEDED:
            return "Rastreo completado"
        return self.get_status_display()


class AuditPage(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="pages")
    resource = models.CharField(max_length=10, choices=[("products", "Productos"), ("categories", "Categorías")])
    number = models.PositiveIntegerField()
    items = models.JSONField(default=list)
    total_reported = models.PositiveBigIntegerField(null=True)
    language = models.CharField(max_length=20)
    collected_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["collected_at", "id"]
        constraints = [models.UniqueConstraint(fields=["job", "resource", "number"], name="unique_audit_source_page")]


class CrawlRecord(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="crawl_records")
    url = models.CharField(max_length=2048)
    resource = models.CharField(max_length=10)
    source = models.CharField(max_length=2048, blank=True)
    status_code = models.PositiveSmallIntegerField(null=True)
    outcome = models.CharField(max_length=30)
    redirect_to = models.CharField(max_length=2048, blank=True)
    content_type = models.CharField(max_length=200, blank=True)
    body_hash = models.CharField(max_length=64, blank=True)
    body = models.TextField(blank=True)
    links = models.JSONField(default=list)
    metadata = models.JSONField(default=dict)
    collected_at = models.DateTimeField(auto_now_add=True)

    @property
    def outcome_label(self):
        return {
            "received": "Respuesta recibida", "blocked_robots": "No permitido por robots.txt",
            "robots_absent": "Robots.txt no disponible (404 o 410)", "invalid_sitemap": "Formato de sitemap no admitido",
            "redirect_loop": "Bucle de redirección", "redirect_limit": "Límite de saltos alcanzado",
            "redirect_excluded": "Destino de redirección fuera del alcance", "http_blocked": "Bloqueo HTTP; rastreo detenido",
            "blocked_destination": "Dirección de destino no permitida", "download_failed": "No se pudo descargar",
        }.get(self.outcome, "Sin clasificación")

    @property
    def resource_label(self):
        return {"page": "Página", "robots": "Robots.txt", "sitemap": "Sitemap"}.get(self.resource, "Recurso")

    class Meta:
        ordering = ["collected_at", "id"]
        constraints = [models.UniqueConstraint(fields=["job", "url"], name="unique_crawl_url")]
