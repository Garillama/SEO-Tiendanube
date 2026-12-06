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
        DIAGNOSIS = "diagnosis", "Diagnóstico de evidencia guardada"
        SEARCH = "search", "Importación de Search Console"
        INSPECT = "inspect", "Inspección de URL en Google"
        REPORT = "report", "Reporte HTML y PDF"
        ANALYTICS = "analytics", "Importación de Analytics 4"
        QUALITY = "quality", "Rendimiento y calidad web"
        THEME = "theme", "Descarga de plantilla por CLI"
        SOURCE = "source", "Relación de hallazgos con código"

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
    source_search_connection = models.ForeignKey("searchconsole.SearchConnection", null=True, on_delete=models.SET_NULL)
    source_connected_at = models.DateTimeField()
    domain = models.CharField(max_length=253)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.CATALOG)
    source_job = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="diagnostic_runs")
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
    def search_snapshot(self):
        return self.search_inspection if self.kind == self.Kind.INSPECT else self.search_import

    @property
    def status_label(self):
        if self.kind == self.Kind.SOURCE and self.status == self.Status.SUCCEEDED:
            return "Relación con código preparada"
        if self.kind == self.Kind.SOURCE and self.status == self.Status.LIMITED:
            return "Relación con código de muestra parcial"
        if self.kind == self.Kind.THEME and self.status == self.Status.SUCCEEDED:
            return "Plantilla descargada"
        if self.status == self.Status.LIMITED:
            if self.kind == self.Kind.DIAGNOSIS:
                return 'Diagnóstico de muestra parcial'
            if self.kind == self.Kind.CRAWL:
                return 'Rastreo parcial'
        if self.kind == self.Kind.QUALITY and self.status == self.Status.SUCCEEDED:
            return "Auditoría de calidad guardada"
        if self.kind == self.Kind.ANALYTICS and self.status == self.Status.SUCCEEDED:
            return "Analytics guardado"
        if self.kind == self.Kind.REPORT and self.status == self.Status.SUCCEEDED:
            return "Reporte generado"
        if self.kind == self.Kind.INSPECT and self.status == self.Status.SUCCEEDED:
            return "Inspección guardada"
        if self.kind == self.Kind.SEARCH and self.status == self.Status.SUCCEEDED:
            return "Importación guardada"
        if self.kind == self.Kind.DIAGNOSIS and self.status == self.Status.SUCCEEDED:
            return "Diagnóstico completado"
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
            "body_too_large": "El recurso supera el límite de tamaño permitido",
        }.get(self.outcome, "Sin clasificación")

    @property
    def resource_label(self):
        return {"page": "Página", "robots": "Robots.txt", "sitemap": "Sitemap"}.get(self.resource, "Recurso")

    class Meta:
        ordering = ["collected_at", "id"]
        constraints = [models.UniqueConstraint(fields=["job", "url"], name="unique_crawl_url")]


class PageDiagnostic(models.Model):
    job = models.ForeignKey(AuditJob, on_delete=models.CASCADE, related_name="diagnostics")
    record = models.ForeignKey(CrawlRecord, on_delete=models.CASCADE, related_name="diagnostics")
    engine_version = models.CharField(max_length=30)
    fingerprint = models.CharField(max_length=64)
    facts = models.JSONField(default=dict)
    analyzed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["record__url", "id"]
        constraints = [models.UniqueConstraint(fields=["job", "record"], name="unique_diagnostic_input")]


class Finding(models.Model):
    class Priority(models.TextChoices):
        P1 = "P1", "P1 · Revisar primero"
        P2 = "P2", "P2 · Revisar después"
        P3 = "P3", "P3 · Recomendación o contexto"

    class Certainty(models.TextChoices):
        OBSERVED = "verified_by_tool", "Observado en la captura"
        EXTERNAL = "requires_external_verification", "Requiere comprobación adicional"

    class Category(models.TextChoices):
        TECHNICAL = "technical", "Rastreo e indexabilidad observable"
        METADATA = "metadata", "Títulos y descripciones"
        HEADINGS = "headings", "Encabezados"
        IMAGES = "images", "Imágenes"
        LINKS = "links", "Enlaces y paginación"
        CONTENT = "content", "Contenido y duplicados"
        INTERNATIONAL = "international", "Versiones localizadas"
        STRUCTURED = "structured", "Datos estructurados"

    diagnostic = models.ForeignKey(PageDiagnostic, on_delete=models.CASCADE, related_name="findings")
    code = models.CharField(max_length=60)
    priority = models.CharField(max_length=2, choices=Priority.choices)
    category = models.CharField(max_length=15, choices=Category.choices)
    certainty = models.CharField(max_length=32, choices=Certainty.choices)
    title = models.CharField(max_length=200)
    recommendation = models.TextField()
    evidence = models.JSONField(default=dict)

    @property
    def reference_url(self):
        root = "https://developers.google.com/search/docs/"
        if self.category == "structured":
            return root + "appearance/structured-data/intro-structured-data?hl=es"
        if self.code == "noindex_observed" or self.code == "robots_excluded":
            return root + "crawling-indexing/robots-meta-tag?hl=es"
        if "canonical" in self.code or self.category == "content":
            return root + "crawling-indexing/consolidate-duplicate-urls?hl=es"
        if self.category == "international":
            return root + "specialty/international/localized-versions?hl=es"
        if self.category == "images":
            return root + "appearance/google-images?hl=es"
        if self.code.startswith("description"):
            return root + "appearance/snippet?hl=es"
        if self.category in {"metadata", "headings"}:
            return root + "appearance/title-link?hl=es"
        if self.category == "links":
            return root + "crawling-indexing/links-crawlable?hl=es"
        return "https://developers.google.com/crawling/docs/troubleshooting/http-status-codes?hl=es"

    class Meta:
        ordering = ["priority", "diagnostic__record__url", "code", "id"]
        constraints = [models.UniqueConstraint(fields=["diagnostic", "code"], name="unique_diagnostic_rule")]


class WebQuality(models.Model):
    job = models.OneToOneField(AuditJob, on_delete=models.CASCADE, related_name='web_quality')
    requested_url = models.URLField(max_length=2048)
    strategy = models.CharField(max_length=7, choices=[('mobile', 'Móvil'), ('desktop', 'Computadora')])
    source = models.CharField(max_length=12, choices=[('pagespeed', 'PageSpeed Insights'), ('import', 'Lighthouse importado')])
    result = models.JSONField(default=dict)
    collected_at = models.DateTimeField(null=True)
